from datetime import date
from zoneinfo import ZoneInfo

import pytest

from delivery_analysis.metrics.delivery import _source_stamps, incident_priorities, incidents_weekly
from metrics_seed import pr, prop, put

TZ = ZoneInfo("America/New_York")
TODAY = date(2026, 12, 29)
# weeks=4: rows 11-30, 12-07, 12-14, 12-21; lead-in 11-09, 11-16, 11-23


def defect(conn, n, created, priority="High", type_="Defect", status="To Do", project="MD"):
    sid = f"{project}{n}"
    put(conn, "work_item", source="jira", source_id=sid, project=project, key=f"{project}-{n}", type=type_,
        status=status, created_at=created)
    prop(conn, "work_item", sid, "priority", priority)


def merged(conn, n, when, state="MERGED", source=None):
    pr(conn, n, "acc-ann", state, when, when if state == "MERGED" else None)
    if source:
        conn.execute("UPDATE change_request SET source=? WHERE number=?", (source, str(n)))


def covered(conn):
    """PR history reaching back before the window and its lead-in, so every shown week has a rate."""
    merged(conn, 999, "2025-01-07T15:00:00Z")


def run(conn, **kw):
    kw.setdefault("weeks", 4)
    return incidents_weekly(conn, TODAY, TZ, **kw)


def column(result, name):
    return [row[name] for row in result["rows"]]


def test_shape_weeks_and_rate(conn):
    covered(conn)
    for n in range(50):
        merged(conn, n, "2026-12-22T15:00:00Z")
    defect(conn, 1, "2026-12-23T15:00:00Z", "Highest")
    result = run(conn)
    assert column(result, "week") == ["2026-11-30", "2026-12-07", "2026-12-14", "2026-12-21"]
    assert result["rows"][-1] == {"week": "2026-12-21", "merged_prs": 50, "incidents": 1, "rate": 0.1}
    assert (result["weeks"], result["per"], result["priorities"]) == (4, 5, ["Highest", "High"])
    assert result["notes"] == ["Incidents = MD Defects with priority Highest or High, by created week."]


def test_default_per_is_5(conn):
    assert incidents_weekly(conn, TODAY, TZ)["per"] == 5


def test_rate_rounds_to_two_decimals(conn):
    covered(conn)
    for n in range(3):
        merged(conn, n, "2026-12-22T15:00:00Z")
    defect(conn, 1, "2026-12-23T15:00:00Z")
    assert run(conn, per=1)["rows"][-1]["rate"] == 0.33


def test_rate_null_when_no_merged(conn):
    defect(conn, 1, "2026-12-01T15:00:00Z")
    defect(conn, 2, "2026-12-22T15:00:00Z")
    result = run(conn)
    assert column(result, "rate") == [None] * 4
    assert column(result, "incidents") == [1, 0, 0, 1]


def test_lead_in_counts_first_week(conn):
    covered(conn)
    merged(conn, 1, "2026-11-10T15:00:00Z")
    merged(conn, 2, "2026-12-01T15:00:00Z")
    defect(conn, 1, "2026-11-10T15:00:00Z")
    defect(conn, 2, "2026-11-03T15:00:00Z")  # one week before the lead-in
    result = run(conn)
    assert result["rows"][0] == {"week": "2026-11-30", "merged_prs": 1, "incidents": 0, "rate": 2.5}


def test_queries_return_only_the_window(conn):
    for n, when in enumerate(["2024-12-22T15:00:00Z", "2026-12-22T15:00:00Z", "2026-12-28T15:00:00Z"]):
        merged(conn, n, when)
        defect(conn, n, when)
    inside = ["2026-12-22T15:00:00Z"]
    assert _source_stamps(conn, TODAY, TZ, 4, ("High",)) == (inside, inside)


def test_lead_in_boundary_is_local_monday_midnight(conn):
    covered(conn)
    merged(conn, 1, "2026-12-01T15:00:00Z")
    defect(conn, 1, "2026-11-09T05:00:00Z")  # Monday 11-09 00:00 EST
    defect(conn, 2, "2026-11-09T04:59:59Z")
    assert run(conn)["rows"][0]["rate"] == 5.0
    assert _source_stamps(conn, TODAY, TZ, 4, ("High",))[0] == ["2026-11-09T05:00:00Z"]


def test_disregard_and_bug_excluded(conn):
    defect(conn, 1, "2026-12-22T15:00:00Z", status="Disregard")
    defect(conn, 2, "2026-12-22T15:00:00Z", "Highest", type_="Bug")
    defect(conn, 3, "2026-12-22T15:00:00Z", "Medium")
    assert column(run(conn), "incidents") == [0, 0, 0, 0]


def test_other_project_excluded(conn):
    defect(conn, 1, "2026-12-22T15:00:00Z", project="C3")
    assert column(run(conn), "incidents") == [0, 0, 0, 0]


