from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass, field
from typing import Callable, Collection, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from delivery_analysis.identity.merge import MergedPerson, merge_identities
from delivery_analysis.store.sync_state import list_sync_states
from delivery_analysis.teams.discover import (
    discover_people, discover_unmapped_committers, unknown_repos, window_start,
)

Repo = Tuple[str, str]  # (source, repository_id)


def new_id() -> str:
    return uuid.uuid4().hex[:12]


@dataclass
class ReconcileResult:
    team: str
    added: int = 0
    reactivated: int = 0
    inactivated: int = 0
    excluded: int = 0
    duplicates: int = 0
    skipped_inactive_step: bool = False
    messages: List[str] = field(default_factory=list)

    def summary(self) -> str:
        text = (
            f"Team {self.team}: {self.added} added, {self.reactivated} reactivated, "
            f"{self.inactivated} inactive, {self.excluded} excluded, "
            f"{self.duplicates} possible duplicate(s)"
        )
        return text + "".join("; " + message for message in self.messages)


def create_team(
    conn: sqlite3.Connection,
    name: str,
    repos: Sequence[Repo],
    window_days: int = 90,
    *,
    now: str,
    make_id: Callable[[], str] = new_id,
) -> str:
    if conn.execute("SELECT 1 FROM team WHERE name = ?", (name,)).fetchone():
        raise ValueError(f"A team named {name!r} already exists.")
    team_id = make_id()
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            "INSERT INTO team (team_id, name, window_days, created_at) VALUES (?, ?, ?, ?)",
            (team_id, name, window_days, now),
        )
        for source, repository_id in repos:
            conn.execute(
                "INSERT OR IGNORE INTO team_repo (team_id, repository_source, repository_id) "
                "VALUES (?, ?, ?)",
                (team_id, source, repository_id),
            )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return team_id


def _upsert_identity(conn: sqlite3.Connection, source: str, account_id: str, person_id: str) -> None:
    row = conn.execute(
        "SELECT person_id, manual FROM identity WHERE source = ? AND account_id = ?",
        (source, account_id),
    ).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO identity (source, account_id, person_id, manual) VALUES (?, ?, ?, 0)",
            (source, account_id, person_id),
        )
    elif not row["manual"] and row["person_id"] != person_id:
        conn.execute(
            "UPDATE identity SET person_id = ? WHERE source = ? AND account_id = ?",
            (person_id, source, account_id),
        )


_STATUS_RANK = {"active": 0, "inactive": 1, "excluded": 2}


def _pinned_owners(conn: sqlite3.Connection) -> Dict[str, str]:
    """Emails a human linked to a person; discovery never moves or merges these."""
    return {
        row["account_id"]: row["person_id"]
        for row in conn.execute(
            "SELECT account_id, person_id FROM identity "
            "WHERE source = 'email' AND manual = 1 AND person_id IS NOT NULL"
        )
    }


def _absorb(conn: sqlite3.Connection, loser: str, winner: str) -> None:
    """Fold one stored person into another: move memberships and identities, mark the loser."""
    rows = conn.execute(
        "SELECT team_id, status, first_seen, last_commit, pinned, manual FROM team_member WHERE person_id = ?",
        (loser,),
    ).fetchall()
    for row in rows:
        existing = conn.execute(
            "SELECT status, first_seen, last_commit, pinned, manual FROM team_member "
            "WHERE team_id = ? AND person_id = ?",
            (row["team_id"], winner),
        ).fetchone()
        if existing is None:
            conn.execute(
                "UPDATE team_member SET person_id = ? WHERE team_id = ? AND person_id = ?",
                (winner, row["team_id"], loser),
            )
            continue
        status = min((existing["status"], row["status"]), key=lambda value: _STATUS_RANK[value])
        firsts = [v for v in (existing["first_seen"], row["first_seen"]) if v]
        lasts = [v for v in (existing["last_commit"], row["last_commit"]) if v]
        conn.execute(
            "UPDATE team_member SET status = ?, first_seen = ?, last_commit = ?, pinned = ?, manual = ? "
            "WHERE team_id = ? AND person_id = ?",
            (
                status,
                min(firsts) if firsts else None,
                max(lasts) if lasts else None,
                max(existing["pinned"], row["pinned"]),
                max(existing["manual"], row["manual"]),
                row["team_id"],
                winner,
            ),
        )
        conn.execute(
            "DELETE FROM team_member WHERE team_id = ? AND person_id = ?", (row["team_id"], loser)
        )
    conn.execute("UPDATE identity SET person_id = ? WHERE person_id = ? AND manual = 0", (winner, loser))
    first, second = sorted((loser, winner))
    conn.execute(
        "INSERT INTO possible_duplicate (person_a, person_b, reason, status) "
        "VALUES (?, ?, 'merged by discovery', 'merged') "
        "ON CONFLICT(person_a, person_b) DO UPDATE SET status = 'merged'",
        (first, second),
    )


