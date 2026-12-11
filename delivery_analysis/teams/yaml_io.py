"""Teams file: read and write teams, members, identity links and the AI uplift cohort.

The format is JSON (or YAML when PyYAML is installed)::

    teams:
      - name: Core
        repos: ["bitbucket:workspace/slug"]   # optional
        window_days: 90                       # optional
        members:
          - name: Ann Example
            emails: [ann@corp.example]
            user: ann-gh                       # optional GitHub login
            accounts: {bitbucket: ["{acc}"], jira: ["acc"]}   # optional
    cohort:                                    # optional
      - name: Ann Example
        emails: [ann@corp.example]
        level: Mid
        day0: 2026-09-19
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from delivery_analysis.store import cohort
from delivery_analysis.store.repo_selection import resolve as resolve_selected
from delivery_analysis.teams.discover import unknown_repos
from delivery_analysis.teams.reconcile import create_team, new_id

Repo = Tuple[str, str]
Key = Tuple[str, str]  # (identity source, account id)
SUFFIXES = (".json", ".yaml", ".yml")
DEFAULT_WINDOW = 90


class TeamsFileError(ValueError):
    """A teams file that cannot be read or is not valid; the message is safe to print."""


class _Person:
    def __init__(self, name: str, emails: List[str], user: str, accounts: Dict[str, List[str]]) -> None:
        self.name = name
        self.emails = emails
        self.user = user
        self.accounts = accounts

    def keys(self) -> List[Key]:
        keys: List[Key] = [("email", email) for email in self.emails]
        if self.user:
            keys.append(("github", self.user))
        for source in sorted(self.accounts):
            keys.extend((source, account) for account in self.accounts[source])
        return keys


class _Team:
    def __init__(self, name: str, members: List[_Person], repos: List[Repo], window_days: int) -> None:
        self.name = name
        self.members = members
        self.repos = repos
        self.window_days = window_days


class _CohortEntry:
    def __init__(self, person: _Person, level: str, day0: str) -> None:
        self.person = person
        self.level = level
        self.day0 = day0


def _check_suffix(suffix: str, label: str) -> str:
    suffix = suffix.lower()
    if suffix not in SUFFIXES:
        raise TeamsFileError(f"{label} must be a .json, .yaml or .yml file.")
    return suffix


def load_text(text: str, suffix: str, label: str = "The teams file") -> Dict[str, Any]:
    suffix = _check_suffix(suffix, label)
    if text.startswith("﻿"):
        text = text[1:]
    if suffix == ".json":
        try:
            data = json.loads(text)
        except ValueError:
            raise TeamsFileError(f"{label} is not valid JSON.") from None
    else:
        try:
            import yaml
        except ImportError:
            raise TeamsFileError(
                "Reading .yaml needs PyYAML (uv sync --group excel); or use a .json file."
            ) from None
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError:
            raise TeamsFileError(f"{label} is not valid YAML.") from None
    if not isinstance(data, dict) or not isinstance(data.get("teams"), list):
        raise TeamsFileError(f"{label} must contain a 'teams' list.")
    return data


def _load(path: Path) -> Dict[str, Any]:
    _check_suffix(path.suffix, str(path))
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise TeamsFileError(f"Could not read {path}: {exc.strerror or exc.__class__.__name__}.") from None
    return load_text(text, path.suffix, str(path))


def _strings(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, (str, int)):
        value = [value]
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _parse_person(raw: Any, where: str) -> _Person:
    if not isinstance(raw, dict):
        raise TeamsFileError(f"{where}: each entry must be an object.")
    name = str(raw.get("name") or "").strip()
    emails = [email.lower() for email in _strings(raw.get("emails"))]
    user = str(raw.get("user") or "").strip()
    accounts: Dict[str, List[str]] = {}
    raw_accounts = raw.get("accounts") or {}
    if not isinstance(raw_accounts, dict):
        raise TeamsFileError(f"{where}: accounts must map a source to a list of account ids.")
    for source, ids in raw_accounts.items():
        source = str(source).strip()
        if not source or source in ("email", "github"):
            continue
        values = _strings(ids)
        if values:
            accounts[source] = values
    if not name or not (emails or user or accounts):
        label = name or "(no name)"
        raise TeamsFileError(f"{where}: member {label!r} needs a name and emails or user (or accounts).")
    return _Person(name, emails, user, accounts)


def _parse_repo(text: str, where: str) -> Repo:
    source, separator, repository = str(text).partition(":")
    if not separator or not source.strip() or not repository.strip():
        raise TeamsFileError(f"{where}: repository {text!r} must look like bitbucket:workspace/repo.")
    return source.strip(), repository.strip()


def _parse(data: Dict[str, Any]) -> Tuple[List[_Team], List[_CohortEntry]]:
    teams: List[_Team] = []
    for index, raw in enumerate(data["teams"]):
        if not isinstance(raw, dict) or not str(raw.get("name") or "").strip():
            raise TeamsFileError(f"teams[{index}] needs a name.")
        name = str(raw["name"]).strip()
        members = [_parse_person(member, name) for member in raw.get("members") or []]
        repos = [_parse_repo(text, name) for text in _strings(raw.get("repos"))]
        window = raw.get("window_days", DEFAULT_WINDOW)
        if isinstance(window, bool) or not isinstance(window, int) or window < 1:
            raise TeamsFileError(f"{name}: window_days must be a whole number of days, 1 or more.")
        teams.append(_Team(name, members, repos, window))
    entries: List[_CohortEntry] = []
    raw_cohort = data.get("cohort") or []
    if not isinstance(raw_cohort, list):
        raise TeamsFileError("cohort must be a list.")
    for index, raw in enumerate(raw_cohort):
        where = f"cohort[{index}]"
        if not isinstance(raw, dict):
            raise TeamsFileError(f"{where}: each entry must be an object.")
        name = str(raw.get("name") or "").strip()
        emails = [email.lower() for email in _strings(raw.get("emails"))]
        if not name and not emails:
            raise TeamsFileError(f"{where} needs a name or emails.")
        try:
            person = _parse_person(raw, where)
        except TeamsFileError:
            if not name:
                raise
            person = _Person(name, [], "", {})  # a name alone is matched against existing people
        level = str(raw.get("level") or "").strip()
        day0 = str(raw.get("day0") or "").strip()
        try:
            cohort.validate(level, day0)
        except ValueError as exc:
            raise TeamsFileError(f"{where} ({person.name}): {exc}") from None
        entries.append(_CohortEntry(person, level, day0))
    return teams, entries


def _find_person(conn: sqlite3.Connection, keys: Sequence[Key]) -> Optional[str]:
    if not keys:
        return None
    clause = " OR ".join("(source = ? AND account_id = ?)" for _ in keys)
    rows = conn.execute(
        f"SELECT person_id FROM identity WHERE person_id IS NOT NULL AND ({clause})",
        [value for key in keys for value in key],
    ).fetchall()
    ids = sorted({row["person_id"] for row in rows})
    return ids[0] if ids else None


def _upsert_person(
    conn: sqlite3.Connection, name: str, keys: Sequence[Key], make_id: Callable[[], str]
) -> str:
    """The person owning any of the keys (or a new one), named `name`, owning every key. No transaction."""
    person_id = _find_person(conn, keys)
    if person_id is None:
        person_id = make_id()
        conn.execute(
            "INSERT INTO person (person_id, display_name, manual) VALUES (?, ?, 1)", (person_id, name)
        )
    # The name written in the file is a human edit, so it sticks.
    conn.execute("UPDATE person SET display_name = ?, manual = 1 WHERE person_id = ?", (name, person_id))
    for source, account in keys:
        conn.execute(
            "INSERT INTO identity (source, account_id, person_id, manual) VALUES (?, ?, ?, 1) "
            "ON CONFLICT(source, account_id) DO UPDATE SET person_id = excluded.person_id, manual = 1",
            (source, account, person_id),
        )
    return person_id


def _import_member(
    conn: sqlite3.Connection, team_id: str, member: _Person, now: str, make_id: Callable[[], str]
) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        person_id = _upsert_person(conn, member.name, member.keys(), make_id)
        # A member with no email can never be seen in commit history, so pin them.
        pinned = 0 if member.emails else 1
        conn.execute(
            "INSERT INTO team_member (team_id, person_id, status, first_seen, last_commit, pinned, manual) "
            "VALUES (?, ?, 'active', ?, NULL, ?, 0) ON CONFLICT(team_id, person_id) DO NOTHING",
            (team_id, person_id, now[:10], pinned),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def _usable_repos(conn: sqlite3.Connection, repos: Sequence[Repo], lines: List[str]) -> List[Repo]:
    usable: List[Repo] = []
    for source, text in repos:
        repository_id = resolve_selected(conn, source, text)
        selected = conn.execute(
            "SELECT 1 FROM repo_selection WHERE source = ? AND repository_id = ?", (source, repository_id)
        ).fetchone()
        if selected or not unknown_repos(conn, [(source, repository_id)]):
            if (source, repository_id) not in usable:
                usable.append((source, repository_id))
        else:
            lines.append(
                f"Repository {source}:{text} is not selected here; add it on the Selection page and import again"
            )
    return usable


def _team_repo_set(conn: sqlite3.Connection, team_id: str) -> set:
    return {
        (row["repository_source"], row["repository_id"])
        for row in conn.execute(
            "SELECT repository_source, repository_id FROM team_repo WHERE team_id = ?", (team_id,)
        )
    }


def _same_repos_team(conn: sqlite3.Connection, repos: Sequence[Repo]) -> Optional[sqlite3.Row]:
    wanted = set(repos)
    for row in conn.execute("SELECT team_id, name FROM team ORDER BY name").fetchall():
        if _team_repo_set(conn, row["team_id"]) == wanted:
            return row
    return None


def _import_cohort(
    conn: sqlite3.Connection, entries: Sequence[_CohortEntry], make_id: Callable[[], str]
) -> List[str]:
    lines: List[str] = []
    imported = 0
    for entry in entries:
        person = entry.person
        keys = person.keys()
        person_id = _find_person(conn, keys)
        if person_id is None:
            rows = conn.execute(
                "SELECT person_id FROM person WHERE lower(display_name) = lower(?) ORDER BY person_id",
                (person.name,),
            ).fetchall()
            if len(rows) > 1:
                lines.append(f"Cohort: {person.name!r} matches more than one person, skipped; add emails to the file")
                continue
            if rows:
                person_id = rows[0]["person_id"]
            elif keys:
                conn.execute("BEGIN IMMEDIATE")
                try:
                    person_id = _upsert_person(conn, person.name, keys, make_id)
                    conn.execute("COMMIT")
                except Exception:
                    conn.execute("ROLLBACK")
                    raise
            else:
                lines.append(f"Cohort: nobody named {person.name!r} here, skipped")
                continue
        cohort.set_member(conn, person_id, entry.level, entry.day0)
        imported += 1
    if entries:
        lines.insert(0, f"Cohort: {imported} member(s) imported")
    return lines


def import_data(
    conn: sqlite3.Connection,
    data: Dict[str, Any],
    repos: Sequence[Repo],
    now: str,
    make_id: Callable[[], str] = new_id,
) -> List[str]:
    teams, entries = _parse(data)  # validate the whole file before writing anything
    lines: List[str] = []
    for team in teams:
        repo_lines: List[str] = []
        file_repos = _usable_repos(conn, team.repos, repo_lines)
        all_repos = list(file_repos) + [repo for repo in repos if repo not in file_repos]
        row = conn.execute("SELECT team_id, name FROM team WHERE name = ?", (team.name,)).fetchone()
        into = ""
        if row is None and file_repos:
            row = _same_repos_team(conn, file_repos)
            if row is not None:
                into = f" into existing team {row['name']} (same repositories)"
        if row is None:
            team_id = create_team(conn, team.name, all_repos, team.window_days, now=now, make_id=make_id)
        else:
            team_id = row["team_id"]
            for source, repository_id in all_repos:
                conn.execute(
                    "INSERT OR IGNORE INTO team_repo (team_id, repository_source, repository_id) "
                    "VALUES (?, ?, ?)",
                    (team_id, source, repository_id),
                )
        for member in team.members:
            _import_member(conn, team_id, member, now, make_id)
        lines.append(f"Team {team.name}: {len(team.members)} member(s) imported{into}")
        lines.extend(repo_lines)
    lines.extend(_import_cohort(conn, entries, make_id))
    return lines


def import_teams(
    conn: sqlite3.Connection,
    path: Path,
    repos: Sequence[Repo],
    now: str,
    make_id: Callable[[], str] = new_id,
) -> List[str]:
    return import_data(conn, _load(Path(path)), repos, now, make_id)


def _person_entry(conn: sqlite3.Connection, person_id: str, name: str) -> Dict[str, Any]:
    entry: Dict[str, Any] = {"name": name}
    rows = conn.execute(
        "SELECT source, account_id FROM identity WHERE person_id = ? ORDER BY source, account_id",
        (person_id,),
    ).fetchall()
    emails = [row["account_id"] for row in rows if row["source"] == "email"]
    if emails:
        entry["emails"] = emails
    github = [row["account_id"] for row in rows if row["source"] == "github"]
    if github:
        entry["user"] = github[0]
    accounts: Dict[str, List[str]] = {}
    for row in rows:
        if row["source"] not in ("email", "github"):
            accounts.setdefault(row["source"], []).append(row["account_id"])
    if accounts:
        entry["accounts"] = accounts
    return entry


def _repo_text(conn: sqlite3.Connection, source: str, repository_id: str) -> str:
    row = conn.execute(
        "SELECT workspace, slug FROM repo_selection WHERE source = ? AND repository_id = ?",
        (source, repository_id),
    ).fetchone()
    if row and row["workspace"] and row["slug"]:
        return f"{source}:{row['workspace']}/{row['slug']}"
    return f"{source}:{repository_id}"


def export_data(conn: sqlite3.Connection, team_name: str = "") -> Dict[str, Any]:
    if team_name:
        teams = conn.execute(
            "SELECT team_id, name, window_days FROM team WHERE name = ?", (team_name,)
        ).fetchall()
        if not teams:
            raise TeamsFileError(f"No team named {team_name!r}.")
    else:
        teams = conn.execute("SELECT team_id, name, window_days FROM team ORDER BY name").fetchall()
    out: List[Dict[str, Any]] = []
    active_ids: set = set()
    for team in teams:
        members = conn.execute(
            "SELECT p.person_id AS pid, p.display_name AS name FROM team_member m "
            "JOIN person p ON p.person_id = m.person_id "
            "WHERE m.team_id = ? AND m.status = 'active' ORDER BY lower(p.display_name)",
            (team["team_id"],),
        ).fetchall()
        active_ids.update(member["pid"] for member in members)
        entry: Dict[str, Any] = {"name": team["name"]}
        repos = [
            _repo_text(conn, row["repository_source"], row["repository_id"])
            for row in conn.execute(
                "SELECT repository_source, repository_id FROM team_repo WHERE team_id = ? "
                "ORDER BY repository_source, repository_id",
                (team["team_id"],),
            )
        ]
        if repos:
            entry["repos"] = repos
        if team["window_days"] != DEFAULT_WINDOW:
            entry["window_days"] = team["window_days"]
        entry["members"] = [_person_entry(conn, member["pid"], member["name"]) for member in members]
        out.append(entry)
    payload: Dict[str, Any] = {"teams": out}
    entries: List[Dict[str, Any]] = []
    for member in cohort.list_members(conn):
        if team_name and member["person_id"] not in active_ids:
            continue
        entry = _person_entry(conn, member["person_id"], member["name"])
        entry["level"] = member["level"]
        entry["day0"] = member["day0"]
        entries.append(entry)
    if entries:
        payload["cohort"] = entries
    return payload


def dump_text(payload: Dict[str, Any], suffix: str) -> str:
    suffix = _check_suffix(suffix, "The teams file")
    if suffix == ".json":
        text = json.dumps(payload, indent=2, ensure_ascii=False)
    else:
        try:
            import yaml
        except ImportError:
            raise TeamsFileError(
                "Writing .yaml needs PyYAML (uv sync --group excel); or use a .json file."
            ) from None
        text = yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
    return text.rstrip("\n") + "\n"


def export_teams(conn: sqlite3.Connection, path: Path, team_name: str = "") -> str:
    path = Path(path)
    _check_suffix(path.suffix, str(path))
    payload = export_data(conn, team_name)
    path.write_text(dump_text(payload, path.suffix), encoding="utf-8")
    return f"Exported {len(payload['teams'])} team(s) to {path}"
