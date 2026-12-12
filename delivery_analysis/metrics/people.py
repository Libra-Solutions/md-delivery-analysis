from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

from delivery_analysis.store.db import remembered
from delivery_analysis.teams.reconcile import new_id


@dataclass(frozen=True)
class Scope:
    """What a metric covers: a team's repositories and members, or everything when team_id is None."""

    team_id: Optional[str] = None
    repos: Optional[Tuple[str, ...]] = None
    members: Optional[Dict[str, str]] = None

    def repo_filter(self, column: str) -> Tuple[str, List[str]]:
        if self.repos is None:
            return "1=1", []
        if not self.repos:
            return "0=1", []
        return f"{column} IN ({', '.join('?' for _ in self.repos)})", list(self.repos)


def team_scope(conn: sqlite3.Connection, team_id: Optional[str], include_inactive: bool = False) -> Scope:
    if not team_id:
        return Scope()
    if conn.execute("SELECT 1 FROM team WHERE team_id = ?", (team_id,)).fetchone() is None:
        raise LookupError(f"No team with id {team_id!r}.")
    repos = tuple(
        row["repository_id"]
        for row in conn.execute(
            "SELECT repository_id FROM team_repo WHERE team_id = ? ORDER BY repository_id", (team_id,)
        )
    )
    wanted = ("active", "inactive") if include_inactive else ("active",)
    members = {
        row["person_id"]: row["status"]
        for row in conn.execute("SELECT person_id, status FROM team_member WHERE team_id = ?", (team_id,))
        if row["status"] in wanted
    }
    return Scope(team_id, repos, members)


def actor_key(*candidates: Tuple[str, Optional[str]]) -> Optional[str]:
    """Join (source, account) candidates, best first: 'bitbucket:acc-1|email:a@x.example'."""
    parts = [f"{source}:{value}" for source, value in candidates if value]
    return "|".join(parts) if parts else None


def _load_people(conn: sqlite3.Connection) -> Tuple[Dict[str, str], Dict[str, str], frozenset]:
    person: Dict[str, str] = {}
    for row in conn.execute("SELECT source, account_id, person_id FROM identity WHERE person_id IS NOT NULL"):
        person[f"{row['source']}:{row['account_id']}"] = row["person_id"]
    names: Dict[str, str] = {}
    excluded = set()
    for row in conn.execute("SELECT person_id, display_name, excluded FROM person"):
        names[row["person_id"]] = row["display_name"]
        if row["excluded"]:
            excluded.add(row["person_id"])
    return person, names, frozenset(excluded)


class People:
    """Account and email to person lookups, read once per store connection (one request).

    The maps are shared by every People built on the same connection, so they are never changed here.
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._person, self._names, self._excluded = remembered(conn, "people", lambda: _load_people(conn))

    def resolve(self, key: str) -> Optional[str]:
        for part in key.split("|"):
            if part.startswith("person:"):
                person_id = part[len("person:"):]
                if person_id in self._names:
                    return person_id
                continue
            person = self._person.get(part)
            if person is not None:
                return person
        return None

    def name(self, person_id: str) -> str:
        return self._names.get(person_id, person_id)

    def is_excluded(self, person_id: str) -> bool:
        return person_id in self._excluded

    def all(self) -> List[Dict[str, str]]:
        return sorted(
            ({"person_id": pid, "name": name} for pid, name in self._names.items() if pid not in self._excluded),
            key=lambda row: row["name"].lower(),
        )


_UNMAPPED_SQL = """
SELECT source, account, COUNT(*) AS activity, SUM(cost) AS cost FROM (
    SELECT source, author_account AS account, 0.0 AS cost FROM change_request
    UNION ALL SELECT source, actor_account, 0.0 FROM change_event
    UNION ALL SELECT source, author_account, 0.0 FROM vcs_commit
    UNION ALL SELECT 'email', lower(trim(author_email)), 0.0 FROM vcs_commit
        WHERE (author_account IS NULL OR author_account = '')
          AND author_email IS NOT NULL AND author_email != ''
    UNION ALL SELECT 'bitbucket', substr(name, 10), 0.0 FROM property
        WHERE record_kind = 'change_request' AND name LIKE 'reviewer:%'
    UNION ALL SELECT actor_type, actor, cost_usd FROM claude_usage_day
) a
WHERE account IS NOT NULL AND account != ''
  AND NOT EXISTS (
      SELECT 1 FROM identity i
      WHERE i.source = a.source AND i.account_id = a.account AND i.person_id IS NOT NULL
  )
