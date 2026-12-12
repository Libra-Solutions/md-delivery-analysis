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
