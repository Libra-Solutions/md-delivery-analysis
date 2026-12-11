"""Sync progress reaches the log, one line per event, and never shows a credential. Made-up people only."""
import io
import logging

import httpx
import pytest

from bitbucket_fakes import FakeBitbucket, commit, pr, recent
from delivery_analysis.app.refresh import RefreshWorker
from delivery_analysis.cli.main import main
from delivery_analysis.connectors.bitbucket.client import BitbucketClient, BudgetExhausted
from delivery_analysis.connectors.fake import FakeConnector
from delivery_analysis.connectors.registry import build_connectors
from delivery_analysis.logs import ROOT, configure_logging
from delivery_analysis.model.records import Batch, Record
from delivery_analysis.settings import Settings
from delivery_analysis.store import db
from delivery_analysis.sync import runner
from delivery_analysis.sync.service import sync_and_reconcile

UUID = "{22222222-2222-2222-2222-222222222222}"
TOKEN = "tok-bb-LOG-LEAK-CHECK-7"


@pytest.fixture(autouse=True)
def restore_logging():
    logger = logging.getLogger(ROOT)
    handlers, level, propagate = list(logger.handlers), logger.level, logger.propagate
    yield
    logger.handlers[:] = handlers
    logger.setLevel(level)
    logger.propagate = propagate


def messages(caplog):
    return [record.getMessage() for record in caplog.records]


def test_configure_logging_writes_one_redacted_line_per_event_and_honours_log_level():
    stream = io.StringIO()
    configure_logging({"BITBUCKET": TOKEN, "LOG_LEVEL": "info"}, stream=stream)
    configure_logging({"BITBUCKET": TOKEN, "LOG_LEVEL": "info"}, stream=stream)  # replaces, never doubles
    log = logging.getLogger("delivery_analysis.sync.runner")
    log.info("token is %s", TOKEN)
    log.debug("hidden detail")
    out = stream.getvalue().splitlines()
    assert len(out) == 1
    assert "INFO delivery_analysis.sync.runner: token is ***" in out[0] and TOKEN not in out[0]

    debug = io.StringIO()
    configure_logging({"LOG_LEVEL": "DEBUG"}, stream=debug)
    log.debug("now shown")
    assert "now shown" in debug.getvalue()


def test_an_unknown_log_level_falls_back_to_info():
    stream = io.StringIO()
    configure_logging({"LOG_LEVEL": "chatty"}, stream=stream)
    assert logging.getLogger(ROOT).level == logging.INFO


def test_refresh_logs_start_finish_and_failure(caplog):
    caplog.set_level(logging.INFO, logger=ROOT)
    worker = RefreshWorker(lambda source, full: "2 ok, 0 failed")
    worker.start("bitbucket", True)
    worker.wait()
    text = messages(caplog)
    assert "refresh started: sources=bitbucket mode=full" in text
    assert any(m.startswith("refresh finished in ") and "summary=2 ok, 0 failed" in m for m in text)

    def boom(source, full):
        raise RuntimeError("source down SECRET")

    caplog.clear()
    failing = RefreshWorker(boom, redact=lambda value: value.replace("SECRET", "***"))
    failing.start()
    failing.wait()
    failed = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(failed) == 1
    message = failed[0].getMessage()
    assert "sources=all mode=incremental" in message and "error=source down ***" in message


def test_run_sync_logs_each_scope_with_counts_and_failures(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger=ROOT)
    conn = db.connect(tmp_path / "d.sqlite")
    db.migrate(conn)
    work = [Record("work_item", {"source": "jira", "source_id": str(n), "key": f"MD-{n}"}) for n in (1, 2)]
    good = FakeConnector("jira", batches={"MD": [Batch(work, cursor="2026-05-10T00:00:00Z")]})
    bad = FakeConnector("other", batches={"x": [Batch([])]}, fail_on_batch=0, fail_message="it broke")
    runner.run_sync(conn, [good, bad])
    conn.close()
    text = messages(caplog)
    assert "jira: 1 scope(s) to sync: MD" in text
    assert "jira/MD: sync started (full window)" in text
    assert any(m.startswith("jira/MD: sync finished in ") and m.endswith("2 record(s) (rows by kind: tickets=2)") for m in text)
    errors = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1 and errors[0].startswith("other/x: sync failed after ") and "it broke" in errors[0]


