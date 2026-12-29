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
NAMED_ORIGINS = ("MoveDocs", "C3", "CMS Integration")
ORIGIN_GROUPS = list(NAMED_ORIGINS) + ["Other", "Not set"]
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
    """Every release, oldest first. A release's window runs to the next release's date. Its `major` is the family it
    is shown under: the latest X.Y.0 released on or before it (its own X.Y.0 when none is), as the kit groups them."""
    start = date.fromisoformat(rules["year_start"])
    skip = set(rules.get("release_overrides", {}).get("skip", []))
    seen: Dict[str, date] = {}
    for v in versions.values():
        name = normalize_name(v.get("name"))
        raw = str(v.get("name") or "").strip()
        raw_base = re.sub(r"\s*\(.*\)\s*$", "", raw).strip()
        if not name or name in skip or raw in skip or raw_base in skip or not v.get("released") \
                or v.get("archived") or not v.get("releaseDate"):
            continue
        try:
            when = date.fromisoformat(str(v["releaseDate"])[:10])
        except ValueError:
            continue
        if start <= when <= today and (name not in seen or when < seen[name]):
            seen[name] = when
    ordered = sorted(seen.items(), key=lambda kv: (kv[1], tuple(int(p) for p in kv[0].split("."))))
    out = []
    family: Optional[str] = None
    for i, (name, when) in enumerate(ordered):
        if name.endswith(".0"):
            family = name
        nxt = ordered[i + 1][1] if i + 1 < len(ordered) else None
        out.append({"name": name, "major": family or ".".join(name.split(".")[:2]) + ".0", "date": when,
                    "window_start": when, "window_end": nxt, "current": nxt is None})
    return out


def _origin_group(origin: Optional[str]) -> str:
    if origin is None:
        return "Not set"
    return origin if origin in NAMED_ORIGINS else "Other"


