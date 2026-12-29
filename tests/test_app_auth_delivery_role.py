import json
from pathlib import Path

from delivery_analysis.app import auth
from tests.test_app_auth_roles import _admin, _as, _refused, app  # noqa: F401  (app is a fixture)


def test_delivery_role_routes(app):
    c = _as(app, "d@corp.example", "viewer_delivery")
    for path in ("/api/delivery/incidents", "/api/qa", "/api/teams", "/api/auth/me"):
        assert c.get(path).status_code != 403, path
    for path in ("/api/people", "/api/admin/users", "/api/deliveryz"):
        r = c.get(path)
        assert _refused(r), path
    assert c.get("/api/people").json()["detail"] == "You are not authorised to view this."
    assert _refused(c.post("/api/teams", json={"name": "x"}))
    assert _refused(c.post("/api/admin/users", json={"email": "n@corp.example", "role": "admin"}))


def test_delivery_path_traversal(app):
    c = _as(app, "d@corp.example", "viewer_delivery")
    # Percent-encoded, so the client does not collapse the dot segments before the server sees them.
    assert _refused(c.get("/api/delivery/%2E%2E/people"))
    for path in ("/api/delivery/../people", "/api/delivery/../admin/users", "//api/delivery",
                 "/api/delivery//incidents", "/api/delivery\\..\\people", "/api/DELIVERY/incidents"):
        assert not auth.delivery_api_allowed("GET", path), path


def test_delivery_api_allowed_examples():
    assert auth.delivery_api_allowed("GET", "/api/delivery/incidents")
    assert auth.delivery_api_allowed("GET", "/api/qa")
    assert not auth.delivery_api_allowed("GET", "/api/people")
    assert auth.delivery_api_allowed("head", "/api/settings")
    assert not auth.delivery_api_allowed("PUT", "/api/settings")


def test_viewer_qa_cannot_reach_delivery(app):
    c = _as(app, "q@corp.example", "viewer_qa")
    assert _refused(c.get("/api/delivery/incidents"))
    assert not auth.qa_api_allowed("GET", "/api/delivery/incidents")


def test_admin_sets_delivery_role(app):
    a = _admin(app)
    q = _as(app, "q@corp.example", "viewer_qa")
    r = a.put("/api/admin/users/q@corp.example/role", json={"role": "viewer_delivery"})
    assert r.status_code == 200
    assert q.get("/api/auth/me").json()["role"] == "viewer_delivery"
    assert q.get("/api/delivery/incidents").status_code != 403
    assert _refused(q.get("/api/people"))
    r = a.post("/api/admin/users", json={"email": "n@corp.example", "role": "viewer_delivery"})
    assert r.status_code == 200


def test_every_get_route_for_delivery(app):
    c = _as(app, "d@corp.example", "viewer_delivery")
    paths = [r.path for r in app.routes if getattr(r, "path", "").startswith("/api/")
             and "GET" in getattr(r, "methods", set())]
    assert paths
    for path in paths:
        concrete = path.replace("{", "x").replace("}", "x")
        allowed = auth.delivery_api_allowed("GET", concrete) and not concrete.startswith("/api/admin/")
        assert _refused(c.get(concrete)) == (not allowed), path


def test_allowlist_is_qa_plus_delivery():
    folder = Path(auth.__file__).parent
    qa = json.loads((folder / "qa_allowlist.json").read_text(encoding="utf-8"))
    on_disk = json.loads((folder / "delivery_allowlist.json").read_text(encoding="utf-8"))
    assert on_disk == {
        **qa, "pages": qa["pages"] + ["/delivery"], "api_prefixes": qa["api_prefixes"] + ["/api/delivery"],
    }
    assert auth.DELIVERY_ALLOWLIST == on_disk