def test_a_long_scope_logs_that_it_is_still_running(tmp_path, caplog, monkeypatch):
    caplog.set_level(logging.INFO, logger=ROOT)
    monkeypatch.setattr(runner, "PROGRESS_SECONDS", 0.0)
    conn = db.connect(tmp_path / "d.sqlite")
    db.migrate(conn)
    batches = [Batch([Record("work_item", {"source": "jira", "source_id": str(n), "key": f"MD-{n}"})]) for n in (1, 2)]
    runner.run_sync(conn, [FakeConnector("jira", batches={"MD": batches})])
    conn.close()
    assert sum("still syncing" in m for m in messages(caplog)) == 2


def test_bitbucket_sync_logs_repo_name_counts_and_budget_without_the_token(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger=ROOT)
    fake = FakeBitbucket(token=TOKEN)
    fake.add_repo(
        "movedocs_v1.0", UUID,
        commits=[
            commit("h1", "Ann Example <ann@corp.example>", recent(1), account="acc-ann"),
            commit("h2", "Bob Builder <bob@corp.example>", recent(2), account="acc-bob"),
        ],
        prs=[pr(1, "MERGED", recent(1))],
        activity={1: []}, pr_commits={1: [{"hash": "h1"}]}, diffstat={1: []},
    )
    environ = {"GITHUB_ANALYSIS_RESULTS": str(tmp_path), "BITBUCKET": TOKEN, "BITBUCKET_WORKSPACE": "keyhealthtech"}

    def run(args):
        return main(args, env_path=tmp_path / "missing.env", environ=environ, transport=fake.transport())

    assert run(["repos", "add", "bitbucket:movedocs_v1.0"]) == 0
    caplog.clear()
    settings = Settings.from_env(environ)
    conn = db.connect(settings.db_path)
    try:  # the refresh path, without fetching code clones (no git over the network in tests)
        results, _, _ = sync_and_reconcile(conn, build_connectors(settings, environ, fake.transport()), settings,
                                           environ, only="bitbucket", fetch_code=False)
    finally:
        conn.close()
    assert [r.status for r in results] == ["ok"]
    text = messages(caplog)
    assert "bitbucket: 1 scope(s) to sync: keyhealthtech/movedocs_v1.0" in text
    assert "bitbucket/keyhealthtech/movedocs_v1.0: pr detail: 1 pull request(s) to fetch, budget_left=" in " ".join(text)
    summary = [m for m in text if "listed commits=" in m]
    assert len(summary) == 1
    assert summary[0].startswith("bitbucket/keyhealthtech/movedocs_v1.0: listed commits=2 prs=1; "
                                 "pr detail fetched=1 remaining=0; requests=")
    assert "budget_left=" in summary[0] and "stopped early" not in summary[0]
    assert any(m.startswith("after sync: code build finished in ") for m in text)
    assert all(TOKEN not in m for m in text)


def _client(responses, **kwargs):
    queue = list(responses)

    def handler(request):
        status, headers = queue.pop(0)
        return httpx.Response(status, headers=headers, json={"ok": True})

    return BitbucketClient("made-up-token", transport=httpx.MockTransport(handler), sleep=lambda s: None,
                           jitter=lambda: 0.0, **kwargs)


def test_bitbucket_client_logs_rate_limit_waits_back_off_and_budget(caplog):
    caplog.set_level(logging.INFO, logger=ROOT)
    patient = _client([(429, {"Retry-After": "40"}), (200, {})], patience=3600)
    patient.get("/x")
    waits = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert waits and "rate limited (HTTP 429), waiting 40s (Retry-After 40" in waits[0]

    caplog.clear()
    backing_off = _client([(503, {}), (200, {"X-RateLimit-NearLimit": "true"})])
    backing_off.get("/x")
    text = messages(caplog)
    assert any("HTTP 503, retry 1/4 in 2s" in m for m in text)
    assert any("near the rate limit, pausing 2s" in m for m in text)
    assert backing_off.paused == 4.0 and backing_off.waited == 0.0

    caplog.clear()
    spent = _client([(200, {})], budget=1)
    spent.get("/x")
    for _ in range(2):
        with pytest.raises(BudgetExhausted):
            spent.get("/x")
    assert sum("request budget used up (1 requests)" in m for m in messages(caplog)) == 1
