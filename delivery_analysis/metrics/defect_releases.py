"""Defects and escape rate per release, from the synced Jira data (the MD Defect Dashboard kit's rules).

Read-only over work_item, property and link. Releases come from the fix_versions/versions properties of
synced tickets; overrides (skips, tracker fold, pinned regression tickets) live in defect_release_rules.json.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timezone, tzinfo
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT = "MD"
RULES_PATH = Path(__file__).with_name("defect_release_rules.json")
ISO_Z = "%Y-%m-%dT%H:%M:%SZ"
TRACKER_RE = re.compile(r"^\s*(\d+\.\d+)\s+regression(?:\s+round\s+\d+|\s+lite)?\s*$", re.I)
NAME_RE = re.compile(r"^\d+\.\d+(?:\.\d+)?$")
EXCLUDED_PROJECTS = ("QATL",)
RED, AMBER = 0.45, 0.25


def load_rules(path: Optional[Path] = None) -> Dict[str, Any]:
    return json.loads((path or RULES_PATH).read_text(encoding="utf-8"))


def normalize_name(name: Any) -> Optional[str]:
    """`3.42` -> `3.42.0`; a trailing `(note)` is dropped; anything non-numeric is no release."""
    text = re.sub(r"\s*\(.*\)\s*$", "", str(name or "")).strip()
    if not NAME_RE.match(text):
        return None
    return text if text.count(".") == 2 else text + ".0"


def band(rate: Optional[float]) -> Optional[str]:
    if rate is None:
        return None
    return "red" if rate >= RED else "amber" if rate >= AMBER else "green"


def _rate(caught: int, escaped: int) -> Optional[float]:
    return escaped / (caught + escaped) if caught + escaped else None


def _scalar(value: Optional[str]) -> Optional[str]:
    """A select/text field stored raw or as JSON ({"value": ...}, a string, or a one-item list)."""
    if value is None or value == "":
        return None
    try:
        parsed = json.loads(value)
    except ValueError:
        return str(value)
    if isinstance(parsed, list):
        parsed = parsed[0] if parsed else None
    if isinstance(parsed, dict):
        parsed = parsed.get("value") or parsed.get("name")
    return None if parsed in (None, "") else str(parsed)


def _number(value: Optional[str]) -> Optional[float]:
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _props(conn: sqlite3.Connection, name: str) -> Dict[str, str]:
    rows = conn.execute(
        "SELECT record_id, value FROM property WHERE record_kind = 'work_item' AND name = ?", (name,)
    ).fetchall()
    return {r[0]: r[1] for r in rows}


def _items(conn: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    rows = conn.execute(
        "SELECT source_id, project, key, type, summary, status, created_at, fetched_at FROM work_item "
        "WHERE source = 'jira'"
    ).fetchall()
    return {
        r[0]: {"id": r[0], "project": r[1], "key": r[2], "type": r[3], "summary": r[4] or "",
               "status": r[5] or "", "created_at": r[6], "fetched_at": r[7] or ""}
        for r in rows
    }


def _versions(items: Dict[str, Dict[str, Any]], conn: sqlite3.Connection) -> Dict[str, Dict[str, Any]]:
    """Version objects by id; the copy on the most recently fetched ticket wins."""
    best: Dict[str, Tuple[str, Dict[str, Any]]] = {}
    for name in ("fix_versions", "versions"):
        for rid, value in _props(conn, name).items():
            item = items.get(rid)
            if not item or item["project"] != PROJECT:
                continue
            try:
                lst = json.loads(value)
            except (TypeError, ValueError):
                continue
            for v in lst if isinstance(lst, list) else []:
                if isinstance(v, dict) and v.get("id") is not None:
                    vid = str(v["id"])
                    if vid not in best or item["fetched_at"] >= best[vid][0]:
                        best[vid] = (item["fetched_at"], v)
    return {vid: v for vid, (_, v) in best.items()}


def _releases(versions: Dict[str, Dict[str, Any]], rules: Dict[str, Any], today: date) -> List[Dict[str, Any]]:
    start = date.fromisoformat(rules["year_start"])
    skip = set(rules.get("release_overrides", {}).get("skip", []))
    seen: Dict[str, date] = {}
    for v in versions.values():
        name = normalize_name(v.get("name"))
        raw = str(v.get("name") or "").strip()
        if not name or name in skip or raw in skip or not v.get("released") or not v.get("releaseDate"):
            continue
        try:
            when = date.fromisoformat(str(v["releaseDate"])[:10])
        except ValueError:
            continue
        if start <= when <= today and (name not in seen or when < seen[name]):
            seen[name] = when
    ordered = sorted(seen.items(), key=lambda kv: (kv[1], tuple(int(p) for p in kv[0].split("."))))
    out = []
    for i, (name, when) in enumerate(ordered):
        nxt = ordered[i + 1][1] if i + 1 < len(ordered) else None
        major = ".".join(name.split(".")[:2]) + ".0"
        out.append({"name": name, "major": major, "date": when, "window_start": when, "window_end": nxt,
                    "current": nxt is None and i == len(ordered) - 1})
    return out


def _local_date(iso: str, tz: tzinfo) -> Optional[date]:
    try:
        return datetime.strptime(iso, ISO_Z).replace(tzinfo=timezone.utc).astimezone(tz).date()
    except (TypeError, ValueError):
        return None


def _trackers(items: Dict[str, Dict[str, Any]], rules: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Regression tracker items by source id -> {major release name, key}."""
    fold = rules.get("release_overrides", {}).get("fold_trackers", {})
    by_key = {i["key"]: i for i in items.values()}
    found: Dict[str, str] = {}
    for item in items.values():
        m = TRACKER_RE.match(item["summary"]) if item["type"] == "Story" and item["project"] == PROJECT else None
        if m:
            found[item["id"]] = m.group(1)
    for minor, keys in rules.get("regression_tickets", {}).items():
        for key in keys:
            if key in by_key:
                found[by_key[key]["id"]] = minor
    return {sid: {"key": items[sid]["key"], "major": fold.get(minor, minor + ".0")} for sid, minor in found.items()}


