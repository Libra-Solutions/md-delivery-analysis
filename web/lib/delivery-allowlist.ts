// What a viewer_delivery user may reach: everything viewer_qa may, plus the Delivery page and its API.
// Repeated here because Next cannot import files outside web/; delivery-allowlist.test.ts fails if this drifts
// from delivery_analysis/app/delivery_allowlist.json.
export const DELIVERY_ALLOWLIST: {
  pages: string[];
  api_prefixes: string[];
  api_exact: string[];
  api_get_only: string[];
} = {
  pages: ["/qa", "/selection", "/account/password", "/denied", "/login", "/delivery"],
  api_prefixes: ["/api/qa", "/api/repos", "/api/projects", "/api/auth", "/api/delivery"],
  api_exact: ["/api/sources", "/api/refresh", "/api/version", "/api/health"],
  api_get_only: ["/api/teams", "/api/settings"],
};

/** A prefix `p` matches `path == p` or `path` under `p/`. */
const under = (p: string, path: string) => path === p || path.startsWith(p + "/");

export function deliveryPageAllowed(pathname: string): boolean {
  return DELIVERY_ALLOWLIST.pages.some((p) => under(p, pathname));
}

/** Paths FastAPI refuses outright (auth.py), judged as it sees them: percent-decoded. */
function unsafe(pathname: string): boolean {
  let path: string;
  try {
    path = decodeURIComponent(pathname);
  } catch {
    return true;
  }
  return path.split("/").includes("..") || path.includes("//") || path.includes("\\");
}

export function deliveryApiAllowed(method: string, pathname: string): boolean {
  if (unsafe(pathname)) return false;
  const a = DELIVERY_ALLOWLIST;
  if (a.api_prefixes.some((p) => under(p, pathname))) return true;
  if (a.api_exact.includes(pathname)) return true;
  const m = method.toUpperCase();
  return (m === "GET" || m === "HEAD") && a.api_get_only.includes(pathname);
}
