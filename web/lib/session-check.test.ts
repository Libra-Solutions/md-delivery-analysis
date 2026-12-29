import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { decide, type Me } from "./session-check";
import { QA_ALLOWLIST, qaApiAllowed } from "./qa-allowlist";

const me = (over: Partial<Me>): Me => ({
  login_required: true, signed_in: true, email: "pat@corp.example", is_admin: false, must_change_password: false, ...over,
});

describe("decide", () => {
  it("lets everyone in when login is off, and sends /login home", () => {
    const off = me({ login_required: false, signed_in: false });
    expect(decide(off, "/").kind).toBe("allow");
    expect(decide(off, "/admin/users").kind).toBe("allow");
    expect(decide(off, "/login").kind).toBe("home");
  });

  it("sends signed-out visitors to sign in, except on /login", () => {
    const out = me({ signed_in: false, email: null });
    expect(decide(out, "/").kind).toBe("sign_in");
    expect(decide(out, "/api/teams").kind).toBe("sign_in");
    expect(decide(out, "/denied").kind).toBe("sign_in");
    expect(decide(out, "/login").kind).toBe("allow");
  });

  it("forces a password change before anything else", () => {
    const fresh = me({ must_change_password: true });
    expect(decide(fresh, "/").kind).toBe("change_password");
    expect(decide(fresh, "/account/password").kind).toBe("allow");
  });

  it("keeps non-admins out of user management", () => {
    expect(decide(me({}), "/admin/users").kind).toBe("not_authorised");
    expect(decide(me({}), "/api/admin/users").kind).toBe("not_authorised");
    expect(decide(me({}), "/administrators-guide").kind).toBe("allow");
    expect(decide(me({ is_admin: true }), "/admin/users").kind).toBe("allow");
  });

  it("sends signed-in people away from /login", () => {
    expect(decide(me({}), "/login").kind).toBe("home");
  });

  const qa = me({ role: "viewer_qa" });

  it("sends viewer_qa from / and /login to /qa, and lets /qa through (no loop)", () => {
    expect(decide(qa, "/")).toEqual({ kind: "redirect", to: "/qa" });
    expect(decide(qa, "/login")).toEqual({ kind: "redirect", to: "/qa" });
    expect(decide(qa, "/qa").kind).toBe("allow");
    expect(decide(me({ role: "viewer_all" }), "/").kind).toBe("allow");
    expect(decide(me({ role: "viewer_all" }), "/login").kind).toBe("home");
  });

  it("keeps viewer_qa to the allowlist, pages and api", () => {
    expect(decide(qa, "/people").kind).toBe("not_authorised");
    expect(decide(qa, "/qaz").kind).toBe("not_authorised");
    expect(decide(qa, "/selection").kind).toBe("allow");
    expect(decide(qa, "/denied").kind).toBe("allow");
    expect(decide(qa, "/api/people").kind).toBe("not_authorised");
    expect(decide(qa, "/api/repos/x").kind).toBe("allow");
    expect(decide(qa, "/api/qaz").kind).toBe("not_authorised");
    expect(decide(qa, "/api/teams", "GET").kind).toBe("allow");
    expect(decide(qa, "/api/teams", "POST").kind).toBe("not_authorised");
    expect(decide(qa, "/api/settings", "PUT").kind).toBe("not_authorised");
    expect(decide(qa, "/api/settings").kind).toBe("allow");
    expect(decide(qa, "/api/sources", "POST").kind).toBe("allow");
  });

  it("keeps the password change first and the admin area closed to viewers", () => {
    expect(decide(me({ role: "viewer_qa", must_change_password: true }), "/qa").kind).toBe("change_password");
    expect(decide(me({ role: "viewer_qa", must_change_password: true }), "/account/password").kind).toBe("allow");
    expect(decide(me({ role: "viewer_all" }), "/admin/users").kind).toBe("not_authorised");
    expect(decide(me({ role: "viewer_all" }), "/people").kind).toBe("allow");
    expect(decide(me({ role: "admin" }), "/admin/users").kind).toBe("allow");
    expect(decide(qa, "/admin/users").kind).toBe("not_authorised");
  });

  it("treats a missing role from an old API by is_admin", () => {
    expect(decide(me({ role: undefined }), "/people").kind).toBe("allow");
    expect(decide(me({ role: undefined }), "/admin/users").kind).toBe("not_authorised");
    expect(decide(me({ role: undefined, is_admin: true }), "/admin/users").kind).toBe("allow");
  });

  const delivery = me({ role: "viewer_delivery" });

  it("sends viewer_delivery from / and /login to /delivery, and lets /delivery and /qa through", () => {
    expect(decide(delivery, "/")).toEqual({ kind: "redirect", to: "/delivery" });
    expect(decide(delivery, "/login")).toEqual({ kind: "redirect", to: "/delivery" });
    expect(decide(delivery, "/delivery").kind).toBe("allow");
    expect(decide(delivery, "/qa").kind).toBe("allow");
  });

  it("keeps viewer_delivery to the delivery allowlist, pages and api", () => {
    expect(decide(delivery, "/teams").kind).toBe("not_authorised");
    expect(decide(delivery, "/admin/users").kind).toBe("not_authorised");
    expect(decide(delivery, "/api/delivery/incidents").kind).toBe("allow");
    expect(decide(delivery, "/api/qa/x").kind).toBe("allow");
    expect(decide(delivery, "/api/people").kind).toBe("not_authorised");
    expect(decide(delivery, "/api/teams", "POST").kind).toBe("not_authorised");
  });

  it("makes viewer_delivery change the password first", () => {
    const fresh = me({ role: "viewer_delivery", must_change_password: true });
    expect(decide(fresh, "/").kind).toBe("change_password");
    expect(decide(fresh, "/delivery").kind).toBe("change_password");
    expect(decide(fresh, "/account/password").kind).toBe("allow");
  });

  it("does not open /delivery or its api to viewer_qa", () => {
    expect(decide(qa, "/delivery").kind).toBe("not_authorised");
    expect(decide(qa, "/api/delivery/incidents").kind).toBe("not_authorised");
  });

  it("allowlist matches the shared JSON file", () => {
    const path = resolve(__dirname, "../../delivery_analysis/app/qa_allowlist.json");
    expect(existsSync(path)).toBe(true);
    const file = JSON.parse(readFileSync(path, "utf8"));
    expect(QA_ALLOWLIST).toEqual(file);
    expect(qaApiAllowed("get", "/api/teams")).toBe(true);
    expect(qaApiAllowed("HEAD", "/api/teams")).toBe(true);
    expect(qaApiAllowed("get", "/api/teams/x")).toBe(false);
    expect(qaApiAllowed("get", "/api/teams/")).toBe(false);
    expect(qaApiAllowed("get", "/api/settings/x")).toBe(false);
  });
});