def _resolve_person(
    conn: sqlite3.Connection, person: MergedPerson, make_id: Callable[[], str]
) -> str:
    marks = ", ".join("?" for _ in person.emails)
    rows = conn.execute(
        "SELECT person_id, manual FROM identity "
        f"WHERE source = 'email' AND person_id IS NOT NULL AND account_id IN ({marks})",
        list(person.emails),
    ).fetchall()
    for source, account_id in person.account_ids:
        rows += conn.execute(
            "SELECT person_id, manual FROM identity "
            "WHERE source = ? AND account_id = ? AND person_id IS NOT NULL",
            (source, account_id),
        ).fetchall()
    manual_ids = sorted({row["person_id"] for row in rows if row["manual"]})
    if manual_ids:
        person_id = manual_ids[0]
    else:
        ids = sorted({row["person_id"] for row in rows})
        if ids:
            renamed = [
                pid for pid in ids
                if conn.execute("SELECT manual FROM person WHERE person_id = ?", (pid,)).fetchone()["manual"]
            ]
            person_id = (renamed or ids)[0]
            for loser in ids:
                if loser != person_id:
                    _absorb(conn, loser, person_id)
        else:
            person_id = make_id()
            conn.execute(
                "INSERT INTO person (person_id, display_name, excluded, manual) VALUES (?, ?, ?, 0)",
                (person_id, person.display_name, 1 if person.is_bot else 0),
            )
    conn.execute(
        "UPDATE person SET display_name = ? WHERE person_id = ? AND manual = 0",
        (person.display_name, person_id),
    )
    return person_id


def _record_member(
    conn: sqlite3.Connection, team_id: str, person_id: str, last_commit: str, now: str,
    result: ReconcileResult,
) -> None:
    excluded = conn.execute(
        "SELECT excluded FROM person WHERE person_id = ?", (person_id,)
    ).fetchone()["excluded"]
    member = conn.execute(
        "SELECT status, manual FROM team_member WHERE team_id = ? AND person_id = ?",
        (team_id, person_id),
    ).fetchone()
    if member is None:
        status = "excluded" if excluded else "active"
        conn.execute(
            "INSERT INTO team_member (team_id, person_id, status, first_seen, last_commit, pinned, manual) "
            "VALUES (?, ?, ?, ?, ?, 0, 0)",
            (team_id, person_id, status, now[:10], last_commit),
        )
        if excluded:
            result.excluded += 1
        else:
            result.added += 1
        return
    status = member["status"]
    if status == "inactive" and not member["manual"] and not excluded:
        status = "active"
        result.reactivated += 1
    conn.execute(
        "UPDATE team_member SET status = ?, "
        "last_commit = CASE WHEN last_commit IS NULL OR last_commit < ? THEN ? ELSE last_commit END "
        "WHERE team_id = ? AND person_id = ?",
        (status, last_commit, last_commit, team_id, person_id),
    )


def reconcile_team(
    conn: sqlite3.Connection,
    team_id: str,
    now: str,
    stale_repos: Iterable[Repo] = (),
    make_id: Callable[[], str] = new_id,
) -> ReconcileResult:
    team = conn.execute(
        "SELECT team_id, name, window_days FROM team WHERE team_id = ?", (team_id,)
    ).fetchone()
    if team is None:
        raise ValueError(f"Unknown team {team_id!r}.")
    result = ReconcileResult(team=team["name"])
    repos: List[Repo] = [
        (row["repository_source"], row["repository_id"])
        for row in conn.execute(
            "SELECT repository_source, repository_id FROM team_repo WHERE team_id = ? "
            "ORDER BY repository_source, repository_id",
            (team_id,),
        )
    ]
    if not repos:
        result.messages.append("no repositories selected, nothing to discover")
        return result

    for source, repository_id in unknown_repos(conn, repos):
        result.messages.append(f"repository {source}:{repository_id} has no stored commits")

    activities = discover_people(conn, repos, window_start(now, team["window_days"]))
    people, duplicates = merge_identities(activities, _pinned_owners(conn))
    if not people:
        result.messages.append("no commits in the window, roster unchanged")
        return result

    stale = set(stale_repos)
    # A connector-level failure is stored under scope * and protects every repo of that source.
    skip_inactive = any(repo in stale or (repo[0], "*") in stale for repo in repos)
    result.skipped_inactive_step = skip_inactive
    if skip_inactive:
        result.messages.append("a repository is stale, nobody was marked inactive")

    conn.execute("BEGIN IMMEDIATE")
    try:
        seen: Set[str] = set()
        person_of_key = {}
        for person in people:
            person_id = _resolve_person(conn, person, make_id)
            person_of_key[person.key] = person_id
            seen.add(person_id)
            for email in person.emails:
                _upsert_identity(conn, "email", email, person_id)
            for source, account_id in person.account_ids:
                _upsert_identity(conn, source, account_id, person_id)
            _record_member(conn, team_id, person_id, person.last_commit, now, result)

        if not skip_inactive:
            actives = conn.execute(
                "SELECT person_id FROM team_member "
                "WHERE team_id = ? AND status = 'active' AND manual = 0 AND pinned = 0",
                (team_id,),
            ).fetchall()
            for row in actives:
                if row["person_id"] not in seen:
                    conn.execute(
                        "UPDATE team_member SET status = 'inactive' WHERE team_id = ? AND person_id = ?",
                        (team_id, row["person_id"]),
                    )
                    result.inactivated += 1

        for duplicate in duplicates:
            a = person_of_key.get(duplicate.email_a)
            b = person_of_key.get(duplicate.email_b)
            if a and b and a != b:
                first, second = sorted((a, b))
                cursor = conn.execute(
                    "INSERT INTO possible_duplicate (person_a, person_b, reason) VALUES (?, ?, ?) "
                    "ON CONFLICT(person_a, person_b) DO NOTHING",
                    (first, second, duplicate.reason),
                )
                result.duplicates += cursor.rowcount
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return result


