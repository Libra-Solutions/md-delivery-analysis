# Integration: user roles (admin, viewer_all, viewer_qa) and the MoveDocs login page

**Goal:** port the approved prototype into the real code: three roles enforced in FastAPI and the Next proxy, role management in Admin › Users and the CLI, a bootstrap admin from env vars, and the linearb-structured MoveDocs login page.
**Architecture:** roles live in `app_user.role` (migration 0017). `check_request` adds a QA allowlist read from `delivery_analysis/app/qa_allowlist.json`; `decide()` in `web/lib/session-check.ts` mirrors it from a TS constant guarded by a parity test that reads the JSON. `create_app` calls `ensure_bootstrap_admin` after `migrate()`.
**Tech stack:** Python 3 + FastAPI + sqlite (`uv run pytest`), Next.js 16 + React 19 + Astryx (`cd web && npx vitest run`).
**Spec:** docs/plans/2026-12-12-auth-roles.spec.md
**Review plan:** docs/plans/2026-12-12-auth-roles.feature.md
**Detail:** contracts
**Full suite:** no
**Target-min:** 11
**Ignore:** web/.next/, *.sqlite

## Global constraints

- `PROTO` = `.superlite/sandboxes/auth-roles/auth-roles` (git-ignored; read-only reference). Port its code task by task; never import from it, never copy `run_api.py`, `conftest.py`, `setup_web.sh`, `run.sh` or `shared/`. Its stubs and fakes stay behind.
- Roles `admin | viewer_all | viewer_qa`; labels Admin, Viewer – All, Viewer – QA; default `viewer_all`; `is_admin` always equals `role == "admin"`.
- QA allowlist (exact): `{"pages": ["/qa", "/selection", "/account/password", "/denied", "/login"], "api_prefixes": ["/api/qa", "/api/repos", "/api/projects", "/api/auth"], "api_exact": ["/api/sources", "/api/refresh", "/api/version", "/api/health"], "api_get_only": ["/api/teams", "/api/settings"]}`. Prefix `p` matches `path == p` or `path.startswith(p + "/")`; GET-only also allows HEAD. `/` redirects viewer_qa to `/qa`.
- Refusals: viewer_qa outside the list, and viewer_all on `/api/admin/*`, give 403 `{"detail": "You are not authorised to view this.", "code": "not_authorised"}`; the existing admin message stays for `/api/admin/*`.
- FROZEN: `/api/auth/me` fields (add `role` only), `is_admin` meaning, `{detail, code}` codes, `OPEN_PATHS`, `X-Internal-Token` behaviour, `da_session` cookie, existing admin endpoints and shapes, `_target` refusing admins on reset/delete, `create_app` kwargs, `app_users.add_user(..., is_admin=)`, `list_users` keys (add `role`), `users add EMAIL --admin`, `useApi`/`useWrite`, `MAIN_LINKS`/`SETUP_LINKS`, `BARE_PATHS`, `isLivePath`, `safeNext`, `LoginView`.
- Every existing test must still pass (`tests/test_app_auth.py`, `tests/test_migrations_order.py`, the web suite). Tests use `*@corp.example` only; never print or log a password or token. No credential in source.
- Web: read `web/AGENTS.md`; no raw hex/px in TSX; the `movedocs` theme applies only to bare pages.

## Main diagram

```mermaid
flowchart LR
  B[browser] --> PX["web/proxy.ts decide()"]
  PX --> PG[pages: Nav, TopBar, AdminUsers, Login]
  PG -->|/api/*| CR["auth.check_request"]
  CR --> AU["store/app_users roles"]
  AU --> DB[("app_user.role, 0017")]
  JS[app/qa_allowlist.json] --> CR
  JS -. parity test .-> TS[web/lib/qa-allowlist.ts]
  TS --> PX
```

## File structure

- `delivery_analysis/store/migrations/0017_app_user_role.sql`: role column, backfill, `person_merge` if missing.
- `delivery_analysis/store/app_users.py`: role-aware user functions, `set_role`, `ensure_bootstrap_admin`.
- `delivery_analysis/app/qa_allowlist.json`, `delivery_analysis/app/auth.py`, `delivery_analysis/app/server.py`: enforcement, role routes, bootstrap call.
- `delivery_analysis/cli/users.py`, `README.md`: `--role`, bootstrap env vars.
- `web/lib/{session-check,qa-allowlist}.ts`, `web/proxy.ts`; `web/components/{Nav,Chrome}.tsx`; `web/components/pages/{Denied,AdminUsers,Login}.tsx`; `web/astryx-themes.ts`, `web/src/themes/movedocs/`, `web/themes/movedocs/`.

## Task graph

```mermaid
flowchart LR
  T1[store + migration]
  T2[auth + server]
  T3[cli + readme]
  T4[decide + proxy]
  T5[nav + denied]
  T6[admin users]
  T7[login + chrome + theme]
  T8[schema version test]
  %% taskgraph
  T1 --> T2
  T1 --> T3
  T1 --> T8
```

