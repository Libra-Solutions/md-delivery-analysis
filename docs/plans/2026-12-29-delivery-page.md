# Delivery page and Viewer – Delivery role: integration plan

**Goal:** A `/delivery` page with a dual-axis weekly chart (bad + worst incidents per 5 merged PRs, 4-week rolling; merged PRs per week) and a `viewer_delivery` role that sees Delivery and QA only.
**Architecture:** Python computes the series (`delivery_analysis/metrics/delivery.py`) behind `GET /api/delivery/incidents`; a delivery allowlist gates the new role in FastAPI and in the Next proxy; a Next page renders the series with recharts.
**Tech stack:** Python 3 + FastAPI + SQLite (`uv run pytest`); Next.js + React + Astryx + recharts 3 (`cd web && npx vitest run`).
**Spec:** docs/plans/2026-12-29-delivery-page.spec.md
**Review plan:** docs/plans/2026-12-29-delivery-page.feature.md
**Detail:** contracts
**Full suite:** no
**Target-min:** 11
**Ignore:** docs/plans/2026-12-29-delivery-page.spec.md, web/node_modules, web/node_modules/, web/.next/, *.sqlite, *.tsbuildinfo

## Global constraints

- Role key `viewer_delivery`, label `Viewer – Delivery` (en dash U+2013, as `Viewer – QA`). Append to role lists; existing keys and their order stay.
- Delivery allowlist = QA allowlist + page `/delivery` + API prefix `/api/delivery`. File `delivery_analysis/app/delivery_allowlist.json`; mirror `web/lib/delivery-allowlist.ts`; `qa_allowlist.json` is FROZEN.
- `viewer_delivery`: `/` and `/login` redirect to `/delivery`; other pages `not_authorised`; other APIs 403 `not_authorised`.
- Incident: `work_item` project `MD`, type `Defect`, `upper(status) != 'DISREGARD'`, `property` row (`record_kind='work_item'`, `record_id=work_item.source_id`, `name='priority'`) value in `Highest`,`High`; env `INCIDENT_PRIORITIES` (comma-separated) overrides. Week by `created_at`, local tz Monday start (`metrics/window.py` `week_start`, `local_day`).
- Merged PR: `change_request` `source='bitbucket' AND state='MERGED'`, week by `merged_at`.
- Series ends at the last full week (week before the one containing `today`). `rate` = sum incidents W-3..W ÷ sum merged W-3..W × `per`, round 2; `None` when merged sum is 0. Lead-in weeks are computed, not returned.
- `weeks` 4–156 default 52; `per` 1–10000 default 5; else HTTP 400.
- Never compute numbers in the browser. Tests use made-up people on `*.example` only. Existing tests stay green.

## Main diagram

```mermaid
flowchart LR
  DB[("work_item, property, change_request")] --> M["metrics/delivery.incidents_weekly"]
  M --> R["GET /api/delivery/incidents"]
  R --> P["web/app/delivery page"]
  P --> CH["IncidentRateChart"]
  A["auth.check_request + delivery_allowlist.json"] --> R
  S["web session-check decide + delivery-allowlist.ts"] --> P
  N["Nav, AdminUsers, Denied"] --> P
```

## File structure

| File | Responsibility |
|---|---|
| delivery_analysis/metrics/delivery.py | weekly incidents, merged PRs, rolling rate |
| delivery_analysis/app/api.py | `GET /delivery/incidents` route |
| delivery_analysis/store/migrations/0018_app_user_role_delivery.sql | rebuild `app_user` with the new CHECK |
| delivery_analysis/store/app_users.py, delivery_analysis/cli/users.py | role list, CLI help |
| delivery_analysis/app/delivery_allowlist.json, delivery_analysis/app/auth.py | backend gate |
| web/lib/delivery-allowlist.ts, web/lib/session-check.ts | web gate |
| web/components/Nav.tsx, web/components/pages/AdminUsers.tsx, web/components/pages/Denied.tsx | nav, role picker, back link |
| web/app/delivery/page.tsx, web/components/pages/Delivery.tsx, web/components/charts/IncidentRateChart.tsx | page and chart |

