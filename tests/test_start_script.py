import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STANDALONE = ROOT / "web" / ".next" / "standalone"
ROUTES = ["/", "/people", "/person", "/uplift", "/uplift/person", "/ai-year", "/rankings", "/qa", "/ask",
          "/selection", "/teams", "/sources", "/settings"]

FAKE_CLI = """import http.server, os, sys, time
args = sys.argv[1:]
if args[0] == "serve":
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
    http.server.HTTPServer(("127.0.0.1", int(args[args.index("--port") + 1])), H).serve_forever()
with open(os.environ["FAKE_ARGS"], "w") as f:
    f.write(" ".join(args))
print("fake backfill ran", flush=True)
if os.environ.get("FAKE_HANG"):
    with open(os.environ["FAKE_HANG"], "w") as f:
        f.write(str(os.getpid()))
    time.sleep(60)
sys.exit(int(os.environ.get("FAKE_EXIT", "0")))
"""


def _free(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def _get(port, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=30) as r:
        return r.status, r.headers.get("content-type", ""), r.read()


def _children(pid):
    out = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout.split()
    return [int(p) for p in out]


@pytest.mark.skipif(os.environ.get("RUN_SLOW") != "1", reason="slow: set RUN_SLOW=1")
@pytest.mark.skipif(not (STANDALONE / "server.js").exists(), reason="web/.next/standalone missing; run npm run build")
def test_start_script_serves_pages_and_api(tmp_path):
    if not _free(8001):
        pytest.skip("port 8001 is busy (the Next rewrite is built for it)")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    cli = shutil.which("delivery-analysis") or str(Path(sys.executable).with_name("delivery-analysis"))
    env = dict(os.environ, PORT=str(port), GITHUB_ANALYSIS_RESULTS=str(tmp_path), DA_CMD=cli)
    proc = subprocess.Popen(["bash", str(ROOT / "scripts" / "start.sh")], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.time() + 90
        while True:
            try:
                _get(port, "/api/version")
                break
            except Exception:
                if proc.poll() is not None or time.time() > deadline:
                    pytest.fail("start.sh did not become ready")
                time.sleep(1)
        for route in ROUTES:
            status, kind, _ = _get(port, route)
            assert status == 200, route
            assert "text/html" in kind, route
        status, kind, body = _get(port, "/api/version")
        assert "json" in kind
        assert "version" in json.loads(body)

        api_pids = [p for p in _children(proc.pid) if "serve" in Path(f"/proc/{p}/cmdline").read_text().replace("\0", " ")]
        assert api_pids, "FastAPI child not found"
        os.kill(api_pids[0], signal.SIGKILL)
        assert proc.wait(timeout=30) != 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def _port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_for(check, message):
    deadline = time.time() + 30
    while not check():
        if time.time() > deadline:
            pytest.fail(message)
        time.sleep(0.1)


@pytest.fixture
def start_fake(tmp_path):
    """Run start.sh with a fake CLI and a fake Next server.js; no build needed."""
    if not shutil.which("node"):
        pytest.skip("node is not installed")
    web = tmp_path / "web"
    (web / ".next" / "static").mkdir(parents=True)
    (web / "public").mkdir()
    (web / "server.js").write_text("setInterval(() => {}, 1000)\n")
    (tmp_path / "cli.py").write_text(FAKE_CLI)
    log = tmp_path / "out.log"
    procs = []

    def start(**extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith("BACKFILL_")}
        env.update(PORT=str(_port()), API_PORT=str(_port()), WEB_DIR=str(web),
                   DA_CMD=f"{sys.executable} {tmp_path / 'cli.py'}", FAKE_ARGS=str(tmp_path / "args"), **extra)
        with log.open("w") as out:
            procs.append(subprocess.Popen(["bash", str(ROOT / "scripts" / "start.sh")], env=env,
                                          stdout=out, stderr=subprocess.STDOUT, start_new_session=True))
        return procs[-1], log

    yield start
    for proc in procs:  # each has its own process group, so only what the test started dies
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()


@pytest.mark.parametrize("exit_code", ["0", "1"])
def test_backfill_runs_and_its_exit_keeps_the_app_up(start_fake, tmp_path, exit_code):
    proc, log = start_fake(BACKFILL_DAYS="400", FAKE_EXIT=exit_code)
    _wait_for(lambda: "backfill: fake backfill ran" in log.read_text(), "backfill did not run")
    assert (tmp_path / "args").read_text() == "backfill --days 400 --until-done --max-hours 8"
    time.sleep(1)
    assert proc.poll() is None


def test_invalid_backfill_days_is_skipped_with_a_warning(start_fake, tmp_path):
    proc, log = start_fake(BACKFILL_DAYS="abc")
    _wait_for(lambda: "backfill skipped" in log.read_text(), "no warning")
    time.sleep(1)
    assert proc.poll() is None
    assert not (tmp_path / "args").exists()


def test_term_stops_a_running_backfill(start_fake, tmp_path):
    pid_file = tmp_path / "pid"
    proc, _ = start_fake(BACKFILL_DAYS="400", FAKE_HANG=str(pid_file))
    _wait_for(lambda: pid_file.exists() and pid_file.read_text(), "backfill did not run")
    proc.terminate()
    assert proc.wait(timeout=30) == 143
    stat = Path(f"/proc/{pid_file.read_text()}/stat")
    _wait_for(lambda: not stat.exists() or stat.read_text().rsplit(")", 1)[1].split()[0] == "Z",
              "backfill still running")
