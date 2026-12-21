import json
from datetime import date
from zoneinfo import ZoneInfo

from metrics_seed import prop, put
from qa_seed import link, ticket
from delivery_analysis.metrics.defect_releases import band, defect_releases, load_rules, normalize_name
from delivery_analysis.store import db

TZ = ZoneInfo("America/New_York")
TODAY = date(2026, 12, 17)
RULES = {
    "jira_site": "https://j.example/", "year_start": "2026-01-01",
    "fields": {}, "release_overrides": {"skip": ["3.32.0"], "fold_trackers": {"3.32": "3.33.0"}},
    "regression_tickets": {"3.30": []},
}


def ver(i, name, day, released=True):
    return {"id": str(i), "name": name, "releaseDate": day, "released": released}


def conn_with(tmp_path, versions):
    conn = db.connect(tmp_path / "d.sqlite")
    db.migrate(conn)
    holder = ticket(conn, 500, "Story", "2026-01-02T00:00:00Z", summary="holder")
    prop(conn, "work_item", holder, "fix_versions", json.dumps(versions))
    return conn


def defect(conn, n, created, status="Done", origin=None, warranty=None, sp=None):
    sid = ticket(conn, n, "Defect", created)
    conn.execute("UPDATE work_item SET status = ? WHERE source_id = ?", (status, sid))
    if origin:
        prop(conn, "work_item", sid, "defect_origin_12165", json.dumps({"value": origin}))
    if warranty:
        prop(conn, "work_item", sid, "warranty_defect_11327", json.dumps({"value": warranty}))
    if sp is not None:
        prop(conn, "work_item", sid, "story_points_10004", str(sp))
    return sid


def run(conn):
    return defect_releases(conn, TODAY, TZ, RULES)


VERSIONS = [ver(1, "3.30", "2026-02-01"), ver(2, "3.31.0 (hotfix)", "2026-03-01"), ver(3, "3.32.0", "2026-04-01"),
            ver(4, "3.33.0", "2026-05-01"), ver(5, "3.33.1", "2026-06-01"), ver(6, "3.99.0", "2027-01-01"),
            ver(7, "3.34.0", "2026-07-01", released=False), ver(8, "Beta", "2026-02-02"),
            ver(9, "3.20.0", "2025-12-01")]


def test_names_and_bands():
    assert normalize_name("3.42") == "3.42.0" and normalize_name("3.41.0 (x)") == "3.41.0" and normalize_name("Beta") is None
    assert [band(r) for r in (0.45, 0.449, 0.25, 0.249, None)] == ["red", "amber", "amber", "green", None]


def test_rules_file_loads():
    r = load_rules()
    assert r["jira_site"].startswith("https://") and "3.32.0" in r["release_overrides"]["skip"]


def test_release_list_skips_and_current(tmp_path):
    out = run(conn_with(tmp_path, VERSIONS))
    assert [r["name"] for r in out["releases"]] == ["3.30.0", "3.31.0", "3.33.0", "3.33.1"]
    assert [r["current"] for r in out["releases"]] == [False, False, False, True]
    assert out["releases"][0]["window_end"] == "2026-03-01"
    assert out["browse_url"] == "https://j.example/browse/"


def test_defects_bucket_by_report_tz_and_before_window(tmp_path):
    conn = conn_with(tmp_path, VERSIONS)
    defect(conn, 1, "2026-01-15T00:00:00Z")  # before first window
    defect(conn, 2, "2026-03-01T03:00:00Z", origin="MoveDocs", sp=3)  # 2026-02-28 22:00 ET -> 3.30.0
    defect(conn, 3, "2026-03-01T06:00:00Z")  # 01:00 ET Mar 1 -> 3.31.0
    defect(conn, 4, "2026-04-15T00:00:00Z")  # skipped 3.32 window folds into 3.31.0
    defect(conn, 5, "2026-04-16T00:00:00Z", status="DISREGARD")
    out = run(conn)
    assert out["before_first_window"] == ["MD-1"]
    by = {r["name"]: r for r in out["releases"]}
    assert by["3.30.0"]["defect_keys"] == ["MD-2"] and by["3.30.0"]["sp"] == 3
    assert by["3.31.0"]["defect_keys"] == ["MD-3", "MD-4"]
    assert "MD-5" not in {d["key"] for d in out["defects"]}
    assert next(d for d in out["defects"] if d["key"] == "MD-2")["origin"] == "MoveDocs"


