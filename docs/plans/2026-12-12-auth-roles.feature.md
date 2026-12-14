# Feature: user roles (admin, viewer – all, viewer – QA)

**Spec:** docs/plans/2026-12-12-auth-roles.spec.md. The spec wins if the two drift.
**Base:** `claude/login-allowlist-d2fcef` (PR #9), which already contains the latest `origin/main`.

## Goal

The admin signs in and manages who else can use the hosted app. Everyone the admin adds is a viewer by default. A Viewer – All sees every report. A Viewer – QA sees only the QA page and the Selection page.

## What changes

- **Login:** the same `/login` page. Setting `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` (in `scripts/dev.sh` locally, or App Service settings when hosted) creates the first admin if there is none.
- **Admin › Users (`/admin/users`):**
  - The Add row gets a Role selector, defaulting to Viewer – All.
  - The table gets a Role column with an inline selector for every user except yourself.
- **Viewer – QA:**
  - Lands on `/qa`. The nav shows QA and Selection.
  - Any other page shows Not authorised, and any other API returns 403.
- **API:**
  - `GET /api/auth/me` and `POST /api/auth/login` add `role`.
  - `POST /api/admin/users` takes an optional `role`.
  - New `PUT /api/admin/users/{email}/role`.
- **CLI:** `delivery-analysis users add EMAIL --role viewer_qa`. `--admin` still works.
- **DB:** migration `0017_app_user_role.sql` adds `app_user.role`.

## Acceptance checks

1. Run `scripts/dev.sh` with the bootstrap variables set, then sign in as `iwogu@librasolutionsgroup.com` / `admin`. You land on the Dashboard, and Users is in the nav.
2. In Users, add `all@corp.example`, leaving the default Viewer – All. The one-time password shows, and the Role column says Viewer – All.
3. Add `srutherford@librasolutionsgroup.com` as Viewer – QA. Sign in as that user in a private window and set a new password. You land on QA, and the nav shows only QA and Selection.
4. As the QA user, open `/people`: it shows Not authorised. `curl` of `/api/people` with that user's cookie returns 403.
5. As the QA user, add and then remove a Jira project on Selection. Both work.
6. As `all@corp.example`, every page opens except `/admin/users`, which shows Not authorised.
7. As admin, change `srutherford@librasolutionsgroup.com` to Viewer – All. The QA user's next page load shows the full nav. There is no role selector on your own row.

Run the whole test suite at finish? **No, affected tests only.**

## Code map

- **Stand-up:**
  - `scripts/dev.sh` runs FastAPI on :8001 (`uv run delivery-analysis serve`) and Next on :8000. Browser `/api/*` goes to `web/app/api/[...path]/route.ts`, then `web/lib/api-proxy.ts handleApi`, then FastAPI.
  - `create_app` (`delivery_analysis/app/server.py:50`) runs `migrate()` at startup (:97). Auth is the middleware `local_only` (server.py:103-119), which calls `check_request`.
- **Backend files touched:**
  - `delivery_analysis/app/auth.py`: `check_request` :97-120 adds the QA allowlist after the admin check; `/me` :153; login :171; admin router :220-270 adds `role` on POST and a PUT role route.
  - `delivery_analysis/store/app_users.py`: `add_user` :85 gets `role=`; `list_users` :74 and `session_user` :178 return `role`; new `set_role`; new `ensure_bootstrap_admin`.
  - `delivery_analysis/store/migrations/0017_app_user_role.sql`: new.
  - `delivery_analysis/cli/users.py`: `--role`.
  - Bootstrap is called from `create_app`.
- **Web files touched:**
  - `web/lib/session-check.ts`: `Me` gets `role`, and `decide()` gets the QA rule plus `/` → `/qa`. The verdict union gains `{kind:"redirect", to}`, or the existing `home` verdict becomes role-aware.
  - `web/proxy.ts`: handles the new redirect.
  - `web/components/Nav.tsx`: filters links by role.
  - `web/components/pages/AdminUsers.tsx`: Role selector and column.
  - `web/components/pages/Denied.tsx`: generic wording, with the back link going to the role's home.
- **Tests:**
  - Backend: `tests/test_app_auth.py`, which has the helpers `_app/_seed/_client/_login` and loops over every GET route.
  - Web: `web/lib/session-check.test.ts`, `Nav.test.tsx`, `AdminUsers.test.tsx`, `Denied.test.tsx`.
- **Frozen interfaces:**
  - The `/api/auth/me` fields (`role` is added, nothing removed), `is_admin` semantics, and the `{detail, code}` error codes.
  - `OPEN_PATHS`, `X-Internal-Token`, and the `da_session` cookie.
  - The existing admin endpoints and their shapes. `_target` keeps protecting admins on reset and delete.
  - `create_app` kwargs, `add_user(is_admin=)`, `list_users` keys, and `users add --admin`.
  - The `useApi`/`useWrite` signatures, the `MAIN_LINKS`/`SETUP_LINKS` exports, `BARE_PATHS`, and `isLivePath`.
- **Conventions:**
  - Python tests: `uv run pytest tests/<file>`.
  - Web tests: `cd web && npx vitest run <file>`, with tests next to their source that mock `@/lib/query` per module.
  - Test emails use `*@corp.example`, never real names (AGENTS.md).
- **UI component set:** `@astryxdesign/core/<Name>`: `Selector` for dropdowns (`options=[{value,label}]`), `Table` (`columns {key, header, renderCell}`), `TextInput`, `Button`, `Banner`, `Badge`.

## Decisions

- Decided (12 Dec): base is PR #9 after merging main with PR #10 (`c0bca25`). PR #9's migration is now `0016_app_users`; roles is `0017`, which also creates the `person_merge` table if missing (PR #9 was run against a kept database stuck at version 15). The admin-only Users link lives in the top bar (PR #10 moved setup links there), so the role filter covers Nav and TopBar.
- Decided: admin email `iwogu@librasolutionsgroup.com`. Login page: linearb.io page structure in MoveDocs colours, theme scoped to the bare pages (prototype rounds 2-3).

- Decided: three roles, and new users default to `viewer_all` (spec).
- Decided: Viewer – QA may also write on Selection (repos and projects), use the header team filter and trigger refresh. You chose "/qa + Selection".
- Decided: the bootstrap admin comes from env vars, not code. It is created without a forced password change, because you asked to sign in with `admin`. **Risk:** on the public hosted app, `admin` is guessable. Change it in the UI after the first sign-in, or set a strong `BOOTSTRAP_ADMIN_PASSWORD` in App Service.
- Decided: the admin can change any other user's role, including demoting another admin, but not their own. Reset and remove keep refusing admin accounts.
- Assumption: the admin email is `iwogu@librasolutionsgroup.com`, exactly as you typed it. The QA tester is `srutherford@librasolutionsgroup.com` (Viewer – QA), used in the try-out only. Automated tests keep `*@corp.example` (AGENTS.md).
- Prototype decides: the Role column layout and the Denied wording.

## Prototype scope

- **Level L1.** The sandbox keeps the real `auth.py`/`app_users.py`/migration path, plus the `session-check.ts`, `Nav.tsx` and `AdminUsers.tsx` copies.
- Report data endpoints are stubbed: `/api/qa` and `/api/people` return fixed JSON.
- **Tests:** a pytest file for A1, A4, A5, A7 and A8 against the sandbox app, and vitest files for `decide()` (A3, A4, A6), Nav filtering (A3) and AdminUsers role picker (A2, A7).
- **Try-out:** run the sandbox FastAPI and the real Next dev server pointed at it.

## Integration outline

1. Migration 0016 plus `app_users` role functions, including bootstrap (backend store).
2. `auth.py` check_request QA allowlist, `role` on `/me` and login, admin role endpoints, and the `create_app` bootstrap call.
3. CLI `--role`, and README Hosting/Users notes for `BOOTSTRAP_ADMIN_*`.
4. `session-check.ts` and `proxy.ts`: role rule and `/` → `/qa`.
5. Nav filter and Denied wording.
6. AdminUsers role picker and column.
7. Seam check: one pytest that loops over every GET route for a `viewer_qa` user and asserts the allowlist, plus a vitest that asserts the TS allowlist matches the Python one (a shared JSON fixture).
