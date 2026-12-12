from pathlib import Path

from delivery_analysis.settings import Settings
from delivery_analysis.sync import service


def settings():
    return Settings(db_path=Path("unused.sqlite"))


def test_a_sync_maps_committers_to_people(conn, add_commit):
    add_commit("zed@corp.example", "Zed Example", "2026-09-01", account="acc-zed")
    _, lines, failed = service.sync_and_reconcile(conn, [], settings(), {})
    assert failed == 0
    assert "People: 1 new, 0 matched; 1 account(s) mapped." in lines
    row = conn.execute(
        "SELECT p.display_name FROM identity i JOIN person p ON p.person_id = i.person_id "
        "WHERE i.source = 'bitbucket' AND i.account_id = 'acc-zed'"
    ).fetchone()
    assert row["display_name"] == "Zed Example"


def test_a_failing_auto_map_is_one_line_and_never_fails_the_sync(conn, monkeypatch):
    def boom(connection):
        raise RuntimeError("bad tok-XYZ")

    monkeypatch.setattr(service, "auto_map_committers", boom)
    results, lines, failed = service.sync_and_reconcile(conn, [], settings(), {"BITBUCKET": "tok-XYZ"})
    assert "Account mapping failed: bad ***" in lines
    assert results == [] and failed == 0


def test_a_source_other_than_bitbucket_skips_auto_map(conn, add_commit):
    add_commit("zed@corp.example", "Zed Example", "2026-09-01", account="acc-zed")
    _, lines, _ = service.sync_and_reconcile(conn, [], settings(), {}, only="jira")
    assert not any(line.startswith("People: ") for line in lines)


def test_a_sync_is_quiet_when_nothing_was_mapped_and_never_touches_teams(conn, add_commit):
    add_commit("eve@corp.example", "Eve Example", "2026-09-01")
    conn.execute("INSERT INTO repo_selection (source, repository_id, workspace, slug, added_at) "
                 "VALUES ('bitbucket', 'r1', 'acme', 'phoenix', '2026-10-01T00:00:00Z')")
    _, first, failed = service.sync_and_reconcile(conn, [], settings(), {})
    assert failed == 0
    assert "People: 1 new, 0 matched; 0 account(s) mapped." in first
    _, second, _ = service.sync_and_reconcile(conn, [], settings(), {})
    assert not any(line.startswith("People: ") for line in second)
    for table in ("team", "team_repo", "team_member"):
        assert conn.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"] == 0