def _tally(rows: List[Dict[str, Any]], field: str, order: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """[{name, count, keys}] for each value of `field`, biggest first (or in `order`, empty ones left out)."""
    groups: Dict[str, List[str]] = defaultdict(list)
    for d in rows:
        groups[d[field] or "Unknown"].append(d["key"])
    names = [n for n in order if n in groups] if order else \
        sorted(groups, key=lambda n: (-len(groups[n]), n))
    return [{"name": n, "count": len(groups[n]), "keys": groups[n]} for n in names]


def _origin_counts(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    return {o: sum(1 for d in rows if d["origin_group"] == o) for o in ORIGIN_GROUPS}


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
    """Per major: tickets linked to its trackers (any link type) plus the trackers' own sub-tasks, as the kit counts
    them. QATL-*, DISREGARD and the major's own trackers are left out; duplicates go within a major only."""
    links = conn.execute(
        "SELECT from_id, to_id, kind FROM link WHERE from_kind = 'work_item' AND to_kind = 'work_item'"
    ).fetchall()
    pairs: List[Tuple[str, str, str]] = []
    for frm, to, kind in links:
        if kind == "parent":
            if to in trackers:
                pairs.append((to, frm, "sub-task"))
            continue
        for tracker, other in ((frm, to), (to, frm)):
            if tracker in trackers:
                pairs.append((tracker, other, kind))

    out: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)
    for tracker, sid, kind in pairs:
        t = trackers[tracker]
        item = items.get(sid)
        if not item or item["project"] in EXCLUDED_PROJECTS or item["status"].upper() == "DISREGARD":
            continue
        if sid in trackers and trackers[sid]["major"] == t["major"]:
            continue
        if item["key"] not in out[t["major"]]:
            out[t["major"]][item["key"]] = {
                "key": item["key"], "summary": item["summary"], "status": item["status"],
                "major": t["major"], "via": t["key"], "link_type": kind}
    return {m: list(rows.values()) for m, rows in out.items()}


def _key_order(key: str) -> Tuple[str, int]:
    prefix, _, number = key.rpartition("-")
    return (prefix, int(number)) if number.isdigit() else (key, 0)


def _window_rows(windows: List[Dict[str, Any]], defects: List[Dict[str, Any]], field: str) -> None:
    """Put each defect in the window its created date falls in (sets d[field]); fills the windows' lists."""
    for d in defects:
        created = date.fromisoformat(d["created"])
        home = None
        for w in windows:
            if w["window_start"] <= created and (w["window_end"] is None or created < w["window_end"]):
                home = w
        d[field] = home["name"] if home else None
        if home:
            home["rows"].append(d)


def _summary(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    sp = sum(d["sp"] or 0 for d in rows)
    return {"defects": len(rows), "defect_keys": [d["key"] for d in rows], "sp": round(sp, 2),
            "by_origin": _origin_counts(rows)}


def _share(n: int, total: int) -> Optional[float]:
    return n / total if total else None


def _view(placed: List[Dict[str, Any]], before: List[str], top: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """KPIs, origin and status tallies over the defects one grouping places (every release, or majors only)."""
    total_sp = sum(d["sp"] or 0 for d in placed)
    origin_tally = _tally(placed, "origin_group", ORIGIN_GROUPS)
    moved = next((o for o in origin_tally if o["name"] == "MoveDocs"), {"count": 0, "keys": []})
    c3 = next((o for o in origin_tally if o["name"] == "C3"), {"count": 0, "keys": []})
    return {
        "kpis": {
            "total": len(placed), "total_keys": [d["key"] for d in placed], "sp": round(total_sp, 2),
            "sp_per_defect": round(total_sp / len(placed), 1) if placed else None,
            "movedocs": moved["count"], "movedocs_keys": moved["keys"],
            "movedocs_share": _share(moved["count"], len(placed)),
            "c3": c3["count"], "c3_keys": c3["keys"], "c3_share": _share(c3["count"], len(placed)),
            "top": top,
        },
        "by_origin": origin_tally,
        "other_origins": sorted({d["origin"] for d in placed if d["origin_group"] == "Other"}),
        "by_status": _tally(placed, "status"),
        "before_first_window": before,
    }


def defect_releases(conn: sqlite3.Connection, today: date, tz: tzinfo, rules: Dict[str, Any]) -> Dict[str, Any]:
    items = _items(conn)
    releases = _releases(_versions(items, conn), rules, today)
    fields = rules.get("fields", {})
    origin = _props(conn, fields.get("origin", "defect_origin_12165"))
    warranty = _props(conn, fields.get("warranty", "warranty_defect_11327"))
    points = _props(conn, fields.get("story_points", "story_points_10004"))
    start = date.fromisoformat(rules["year_start"])

    defects: List[Dict[str, Any]] = []
    for item in sorted(items.values(), key=lambda i: _key_order(i["key"])):
        if item["project"] != PROJECT or item["type"] != "Defect" or item["status"].upper() == "DISREGARD":
            continue
        created = _local_date(item["created_at"], tz)
        if created is None or created < start:
            continue
        raw_origin = _scalar(origin.get(item["id"]))
        defects.append({
            "key": item["key"], "summary": item["summary"], "status": item["status"], "created": created.isoformat(),
            "origin": raw_origin or "Not set", "origin_group": _origin_group(raw_origin),
            "warranty": _scalar(warranty.get(item["id"])), "sp": _number(points.get(item["id"]))})

    # Every-release windows (tab 1): a release runs to the next release of any kind.
    rel_windows = [dict(r, rows=[]) for r in releases]
    _window_rows(rel_windows, defects, "release")
    family_of = {r["name"]: r["major"] for r in releases}
    for d in defects:
        d["major"] = family_of.get(d["release"]) if d["release"] else None
    placed = [d for d in defects if d["release"]]
    before = [d["key"] for d in defects if not d["release"]]

    # Major windows (escape rate and the major view): an X.Y.0 runs to the next X.Y.0, patches included.
    major_windows = [dict(r, rows=[]) for r in releases if r["name"].endswith(".0")]
    for i, w in enumerate(major_windows):
        w["window_end"] = major_windows[i + 1]["window_start"] if i + 1 < len(major_windows) else None
        w["current"] = i + 1 == len(major_windows)
    _window_rows(major_windows, [dict(d) for d in defects], "escape_major")

    trackers = _trackers(items, rules)
    caught = _caught(conn, items, trackers)
    majors: List[Dict[str, Any]] = []
    for w in major_windows:
        name, rows = w["name"], w["rows"]
        keys = [d["key"] for d in rows]
        c = caught.get(name, [])
        yes = [d["key"] for d in rows if (d["warranty"] or "").lower() == "yes"]
        pend = [d["key"] for d in rows if not d["warranty"]]
        rate = _rate(len(c), len(keys))
        majors.append(dict(
            _summary(rows), major=name, window_start=w["window_start"].isoformat(),
            window_end=w["window_end"].isoformat() if w["window_end"] else None, current=w["current"],
            trackers=sorted({t["key"] for t in trackers.values() if t["major"] == name}, key=_key_order),
            caught=len(c), caught_keys=[r["key"] for r in c], escaped=len(keys), escaped_keys=keys,
            warranty_yes=len(yes), warranty_yes_keys=yes, pending=len(pend), pending_keys=pend,
            rate=rate, band=band(rate)))

    done = [m for m in majors if not m["current"]]
    tc, te = sum(m["caught"] for m in done), sum(m["escaped"] for m in done)
    rate = _rate(tc, te)
    totals = {
        "caught": tc, "escaped": te, "rate": rate, "band": band(rate), "majors_tracked": len(done),
        "caught_keys": [k for m in done for k in m["caught_keys"]],
        "caught_majors": [m["major"] for m in done for _ in m["caught_keys"]],
        "escaped_keys": [k for m in done for k in m["escaped_keys"]],
        "warranty_yes": sum(m["warranty_yes"] for m in done),
        "warranty_yes_keys": [k for m in done for k in m["warranty_yes_keys"]],
        "pending": sum(m["pending"] for m in done), "pending_keys": [k for m in done for k in m["pending_keys"]],
    }

    families: List[Dict[str, Any]] = []
    for w in rel_windows:
        if not families or families[-1]["major"] != w["major"]:
            families.append({"major": w["major"], "releases": [], "rows": [], "current": False})
        families[-1]["releases"].append(w["name"])
        families[-1]["rows"].extend(w["rows"])
        families[-1]["current"] = families[-1]["current"] or w["current"]

    def pick_top(rows: List[Dict[str, Any]], key: str) -> Optional[Dict[str, Any]]:
        best = None
        for r in rows:
            if r["defects"] and (best is None or r["defects"] > best["defects"]):
                best = r
        return {"name": best[key], "defects": best["defects"], "defect_keys": best["defect_keys"],
                "current": best["current"]} if best else None

    out_releases = [dict(_summary(w["rows"]), name=w["name"], major=w["major"], date=w["date"].isoformat(),
                         window_start=w["window_start"].isoformat(),
                         window_end=w["window_end"].isoformat() if w["window_end"] else None, current=w["current"])
                    for w in rel_windows]
    major_placed = sorted((d for w in major_windows for d in w["rows"]), key=lambda d: _key_order(d["key"]))
    placed_keys = {d["key"] for d in major_placed}
    every_view = _view(placed, before, pick_top(out_releases, "name"))
    major_view = _view(major_placed, [d["key"] for d in defects if d["key"] not in placed_keys],
                       pick_top(majors, "major"))
    as_of = max((i["fetched_at"] for i in items.values() if i["project"] == PROJECT and i["fetched_at"]), default=None)
    return {
        "project": PROJECT, "year_start": start.isoformat(), "today": today.isoformat(), "as_of": as_of,
        "browse_url": rules["jira_site"].rstrip("/") + "/browse/",
        "origin_groups": ORIGIN_GROUPS,
        "releases": out_releases,
        "families": [dict(_summary(f["rows"]), major=f["major"], releases=f["releases"], current=f["current"])
                     for f in families],
        "majors": majors, "totals": totals,
        **every_view,
        "major_view": major_view,
        "defects": defects, "caught": [row for m in majors for row in caught.get(m["major"], [])],
    }
