# Feature plan: Delivery page and Viewer – Delivery role

**Spec:** docs/plans/2026-12-29-delivery-page.spec.md (wins on drift)

## Goal and who it is for

Delivery leadership: a `/delivery` page showing serious incidents per 5 merged PRs (4-week rolling) against merged PRs per week, plus a `viewer_delivery` role that sees Delivery and QA only.

## What the user will see or do differently

- **Screen:** side nav "Delivery" → `/delivery`: a Card titled "Bad + worst incidents per 5 merged PRs, 4-week rolling", a dual-axis line chart, a short note on what counts as an incident.
- **Admin:** role dropdown gains "Viewer – Delivery".
- **CLI:** `delivery-analysis users add EMAIL --role viewer_delivery`.
- **Endpoint:** `GET /api/delivery/incidents?weeks=52`.

## Acceptance checks

Spec A1–A9. Human-tryable:
1. Sign in as admin → Delivery in the nav → chart with a solid line and a dotted line, labels on the last points.
2. Users → add someone as Viewer – Delivery → sign in as them → land on /delivery; nav shows Delivery and QA only; /teams goes to Denied.
3. `curl` `/api/delivery/incidents?weeks=500` → 400.

Run the whole test suite at finish: **No, affected tests only** (Ruling, default).

## Code map

- **Stand-up:** `scripts/dev.sh` → FastAPI `delivery-analysis serve` on :8001 + Next on :8000. Router `build_router` in `delivery_analysis/app/api.py` (QA routes ~:533); auth middleware `server.py:136` → `auth.check_request` (`auth.py:131`).
- **Roles:** `store/app_users.py:20` `ROLES`, `_check_role`; migration `0017_app_user_role.sql` CHECK; `cli/users.py:21`; `auth.py:160-167` bodies; tests `tests/test_app_users_roles.py:94`, `tests/test_cli_users_roles.py:55`, `tests/test_app_auth_roles.py`.
- **Gating:** `app/qa_allowlist.json` + `auth.qa_api_allowed` (:101); `web/lib/qa-allowlist.ts` mirror; `web/lib/session-check.ts` `Role` (:7), `decide()` (:42-58); `web/proxy.ts`, `web/lib/api-proxy.ts:57`.
- **UI:** `web/components/Nav.tsx` (`MAIN_LINKS` :12, `isQaOnly` :46); `web/components/pages/AdminUsers.tsx:19-24`; `web/components/pages/Denied.tsx:17`.
- **Data:** `metrics/bitbucket.py:_merged` (Bitbucket MERGED by merged_at); `metrics/window.py` `weekly`, `week_start`, `local_day`, `Window`; Jira priority is a `property` row (`record_kind='work_item'`, `name='priority'`, value e.g. `Highest`); defect filter as `defect_releases.py:278` (project MD, type Defect, not DISREGARD).
- **Charts:** recharts 3 via `web/components/charts/Charts.tsx`; closest `PersonCharts.tsx:70-108` (ComposedChart, dashed lines, ChartCard empty state). `yAxisId` and `LabelList` are new.
- **Pages:** `web/app/qa/page.tsx` pattern (`prefetch` + `HydrationBoundary`); client uses `useApi` from `@/lib/query`; UI set is Astryx (`Card`, `Heading`, `Text`, `Banner`).
- **Frozen:** existing routes, role keys, `qa_allowlist.json` contents, `ROLES` order for existing entries (append only), `/api/auth/me` shape.
- **Toolchain:** `uv run pytest <paths>`; `cd web && npx vitest run <paths>`, `npm run typecheck`.

## Prototype scope

Ruling: no sandbox prototype. Every piece follows an established pattern in the code map (role/allowlist from viewer_qa, page from /qa, chart from PersonCharts); the try-out runs on the integrated app instead (acceptance checks 1–3 via tests plus a live API call).

## Integration outline

1. Backend data: `metrics/delivery.py` `incidents_weekly` + route + tests.
2. Backend role: migration 0018, `ROLES`, CLI help, delivery allowlist + `check_request`, tests.
3. Web gating: `Role`, delivery allowlist mirror + drift test, `decide()`, Nav, AdminUsers, Denied, tests.
4. Web page: `app/delivery/page.tsx`, `components/pages/Delivery.tsx`, `components/charts/IncidentRateChart.tsx`, tests.

## Decisions

- Ruling: incident = MD Defect, priority Highest/High, by created week; `INCIDENT_PRIORITIES` overrides.
- Ruling: series ends at the last full week (the in-progress week would dip merged PRs).
- Ruling: base is current `origin/main` (the starting branch `hosting/docker-app-service` is behind main and lacks roles).
- Ruling (user: not 10,000): base defaults to per 5 merged PRs (MD rate ≈ 0.019/PR → ~2), `per` param makes it adjustable.
- Ruling: right axis shows plain weekly counts (MD volumes are far below thousands).