def test_caught_dedupe_exclusions_subtasks_and_fold(tmp_path):
    conn = conn_with(tmp_path, VERSIONS)
    t30 = ticket(conn, 10, "Story", "2026-02-02T00:00:00Z", summary="3.30 regression round 2")
    t32 = ticket(conn, 11, "Story", "2026-04-02T00:00:00Z", summary="3.32 regression lite")
    a = ticket(conn, 12, "Bug", "2026-02-03T00:00:00Z")
    sub = ticket(conn, 13, "Sub-task", "2026-02-03T00:00:00Z")
    qatl = ticket(conn, 14, "Bug", "2026-02-03T00:00:00Z", project="QATL")
    dis = ticket(conn, 15, "Bug", "2026-02-03T00:00:00Z")
    conn.execute("UPDATE work_item SET status = 'DISREGARD' WHERE source_id = ?", (dis,))
    link(conn, t30, a, "Block")
    link(conn, a, t30, "Relates")  # duplicate of the same ticket
    link(conn, sub, a, "parent")
    link(conn, t30, qatl, "Block")
    link(conn, t30, dis, "Block")
    link(conn, t30, t32, "Relates")  # tracker to tracker is no catch
    b = ticket(conn, 16, "Bug", "2026-04-03T00:00:00Z")
    link(conn, t32, b, "Block")
    majors = {m["major"]: m for m in run(conn)["majors"]}
    assert sorted(majors["3.30.0"]["caught_keys"]) == ["MD-12", "MD-13"]
    assert majors["3.30.0"]["trackers"] == ["MD-10"]
    assert majors["3.33.0"]["caught_keys"] == ["MD-16"]


def test_escape_rate_totals_and_warranty(tmp_path):
    conn = conn_with(tmp_path, VERSIONS)
    t = ticket(conn, 10, "Story", "2026-02-02T00:00:00Z", summary="3.30 regression")
    for n in (11, 12, 13):
        link(conn, t, ticket(conn, n, "Bug", "2026-02-03T00:00:00Z"), "Block")
    defect(conn, 20, "2026-02-10T00:00:00Z", warranty="Yes")
    defect(conn, 21, "2026-02-11T00:00:00Z", warranty="No")
    defect(conn, 22, "2026-02-12T00:00:00Z")
    defect(conn, 23, "2026-07-01T00:00:00Z")  # current window
    out = run(conn)
    m = out["majors"][0]
    assert (m["caught"], m["escaped"], m["warranty_yes"], m["pending"]) == (3, 3, 1, 1)
    assert m["rate"] == 0.5 and m["band"] == "red" and m["window_end"] == "2026-03-01"
    cur = out["majors"][-1]
    assert cur["current"] and cur["window_end"] is None
    assert out["totals"] == {"caught": 3, "escaped": 3, "rate": 0.5, "band": "red"}


def test_newest_fetched_version_copy_wins(tmp_path):
    conn = conn_with(tmp_path, [ver(1, "3.30.0", "2026-02-01")])
    other = ticket(conn, 600, "Story", "2026-01-03T00:00:00Z")
    prop(conn, "work_item", other, "fix_versions", json.dumps([ver(1, "3.30.0", "2026-02-05")]))
    conn.execute("UPDATE work_item SET fetched_at = '2099-01-01T00:00:00Z' WHERE source_id = ?", (other,))
    assert run(conn)["releases"][0]["date"] == "2026-02-05"
