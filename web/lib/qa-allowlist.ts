// What a viewer_qa user may reach. Next cannot import files outside web/, so the list is repeated here.
// The shared allowlist file is the source the Python side reads; session-check.test.ts fails if the two drift.
export const QA_ALLOWLIST: {
  pages: string[];
  api_prefixes: string[];
  api_exact: string[];
  api_get_only: string[];
} = {
  pages: ["/qa", "/selection", "/account/password", "/denied", "/login"],
  api_prefixes: ["/api/qa", "/api/repos", "/api/projects", "/api/auth"],
  api_exact: ["/api/sources", "/api/refresh", "/api/version", "/api/health"],
  api_get_only: ["/api/teams", "/api/settings"],
};

/** A prefix `p` matches `path == p` or `path` under `p/`. */
const under = (p: string, path: string) => path === p || path.startsWith(p + "/");

export function qaPageAllowed(path: string): boolean {
  return QA_ALLOWLIST.pages.some((p) => under(p, path));
}

export function qaApiAllowed(method: string, path: string): boolean {
  const a = QA_ALLOWLIST;
  if (a.api_prefixes.some((p) => under(p, path))) return true;
  if (a.api_exact.includes(path)) return true;
  const m = method.toUpperCase();
  return (m === "GET" || m === "HEAD") && a.api_get_only.includes(path);
}
