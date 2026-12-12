from delivery_analysis.metrics.people import map_identity, unmapped_accounts
from delivery_analysis.teams.reconcile import auto_map_committers

NOW = "2026-10-15T00:00:00Z"


def person_of(conn, source, account):
    row = conn.execute(
        "SELECT p.person_id, p.display_name, p.excluded FROM identity i JOIN person p ON p.person_id = i.person_id "
        "WHERE i.source = ? AND i.account_id = ?",
        (source, account),
    ).fetchone()
    return dict(row) if row else None


def snapshot(conn):
    return [
        [tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY 1, 2")]
        for table in ("person", "identity", "team_member")
    ]


def test_a_committer_with_an_account_becomes_one_person_with_account_and_email(conn, add_commit, make_id):
    add_commit("zed@corp.example", "Zed Example", "2026-09-01", account="acc-zed")
    add_commit("zed@corp.example", "Zed Example", "2026-09-02", account="acc-zed")

    result = auto_map_committers(conn, make_id=make_id)

    assert (result.created, result.linked, result.emails, result.accounts) == (1, 0, 1, 1)
    account = person_of(conn, "bitbucket", "acc-zed")
    assert account["display_name"] == "Zed Example"
    assert person_of(conn, "email", "zed@corp.example")["person_id"] == account["person_id"]
    assert unmapped_accounts(conn) == []


def test_an_account_joins_the_person_who_already_owns_its_email(conn, add_commit, make_id):
    add_commit("ann@corp.example", "Ann Example", "2026-09-01")
    ann = map_identity(conn, "email", "ann@corp.example", new_name="Ann", now=NOW)
    add_commit("ann@corp.example", "Ann Example", "2026-09-02", account="acc-ann")

    result = auto_map_committers(conn, make_id=make_id)

    assert (result.created, result.linked, result.emails, result.accounts) == (0, 1, 0, 1)
    assert person_of(conn, "bitbucket", "acc-ann")["person_id"] == ann
    assert conn.execute("SELECT COUNT(*) AS n FROM person").fetchone()["n"] == 1


def test_accounts_without_commits_stay_unmapped(conn, add_commit, make_id):
    conn.execute(
        "INSERT INTO change_request (source, source_id, repository_id, number, author_account, fetched_at) "
        "VALUES ('bitbucket', 'pr1', 'r1', 1, 'acc-reviewer', ?)",
        (NOW,),
    )
    result = auto_map_committers(conn, make_id=make_id)
    assert not result.changed
    assert [row["account"] for row in unmapped_accounts(conn)] == ["acc-reviewer"]


def test_a_bot_committer_is_mapped_but_excluded(conn, add_commit, make_id):
    add_commit("build-bot@corp.example", "Build Bot", "2026-09-01", account="acc-bot")
    auto_map_committers(conn, make_id=make_id)
    assert person_of(conn, "bitbucket", "acc-bot")["excluded"] == 1


def test_running_twice_changes_nothing_and_adds_nobody_to_teams(conn, add_commit, make_id):
    add_commit("zed@corp.example", "Zed Example", "2026-09-01", account="acc-zed")
    auto_map_committers(conn, make_id=make_id)
    before = snapshot(conn)

    second = auto_map_committers(conn, make_id=make_id)

    assert not second.changed
    assert snapshot(conn) == before
    assert before[2] == []


def test_an_email_only_committer_becomes_a_person(conn, add_commit, make_id):
    add_commit("eve@corp.example", "Eve Example", "2026-09-01")
    add_commit("eve@corp.example", "Eve Example", "2026-09-02")

    result = auto_map_committers(conn, make_id=make_id)

    assert (result.created, result.linked, result.emails, result.accounts) == (1, 0, 1, 0)
    eve = person_of(conn, "email", "eve@corp.example")
    assert eve["display_name"] == "Eve Example" and eve["excluded"] == 0
    assert result.summary() == "People: 1 new, 0 matched; 0 account(s) mapped."
    assert conn.execute("SELECT COUNT(*) AS n FROM team_member").fetchone()["n"] == 0
    assert not auto_map_committers(conn, make_id=make_id).changed


def test_a_new_email_joins_the_person_who_owns_its_account(conn, add_commit, make_id):
    add_commit("ann@corp.example", "Ann Example", "2026-09-01", account="acc-ann")
    auto_map_committers(conn, make_id=make_id)
    add_commit("ann@home.example", "Ann Example", "2026-09-02", account="acc-ann")

    result = auto_map_committers(conn, make_id=make_id)

    assert (result.created, result.linked, result.emails, result.accounts) == (0, 1, 1, 0)
    assert person_of(conn, "email", "ann@home.example")["person_id"] == person_of(conn, "bitbucket", "acc-ann")["person_id"]
    assert conn.execute("SELECT COUNT(*) AS n FROM person").fetchone()["n"] == 1


def test_a_manual_email_mapping_never_moves(conn, add_commit, make_id):
    add_commit("ann@corp.example", "Ann Example", "2026-09-01")
    ann = map_identity(conn, "email", "ann@corp.example", new_name="Ann", now=NOW)
    add_commit("ann@corp.example", "Ann Example", "2026-09-02", account="acc-other")

    auto_map_committers(conn, make_id=make_id)

    assert person_of(conn, "email", "ann@corp.example")["person_id"] == ann
    assert person_of(conn, "bitbucket", "acc-other")["person_id"] == ann