## Task graph

```mermaid
flowchart LR
  T1[metric]
  T2[role + migration]
  T3[web gate]
  T4[nav]
  T5[chart]
  T6[route]
  T7[backend gate]
  T8[admin picker]
  T9[view]
  T10[route page]
  T11[denied]
  %% taskgraph
  T1 --> T6
  T2 --> T7
  T9 --> T10
```

Route tests run the metric (T1 → T6) and gate tests seed a viewer_delivery user that needs the migration (T2 → T7). Ruling: sequential - both tests execute the producer's code - one extra short task on the path.

## Backend

**Probe entry:** call=delivery_analysis.metrics.delivery.incidents_weekly

### T1 incidents metric · Complexity 5 · Est. context 27k
**Owns:** delivery_analysis/metrics/delivery.py, tests/test_delivery_incidents.py
**Components:** 1
**LOC owned:** 120
**Tests:** fast
**Kind:** design
**Model:** sonnet
**Est. time:** 3 min
**Produces:** delivery_analysis.metrics.delivery.incidents_weekly(conn: sqlite3.Connection, today: date, tz: tzinfo, weeks: int = 52, per: int = 100, priorities: Optional[Sequence[str]] = None) -> Dict[str, Any]
e.g. with today=2026-12-29 (Tue), weeks=4: rows weeks are 2026-11-30, 2026-12-07, 2026-12-14, 2026-12-21
e.g. `{"weeks": 4, "per": 100, "priorities": ["Highest", "High"], "rows": [{"week": "2026-12-21", "merged_prs": 50, "incidents": 1, "rate": 0.5}], "notes": ["Incidents = MD Defects with priority Highest or High, by created week."]}`
**Produces:** delivery_analysis.metrics.delivery.incident_priorities(environ: Mapping[str, str]) -> List[str]
e.g. incident_priorities({}) -> ["Highest", "High"]; incident_priorities({"INCIDENT_PRIORITIES": "Highest, Critical"}) -> ["Highest", "Critical"]
**Review Focus:** `test_rate_null_when_no_merged`: 4 weeks with 0 merged PRs and 2 incidents → rate None, no ZeroDivisionError; `test_lead_in_counts_first_week`: incidents 3 weeks before the first returned week count in its rate; `test_disregard_and_bug_excluded`: DISREGARD Defect and a Highest `Bug` are not incidents; `test_other_project_excluded`; `test_github_and_open_prs_excluded`: source github or state OPEN not counted; `test_current_week_excluded`; `test_priorities_env_override`.
**Steps:** 1 failing tests (seed a temp DB like other tests in tests/ do; see tests/schema.py), 2 run: FAIL, 3 implement, 4 run: PASS
**Notes:** `incidents_weekly` raises ValueError for weeks outside 4–156 or per outside 1–10000. Wrap the build in `store.db.remembered(conn, key, ...)` keyed on (today, weeks, per, priorities).