GROUP BY source, account
ORDER BY activity DESC, source, account
LIMIT ?
"""


def name_from_email(email: Optional[str]) -> Optional[str]:
    """A display name from an email's local part: "new.person@x.io" gives "New Person"."""
    local = (email or "").split("@", 1)[0]
    words = []
    for part in re.split(r"[._+-]+", local):
        part = part.rstrip("0123456789")
        if part:
            words.append(part.capitalize())
    return " ".join(words) or None


def _commit_emails(conn: sqlite3.Connection, accounts_by_source: Dict[str, List[str]]) -> Dict[Tuple[str, str], str]:
    """One commit author email per (source, account), from one query per source for all its accounts."""
    found: Dict[Tuple[str, str], str] = {}
    for source, accounts in accounts_by_source.items():
        marks = ", ".join("?" for _ in accounts)
        for row in conn.execute(
            f"SELECT author_account, MIN(author_email) AS email FROM vcs_commit "
            f"WHERE source = ? AND author_account IN ({marks}) AND author_email != '' "
            f"GROUP BY author_account",
            [source, *accounts],
        ):
            found[(source, row["author_account"])] = row["email"]
    return found


def unmapped_accounts(conn: sqlite3.Connection, limit: int = 200) -> List[Dict[str, Any]]:
    """Accounts with activity and no person, most active first, with a display-name hint from an email."""
    rows = conn.execute(_UNMAPPED_SQL, (limit,)).fetchall()
    to_look_up: Dict[str, List[str]] = {}
    for row in rows:
        if row["source"] != "email":
            to_look_up.setdefault(row["source"], []).append(row["account"])
    emails = _commit_emails(conn, to_look_up)
    out = []
    for row in rows:
        email = row["account"] if row["source"] == "email" else emails.get((row["source"], row["account"]))
        item: Dict[str, Any] = {
            "source": row["source"],
            "account": row["account"],
            "activity": row["activity"],
            "name_hint": name_from_email(email),
        }
        if row["cost"]:
            item["cost_usd"] = round(row["cost"], 2)  # Claude spend of the account; activity stays a count
        out.append(item)
    return out


def set_member_status(conn: sqlite3.Connection, team_id: str, person_id: str, status: str, now: str) -> None:
    """Include or exclude a person on a team as a manual edit that reconcile keeps."""
    if status not in ("active", "excluded"):
        raise ValueError("Status must be active or excluded.")
    if conn.execute("SELECT 1 FROM team WHERE team_id = ?", (team_id,)).fetchone() is None:
        raise LookupError(f"No team with id {team_id!r}.")
    if conn.execute("SELECT 1 FROM person WHERE person_id = ?", (person_id,)).fetchone() is None:
        raise LookupError(f"No person with id {person_id!r}.")
    conn.execute(
        "INSERT INTO team_member (team_id, person_id, status, first_seen, last_commit, pinned, manual) "
        "VALUES (?, ?, ?, ?, NULL, 0, 1) "
        "ON CONFLICT(team_id, person_id) DO UPDATE SET status = excluded.status, manual = 1",
        (team_id, person_id, status, now[:10]),
    )


