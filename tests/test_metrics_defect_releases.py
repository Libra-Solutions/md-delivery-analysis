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
    link(conn, sub, t30, "parent")  # the tracker's own sub-task is caught
    child = ticket(conn, 17, "Sub-task", "2026-02-03T00:00:00Z")
    link(conn, child, a, "parent")  # a linked ticket's sub-task is not (the kit counts trackers' sub-tasks only)
    link(conn, t30, qatl, "Block")
    link(conn, t30, dis, "Block")
    link(conn, t30, t32, "Relates")  # another release's tracker counts (the kit drops only this release's own)
    t30b = ticket(conn, 18, "Story", "2026-02-04T00:00:00Z", summary="3.30 regression lite")
    link(conn, t30, t30b, "Relates")  # between this release's own trackers: no catch
    b = ticket(conn, 16, "Bug", "2026-04-03T00:00:00Z")
    link(conn, t32, b, "Block")
    majors = {m["major"]: m for m in run(conn)["majors"]}
    assert sorted(majors["3.30.0"]["caught_keys"]) == ["MD-11", "MD-12", "MD-13"]
    sub_row = next(r for r in run(conn)["caught"] if r["key"] == "MD-13")
    assert (sub_row["via"], sub_row["link_type"]) == ("MD-10", "sub-task")
    assert majors["3.30.0"]["trackers"] == ["MD-10", "MD-18"]
    assert sorted(majors["3.33.0"]["caught_keys"]) == ["MD-10", "MD-16"]  # the link counts from both sides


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
    t = out["totals"]
    assert (t["caught"], t["escaped"], t["rate"], t["band"]) == (3, 3, 0.5, "red")
    assert (t["warranty_yes"], t["warranty_yes_keys"], t["pending"], t["pending_keys"]) == (1, ["MD-20"], 1, ["MD-22"])
    assert t["escaped_keys"] == ["MD-20", "MD-21", "MD-22"] and t["caught_majors"] == ["3.30.0"] * 3
    assert t["majors_tracked"] == len([m for m in out["majors"] if not m["current"]])


def test_newest_fetched_version_copy_wins(tmp_path):
    conn = conn_with(tmp_path, [ver(1, "3.30.0", "2026-02-01")])
    other = ticket(conn, 600, "Story", "2026-01-03T00:00:00Z")
    prop(conn, "work_item", other, "fix_versions", json.dumps([ver(1, "3.30.0", "2026-02-05")]))
    conn.execute("UPDATE work_item SET fetched_at = '2099-01-01T00:00:00Z' WHERE source_id = ?", (other,))
    assert run(conn)["releases"][0]["date"] == "2026-02-05"


def test_pinned_tracker_counts_without_matching_summary(tmp_path):
    conn = conn_with(tmp_path, VERSIONS)
    pinned = ticket(conn, 30, "Task", "2026-02-02T00:00:00Z", summary="Release checklist")
    link(conn, pinned, ticket(conn, 31, "Bug", "2026-02-03T00:00:00Z"), "Block")
    rules = dict(RULES, regression_tickets={"3.30": ["MD-30"]})
    m = defect_releases(conn, TODAY, TZ, rules)["majors"][0]
    assert m["trackers"] == ["MD-30"] and m["caught_keys"] == ["MD-31"]


def test_rules_file_pins_kit_trackers():
    pins = load_rules()["regression_tickets"]
    assert pins["3.30"] == ["MD-6938", "MD-7148"] and pins["3.39"] == ["MD-9260"]
    assert all(pins[f"3.{n}"] for n in range(30, 40) if n != 32)


def test_older_major_patch_after_newer_major_keeps_major_windows(tmp_path):
    versions = [ver(1, "3.30.0", "2026-02-01"), ver(2, "3.31.0", "2026-03-01"), ver(3, "3.30.1", "2026-03-15")]
    conn = conn_with(tmp_path, versions)
    defect(conn, 1, "2026-02-10T12:00:00Z")
    defect(conn, 2, "2026-04-10T12:00:00Z")  # after the late 3.30.1 patch: still 3.31.0's window
    out = run(conn)
    majors = {m["major"]: m for m in out["majors"]}
    assert majors["3.30.0"]["escaped_keys"] == ["MD-1"] and majors["3.30.0"]["window_end"] == "2026-03-01"
    assert majors["3.31.0"]["escaped_keys"] == ["MD-2"] and majors["3.31.0"]["current"]
    assert not majors["3.30.0"]["current"] and out["totals"]["escaped"] == 1
    by = {r["name"]: r for r in out["releases"]}
    assert by["3.30.1"]["major"] == "3.31.0" and by["3.30.1"]["current"]  # shown under the family it follows
    assert [f["major"] for f in out["families"]] == ["3.30.0", "3.31.0"]