### T6 incidents route · Complexity 2 · Est. context 22k
**Owns:** delivery_analysis/app/api.py, tests/test_api_delivery.py
**Components:** 1
**LOC owned:** 60
**Tests:** fast
**Kind:** design
**Model:** sonnet
**Est. time:** 1.5 min
**Consumes:** delivery_analysis.metrics.delivery.incident_priorities(environ: Mapping[str, str]) -> List[str] (T1) · incidents_weekly from T1 (already checkpointed; call the real one)
e.g. incidents_weekly(conn, date(2026, 12, 29), tz, weeks=4) -> {"weeks": 4, "per": 100, "priorities": ["Highest", "High"], "rows": [4 rows, first week "2026-11-30"], "notes": [...]}
e.g. incidents_weekly(conn, date(2026, 12, 29), tz, weeks=3) raises ValueError
**Review Focus:** `test_weeks_out_of_range_400`: `/api/delivery/incidents?weeks=3` and `?weeks=157` → 400; `test_per_out_of_range_400`: `?per=0` → 400; `test_default_shape`: `GET /api/delivery/incidents` → 200 with 52 rows and per 5; `test_non_integer_400`: `?weeks=abc` → 400.
**Steps:** 1 failing tests (build the app the way existing tests/test_api*.py do), 2 run: FAIL, 3 implement, 4 run: PASS
**Notes:** Route `@router.get("/delivery/incidents")` next to the `/qa` routes in `build_router`; `today=ctx.today()`, `tz=ctx.settings.report_tz`, priorities `incident_priorities(os.environ)`; map ValueError and FastAPI validation to HTTP 400 (FastAPI's default 422 is not 400).

### T2 viewer_delivery role and migration · Complexity 4 · Est. context 26k
**Owns:** delivery_analysis/store/migrations/0018_app_user_role_delivery.sql, delivery_analysis/store/app_users.py, delivery_analysis/cli/users.py, tests/test_migration_0018_role.py, tests/test_app_users_roles.py, tests/test_cli_users_roles.py
**Components:** 1
**LOC owned:** 110
**Tests:** fast
**Kind:** design
**Model:** sonnet
**Est. time:** 3 min
**Produces:** delivery_analysis.store.app_users.ROLES: Tuple[str, ...]
e.g. app_users.ROLES == ("admin", "viewer_all", "viewer_qa", "viewer_delivery")
**Review Focus:** `test_migration_keeps_rows_and_roles`: DB at 0017 with an admin, a viewer_all and a viewer_qa user plus a session → after 0018 all rows, roles, is_admin and sessions remain; `test_check_rejects_unknown_role`: `UPDATE app_user SET role='x'` raises IntegrityError; `test_set_role_delivery`: `set_role(conn, email, "viewer_delivery")` works; `test_cli_add_delivery`: `users add d@corp.example --role viewer_delivery` → exit 0; update the two tests pinning `ROLES`.
**Steps:** 1 failing tests, 2 run: FAIL, 3 implement, 4 run: PASS
**Notes:** SQLite cannot alter a CHECK: in 0018 create `app_user_new` with every column of `app_user` (0016 + 0017 `role` with CHECK including `viewer_delivery`), copy rows, drop, rename; `app_session` references `app_user(email)` — check how `store/db.py` runs migrations (foreign keys, transactions) and make sure sessions survive. CLI `--role` help names the new role.

### T7 delivery allowlist and backend gate · Complexity 4 · Est. context 25k
**Owns:** delivery_analysis/app/delivery_allowlist.json, delivery_analysis/app/auth.py, tests/test_app_auth_delivery_role.py
**Components:** 1
**LOC owned:** 100
**Tests:** fast
**Kind:** design
**Model:** sonnet
**Est. time:** 3 min
**Consumes:** delivery_analysis.store.app_users.ROLES: Tuple[str, ...] (T2)
**Produces:** delivery_analysis.app.auth.delivery_api_allowed(method: str, path: str) -> bool
e.g. delivery_api_allowed("GET", "/api/delivery/incidents") -> True; delivery_api_allowed("GET", "/api/qa") -> True; delivery_api_allowed("GET", "/api/people") -> False
**Review Focus:** `test_delivery_role_routes`: viewer_delivery gets past the gate on `/api/delivery/incidents` and `/api/qa`, 403 `not_authorised` on `/api/people` and `/api/admin/users`; `test_delivery_path_traversal`: `/api/delivery/../people` → 403; `test_viewer_qa_cannot_reach_delivery`: viewer_qa on `/api/delivery/incidents` → 403; `test_admin_sets_delivery_role`: `PUT /api/admin/users/{email}/role {"role":"viewer_delivery"}` → 200; `test_allowlist_is_qa_plus_delivery`: JSON equals qa_allowlist.json with `/delivery` added to pages and `/api/delivery` to api_prefixes.
**Steps:** 1 failing tests (seed users like tests/test_app_auth_roles.py), 2 run: FAIL, 3 implement, 4 run: PASS
**Notes:** Share the prefix/traversal logic with `qa_api_allowed`; `check_request` adds the viewer_delivery branch. `/api/delivery/incidents` may not exist in your tree yet: a 404 after the gate counts as allowed; assert "not 403".

## Web

**Probe entry:** run=cd web && npx vitest run

### T3 web gate for viewer_delivery · Complexity 4 · Est. context 35k
**Owns:** web/lib/delivery-allowlist.ts, web/lib/session-check.ts, web/lib/session-check.test.ts, web/lib/delivery-allowlist.test.ts
**Components:** 1
**LOC owned:** 110
**Tests:** fast
**Kind:** design
**Model:** sonnet
**Est. time:** 2.5 min
**Produces:** web/lib/delivery-allowlist.ts deliveryPageAllowed(pathname: string) -> boolean · deliveryApiAllowed(method: string, pathname: string) -> boolean
e.g. deliveryPageAllowed("/delivery") -> true; deliveryPageAllowed("/qa") -> true; deliveryPageAllowed("/teams") -> false
**Review Focus:** `decide viewer_delivery "/" → redirect /delivery`; `"/login" → redirect /delivery`; `"/qa" → allow`; `"/teams" → not_authorised`; `"/api/delivery/incidents" → allow`; `"/api/people" → not_authorised`; must_change_password still sends to change_password; drift test: `delivery-allowlist.ts` equals `delivery_analysis/app/delivery_allowlist.json` (read the JSON from disk like the QA drift test, session-check.test.ts:85-88). If T2's JSON is not there yet, write it with the contents in Global constraints only in your test expectation, not as a file.
**Steps:** 1 failing tests, 2 run: FAIL, 3 implement, 4 run: PASS
**Notes:** `Role` gains `"viewer_delivery"`. Model the mirror on `web/lib/qa-allowlist.ts`.

### T4 nav links for viewer_delivery · Complexity 3 · Est. context 24k
**Owns:** web/components/Nav.tsx, web/components/Nav.test.tsx
**Components:** 1
**LOC owned:** 60
**Tests:** fast
**Kind:** design
**Model:** sonnet
**Est. time:** 2 min
**Review Focus:** `viewer_delivery sees Delivery and QA in the side nav, Selection only in the top bar, no Users`; `admin and viewer_all see Delivery plus all previous links`; `viewer_qa sees no Delivery link`.
**Steps:** 1 failing tests, 2 run: FAIL, 3 implement, 4 run: PASS
**Notes:** Add `{ href: "/delivery", label: "Delivery" }` to `MAIN_LINKS` after QA; viewer_qa filter must keep excluding it.

### T8 admin role picker · Complexity 2 · Est. context 22k
**Owns:** web/components/pages/AdminUsers.tsx, web/components/pages/AdminUsers.test.tsx
**Components:** 1
**LOC owned:** 30
**Tests:** fast
**Kind:** design
**Model:** sonnet
**Est. time:** 1.5 min
**Review Focus:** `role picker offers "Viewer – Delivery" and sends role viewer_delivery`.
**Steps:** 1 failing tests, 2 run: FAIL, 3 implement, 4 run: PASS

### T11 denied back link · Complexity 1 · Est. context 20k
**Owns:** web/components/pages/Denied.tsx, web/components/pages/Denied.test.tsx
**Components:** 1
**LOC owned:** 20
**Tests:** fast
**Kind:** design
**Model:** sonnet
**Est. time:** 1.5 min
**Review Focus:** `back link goes to /delivery for viewer_delivery, /qa for viewer_qa unchanged`.
**Steps:** 1 failing tests, 2 run: FAIL, 3 implement, 4 run: PASS

### T5 incident rate chart · Complexity 4 · Est. context 26k
**Owns:** web/components/charts/IncidentRateChart.tsx, web/components/charts/IncidentRateChart.test.tsx
**Components:** 1
**LOC owned:** 110
**Tests:** fast
**Kind:** design
**Model:** sonnet
**Est. time:** 3 min
**Produces:** web/components/charts/IncidentRateChart.tsx IncidentRateChart(props: { rows: Row[]; per: number }) -> JSX.Element
e.g. `<IncidentRateChart per={100} rows={[{week:"2026-12-21",merged_prs:50,incidents:1,rate:0.5}]} />` renders one rate point labelled "0.50"
**Review Focus:** `solid rate line on yAxisId left, dotted merged line (strokeDasharray set) on yAxisId right`; `last 5 non-null rate points carry labels with 2 decimals, earlier points none`; `rate null renders a gap, not 0`; `legend names both series`.
**Steps:** 1 failing tests, 2 run: FAIL, 3 implement, 4 run: PASS
**Notes:** recharts `ComposedChart` like `components/charts/PersonCharts.tsx:70-108`; two `YAxis` (`yAxisId="left"`, `yAxisId="right" orientation="right"`); `LabelList` on the rate line limited to the last 5 non-null points; colours from `seriesColour` in `Charts.tsx`; legend "Bad + worst per {per} PRs, 4-week rolling" and "Merged PRs (per week, right axis)"; wrap in `<div role="img" aria-label>`; x ticks as short month labels. Export `type Row`. Mock ResponsiveContainer in tests as `Charts.test.tsx` does.

### T9 delivery view · Complexity 3 · Est. context 24k
**Owns:** web/components/pages/Delivery.tsx, web/components/pages/Delivery.test.tsx
**Components:** 1
**LOC owned:** 70
**Tests:** fast
**Kind:** design
**Model:** sonnet
**Est. time:** 2.5 min
**Consumes:** web/components/charts/IncidentRateChart.tsx IncidentRateChart(props: { rows: Row[]; per: number }) -> JSX.Element (T5) · JSON of GET /api/delivery/incidents, as T1's e.g. line
**Produces:** web/components/pages/Delivery.tsx Delivery() -> JSX.Element
e.g. `<Delivery />` with useApi data `{rows: [], per: 100}` renders the empty-state text
**Review Focus:** `empty rows → empty state, no chart`; `error → Banner status error`; `notes text shown`; title `Bad + worst incidents per 5 merged PRs, 4-week rolling` uses `per`; `passes rows and per to IncidentRateChart` (chart mocked).
**Steps:** 1 failing tests, 2 run: FAIL, 3 implement, 4 run: PASS
**Notes:** Client component like `components/pages/Qa.tsx` (`useApi("/api/delivery/incidents")`, Banner, loading text, `Card padding={4}` + `Heading level 3`). Mock `@/components/charts/IncidentRateChart` and `@/lib/query` as Qa.test.tsx does.

### T10 delivery route page · Complexity 1 · Est. context 18k
**Owns:** web/app/delivery/page.tsx
**Components:** 1
**LOC owned:** 15
**Tests:** fast
**Kind:** mechanical
**Model:** haiku
**Est. time:** 1 min
**Consumes:** web/components/pages/Delivery.tsx Delivery() -> JSX.Element (T9)
**Steps:** copy `web/app/qa/page.tsx`; swap the prefetch list for `["/api/delivery/incidents"]` and `Qa` for `Delivery` from `@/components/pages/Delivery`; run `cd web && npx tsc --noEmit -p .` → no errors in this file.
**Test code (verbatim):** none; `test_typecheck`: `npx tsc --noEmit -p .` exits 0.

## Review Focus

Backend (HTTP + auth + data; security review): divide by zero, DST week edges, CHECK rebuild losing sessions, allowlist traversal, viewer_qa widening. Web (UI): allowlist drift, nav leaking pages, null rate drawn as 0.

## Self-review

- Owns disjoint across T1–T11.
- Spec A1–A3 → T1; A4 → T6; A5 → T3, T7, T11; A6 → T2, T8; A7 → T4; A8 → T5, T9, T10; A9 → all.
- Spec Intent, Done looks like, Decided, Left to the builder / plan, Diagrams: covered by T1–T11 as above.
