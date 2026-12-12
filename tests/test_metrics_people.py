import pytest

from metrics_seed import NOW, OTHER, REPO, put, seed
from delivery_analysis.metrics import people as pp


def test_team_scope_has_the_repositories_and_active_members(conn):
    seed(conn)
    scope = pp.team_scope(conn, "t1")
    assert scope.repos == (REPO,)
    assert scope.members == {"p-ann": "active", "p-bob": "active"}
    assert pp.team_scope(conn, "t1", include_inactive=True).members == {
        "p-ann": "active", "p-bob": "active", "p-cy": "inactive"
    }
    assert pp.team_scope(conn, None) == pp.Scope()
    with pytest.raises(LookupError):
        pp.team_scope(conn, "nope")


def test_repo_filter_covers_all_none_and_some():
    assert pp.Scope().repo_filter("c.repository_id") == ("1=1", [])
    assert pp.Scope(repos=()).repo_filter("c.repository_id") == ("0=1", [])
    assert pp.Scope(repos=(REPO, OTHER)).repo_filter("x") == ("x IN (?, ?)", [REPO, OTHER])


def test_actor_keys_and_resolution_fall_back_from_account_to_email(conn):
    seed(conn)
    people = pp.People(conn)
    assert pp.actor_key(("bitbucket", "acc-x"), ("email", "ann@corp.example")) == "bitbucket:acc-x|email:ann@corp.example"
    assert pp.actor_key(("bitbucket", None)) is None
    assert people.resolve("bitbucket:acc-x|email:ann@corp.example") == "p-ann"
    assert people.resolve("bitbucket:acc-zed") is None
    assert people.name("p-bob") == "Bob Builder"
    assert people.is_excluded("p-dee") and not people.is_excluded("p-ann")


def test_unmapped_accounts_include_reviewers_and_count_their_activity(conn):
    seed(conn)
    assert pp.unmapped_accounts(conn) == [
        {"source": "bitbucket", "account": "acc-zed", "activity": 2, "name_hint": None}
    ]


def test_a_bitbucket_hint_comes_from_the_commit_email_and_ignores_raw_payloads(conn):
    from metrics_seed import commit

    seed(conn)
    assert pp.unmapped_accounts(conn)[0]["name_hint"] is None  # no commit, so no email to derive from
    conn.execute(
        "INSERT INTO raw_payload (source, source_id, kind, json, fetched_at) VALUES (?, ?, ?, ?, ?)",
        ("bitbucket", f"{REPO}#2", "pr_activity",
         '[{"comment": {"user": {"account_id": "acc-zed", "display_name": "Zed Reviewer"}}}]', NOW),
    )
    assert pp.unmapped_accounts(conn)[0]["name_hint"] is None
    commit(conn, "z1", "acc-zed", "zed.committer42@corp.example", "2026-09-07T12:00:00Z")
    assert pp.unmapped_accounts(conn)[0]["name_hint"] == "Zed Committer"


def test_a_name_comes_from_the_email_local_part():
    assert pp.name_from_email("new.person@corp.example") == "New Person"
    assert pp.name_from_email("jsmith42@x.io") == "Jsmith"
    assert pp.name_from_email("a_b-c+d@x.io") == "A B C D"
    assert pp.name_from_email("12345@x.io") is None
    assert pp.name_from_email("") is None and pp.name_from_email(None) is None


def test_map_identity_to_a_new_person_and_into_the_team(conn):
    seed(conn)
    person_id = pp.map_identity(conn, "bitbucket", "acc-zed", new_name="Zed Reviewer", team_id="t1", now=NOW)
    assert pp.People(conn).resolve("bitbucket:acc-zed") == person_id
    member = conn.execute(
        "SELECT status, manual FROM team_member WHERE team_id = 't1' AND person_id = ?", (person_id,)
    ).fetchone()
    assert (member["status"], member["manual"]) == ("active", 1)
    assert pp.unmapped_accounts(conn) == []


def test_map_identity_to_an_existing_person_and_the_errors(conn):
    seed(conn)
    assert pp.map_identity(conn, "bitbucket", "acc-zed", person_id="p-bob", now=NOW) == "p-bob"
    with pytest.raises(LookupError):
        pp.map_identity(conn, "bitbucket", "acc-q", person_id="nobody", now=NOW)
    with pytest.raises(ValueError):
        pp.map_identity(conn, "bitbucket", "acc-q", now=NOW)
    with pytest.raises(ValueError):
        pp.map_identity(conn, "bitbucket", " ", new_name="X", now=NOW)