def delete_team(conn: sqlite3.Connection, team_id: str) -> str:
    """Remove a team with its repositories, roster and comparison group; people and identities stay."""
    row = conn.execute("SELECT name FROM team WHERE team_id = ?", (team_id,)).fetchone()
    if row is None:
        raise LookupError(f"No team with id {team_id!r}.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        for table in ("comparison_member", "team_member", "team_repo", "team"):
            conn.execute(f"DELETE FROM {table} WHERE team_id = ?", (team_id,))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return row["name"]


@dataclass
class AutoMapResult:
    created: int = 0  # new people
    linked: int = 0  # existing people that gained an email or account
    emails: int = 0  # emails that were unmapped and now have a person
    accounts: int = 0  # accounts that were unmapped and now have a person

    @property
    def changed(self) -> bool:
        return bool(self.created or self.linked or self.emails or self.accounts)

    def summary(self) -> str:
        return (
            f"People: {self.created} new, {self.linked} matched; "
            f"{self.accounts} account(s) mapped."
        )


def _is_mapped(conn: sqlite3.Connection, source: str, account_id: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM identity WHERE source = ? AND account_id = ? AND person_id IS NOT NULL",
        (source, account_id),
    ).fetchone() is not None


def auto_map_committers(conn: sqlite3.Connection, make_id: Callable[[], str] = new_id) -> AutoMapResult:
    """Give every committer email and account that has no person one, matched through the commit emails.

    Uses the same grouping as team discovery: an identity someone already owns keeps its person, a manual
    mapping is never moved, and bots are created excluded. Nobody is added to a team."""
    result = AutoMapResult()
    activities = discover_unmapped_committers(conn)
    if not activities:
        return result
    people, _duplicates = merge_identities(activities, _pinned_owners(conn))
    conn.execute("BEGIN IMMEDIATE")
    try:
        for person in people:
            existed = bool(_known_person_ids(conn, person))
            person_id = _resolve_person(conn, person, make_id)
            for email in person.emails:
                if not _is_mapped(conn, "email", email):
                    result.emails += 1
                _upsert_identity(conn, "email", email, person_id)
            for source, account_id in person.account_ids:
                if not _is_mapped(conn, source, account_id):
                    result.accounts += 1
                _upsert_identity(conn, source, account_id, person_id)
            if existed:
                result.linked += 1
            else:
                result.created += 1
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return result


def _known_person_ids(conn: sqlite3.Connection, person: MergedPerson) -> Set[str]:
    keys = [("email", email) for email in person.emails] + list(person.account_ids)
    found: Set[str] = set()
    for source, account_id in keys:
        row = conn.execute(
            "SELECT person_id FROM identity WHERE source = ? AND account_id = ? AND person_id IS NOT NULL",
            (source, account_id),
        ).fetchone()
        if row:
            found.add(row["person_id"])
    return found


def reconcile_all(
    conn: sqlite3.Connection,
    now: str,
    stale_repos: Iterable[Repo] = (),
    sources: Optional[Collection[str]] = None,
    redact: Callable[[str], str] = lambda text: text,
) -> Tuple[List[str], int]:
    """Reconcile every team; returns (summary lines, number of teams that failed).

    When `sources` is given, a team is only reconciled if every one of its repositories comes
    from one of those sources, so a sync limited to one source never touches other teams.
    One failing team never stops the others.
    """
    stale = set(stale_repos)
    lines: List[str] = []
    failed = 0
    for row in conn.execute("SELECT team_id, name FROM team ORDER BY name").fetchall():
        if sources is not None:
            team_sources = {
                r["repository_source"]
                for r in conn.execute(
                    "SELECT DISTINCT repository_source FROM team_repo WHERE team_id = ?", (row["team_id"],)
                )
            }
            if not team_sources <= set(sources):
                continue
        try:
            lines.append(reconcile_team(conn, row["team_id"], now, stale).summary())
        except Exception as exc:
            failed += 1
            lines.append(f"Team {row['name']}: FAILED, " + redact(str(exc) or exc.__class__.__name__))
    return lines, failed


def stale_repo_keys(conn: sqlite3.Connection) -> Set[Repo]:
    """(connector, scope) of every failed source.

    Convention for connectors: a repository scope string equals the repository's `source_id`,
    and a connector's name equals the `source` of its records.
    """
    return {(state["connector"], state["scope"]) for state in list_sync_states(conn) if state["stale"]}
