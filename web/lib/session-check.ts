// Asks FastAPI who the caller is, from their session cookie. Used by proxy.ts (every page and /api call) and by the
// /api route handler before it serves a cached read. FastAPI checks every call again; this keeps pages and the
// Node read cache (which FastAPI never sees per person) behind the same sign-in.

export type Me = {
  login_required: boolean;
  signed_in: boolean;
  email: string | null;
  is_admin: boolean;
  must_change_password: boolean;
};

const origin = () => process.env.API_ORIGIN ?? "http://127.0.0.1:8001";

export async function whoIs(cookie: string | null): Promise<Me> {
  const res = await fetch(origin() + "/api/auth/me", {
    headers: cookie ? { cookie } : {},
    cache: "no-store",
  });
  if (!res.ok) throw new Error(`/api/auth/me failed: ${res.status}`);
  return (await res.json()) as Me;
}

export type Verdict =
  | { kind: "allow" }
  | { kind: "sign_in" }
  | { kind: "change_password" }
  | { kind: "not_authorised" }
  | { kind: "home" };

/** What to do with a request for `pathname` from `me`. */
export function decide(me: Me, pathname: string): Verdict {
  if (!me.login_required) return pathname === "/login" ? { kind: "home" } : { kind: "allow" };
  if (!me.signed_in) return pathname === "/login" ? { kind: "allow" } : { kind: "sign_in" };
  if (pathname === "/login") return { kind: "home" };
  if (me.must_change_password && pathname !== "/account/password") return { kind: "change_password" };
  if ((pathname === "/admin" || pathname.startsWith("/admin/") || pathname.startsWith("/api/admin/")) && !me.is_admin) {
    return { kind: "not_authorised" };
  }
  return { kind: "allow" };
}