## Backend

**Probe entry:** serve=delivery_analysis.app.server.create_app

### T1 store + migration · Complexity 4 · Est. context 35k
**Owns:** delivery_analysis/store/migrations/0017_app_user_role.sql, delivery_analysis/store/app_users.py, tests/test_app_users_roles.py
**Components:** 1
**LOC owned:** 140
**Tests:** fast
**Model:** sonnet
**Produces:** app_users.ROLES: tuple[str, ...] · app_users.add_user(conn, email: str, *, is_admin: bool = False, role: str | None = None, now: datetime | None = None) -> str · app_users.set_role(conn, email: str, role: str) -> None · app_users.ensure_bootstrap_admin(conn, environ: Mapping[str, str]) -> bool · app_users.list_users(conn) -> list[dict] · app_users.session_user(conn, token: str, *, now: datetime | None = None) -> dict | None
**Review Focus:** `test_backfill` (A8): users added before 0017 with is_admin 1/0 get admin/viewer_all; `test_person_merge_created_when_missing`: a DB at version 16 without `person_merge` gets the table and index after 0017, and a DB that has it is untouched; `test_role_check_constraint`: inserting role "owner" fails; `test_set_role_syncs_is_admin`; `test_set_role_unknown_user` raises LookupError, bad role ValueError; `test_add_user_role_default` viewer_all, `is_admin=True` means admin, role and is_admin conflict ValueError; `test_bootstrap` (A1): creates once with must_change_password 0, skips when any admin exists, when the email exists, or when either var is missing; `test_session_user_role`
**Steps:** port `PROTO/backend/roles_store.py` logic into `app_users.py` (no separate migration helper: 0017 runs through `migrate()`), port `PROTO/tests/test_roles_store.py` to the real store. 0017: `ALTER TABLE app_user ADD COLUMN role TEXT NOT NULL DEFAULT 'viewer_all' CHECK (role IN ('admin','viewer_all','viewer_qa'))`, `UPDATE ... SET role='admin' WHERE is_admin=1`, then `CREATE TABLE IF NOT EXISTS person_merge (...)` and `CREATE INDEX IF NOT EXISTS person_merge_open ...` copied exactly from 0015_person_merge.sql, with a comment why.
**Notes:** `add_user` keeps its positional/keyword shape; `role=None` means derive from `is_admin`.

