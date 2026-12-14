import { describe, expect, it } from "vitest";
import { decide, type Me } from "./session-check";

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
});