def test_set_member_status_is_manual_and_validated(conn):
    seed(conn)
    pp.set_member_status(conn, "t1", "p-ann", "excluded", NOW)
    row = conn.execute("SELECT status, manual FROM team_member WHERE person_id = 'p-ann'").fetchone()
    assert (row["status"], row["manual"]) == ("excluded", 1)
    with pytest.raises(ValueError):
        pp.set_member_status(conn, "t1", "p-ann", "inactive", NOW)
    with pytest.raises(LookupError):
        pp.set_member_status(conn, "t1", "nobody", "active", NOW)


def test_remove_member_deletes_the_roster_and_comparison_rows(conn):
    seed(conn)
    conn.execute("INSERT INTO comparison_member (team_id, person_id) VALUES ('t1', 'p-ann')")
    conn.execute("INSERT INTO comparison_member (team_id, person_id) VALUES ('t1', 'p-bob')")
    pp.remove_member(conn, "t1", "p-ann")
    assert conn.execute("SELECT 1 FROM team_member WHERE person_id = 'p-ann'").fetchone() is None
    assert [r["person_id"] for r in conn.execute("SELECT person_id FROM comparison_member")] == ["p-bob"]
    assert conn.execute("SELECT 1 FROM team_member WHERE person_id = 'p-bob'").fetchone() is not None
    assert conn.execute("SELECT 1 FROM person WHERE person_id = 'p-ann'").fetchone() is not None
    with pytest.raises(LookupError):
        pp.remove_member(conn, "t1", "p-ann")
    with pytest.raises(LookupError):
        pp.remove_member(conn, "nope", "p-bob")


def _email_only_commits(conn, email, count=2):
    from metrics_seed import commit

    for n in range(count):
        commit(conn, f"e{n}", None, email, f"2026-09-0{n + 6}T12:00:00Z")


def _email_rows(conn):
    return [row for row in pp.unmapped_accounts(conn) if row["source"] == "email"]


def test_an_email_only_commit_author_is_unmapped_with_its_activity(conn):
    seed(conn)
    _email_only_commits(conn, "New.Person@Corp.Example")
    assert _email_rows(conn) == [
        {"source": "email", "account": "new.person@corp.example", "activity": 2, "name_hint": "New Person"}
    ]


def test_an_email_only_author_with_a_person_is_not_unmapped(conn):
    seed(conn)  # c2 has no account but ann@corp.example is mapped
    assert _email_rows(conn) == []


def test_an_email_hint_comes_from_the_email_not_a_commit_raw_payload(conn):
    seed(conn)
    _email_only_commits(conn, "New.Person@Corp.Example")
    conn.execute(
        "INSERT INTO raw_payload (source, source_id, kind, json, fetched_at) VALUES (?, ?, ?, ?, ?)",
        ("bitbucket", f"{REPO}:e0", "commit", '{"author": {"raw": "Newt Person <New.Person@Corp.Example>"}}', NOW),
    )
    assert _email_rows(conn)[0]["name_hint"] == "New Person"


def test_mapping_an_email_stores_lower_case_and_the_commits_metric_resolves_it(conn):
    from metrics_seed import SEPT, TODAY, TZ
    from delivery_analysis.metrics.catalog import BY_NAME
    from delivery_analysis.metrics.registry import run_metric
    from delivery_analysis.metrics.window import make_window

    seed(conn)
    _email_only_commits(conn, "Ann.New@Corp.Example", count=1)
    pp.map_identity(conn, "email", " Ann.New@Corp.Example ", person_id="p-ann", now=NOW)
    stored = conn.execute("SELECT account_id FROM identity WHERE source = 'email' AND account_id LIKE 'ann.new%'")
    assert [row["account_id"] for row in stored] == ["ann.new@corp.example"]
    result = run_metric(conn, BY_NAME["commits"], pp.team_scope(conn, "t1"), make_window(SEPT, TZ, TODAY))
    assert [(r["name"], r["value"]) for r in result["rows"]][0] == ("Ann Example", 3.0)
    assert _email_rows(conn) == []


def test_an_unmapped_claude_actor_carries_its_cost(conn):
    seed(conn)
    for day, cost in (("2026-09-01", 1.25), ("2026-09-02", 2.0)):
        conn.execute(
            "INSERT INTO claude_usage_day (source, day, actor_type, actor, model, cost_usd, input_tokens, "
            "output_tokens, cache_read_tokens, cache_creation_tokens, fetched_at) "
            "VALUES ('claude_code_analytics', ?, 'email', 'ghost@corp.example', 'm', ?, 1, 0, 0, 0, ?)",
            (day, cost, NOW))
    ghost = next(r for r in pp.unmapped_accounts(conn) if r["account"] == "ghost@corp.example")
    assert ghost["cost_usd"] == 3.25 and ghost["activity"] == 2
    assert "cost_usd" not in next(r for r in pp.unmapped_accounts(conn) if r["account"] == "acc-zed")
