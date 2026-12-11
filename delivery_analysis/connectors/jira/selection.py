"""Selecting a Jira project: shared by `delivery-analysis projects add` and the web API."""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Optional, Set, Tuple

import httpx

from delivery_analysis.connectors.jira.client import (
    JiraClient,
    NotFoundError,
    base_url_from,
    jira_credentials,
)
from delivery_analysis.connectors.jira.connector import credential_problems
from delivery_analysis.connectors.jira.fields import FieldCatalogue, detect_points_field
from delivery_analysis.connectors.jira.statuses import seed_for
from delivery_analysis.store import project_selection

SOURCE = "jira"
KEY_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
CLI_HINT = "Pass --points-field."
_ISSUE_KEY = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)-\d+$")
_URL = re.compile(r"^https?://", re.IGNORECASE)


def _checked(key: str) -> str:
    key = key.strip()
    if not KEY_PATTERN.match(key):
        raise ValueError(f"{key!r} is not a valid project key.")
    return key.upper()


def parse_project(text: str) -> str:
    """The project key from KEY, jira:KEY, an issue key, or a Jira browse or project URL."""
    value = (text or "").strip()
    if not value:
        raise ValueError("Enter a Jira project key, for example MD.")
    if _URL.match(value):
        path = [part for part in httpx.URL(value).path.split("/") if part]
        if "browse" in path and path.index("browse") + 1 < len(path):
            item = path[path.index("browse") + 1]
            match = _ISSUE_KEY.match(item)
            return _checked(match.group(1) if match else item)
        if "projects" in path and path.index("projects") + 1 < len(path):
            return _checked(path[path.index("projects") + 1])
        raise ValueError("That link has no project in it. Use a /browse/KEY-123 or /projects/KEY link.")
    source, separator, rest = value.partition(":")
    if separator:
        if source.strip().lower() != SOURCE:
            raise ValueError("Only Jira projects are supported here. Use KEY or jira:KEY.")
        value = rest
    match = _ISSUE_KEY.match(value.strip())
    return _checked(match.group(1) if match else value)


def make_client(environ: Mapping[str, str], transport: Optional[httpx.BaseTransport] = None) -> JiraClient:
    """A Jira client whose credentials have been checked; ValueError explains what is missing."""
    email, token = jira_credentials(environ)
    if not token:
        raise ValueError(
            "ATLASSIAN is not set. Create an Atlassian API token and put it in .env as ATLASSIAN, "
            "with the account email as ATLASSIAN_EMAIL."
        )
    client = JiraClient(email, token, base_url=base_url_from(environ), transport=transport)
    problems = credential_problems(client)
    if problems:
        raise ValueError(" ".join(problems))
    return client


@dataclass
class Selected:
    key: str
    project_id: str
    name: Optional[str]
    points_field: str
    detail: List[str] = field(default_factory=list)
    mapped: int = 0
    seeded: int = 0
    unmapped: List[str] = field(default_factory=list)


def _detect_points(
    client: JiraClient, key: str, catalogue: FieldCatalogue, hint: str
) -> Tuple[str, List[str]]:
    candidates = catalogue.points_candidates()
    if not candidates:
        raise ValueError(f"No story points field exists on this site. {hint}")
    page = client.search(f'project = "{key}" ORDER BY updated DESC', candidates)
    issues = page.get("issues") or []
    counts: Dict[str, int] = {
        name: sum(1 for item in issues if (item.get("fields") or {}).get(name) is not None)
        for name in candidates
    }
    chosen, reason = detect_points_field(counts)
    lines = [f"  {name}: {counts[name]} of {len(issues)} sampled issues have a value" for name in candidates]
    if chosen is None:
        raise ValueError("\n".join(lines + [reason.replace(CLI_HINT, hint)]))
    return chosen, lines


def status_names(client: JiraClient, key: str) -> Set[str]:
    return {
        status["name"]
        for issue_type in client.project_statuses(key)
        for status in issue_type.get("statuses", [])
    }


def visible_projects(client: JiraClient) -> List[Dict[str, str]]:
    """Projects this token can browse, sorted by key."""
    out = [
        {"key": item.get("key"), "name": item.get("name") or item.get("key")}
        for item in client.projects()
        if item.get("key")
    ]
    return sorted(out, key=lambda item: item["key"])


def select_project(
    conn: sqlite3.Connection,
    client: JiraClient,
    key: str,
    now: str,
    *,
    points_field: Optional[str] = None,
    hint: str = CLI_HINT,
) -> Selected:
    """Check the project exists, pick its story points field, save it and seed its status map."""
    try:
        info = client.project(key)
    except NotFoundError:
        raise ValueError(f"Project {key} was not found, or this token cannot browse it.") from None
    catalogue = FieldCatalogue(client.fields())
    detail: List[str] = []
    if points_field and points_field.strip():
        chosen = points_field.strip()
        if not catalogue.has(chosen):
            raise ValueError(f"Field {chosen} was not found on this Jira site.")
        detail.append(f"Story points field: {chosen} (chosen by you)")
    else:
        chosen, lines = _detect_points(client, key, catalogue, hint)
        detail.append(f"Story points field: {chosen}")
        detail.extend(lines)
    names = status_names(client, key)
    mapped, _ = seed_for(names)
    project_key = info.get("key") or key
    project_selection.add_project(conn, SOURCE, project_key, str(info["id"]), info.get("name"), chosen, now)
    project_selection.seed_statuses(conn, SOURCE, project_key, mapped)
    current = project_selection.status_map(conn, SOURCE, project_key)
    return Selected(
        key=project_key, project_id=str(info["id"]), name=info.get("name"), points_field=chosen,
        detail=detail, mapped=len(current), seeded=len(mapped),
        unmapped=sorted(name for name in names if name not in current),
    )
