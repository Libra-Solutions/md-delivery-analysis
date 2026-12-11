from __future__ import annotations

import logging
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Callable, Iterator, List, Mapping, Optional, Sequence, Tuple

from delivery_analysis.code.build import build_code
from delivery_analysis.connectors.base import Connector
from delivery_analysis.linking.pr_keys import link_pull_requests
from delivery_analysis.metrics.delivered import delivered_statuses, derive_delivered
from delivery_analysis.metrics.impact_build import rebuild_impact
from delivery_analysis.metrics.sprints import derive_sprints
from delivery_analysis.settings import Settings, redact, secret_values
from delivery_analysis.sync.runner import SourceResult, run_sync, utc_now_iso
from delivery_analysis.teams.auto import discover_selected_teams
from delivery_analysis.teams.reconcile import reconcile_all, stale_repo_keys
from delivery_analysis.tokens.rebuild import rebuild as rebuild_tokens

logger = logging.getLogger(__name__)


@contextmanager
def _step(name: str, slow: bool = False) -> Iterator[None]:
    """Log how long one after-sync step took; its own except clause reports a failure.

    A `slow` step (one that may fetch over the network) also logs its start at INFO."""
    began = time.monotonic()
    logger.log(logging.INFO if slow else logging.DEBUG, "after sync: %s started", name)
    yield
    logger.info("after sync: %s finished in %.0fs", name, time.monotonic() - began)


def _failed(lines: List[str], text: str) -> None:
    lines.append(text)
    logger.warning("after sync: %s", text)


def _code_line(text: str) -> None:
    logger.info("after sync: code build: %s", text)


def sync_and_reconcile(
    conn: sqlite3.Connection,
    connectors: Sequence[Connector],
    settings: Settings,
    environ: Mapping[str, str],
    *,
    only: Optional[str] = None,
    log: Optional[Callable[[str], None]] = None,
    fetch_code: bool = False,
    progress: Optional[Callable[[str, str, str], None]] = None,
) -> Tuple[List[SourceResult], List[str], int]:
    """Sync, then update every team. Returns (results, team summary lines, failed team count).

    fetch_code lets the code build fetch clones (needs BITBUCKET); otherwise only existing clones are read.
    """
    secrets = secret_values(environ)
    results = run_sync(
        conn, connectors, overlap_hours=settings.overlap_hours, only=only, redact_values=secrets, log=log,
        progress=progress,
    )
    notice_lines: List[str] = []
    for connector in connectors:
        for notice in getattr(connector, "notices", None) or []:
            notice_lines.append(redact(f"{connector.name}: {notice}", secrets))
        unknown = sorted(getattr(connector, "unknown_statuses", None) or [])
        if unknown:
            notice_lines.append(redact(
                f"{connector.name.capitalize()} statuses with no mapping: {', '.join(unknown)}; "
                "they count as to do until added", secrets,
            ))
    link_lines: List[str] = []
    if only is None or only in ("jira", "bitbucket"):
        try:
            with _step("issue links"):
                link_lines = link_pull_requests(conn, utc_now_iso()).lines()
        except Exception as exc:
            link_lines = []
            _failed(link_lines, "Issue link pass failed: " + redact(str(exc) or exc.__class__.__name__, secrets))
    discovery_lines: List[str] = []
    if only is None or only == "bitbucket":
        try:
            with _step("team discovery"):
                for line in discover_selected_teams(conn, utc_now_iso(), settings.window_days):
                    line = redact(line, secrets)
                    logger.info("after sync: team discovery: %s", line)
                    discovery_lines.append(line)
        except Exception as exc:  # discovery must never fail the sync
            _failed(discovery_lines, "Team discovery failed: " + redact(str(exc) or exc.__class__.__name__, secrets))
    try:
        with _step("team update"):
            lines, failed_teams = reconcile_all(
                conn,
                utc_now_iso(),
                stale_repo_keys(conn),
                {only} if only else None,
                lambda text: redact(text, secrets),
            )
    except Exception as exc:
        lines = []
        _failed(lines, "Team update failed: " + redact(str(exc) or exc.__class__.__name__, secrets))
        failed_teams = 1
    if only is None or only in ("jira", "bitbucket"):
        fetch = fetch_code and bool((environ.get("BITBUCKET") or "").strip())
        try:
            with _step("code build", slow=True):
                lines.extend(build_code(conn, settings, environ, fetch=fetch, log=_code_line).lines)
        except Exception as exc:  # the code build must never fail the sync
            _failed(lines, "Code build failed: " + redact(str(exc) or exc.__class__.__name__, secrets))
        try:
            with _step("sprint dates"):
                derive_sprints(conn)
        except Exception as exc:  # sprint dates only feed a view; never fail the sync
            _failed(lines, "Sprint update failed: " + redact(str(exc) or exc.__class__.__name__, secrets))
        try:
            with _step("delivered dates"):
                derive_delivered(conn, delivered_statuses(environ))
        except Exception as exc:  # a date problem must never fail the sync
            _failed(lines, "Delivered date update failed: " + redact(str(exc) or exc.__class__.__name__, secrets))
        try:
            with _step("impact build"):
                lines.extend(redact(line, secrets) for line in rebuild_impact(conn, utc_now_iso()).lines())
        except Exception as exc:
            _failed(lines, "Impact build failed: " + redact(str(exc) or exc.__class__.__name__, secrets))
    try:
        if conn.execute("SELECT 1 FROM claude_usage_day LIMIT 1").fetchone() is not None:
            with _step("token attribution"):
                summary = rebuild_tokens(conn, datetime.now(timezone.utc).date(), window_days=settings.window_days)
                lines.extend(summary.lines())
    except Exception as exc:  # attribution must never fail the sync
        _failed(lines, "Token attribution failed: " + redact(str(exc) or exc.__class__.__name__, secrets))
    return results, notice_lines + link_lines + discovery_lines + lines, failed_teams
