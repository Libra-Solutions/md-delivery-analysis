"""Per-scope sync progress: the runner reports each scope, the worker tracks it, the API marks rows."""
import threading

import pytest

from delivery_analysis.app.refresh import RefreshWorker
from delivery_analysis.connectors.fake import FakeConnector
from delivery_analysis.model.records import Batch, Record
from delivery_analysis.store import db, project_selection
from delivery_analysis.sync import runner
from metrics_seed import NOW, REPO
from test_app_api import make

CLOCK = lambda: "2026-05-20T00:00:00Z"  # noqa: E731


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "d.sqlite")
    db.migrate(connection)
    yield connection
    connection.close()


def test_the_runner_reports_start_and_finish_for_every_scope_even_a_failing_one(conn):
    record = Record("work_item", {"source": "fake", "source_id": "1", "key": "MD-1"})
    fake = FakeConnector(batches={"a": [Batch([record])], "b": [Batch([])]}, fail_on_batch=0)
    events = []
    runner.run_sync(conn, [fake], now=CLOCK, progress=lambda *event: events.append(event))
    assert events == [("fake", "a", "start"), ("fake", "a", "finish"), ("fake", "b", "start"), ("fake", "b", "finish")]


def test_a_failing_progress_callback_never_breaks_the_sync(conn):
    def boom(*_):
        raise RuntimeError("listener down")

    fake = FakeConnector(batches={"main": [Batch([])]})
    results = runner.run_sync(conn, [fake], now=CLOCK, progress=boom)
    assert [r.status for r in results] == ["ok"]


def test_the_worker_tracks_current_and_done_scopes_and_clears_them_at_the_end():
    gate = threading.Event()
    reached = threading.Event()

    def run(source, full, progress=None):
        progress("bitbucket", "r1", "start")
        progress("jira", "MD", "start")
        progress("bitbucket", "r1", "finish")
        reached.set()
        gate.wait(5)
        return "ok"

    worker = RefreshWorker(run)
    assert worker.activity("jira", "MD") == {"syncing": False, "queued": False}
    worker.start()
    assert reached.wait(5)
    state = worker.state()
    assert [(c["connector"], c["scope"]) for c in state["current"]] == [("jira", "MD")]
    assert state["done"] == ["bitbucket/r1"]
    assert worker.activity("jira", "MD") == {"syncing": True, "queued": False}
    assert worker.activity("bitbucket", "r1") == {"syncing": False, "queued": False}
    assert worker.activity("bitbucket", "r2") == {"syncing": False, "queued": True}
    gate.set()
    worker.wait()
    done = worker.state()
    assert (done["running"], done["current"], done["done"]) == (False, [], [])
    worker.progress("jira", "MD", "start")  # ignored outside a run
    assert worker.state()["current"] == []


def test_a_refresh_limited_to_one_source_queues_only_that_source():
    gate = threading.Event()

    def run(source, full, progress=None):
        gate.wait(5)
        return "ok"

    worker = RefreshWorker(run)
    worker.start("jira")
    assert worker.activity("jira", "MD")["queued"] is True
    assert worker.activity("bitbucket", "r1")["queued"] is False
    gate.set()
    worker.wait()


def test_a_run_without_a_progress_parameter_still_works():
    worker = RefreshWorker(lambda source, full: "1 ok, 0 failed")
    worker.start()
    worker.wait()
    assert worker.state()["summary"] == "1 ok, 0 failed"


class BlockingRun:
    def __init__(self):
        self.gate = threading.Event()
        self.reached = threading.Event()

    def __call__(self, source, full, progress=None):
        progress("jira", "MD", "start")
        self.reached.set()
        self.gate.wait(5)
        progress("jira", "MD", "finish")
        return "1 ok, 0 failed"


def test_api_rows_report_syncing_and_queued_while_a_refresh_runs(tmp_path):
    run = BlockingRun()
    client, path, worker, _ = make(tmp_path, run=run)
    conn = db.connect(path)
    project_selection.add_project(conn, "jira", "MD", "10001", "Move Docs", "customfield_10004", NOW)
    conn.close()
    assert client.post("/api/refresh", json={}).json()["started"] is True
    assert run.reached.wait(5)
    try:
        project = client.get("/api/projects").json()["projects"][0]
        assert (project["syncing"], project["queued"]) == (True, False)
        repo = [r for r in client.get("/api/repos").json()["repos"] if r["repository_id"] == REPO][0]
        assert (repo["syncing"], repo["queued"]) == (False, True)
        sources = client.get("/api/sources").json()
        assert [c["label"] for c in sources["refresh"]["current"]] == ["jira/MD"]
        first_sync = [s for s in sources["sources"] if (s["connector"], s["scope"]) == ("jira", "MD")]
        assert first_sync and first_sync[0]["syncing"] is True
    finally:
        run.gate.set()
        worker.wait()
    project = client.get("/api/projects").json()["projects"][0]
    assert (project["syncing"], project["queued"]) == (False, False)