def remove_member(conn: sqlite3.Connection, team_id: str, person_id: str) -> None:
    """Take a person off a team for good: the roster row and any comparison-group row for the pair."""
    if conn.execute("SELECT 1 FROM team WHERE team_id = ?", (team_id,)).fetchone() is None:
        raise LookupError(f"No team with id {team_id!r}.")
    if conn.execute(
        "SELECT 1 FROM team_member WHERE team_id = ? AND person_id = ?", (team_id, person_id)
    ).fetchone() is None:
        raise LookupError(f"Person {person_id!r} is not on team {team_id!r}.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        for table in ("comparison_member", "team_member"):
            conn.execute(f"DELETE FROM {table} WHERE team_id = ? AND person_id = ?", (team_id, person_id))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def map_identity(
    conn: sqlite3.Connection,
    source: str,
    account: str,
    *,
    person_id: Optional[str] = None,
    new_name: Optional[str] = None,
    team_id: Optional[str] = None,
    now: str,
) -> str:
    """Map an account to an existing or new person (a manual mapping), optionally joining a team."""
    account = (account or "").strip()
    if source == "email":
        account = account.lower()
    if not account:
        raise ValueError("An account is required.")
    conn.execute("BEGIN IMMEDIATE")
    try:
        if person_id:
            if conn.execute("SELECT 1 FROM person WHERE person_id = ?", (person_id,)).fetchone() is None:
                raise LookupError(f"No person with id {person_id!r}.")
        elif new_name and new_name.strip():
            person_id = new_id()
            conn.execute(
                "INSERT INTO person (person_id, display_name, excluded, manual) VALUES (?, ?, 0, 1)",
                (person_id, new_name.strip()),
            )
        else:
            raise ValueError("Choose a person or give a name for a new one.")
        conn.execute(
            "INSERT INTO identity (source, account_id, person_id, manual) VALUES (?, ?, ?, 1) "
            "ON CONFLICT(source, account_id) DO UPDATE SET person_id = excluded.person_id, manual = 1",
            (source, account, person_id),
        )
        if team_id:
            set_member_status(conn, team_id, person_id, "active", now)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return person_id


def _name_key(name: Optional[str]) -> str:
    return " ".join((name or "").lower().split())


def duplicate_people(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Visible people who share a name (case and spacing ignored), grouped, with what tells them apart.

    The usual cause is one person committing from two email domains: matching goes by email and account, so
    each address got its own person."""
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for row in conn.execute("SELECT person_id, display_name FROM person WHERE excluded = 0 ORDER BY person_id"):
        groups.setdefault(_name_key(row["display_name"]), []).append(
            {"person_id": row["person_id"], "name": row["display_name"]}
        )
    out = []
    for key, people in sorted(groups.items()):
        if not key or len(people) < 2:
            continue
        for person in people:
            pid = person["person_id"]
            ids = conn.execute(
                "SELECT source, account_id FROM identity WHERE person_id = ? ORDER BY source, account_id", (pid,)
            ).fetchall()
            person["emails"] = [r["account_id"] for r in ids if r["source"] == "email"]
            person["accounts"] = [f"{r['source']}:{r['account_id']}" for r in ids if r["source"] != "email"]
            person["teams"] = [r["name"] for r in conn.execute(
                "SELECT t.name FROM team_member m JOIN team t ON t.team_id = m.team_id "
                "WHERE m.person_id = ? AND m.status != 'excluded' ORDER BY t.name COLLATE NOCASE", (pid,))]
            person["cohort"] = conn.execute(
                "SELECT 1 FROM cohort_member WHERE person_id = ?", (pid,)).fetchone() is not None
        out.append({"name": people[0]["name"], "people": people})
    return out


# Per-person rows keyed by person: on a clash the kept person's row absorbs the merged one (amounts are added).
_SUMMED = {
    "token_usage": (("day", "model", "purpose", "source"), ("cost_usd", "total_tokens")),
    "token_attribution": (("day", "work_item_source", "work_item_id"), ("cost_usd", "weight")),
    "ticket_credit": (("work_item_source", "work_item_id"), ("share",)),
}


def _rows(conn: sqlite3.Connection, sql: str, *args: Any) -> List[Dict[str, Any]]:
    return [dict(r) for r in conn.execute(sql, args)]


def _merge_record(conn: sqlite3.Connection, keep: str, gone: str) -> Dict[str, Any]:
    """What merging `gone` into `keep` will move, so the merge can be undone later."""
    kept_teams = {r["team_id"] for r in conn.execute("SELECT team_id FROM team_member WHERE person_id = ?", (keep,))}
    kept_groups = {r["team_id"] for r in conn.execute("SELECT team_id FROM comparison_member WHERE person_id = ?", (keep,))}
    teams = _rows(conn, "SELECT team_id, status, first_seen, last_commit, pinned, manual FROM team_member WHERE person_id = ?", gone)
    groups = _rows(conn, "SELECT team_id FROM comparison_member WHERE person_id = ?", gone)
    cohort = _rows(conn, "SELECT level, day0 FROM cohort_member WHERE person_id = ?", gone)
    kept_in_cohort = conn.execute("SELECT 1 FROM cohort_member WHERE person_id = ?", (keep,)).fetchone() is not None
    person = conn.execute("SELECT display_name, team, excluded, manual FROM person WHERE person_id = ?", (gone,)).fetchone()
    kept = conn.execute("SELECT manual FROM person WHERE person_id = ?", (keep,)).fetchone()
    return {
        "person": dict(person),
        "identities": _rows(conn, "SELECT source, account_id, label, manual FROM identity WHERE person_id = ?", gone),
        "teams": teams,
        "teams_gained": [t["team_id"] for t in teams if t["team_id"] not in kept_teams],
        "groups": groups,
        "groups_gained": [g["team_id"] for g in groups if g["team_id"] not in kept_groups],
        "cohort": cohort[0] if cohort else None,
        "cohort_gained": bool(cohort) and not kept_in_cohort,
        "kept_manual": kept["manual"],
        "kept_identities": _rows(conn, "SELECT source, account_id, manual FROM identity WHERE person_id = ?", keep),
    }


def merge_people(
    conn: sqlite3.Connection, keep: str, merge: List[str], now: Optional[str] = None,
    make_id: Callable[[], str] = new_id,
) -> int:
    """Fold each person in `merge` into `keep`: identities (pinned, so a sync never splits them again), team and
    comparison-group places, the cohort entry, token and credit rows; then delete the merged people. Each merge
    is recorded in person_merge so `unmerge` can undo it.

    Returns how many people were merged."""
    from delivery_analysis.sync.runner import utc_now_iso  # local: avoids an import cycle

    others = [pid for pid in dict.fromkeys(merge)]
    if keep in others:
        raise ValueError("A person cannot be merged into themselves.")
    for pid in [keep, *others]:
        if conn.execute("SELECT 1 FROM person WHERE person_id = ?", (pid,)).fetchone() is None:
            raise LookupError(f"No person with id {pid!r}.")
    stamp = now or utc_now_iso()
    conn.execute("BEGIN IMMEDIATE")
    try:
        for pid in others:
            record = _merge_record(conn, keep, pid)
            conn.execute(
                "INSERT INTO person_merge (merge_id, kept_id, merged_id, merged_name, detail, merged_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (make_id(), keep, pid, record["person"]["display_name"], json.dumps(record), stamp),
            )
            args = {"keep": keep, "gone": pid}
            conn.execute("UPDATE identity SET person_id = :keep, manual = 1 WHERE person_id = :gone", args)
            for table in ("team_member", "comparison_member"):
                conn.execute(f"UPDATE OR IGNORE {table} SET person_id = :keep WHERE person_id = :gone", args)
                conn.execute(f"DELETE FROM {table} WHERE person_id = :gone", args)
            conn.execute("UPDATE OR IGNORE cohort_member SET person_id = :keep WHERE person_id = :gone", args)
            conn.execute("DELETE FROM cohort_member WHERE person_id = :gone", args)
            for table, (key, amounts) in _SUMMED.items():
                match = " AND ".join(f"k.{c} = g.{c}" for c in key)
                for col in amounts:
                    conn.execute(
                        f"UPDATE {table} AS k SET {col} = COALESCE(k.{col}, 0) + COALESCE("
                        f"(SELECT g.{col} FROM {table} g WHERE g.person_id = :gone AND {match}), 0) "
                        f"WHERE k.person_id = :keep AND EXISTS (SELECT 1 FROM {table} g WHERE g.person_id = :gone AND {match})",
                        args,
                    )
                conn.execute(f"UPDATE OR IGNORE {table} SET person_id = :keep WHERE person_id = :gone", args)
                conn.execute(f"DELETE FROM {table} WHERE person_id = :gone", args)
            conn.execute("DELETE FROM possible_duplicate WHERE person_a = :gone OR person_b = :gone", args)
            conn.execute("DELETE FROM person WHERE person_id = :gone", args)
        conn.execute("UPDATE identity SET manual = 1 WHERE person_id = ?", (keep,))
        conn.execute("UPDATE person SET manual = 1 WHERE person_id = ?", (keep,))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return len(others)


def list_merges(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Merges that can still be undone, newest first."""
    out = []
    for row in conn.execute(
        "SELECT m.merge_id, m.kept_id, p.display_name AS kept_name, m.merged_id, m.merged_name, m.detail, m.merged_at "
        "FROM person_merge m LEFT JOIN person p ON p.person_id = m.kept_id "
        "WHERE m.undone_at IS NULL ORDER BY m.merged_at DESC, m.rowid DESC"
    ):
        detail = json.loads(row["detail"])
        out.append({
            "merge_id": row["merge_id"], "kept_id": row["kept_id"], "kept_name": row["kept_name"],
            "merged_id": row["merged_id"], "merged_name": row["merged_name"], "merged_at": row["merged_at"],
            "accounts": [f"{i['source']}:{i['account_id']}" for i in detail["identities"]],
        })
    return out


def unmerge(conn: sqlite3.Connection, merge_id: str, now: Optional[str] = None) -> str:
    """Undo one merge: bring the merged person back (same id and name) with their identities, team and
    comparison-group places and cohort entry, and take back what the kept person only had through the merge.
    Token and credit numbers follow at the next sync, which rebuilds them from the identities.

    Returns the restored person's id."""
    from delivery_analysis.sync.runner import utc_now_iso

    row = conn.execute(
        "SELECT kept_id, merged_id, detail FROM person_merge WHERE merge_id = ? AND undone_at IS NULL", (merge_id,)
    ).fetchone()
    if row is None:
        raise LookupError(f"No merge {merge_id!r} to undo.")
    keep, gone, detail = row["kept_id"], row["merged_id"], json.loads(row["detail"])
    if conn.execute("SELECT 1 FROM person WHERE person_id = ?", (keep,)).fetchone() is None:
        raise ValueError("The person this was merged into was merged into someone else later; unmerge that first.")
    if conn.execute("SELECT 1 FROM person WHERE person_id = ?", (gone,)).fetchone() is not None:
        raise ValueError(f"Person {gone!r} already exists.")
    person = detail["person"]
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            "INSERT INTO person (person_id, display_name, team, excluded, manual) VALUES (?, ?, ?, ?, 1)",
            (gone, person["display_name"], person.get("team"), person["excluded"]),
        )
        for ident in detail["identities"]:  # pinned, so a sync does not fold them back
            conn.execute(
                "UPDATE identity SET person_id = ?, manual = 1 WHERE source = ? AND account_id = ? AND person_id = ?",
                (gone, ident["source"], ident["account_id"], keep),
            )
        for team_id in detail["teams_gained"]:
            conn.execute("DELETE FROM team_member WHERE team_id = ? AND person_id = ?", (team_id, keep))
        for t in detail["teams"]:
            conn.execute(
                "INSERT OR IGNORE INTO team_member (team_id, person_id, status, first_seen, last_commit, pinned, manual) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (t["team_id"], gone, t["status"], t["first_seen"], t["last_commit"], t["pinned"], t["manual"]),
            )
        for team_id in detail["groups_gained"]:
            conn.execute("DELETE FROM comparison_member WHERE team_id = ? AND person_id = ?", (team_id, keep))
        for g in detail["groups"]:
            conn.execute("INSERT OR IGNORE INTO comparison_member (team_id, person_id) VALUES (?, ?)", (g["team_id"], gone))
        if detail["cohort"]:
            if detail["cohort_gained"]:
                conn.execute("DELETE FROM cohort_member WHERE person_id = ?", (keep,))
            conn.execute(
                "INSERT OR IGNORE INTO cohort_member (person_id, level, day0) VALUES (?, ?, ?)",
                (gone, detail["cohort"]["level"], detail["cohort"]["day0"]),
            )
        for ident in detail["kept_identities"]:
            conn.execute(
                "UPDATE identity SET manual = ? WHERE source = ? AND account_id = ? AND person_id = ?",
                (ident["manual"], ident["source"], ident["account_id"], keep),
            )
        conn.execute("UPDATE person SET manual = ? WHERE person_id = ?", (detail["kept_manual"], keep))
        conn.execute("UPDATE person_merge SET undone_at = ? WHERE merge_id = ?", (now or utc_now_iso(), merge_id))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return gone
