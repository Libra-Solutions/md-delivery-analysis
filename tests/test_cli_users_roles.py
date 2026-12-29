import pytest

from delivery_analysis.cli.main import main
from delivery_analysis.store import app_users


@pytest.fixture
def run(tmp_path):
    env = {"GITHUB_ANALYSIS_RESULTS": str(tmp_path)}

    def go(*argv):
        return main(["users", *argv], env_path=tmp_path / ".env", environ=env)

    return go


def _users(run, capsys):
    capsys.readouterr()
    assert run("list") == 0
    return capsys.readouterr().out


def test_add_role_qa(run, capsys):
    assert run("add", "qa@corp.example", "--role", "viewer_qa") == 0
    out = capsys.readouterr().out
    assert "One-time password" in out
    assert "qa@corp.example  (viewer_qa, must change password)" in _users(run, capsys)


def test_default_role_is_viewer_all(run, capsys):
    assert run("add", "v@corp.example") == 0
    assert "v@corp.example  (viewer_all, must change password)" in _users(run, capsys)


def test_admin_flag_still_works(run, capsys):
    assert run("add", "boss@corp.example", "--admin") == 0
    assert "as administrator" in capsys.readouterr().out
    assert "boss@corp.example  (admin, must change password)" in _users(run, capsys)


def test_admin_and_role_admin_agree(run, capsys):
    assert run("add", "boss@corp.example", "--admin", "--role", "admin") == 0


def test_admin_and_role_conflict(run, capsys):
    assert run("add", "x@corp.example", "--admin", "--role", "viewer_qa") == 2
    out = capsys.readouterr().out
    assert "conflicts" in out and "One-time password" not in out
    assert "Nobody is allowed yet" in _users(run, capsys)


def test_role_choices_are_exactly_the_roles(run, capsys):
    with pytest.raises(SystemExit):
        run("add", "x@corp.example", "--role", "root")
    assert app_users.ROLES == ("admin", "viewer_all", "viewer_qa", "viewer_delivery")


def test_cli_add_delivery(run, capsys):
    assert run("add", "d@corp.example", "--role", "viewer_delivery") == 0
    assert "as viewer_delivery" in capsys.readouterr().out
    assert "d@corp.example  (viewer_delivery, must change password)" in _users(run, capsys)
