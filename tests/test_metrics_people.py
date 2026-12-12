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


def _second_ann(conn):
    """A second "Ann Example" from another email domain, on another team and in the cohort, with overlapping
    token and credit rows."""
    conn.execute("INSERT INTO person (person_id, display_name, excluded, manual) VALUES ('p-ann2', ' ann  example', 0, 0)")
    conn.execute("INSERT INTO identity (source, account_id, person_id, manual) VALUES ('email', 'ann@other.example', 'p-ann2', 0)")
    conn.execute("INSERT INTO team (team_id, name, window_days, created_at) VALUES ('t2', 'Two', 90, '2026-10-01')")
    for team in ("t1", "t2"):
        conn.execute("INSERT INTO team_member (team_id, person_id, status, first_seen, last_commit, pinned, manual) "
                     "VALUES (?, 'p-ann2', 'active', '2026-10-01', NULL, 0, 1)", (team,))
    conn.execute("INSERT INTO comparison_member (team_id, person_id) VALUES ('t2', 'p-ann2')")
    conn.execute("INSERT INTO cohort_member (person_id, level, day0) VALUES ('p-ann2', 'Mid', '2026-08-01')")
    for pid, cost, tokens in (("p-ann", 1.5, 100), ("p-ann2", 2.0, 50)):
        conn.execute("INSERT INTO token_usage (person_id, day, model, purpose, cost_usd, total_tokens, source, "
                     "purpose_method, purpose_confidence) VALUES (?, '2026-09-01', 'm', 'ask', ?, ?, 'api', 'rule', 'high')",
                     (pid, cost, tokens))
        conn.execute("INSERT INTO ticket_credit (work_item_source, work_item_id, person_id, share, evidence, method) "
                     "VALUES ('jira', 'MD-1', ?, 0.25, 1, 'pr')", (pid,))
    conn.execute("INSERT INTO possible_duplicate (person_a, person_b, reason, status) VALUES ('p-ann', 'p-ann2', 'name', 'open')")
    conn.commit()


def test_duplicate_people_groups_visible_people_by_normalised_name(conn):
    seed(conn)
    _second_ann(conn)
    groups = pp.duplicate_people(conn)
    assert [[p["person_id"] for p in g["people"]] for g in groups] == [["p-ann", "p-ann2"]]
    ann2 = groups[0]["people"][1]
    assert ann2["emails"] == ["ann@other.example"] and ann2["teams"] == ["Core", "Two"] and ann2["cohort"] is True


def test_merge_people_moves_everything_onto_the_kept_person_and_removes_the_other(conn):
    seed(conn)
    _second_ann(conn)
    pp.merge_people(conn, "p-ann", ["p-ann2"])
    one = lambda sql: conn.execute(sql).fetchall()  # noqa: E731
    assert one("SELECT 1 FROM person WHERE person_id = 'p-ann2'") == []
    ids = {(r["account_id"], r["manual"]) for r in one("SELECT account_id, manual FROM identity WHERE person_id = 'p-ann'")}
    assert ("ann@other.example", 1) in ids and ("ann@corp.example", 1) in ids  # pinned so a sync never splits them
    assert sorted(r["team_id"] for r in one("SELECT team_id FROM team_member WHERE person_id = 'p-ann'")) == ["t1", "t2"]
    assert one("SELECT team_id FROM comparison_member WHERE person_id = 'p-ann'")[0]["team_id"] == "t2"
    assert one("SELECT level FROM cohort_member WHERE person_id = 'p-ann'")[0]["level"] == "Mid"
    usage = one("SELECT cost_usd, total_tokens FROM token_usage WHERE person_id = 'p-ann'")
    assert [(u["cost_usd"], u["total_tokens"]) for u in usage] == [(3.5, 150)]
    assert one("SELECT share FROM ticket_credit WHERE person_id = 'p-ann'")[0]["share"] == 0.5
    assert one("SELECT 1 FROM possible_duplicate") == []
    for table, col in (("identity", "person_id"), ("team_member", "person_id"), ("token_usage", "person_id"),
                       ("ticket_credit", "person_id"), ("cohort_member", "person_id"), ("comparison_member", "person_id")):
        assert one(f"SELECT 1 FROM {table} WHERE {col} = 'p-ann2'") == []
    assert pp.duplicate_people(conn) == []


def test_merge_people_rejects_unknown_or_self_merges(conn):
    seed(conn)
    with pytest.raises(LookupError):
        pp.merge_people(conn, "nope", ["p-bob"])
    with pytest.raises(LookupError):
        pp.merge_people(conn, "p-ann", ["nope"])
    with pytest.raises(ValueError):
        pp.merge_people(conn, "p-ann", ["p-ann"])


def test_merges_are_listed_and_an_unmerge_restores_the_person_and_their_places(conn):
    seed(conn)
    _second_ann(conn)
    before_ann_teams = {r["team_id"] for r in conn.execute("SELECT team_id FROM team_member WHERE person_id = 'p-ann'")}
    pp.merge_people(conn, "p-ann", ["p-ann2"], now="2026-12-12T10:00:00Z")
    merges = pp.list_merges(conn)
    assert len(merges) == 1
    m = merges[0]
    assert (m["kept_id"], m["kept_name"], m["merged_id"], m["merged_name"]) == ("p-ann", "Ann Example", "p-ann2", " ann  example")
    assert m["merged_at"] == "2026-12-12T10:00:00Z" and m["accounts"] == ["email:ann@other.example"]

    pp.unmerge(conn, m["merge_id"])
    one = lambda sql: conn.execute(sql).fetchall()  # noqa: E731
    assert one("SELECT display_name FROM person WHERE person_id = 'p-ann2'")[0]["display_name"] == " ann  example"
    assert one("SELECT person_id FROM identity WHERE account_id = 'ann@other.example'")[0]["person_id"] == "p-ann2"
    assert one("SELECT person_id FROM identity WHERE account_id = 'ann@corp.example'")[0]["person_id"] == "p-ann"
    # Ann keeps only her own teams; Ann 2 gets both of hers back, and the cohort and comparison places return.
    assert {r["team_id"] for r in one("SELECT team_id FROM team_member WHERE person_id = 'p-ann'")} == before_ann_teams
    assert {r["team_id"] for r in one("SELECT team_id FROM team_member WHERE person_id = 'p-ann2'")} == {"t1", "t2"}
    assert one("SELECT person_id FROM cohort_member")[0]["person_id"] == "p-ann2"
    assert one("SELECT person_id FROM comparison_member WHERE team_id = 't2'")[0]["person_id"] == "p-ann2"
    assert pp.list_merges(conn) == []
    with pytest.raises(LookupError):
        pp.unmerge(conn, m["merge_id"])


def test_an_unmerge_waits_until_a_later_merge_of_the_kept_person_is_undone(conn):
    seed(conn)
    _second_ann(conn)
    pp.merge_people(conn, "p-ann", ["p-ann2"], now="2026-12-12T10:00:00Z")
    pp.merge_people(conn, "p-bob", ["p-ann"], now="2026-12-12T11:00:00Z")
    first = [m for m in pp.list_merges(conn) if m["merged_id"] == "p-ann2"][0]
    with pytest.raises(ValueError):
        pp.unmerge(conn, first["merge_id"])
