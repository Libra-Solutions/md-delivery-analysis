# Spec: auth-roles

## Intent

The hosted app already requires sign-in (PR #9: email + password allowlist, `is_admin`, Admin › Users). Some people should see only QA data. This adds three roles, so the admin can decide who sees everything and who sees only the QA screens.

## Goals

- Three roles: `admin`, `viewer_all`, `viewer_qa`. New users are `viewer_all` unless the admin picks another role.
- The admin picks a role when adding a user and can change any other user's role later.
- `viewer_qa` sees only `/qa` and `/selection`, plus the sign-in, change-password and denied screens. The server refuses every other page and API for them, not just the nav.
- The first admin can be created at startup from environment variables, so `iwogu@librasolutionsgroup.com` can sign in without using the CLI.

## Non-goals

- Per-team or per-person data scoping.
- SSO or OAuth, self sign-up, and email invites.
- Changing what `viewer_all` can see today (everything except Admin).

## Constraints

- Keep the `/api/auth/me` fields and add `role`. `is_admin` stays and always equals `role == "admin"`.
- Admin endpoints, `{detail, code}` errors, the `da_session` cookie, `X-Internal-Token` and the `users add EMAIL --admin` CLI keep working as they do now.
- Migration 0017 is additive. It backfills `role='admin'` where `is_admin=1` and `viewer_all` for everyone else.
- The role is enforced in two places: FastAPI `check_request` for API calls, and `decide()` in session-check.ts for pages and cached reads. SSR prefetch skips the per-user check.
- No password or other credential is written into source code.

## Done looks like

| # | Check |
|---|---|
| A1 | With `BOOTSTRAP_ADMIN_EMAIL=iwogu@librasolutionsgroup.com` and `BOOTSTRAP_ADMIN_PASSWORD=admin` set and no admin in the database, startup creates that admin. Signing in with those details lands on the Dashboard with Users in the nav. If an admin already exists, startup changes nothing. |
| A2 | Admin › Users has a role picker (Viewer – All by default, Viewer – QA, Admin) and a Role column. Adding a user shows the one-time password as it does today. |
| A3 | A `viewer_qa` user who signs in lands on `/qa`. The nav shows only QA and Selection. |
| A4 | A `viewer_qa` user who opens `/people` (or any other page) sees Not authorised. `GET /api/people` returns 403 `not_authorised`. |
| A5 | A `viewer_qa` user can use `/selection`, including adding or removing a repo or Jira project. The header team filter and refresh still work. |
| A6 | A `viewer_all` user sees every page except Users. `/admin/users` shows Not authorised. |
| A7 | The admin changes a user's role, and the new role applies on that user's next request. The admin cannot change their own role. |
| A8 | Admins created by PR #9 are still admins after the upgrade. Everyone else becomes `viewer_all`. |

## Decided

- The role values are `admin | viewer_all | viewer_qa`. The UI labels are Admin, Viewer – All and Viewer – QA.
- QA allowlist, pages: `/qa`, `/selection`, `/account/password`, `/denied`, `/login`. `/` redirects to `/qa`.
- QA allowlist, API: `/api/qa*`, `/api/repos*`, `/api/projects*`, `/api/sources`, `GET /api/teams`, `/api/refresh`, `/api/auth/*`, `/api/version`, `/api/health`.
- New endpoint `PUT /api/admin/users/{email}/role {role}`. It refuses your own email with 400. `POST /api/admin/users` accepts an optional `role`.
- CLI: `users add EMAIL --role viewer_qa`. `--admin` stays as shorthand for `--role admin`.
- The bootstrap admin is created with `must_change_password=0` and runs only when no admin exists.

## Left to the builder / plan

- Where the QA allowlist constants live and how they are shared between Python and TypeScript. The two lists must agree, and tests on both sides check that.
- The Denied page wording and the role picker's layout.

## Diagrams

```mermaid
flowchart TB
  R[request] --> S{signed in?}
  S -- no --> L[/login or 401/]
  S -- yes --> P{must change pw?}
  P -- yes --> C[/account/password/]
  P -- no --> A{path is /admin*?}
  A -- yes --> AD{role = admin?}
  AD -- no --> D[/denied or 403/]
  AD -- yes --> OK[allow]
  A -- no --> Q{role = viewer_qa?}
  Q -- no --> OK
  Q -- yes --> W{path in QA allowlist?}
  W -- yes --> OK
  W -- "/" --> QA[redirect /qa]
  W -- no --> D
```