def _caught(
    conn: sqlite3.Connection, items: Dict[str, Dict[str, Any]], trackers: Dict[str, Dict[str, Any]]
) -> Dict[str, List[Dict[str, Any]]]:
    links = conn.execute(
        "SELECT from_id, to_id, kind FROM link WHERE from_kind = 'work_item' AND to_kind = 'work_item'"
    ).fetchall()
    children: Dict[str, List[str]] = defaultdict(list)
    for frm, to, kind in links:
        if kind == "parent":
            children[to].append(frm)

    def eligible(sid: str) -> bool:
        item = items.get(sid)
        return bool(item) and sid not in trackers and item["project"] not in EXCLUDED_PROJECTS \
            and item["status"] != "DISREGARD"

    out: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)
    for frm, to, kind in links:
        if kind == "parent":
            continue
        for tracker, other in ((frm, to), (to, frm)):
            if tracker not in trackers or not eligible(other):
                continue
            t = trackers[tracker]
            for sid in [other] + children.get(other, []):
                if eligible(sid) and items[sid]["key"] not in out[t["major"]]:
                    item = items[sid]
                    out[t["major"]][item["key"]] = {
                        "key": item["key"], "summary": item["summary"], "status": item["status"],
                        "major": t["major"], "via": t["key"], "link_type": kind}
    return {m: list(rows.values()) for m, rows in out.items()}


def _key_order(key: str) -> Tuple[str, int]:
    prefix, _, number = key.rpartition("-")
    return (prefix, int(number)) if number.isdigit() else (key, 0)


def defect_releases(conn: sqlite3.Connection, today: date, tz: tzinfo, rules: Dict[str, Any]) -> Dict[str, Any]:
    items = _items(conn)
    releases = _releases(_versions(items, conn), rules, today)
    fields = rules.get("fields", {})
    origin = _props(conn, fields.get("origin", "defect_origin_12165"))
    warranty = _props(conn, fields.get("warranty", "warranty_defect_11327"))
    points = _props(conn, fields.get("story_points", "story_points_10004"))
    start = date.fromisoformat(rules["year_start"])

    rel_rows = [dict(r, defects=0, defect_keys=[], sp=0.0) for r in releases]
    defects: List[Dict[str, Any]] = []
    before: List[str] = []
    for item in sorted(items.values(), key=lambda i: _key_order(i["key"])):
        if item["project"] != PROJECT or item["type"] != "Defect" or item["status"] == "DISREGARD":
            continue
        created = _local_date(item["created_at"], tz)
        if created is None or created < start:
            continue
        home = None
        for r in rel_rows:
            if r["window_start"] <= created and (r["window_end"] is None or created < r["window_end"]):
                home = r
        sp = _number(points.get(item["id"]))
        if home is None:
            before.append(item["key"])
        else:
            home["defects"] += 1
            home["defect_keys"].append(item["key"])
            home["sp"] += sp or 0
        defects.append({
            "key": item["key"], "summary": item["summary"], "status": item["status"], "created": created.isoformat(),
            "origin": _scalar(origin.get(item["id"])) or "Unknown", "warranty": _scalar(warranty.get(item["id"])),
            "sp": sp, "release": home["name"] if home else None, "major": home["major"] if home else None})
    by_key = {d["key"]: d for d in defects}

    trackers = _trackers(items, rules)
    caught = _caught(conn, items, trackers)
    majors: List[Dict[str, Any]] = []
    for name in dict.fromkeys(r["major"] for r in rel_rows):
        group = [r for r in rel_rows if r["major"] == name]
        keys = [k for r in group for k in r["defect_keys"]]
        current = any(r["current"] for r in group)
        c = caught.get(name, [])
        yes = [k for k in keys if (by_key[k]["warranty"] or "").lower() == "yes"]
        pend = [k for k in keys if not by_key[k]["warranty"]]
        rate = _rate(len(c), len(keys))
        majors.append({
            "major": name, "window_start": group[0]["window_start"].isoformat(),
            "window_end": None if current else group[-1]["window_end"].isoformat(), "current": current,
            "trackers": sorted({t["key"] for t in trackers.values() if t["major"] == name}, key=_key_order),
            "caught": len(c), "caught_keys": [r["key"] for r in c], "escaped": len(keys), "escaped_keys": keys,
            "warranty_yes": len(yes), "warranty_yes_keys": yes, "pending": len(pend), "pending_keys": pend,
            "rate": rate, "band": band(rate)})
    done = [m for m in majors if not m["current"]]
    tc, te = sum(m["caught"] for m in done), sum(m["escaped"] for m in done)
    rate = _rate(tc, te)
    as_of = max((i["fetched_at"] for i in items.values() if i["project"] == PROJECT and i["fetched_at"]), default=None)
    return {
        "project": PROJECT, "today": today.isoformat(), "as_of": as_of,
        "browse_url": rules["jira_site"].rstrip("/") + "/browse/",
        "releases": [dict(r, date=r["date"].isoformat(), window_start=r["window_start"].isoformat(),
                          window_end=r["window_end"].isoformat() if r["window_end"] else None,
                          sp=round(r["sp"], 2)) for r in rel_rows],
        "majors": majors, "totals": {"caught": tc, "escaped": te, "rate": rate, "band": band(rate)},
        "defects": defects, "caught": [row for m in majors for row in caught.get(m["major"], [])],
        "before_first_window": before,
    }
