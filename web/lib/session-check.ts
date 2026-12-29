import { deliveryApiAllowed, deliveryPageAllowed } from "./delivery-allowlist";
import { qaApiAllowed, qaPageAllowed } from "./qa-allowlist";

// Asks FastAPI who the caller is, from their session cookie. Used by proxy.ts (every page and /api call) and by the
// /api route handler before it serves a cached read. FastAPI checks every call again; this keeps pages and the
// Node read cache (which FastAPI never sees per person) behind the same sign-in.

export type Role = "admin" | "viewer_all" | "viewer_qa" | "viewer_delivery";

export type Me = {
  login_required: boolean;
  signed_in: boolean;
  email: string | null;
  is_admin: boolean;
  /** Absent on an old API: then is_admin decides (admin or viewer_all). */
  role?: Role | null;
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
  | { kind: "home" }
  | { kind: "redirect"; to: string };

/** Roles held to an allowlist, each with the page it lands on. */
const LIMITED: Partial<Record<Role, {
  home: string;
  page: (pathname: string) => boolean;
  api: (method: string, pathname: string) => boolean;
}>> = {
  viewer_qa: { home: "/qa", page: qaPageAllowed, api: qaApiAllowed },
  viewer_delivery: { home: "/delivery", page: deliveryPageAllowed, api: deliveryApiAllowed },
};

export function roleOf(me: Me): Role {
  return me.role ?? (me.is_admin ? "admin" : "viewer_all");
}

/** What to do with a request for `pathname` from `me`. */
export function decide(me: Me, pathname: string, method: string = "GET"): Verdict {
  if (!me.login_required) return pathname === "/login" ? { kind: "home" } : { kind: "allow" };
  if (!me.signed_in) return pathname === "/login" ? { kind: "allow" } : { kind: "sign_in" };
  const role = roleOf(me);
  const limited = LIMITED[role];
  if (pathname === "/login") return limited ? { kind: "redirect", to: limited.home } : { kind: "home" };
  if (me.must_change_password && pathname !== "/account/password") return { kind: "change_password" };
  if ((pathname === "/admin" || pathname.startsWith("/admin/") || pathname.startsWith("/api/admin/")) && role !== "admin") {
    return { kind: "not_authorised" };
  }
  if (limited) {
    if (pathname === "/") return { kind: "redirect", to: limited.home };
    const ok = pathname.startsWith("/api/") ? limited.api(method, pathname) : limited.page(pathname);
    if (!ok) return { kind: "not_authorised" };
  }
  return { kind: "allow" };
}