def test_non_jira_work_item_excluded(conn):
    put(conn, "work_item", source="github", source_id="gh1", project="MD", key="MD-9", type="Defect",
        status="To Do", created_at="2026-12-22T15:00:00Z")
    prop(conn, "work_item", "gh1", "priority", "High")
    assert column(run(conn), "incidents") == [0, 0, 0, 0]


def test_github_and_open_prs_excluded(conn):
    merged(conn, 1, "2026-12-22T15:00:00Z", source="github")
    merged(conn, 2, "2026-12-22T15:00:00Z", state="OPEN")
    assert column(run(conn), "merged_prs") == [0, 0, 0, 0]


def test_current_week_excluded(conn):
    covered(conn)
    merged(conn, 1, "2026-12-28T15:00:00Z")
    defect(conn, 1, "2026-12-28T15:00:00Z")
    result = run(conn)
    assert len(result["rows"]) == 4
    assert sum(column(result, "merged_prs")) == 0 and sum(column(result, "incidents")) == 0


def test_local_week_edges_across_dst(conn):
    merged(conn, 1, "2026-11-02T04:30:00Z")  # Sunday 23:30 EST, week of 10-26
    merged(conn, 2, "2026-11-02T05:30:00Z")  # Monday 00:30 EST, week of 11-02
    rows = {r["week"]: r["merged_prs"] for r in run(conn, weeks=12)["rows"]}
    assert (rows["2026-10-26"], rows["2026-11-02"]) == (1, 1)


def test_priorities_env_override(conn):
    assert incident_priorities({}) == ["Highest", "High"]
    assert incident_priorities({"INCIDENT_PRIORITIES": "Highest, Critical"}) == ["Highest", "Critical"]
    assert incident_priorities({"INCIDENT_PRIORITIES": " , "}) == ["Highest", "High"]
    defect(conn, 1, "2026-12-22T15:00:00Z", "Critical")
    result = run(conn, priorities=["Highest", "Critical"])
    assert column(result, "incidents")[-1] == 1
    assert result["notes"] == ["Incidents = MD Defects with priority Highest or Critical, by created week."]


def test_cache_respects_every_argument_and_writes(conn):
    merged(conn, 1, "2026-11-02T04:30:00Z")
    first = run(conn, weeks=12)
    assert run(conn, weeks=4) != first
    assert run(conn, weeks=12, per=100)["per"] == 100
    assert run(conn, weeks=12, priorities=["Low"])["priorities"] == ["Low"]
    assert incidents_weekly(conn, TODAY, ZoneInfo("UTC"), weeks=12) != first
    merged(conn, 2, "2026-12-22T15:00:00Z")
    assert run(conn, weeks=12)["rows"][-1]["merged_prs"] == 1


def test_series_starts_at_the_first_pr_week_and_rates_after_four_full_weeks(conn):
    merged(conn, 0, "2026-11-02T04:30:00Z")  # Sunday 23:30 EST: the partial first week is 10-26
    for n, day in enumerate(["11-03", "11-10", "11-17", "11-24"], start=1):
        merged(conn, n, f"2026-{day}T15:00:00Z")
    defect(conn, 1, "2026-10-20T15:00:00Z")  # before PR data
    defect(conn, 2, "2026-10-27T15:00:00Z")  # in the partial first week
    defect(conn, 3, "2026-11-24T15:00:00Z")
    result = run(conn, weeks=12)
    assert column(result, "week")[0] == "2026-10-26"
    assert len(result["rows"]) == 9
    rates = {row["week"]: row["rate"] for row in result["rows"]}
    assert [rates[w] for w in ("2026-10-26", "2026-11-02", "2026-11-09", "2026-11-16")] == [None] * 4
    assert rates["2026-11-23"] == 1.25  # 1 incident / 4 PRs * 5: nothing from before 11-02
    assert result["notes"][1:] == [
        "Pull request data starts the week of 26 Oct 2026; the rate starts once four full weeks are in."
    ]


def test_no_coverage_note_when_prs_start_in_or_before_the_first_shown_week(conn):
    merged(conn, 1, "2026-12-01T15:00:00Z")  # week of 11-30, the first of weeks=4
    result = run(conn)
    assert len(result["rows"]) == 4 and len(result["notes"]) == 1
    covered(conn)
    assert len(run(conn)["notes"]) == 1


def test_without_merged_bitbucket_prs_every_week_is_returned_without_a_rate(conn):
    merged(conn, 1, "2026-12-22T15:00:00Z", source="github")
    merged(conn, 2, "2026-12-22T15:00:00Z", state="OPEN")
    result = run(conn)
    assert len(result["rows"]) == 4 and column(result, "rate") == [None] * 4
    assert len(result["notes"]) == 1


@pytest.mark.parametrize("kw", [{"weeks": 3}, {"weeks": 157}, {"per": 0}, {"per": 10001}])
def test_out_of_range(conn, kw):
    with pytest.raises(ValueError):
        run(conn, **kw)
