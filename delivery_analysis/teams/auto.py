"""Create a team for each selected Bitbucket repository that has commits but no team yet."""

from __future__ import annotations

import sqlite3
from typing import Callable, List

from delivery_analysis.teams.reconcile import create_team, new_id


def discover_selected_teams(
    conn: sqlite3.Connection, now: str, window_days: int, make_id: Callable[[], str] = new_id
) -> List[str]:
    """One new team per uncovered repository, named after its slug. Existing teams are never touched;
    the team update that runs next fills the new team's roster."""
    lines: List[str] = []
    rows = conn.execute(
        "SELECT s.repository_id, s.workspace, s.slug FROM repo_selection s "
        "WHERE s.source = 'bitbucket' "
        "AND NOT EXISTS (SELECT 1 FROM team_repo t WHERE t.repository_source = 'bitbucket' "
        "AND t.repository_id = s.repository_id) "
        "AND EXISTS (SELECT 1 FROM vcs_commit c WHERE c.source = 'bitbucket' "
        "AND c.repository_id = s.repository_id) "
        "ORDER BY s.workspace, s.slug"
    ).fetchall()
    for row in rows:
        slug = row["slug"] or row["repository_id"]
        full = f"{row['workspace']}/{slug}" if row["workspace"] else slug
        name = next(
            (candidate for candidate in (slug, full)
             if conn.execute("SELECT 1 FROM team WHERE name = ?", (candidate,)).fetchone() is None),
            None,
        )
        if name is None:
            lines.append(f"No team created for {full}: the names {slug} and {full} are taken")
            continue
        create_team(conn, name, [("bitbucket", row["repository_id"])], window_days, now=now, make_id=make_id)
        lines.append(f"New team {name} discovered from {full}")
    return lines