### T2 auth + server · Complexity 6 · Est. context 50k
**Owns:** delivery_analysis/app/qa_allowlist.json, delivery_analysis/app/auth.py, delivery_analysis/app/server.py, tests/test_app_auth_roles.py
**Components:** 1
**LOC owned:** 190
**Tests:** slow
**Model:** sonnet
**Consumes:** every app_users Produces line (T1)
**Produces:** auth.QA_ALLOWLIST: dict · auth.qa_api_allowed(method: str, path: str) -> bool
**Review Focus:** `test_qa_people_403` (A4); `test_qa_allowed_routes` (A5: /api/qa, /api/sources, GET /api/teams, GET /api/settings, POST+DELETE on /api/repos are not 403); `test_qa_bypass_attempts` (/api/qaz, /api/QA, /api/people/, //api/qa, /api/qa/../people, POST /api/teams, HEAD on GET-only); `test_every_get_route` (seam: for each GET route of create_app, viewer_qa gets 403 exactly when not qa_api_allowed); `test_viewer_all_admin_403` (A6); `test_me_and_login_role`; `test_add_with_role` (A2) and bad role 400; `test_put_role` (A7: next request sees it; own email 400; unknown 404); `test_demoted_admin_loses_admin_next_request`; `test_bootstrap_on_create_app` (A1, via `environ=`); `test_internal_token_unchanged`; `test_allowlist_json_exact` equals Global constraints
**Steps:** port the role parts of `PROTO/backend/auth.py` into the real `auth.py` (diff it against the real one; keep every other line), the JSON loaded with `importlib.resources` or a path next to the module, and `PUT /api/admin/users/{email}/role`. In `create_app` call `app_users.ensure_bootstrap_admin(conn, env)` right after `migrate()`. Port `PROTO/tests/test_roles_api.py` against `create_app(tmp_path / "a.sqlite", environ=..., login_required=True)` using the helper style of `tests/test_app_auth.py` (import nothing from the sandbox).
**Notes:** confirm the JSON ships in the package (pyproject build config and the Dockerfile copy); add it to package data if needed and say so.

### T3 cli + readme · Complexity 2 · Est. context 25k
**Owns:** delivery_analysis/cli/users.py, tests/test_cli_users_roles.py, README.md
**Components:** 1
**LOC owned:** 70
**Tests:** fast
**Model:** sonnet
**Consumes:** app_users.add_user, app_users.ROLES (T1)
**Review Focus:** `test_add_role_qa`: `users add qa@corp.example --role viewer_qa` stores viewer_qa; `test_admin_flag_still_works`; `test_admin_and_role_conflict` exits non-zero; `test_users_list_shows_role` if a list command exists
**Steps:** add `--role {admin,viewer_all,viewer_qa}`; `--admin` stays shorthand. README: Users/Hosting sections get the three roles, `--role`, and `BOOTSTRAP_ADMIN_EMAIL` / `BOOTSTRAP_ADMIN_PASSWORD` (App Service settings; set a strong password; only creates an admin when none exists). No real addresses in README.

## Web

**Probe entry:** run=cd web && npx vitest run lib/session-check.test.ts

### T4 decide + proxy · Complexity 4 · Est. context 30k
**Owns:** web/lib/session-check.ts, web/lib/session-check.test.ts, web/lib/qa-allowlist.ts, web/proxy.ts
**Components:** 1
**LOC owned:** 120
**Tests:** fast
**Model:** sonnet
**Produces:** decide(me: Me, pathname: string, method?: string) -> Verdict · qaApiAllowed(method: string, path: string): boolean
**Review Focus:** port PROTO's session-check tests; `allowlist parity` reads `../delivery_analysis/app/qa_allowlist.json` (from `web/`) with fs and deep-equals `QA_ALLOWLIST`; no import outside `web/` in non-test code (Turbopack fails); no redirect loop
**Steps:** copy from `PROTO/web/` (the real files were unchanged upstream; diff to confirm), then repoint the parity test path.

### T5 nav + denied · Complexity 3 · Est. context 28k
**Owns:** web/components/Nav.tsx, web/components/Nav.test.tsx, web/components/pages/Denied.tsx, web/components/pages/Denied.test.tsx
**Components:** 1
**LOC owned:** 90
**Tests:** fast
**Model:** sonnet
**Review Focus:** viewer_qa: QA only in `Nav`, Selection only in `TopBar`, no Users (A3); viewer_all: everything but Users; Users in `TopBar` only for admin or an old `me` with `is_admin` and no role; Denied back link "Back to QA" -> /qa for viewer_qa
**Steps:** copy from `PROTO/web/` after diffing against the real files (PROTO was rebuilt on this base).

### T6 admin users · Complexity 3 · Est. context 28k
**Owns:** web/components/pages/AdminUsers.tsx, web/components/pages/AdminUsers.test.tsx
**Components:** 1
**LOC owned:** 120
**Tests:** fast
**Model:** sonnet
**Review Focus:** PROTO's AdminUsers tests (A2, A7, own row, URL-encoding, `<img>` email as text)
**Steps:** copy from `PROTO/web/` after diffing.

### T7 login + chrome + theme · Complexity 4 · Est. context 40k
**Owns:** web/components/pages/Login.tsx, web/components/pages/Login.test.tsx, web/components/Chrome.tsx, web/components/Chrome.test.tsx, web/astryx-themes.ts, web/src/themes/movedocs/, web/themes/movedocs/
**Components:** 1
**LOC owned:** 150
**Tests:** fast
**Model:** sonnet
**Review Focus:** login behaviour unchanged (safeNext, submit, password-change redirect, error banner); sample cards aria-hidden; rotating word still under prefers-reduced-motion; Chrome keeps `topNav={<TopBar />}` on signed-in pages, `movedocs` theme only on bare pages, `/login` padding 0, the other bare pages 4; `npx tsc --noEmit` clean
**Steps:** copy from `PROTO/web/` (including the generated theme folders and `astryx-themes.ts`); confirm the import paths resolve inside `web/`.

## Review Focus

- Backend (auth): protocol, state; security review required. Risks: allowlist bypass, internal-token path, stale role in a live session, self-demotion, bootstrap overwriting a user, migration on a DB stuck at version 15.
- Web: protocol via the API, encoding. Risks: TS/Python allowlist drift, redirect loops, theme leaking into signed-in pages.

## Self-review

Spec sections: Intent and Goals (Goal), Non-goals (no scoping beyond roles), Constraints (Global constraints, FROZEN), Done looks like (A1 T1/T2, A2 T2/T6, A3 T4/T5, A4 T2/T4, A5 T2, A6 T2/T4, A7 T2/T6, A8 T1), Decided (allowlist, PUT route, CLI T3, bootstrap T1/T2), Left to the builder / plan (JSON in the Python package plus TS constant and parity test; Denied wording T5; picker layout T6), Diagrams (main diagram). Seam checks: `test_every_get_route` (T2) and the allowlist parity test (T4).

## Follow-up fixes

### T8 schema version test · Complexity 1 · Est. context 18k
**Owns:** tests/test_migrations_order.py
**Kind:** mechanical
**Components:** 1
**LOC owned:** 4
**Tests:** fast
**Model:** haiku
**Test code:** `test_app_users_migration_applies_over_tables_a_database_already_has` asserts `db.migrate(conn) == LATEST_SCHEMA` (from tests/schema.py) instead of the literal 16.
**Steps:** done by fixer F-T1-1; checkpoint only.