def test_ticket_caught_in_two_majors_keeps_each_tracker(tmp_path):
    conn = conn_with(tmp_path, VERSIONS)
    t30 = ticket(conn, 10, "Story", "2026-02-02T00:00:00Z", summary="3.30 regression")
    t31 = ticket(conn, 11, "Story", "2026-03-02T00:00:00Z", summary="3.31 regression")
    bug = ticket(conn, 12, "Bug", "2026-02-03T00:00:00Z")
    link(conn, t30, bug, "Block")
    link(conn, t31, bug, "Relates")
    rows = [(r["major"], r["via"], r["link_type"]) for r in run(conn)["caught"] if r["key"] == "MD-12"]
    assert sorted(rows) == [("3.30.0", "MD-10", "Block"), ("3.31.0", "MD-11", "Relates")]


def test_skip_matches_raw_name_with_note(tmp_path):
    conn = conn_with(tmp_path, [ver(1, "3.30.0", "2026-02-01"), ver(2, "3.30.01 (dup)", "2026-02-05")])
    rules = dict(RULES, release_overrides={"skip": ["3.30.01"], "fold_trackers": {}})
    assert [r["name"] for r in defect_releases(conn, TODAY, TZ, rules)["releases"]] == ["3.30.0"]


def test_tracker_summary_needs_md_story(tmp_path):
    conn = conn_with(tmp_path, VERSIONS)
    for n, type_, project in ((10, "Bug", "MD"), (11, "Story", "QATL")):
        t = ticket(conn, n, type_, "2026-02-02T00:00:00Z", summary="3.30 regression", project=project)
        link(conn, t, ticket(conn, n + 20, "Bug", "2026-02-03T00:00:00Z"), "Block")
    assert run(conn)["majors"][0]["caught"] == 0


def test_kpis_origin_groups_and_status_from_server(tmp_path):
    conn = conn_with(tmp_path, VERSIONS)
    defect(conn, 1, "2026-01-15T00:00:00Z", origin="MoveDocs")  # before the first window: not in the KPIs
    defect(conn, 2, "2026-02-10T12:00:00Z", origin="MoveDocs", sp=2)
    defect(conn, 3, "2026-02-11T12:00:00Z", origin="C3", sp=1, status="Open")
    defect(conn, 4, "2026-03-10T12:00:00Z", origin="Vendor X")
    defect(conn, 5, "2026-03-11T12:00:00Z")
    out = run(conn)
    k = out["kpis"]
    assert (k["total"], k["sp"], k["movedocs"], k["c3"]) == (4, 3, 1, 1)
    assert k["total_keys"] == ["MD-2", "MD-3", "MD-4", "MD-5"] and k["movedocs_share"] == 0.25
    assert k["top"]["defects"] == 2
    assert [(o["name"], o["count"]) for o in out["by_origin"]] == [("MoveDocs", 1), ("C3", 1), ("Other", 1), ("Not set", 1)]
    assert out["other_origins"] == ["Vendor X"]
    assert out["by_status"][0] == {"name": "Done", "count": 3, "keys": ["MD-2", "MD-4", "MD-5"]}
    by = {r["name"]: r for r in out["releases"]}
    assert by["3.30.0"]["by_origin"]["MoveDocs"] == 1 and by["3.31.0"]["by_origin"]["Other"] == 1


def test_major_view_counts_major_windows_and_lists_earlier_defects(tmp_path):
    versions = [ver(1, "3.29.7", "2026-01-05"), ver(2, "3.30.0", "2026-02-01"), ver(3, "3.31.0", "2026-03-01")]
    conn = conn_with(tmp_path, versions)
    defect(conn, 1, "2026-01-10T12:00:00Z", origin="C3")  # 3.29.7's window, before the first major
    defect(conn, 2, "2026-02-10T12:00:00Z", origin="MoveDocs", sp=2)
    defect(conn, 3, "2026-03-10T12:00:00Z", origin="MoveDocs", sp=1)
    out = run(conn)
    assert out["kpis"]["total"] == 3 and out["before_first_window"] == []
    mv = out["major_view"]
    assert mv["kpis"]["total"] == 2 and mv["kpis"]["total_keys"] == ["MD-2", "MD-3"] and mv["kpis"]["sp"] == 3
    assert mv["kpis"]["movedocs_share"] == 1.0 and mv["before_first_window"] == ["MD-1"]
    assert [(o["name"], o["count"]) for o in mv["by_origin"]] == [("MoveDocs", 2)]
    assert mv["kpis"]["top"]["name"] in ("3.30.0", "3.31.0")
    assert sum(m["defects"] for m in out["majors"]) == mv["kpis"]["total"]


def test_archived_version_is_no_release(tmp_path):
    archived = dict(ver(2, "3.31.0", "2026-03-01"), archived=True)
    conn = conn_with(tmp_path, [ver(1, "3.30.0", "2026-02-01"), archived])
    assert [r["name"] for r in run(conn)["releases"]] == ["3.30.0"]


def test_caught_ignores_disregard_in_any_case(tmp_path):
    conn = conn_with(tmp_path, VERSIONS)
    t = ticket(conn, 10, "Story", "2026-02-02T00:00:00Z", summary="3.30 regression")
    bug = ticket(conn, 11, "Bug", "2026-02-03T00:00:00Z")
    conn.execute("UPDATE work_item SET status = 'Disregard' WHERE source_id = ?", (bug,))
    link(conn, t, bug, "Block")
    assert run(conn)["majors"][0]["caught"] == 0
