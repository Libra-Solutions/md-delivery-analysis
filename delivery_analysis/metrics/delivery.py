"""Delivery page: serious incidents per N merged PRs (default 5), 4-week rolling, by local week."""
from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date, timedelta, tzinfo
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from delivery_analysis.metrics.window import _utc, local_day, week_start
from delivery_analysis.store.db import remembered

DEFAULT_PRIORITIES = ("Highest", "High")
ROLLING_WEEKS = 4


def incident_priorities(environ: Mapping[str, str]) -> List[str]:
    """The Jira priorities that make a Defect an incident (`INCIDENT_PRIORITIES`, comma-separated)."""
    names = [name.strip() for name in environ.get("INCIDENT_PRIORITIES", "").split(",")]
    return [name for name in names if name] or list(DEFAULT_PRIORITIES)


def incidents_weekly(
    conn: sqlite3.Connection,
    today: date,
    tz: tzinfo,
    weeks: int = 52,
    per: int = 5,
    priorities: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """The `weeks` full local weeks before the one containing `today`, oldest first."""
    if not 4 <= weeks <= 156:
        raise ValueError("weeks must be between 4 and 156.")
    if not 1 <= per <= 10000:
        raise ValueError("per must be between 1 and 10000.")
    names = tuple(priorities or DEFAULT_PRIORITIES)
    key = ("delivery_incidents", today, tz, weeks, per, names)
    return remembered(conn, key, lambda: _build(conn, today, tz, weeks, per, names))


def _build(
    conn: sqlite3.Connection, today: date, tz: tzinfo, weeks: int, per: int, names: Sequence[str]
) -> Dict[str, Any]:
    stamps = _source_stamps(conn, today, tz, weeks, names)
    incidents, merged = (_by_week(found, tz) for found in stamps)

    first = week_start(today) - timedelta(weeks=weeks)
    first_week = _first_pr_week(conn, tz)
    rows: List[Dict[str, Any]] = []
    for index in range(weeks):
        week = first + timedelta(weeks=index)
        if first_week and week < first_week:
            continue
        span = [week - timedelta(weeks=back) for back in range(ROLLING_WEEKS)]
        total = sum(merged[w] for w in span)
        # The week PR data starts in is partial: a rate needs the whole window after it.
        complete = first_week is not None and span[-1] > first_week
        rows.append({
            "week": week.isoformat(),
            "merged_prs": merged[week],
            "incidents": incidents[week],
            "rate": round(sum(incidents[w] for w in span) / total * per, 2) if complete and total else None,
        })
    listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"
    notes = [f"Incidents = MD Defects with priority {listed}, by created week."]
    if first_week and first_week > first:
        notes.append(
            f"Pull request data starts the week of {first_week:%d %b %Y}; the rate starts once four full weeks are in."
        )
    return {
        "weeks": weeks,
        "per": per,
        "priorities": list(names),
        "rows": rows,
        "notes": notes,
    }


def _first_pr_week(conn: sqlite3.Connection, tz: tzinfo) -> Optional[date]:
    """The local week of the earliest merged PR, however long before the window."""
    (stamp,) = conn.execute(
        "SELECT min(merged_at) FROM change_request WHERE source = 'bitbucket' AND state = 'MERGED'"
    ).fetchone()
    return week_start(local_day(stamp, tz)) if stamp else None


def _source_stamps(
    conn: sqlite3.Connection, today: date, tz: tzinfo, weeks: int, names: Sequence[str]
) -> Tuple[List[str], List[str]]:
    """Incident and merge timestamps of the shown weeks and the rolling lead-in only."""
    end = week_start(today)
    bounds = (_utc(end - timedelta(weeks=weeks + ROLLING_WEEKS - 1), tz), _utc(end, tz))
    marks = ",".join("?" * len(names))
    incidents = conn.execute(
        "SELECT w.created_at FROM work_item w JOIN property p "
        "ON p.record_kind = 'work_item' AND p.record_id = w.source_id AND p.name = 'priority' "
        "WHERE w.source = 'jira' AND w.project = 'MD' AND w.type = 'Defect' AND upper(coalesce(w.status, '')) != 'DISREGARD' "
        f"AND p.value IN ({marks}) AND w.created_at >= ? AND w.created_at < ?",
        (*names, *bounds),
    )
    merged = conn.execute(
        "SELECT merged_at FROM change_request WHERE source = 'bitbucket' AND state = 'MERGED' "
        "AND merged_at >= ? AND merged_at < ?",
        bounds,
    )
    return [stamp for (stamp,) in incidents], [stamp for (stamp,) in merged]


def _by_week(stamps: List[str], tz: tzinfo) -> Counter:
    return Counter(week_start(local_day(stamp, tz)) for stamp in stamps)
