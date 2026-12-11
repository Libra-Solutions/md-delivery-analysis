from delivery_analysis.teams.auto import discover_selected_teams
from delivery_analysis.teams.reconcile import create_team

NOW = "2026-10-15T00:00:00Z"


def select(conn, repository_id, workspace, slug):
    conn.execute(
        "INSERT INTO repo_selection (source, repository_id, workspace, slug, added_at) VALUES ('bitbucket', ?, ?, ?, ?)",
        (repository_id, workspace, slug, NOW),
    )


def teams(conn):
    return {
        row["name"]: row["repository_id"]
        for row in conn.execute(
            "SELECT t.name AS name, r.repository_id AS repository_id FROM team t "
            "JOIN team_repo r ON r.team_id = t.team_id"
        )
    }


def test_each_selected_repo_with_commits_gets_a_team_once(conn, add_commit, make_id):
    select(conn, "{r1}", "acme", "phoenix")
    select(conn, "{r2}", "acme", "quiet")  # no commits yet: wait for a later sync
    add_commit("ann@corp.example", "Ann Example", "2026-10-01", repo="{r1}")
    assert discover_selected_teams(conn, NOW, 90, make_id) == ["New team phoenix discovered from acme/phoenix"]
    assert teams(conn) == {"phoenix": "{r1}"}
    assert discover_selected_teams(conn, NOW, 90, make_id) == []


def test_a_repo_already_in_a_team_is_left_alone_and_taken_names_fall_back(conn, add_commit, make_id):
    select(conn, "{r1}", "acme", "phoenix")
    select(conn, "{r2}", "other", "phoenix")
    select(conn, "{r3}", "acme", "web")
    for repo in ("{r1}", "{r2}", "{r3}"):
        add_commit("ann@corp.example", "Ann Example", "2026-10-01", repo=repo)
    create_team(conn, "Mine", [("bitbucket", "{r1}")], now=NOW, make_id=make_id)
    create_team(conn, "web", [("fake", "x")], now=NOW, make_id=make_id)
    create_team(conn, "acme/web", [("fake", "y")], now=NOW, make_id=make_id)
    lines = discover_selected_teams(conn, NOW, 30, make_id)
    assert lines == [
        "No team created for acme/web: the names web and acme/web are taken",
        "New team phoenix discovered from other/phoenix",
    ]
    assert teams(conn)["phoenix"] == "{r2}"
    assert teams(conn)["Mine"] == "{r1}"
    assert conn.execute("SELECT window_days FROM team WHERE name = 'phoenix'").fetchone()["window_days"] == 30


def test_the_sync_discovers_then_fills_the_team_and_a_second_sync_changes_nothing(conn, add_commit, caplog):
    import logging
    from datetime import datetime, timedelta, timezone
    from pathlib import Path

    from delivery_analysis.settings import Settings
    from delivery_analysis.sync import service

    recent = (datetime.now(timezone.utc) - timedelta(days=3)).strftime("%Y-%m-%d")
    select(conn, "{r1}", "acme", "phoenix")
    add_commit("ann@corp.example", "Ann Example", recent, repo="{r1}", account="{acc-ann}")
    settings = Settings(db_path=Path("unused.sqlite"))
    with caplog.at_level(logging.INFO, logger="delivery_analysis.sync.service"):
        _, lines, failed = service.sync_and_reconcile(conn, [], settings, {})
    assert failed == 0
    assert "New team phoenix discovered from acme/phoenix" in lines
    assert any(line.startswith("Team phoenix: 1 added") for line in lines)
    assert "team discovery: New team phoenix" in caplog.text
    identities = {(r["source"], r["account_id"]) for r in conn.execute("SELECT source, account_id FROM identity")}
    assert identities == {("email", "ann@corp.example"), ("bitbucket", "{acc-ann}")}

    _, again, _ = service.sync_and_reconcile(conn, [], settings, {})
    assert not any("discovered" in line for line in again)
    assert conn.execute("SELECT COUNT(*) AS n FROM team").fetchone()["n"] == 1
    _, other, _ = service.sync_and_reconcile(conn, [], settings, {}, only="jira")
    assert not any("discovered" in line for line in other)
