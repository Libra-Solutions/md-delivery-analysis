# Feature plan: defect dashboard on the QA page

**Spec:** docs/plans/2026-12-16-defect-dashboard.spec.md (wins if the two drift)

## Goal

Bring the MD Defect Dashboard, now a hand-rebuilt static HTML file, live into the app's `/qa` page, for QA and delivery leads. Same numbers as the kit, always current with the last Jira sync, with no pull or build step.

## What changes

- **Endpoint:** `GET /api/qa/releases` (JSON). It returns releases with their windows, per-major escape rows (caught, escaped, warranty Yes, pending, rate, open flag), the defect list (key, summary, status, created, origin, warranty, SP), the tickets created before the first window, the trackers per release, the Jira browse URL and the data-as-of time.
- **Rules file:** `delivery_analysis/metrics/defect_release_rules.json`, the kit's `settings.json` (skips, the 3.32 → 3.33 fold, pinned regression tickets 3.30–3.39). You edit it in git when a release needs an override.
- **Screen `/qa`:** three tabs at the top.
  1. **Defects by release** (default):
     - KPI row.
     - Chart of defects per release, stacked by origin.
     - By-origin and by-status lists.
     - Release table with an "Every release | Major release" toggle. Every-release mode groups patches into collapsible families (3.41.x …) with Expand/Collapse all.
  2. **Escape rate**:
     - KPI row with the overall rate and its band.
     - Escape-rate line chart.
     - Caught vs escaped bar chart.
     - Per-release table with a completed-windows total.
     - Methodology note.
  3. **Sprint QA**: today's fail-rate and escape-rate panels by sprint and month, unchanged. The old "Regression bugs by release" panel goes, because Escape rate replaces it.
- **Drill-down:** every count opens a ticket list under the views. Each row has the key linked to Jira, summary, status, and origin/SP (defects) or "via tracker · link type" (caught).

## Acceptance checks

1. Open `/qa`. It lands on Defects by release. The total defect KPI is about 176, the live count of non-DISREGARD 2026 defects.
2. Switch to Escape rate. Caught/escaped for 3.30.0 is 31/9, 3.31.0 is 32/36, 3.33.0 is 68/16, 3.41.0 is 16/7. 3.42.0 is marked current and isn't in the total row.
3. Rate cells are red at ≥45% (e.g. 3.39.0 = 66%), amber 25–45%, green <25%.
4. Click 3.41.0's "Bugs caught" 16. A list of 16 tickets appears, each key linking to keyjira.atlassian.net/browse/….
5. Defects by release → "Every release" shows families with a chevron. Collapse one, then use Expand all and Collapse all.
6. Switch to "Major release". The table becomes one row per major, with no families.
7. Click an origin (MoveDocs) and a status chip. Each lists its defects.
8. Reload on `?view=escape`. The Escape rate tab is still selected.
9. Sprint QA shows the existing sprint/month panels with the same numbers as today's `/qa`.
10. Sign in as a Viewer – QA user. `/qa` and all three tabs load.

## Code map

- **Stand-up:**
  - Backend: FastAPI `delivery_analysis/app/server.py`. `build_router(ctx)` is in `app/api.py:185`, with `/qa` at :532 and `/qa/export.csv` at :537 (`with _db(ctx) as conn`, `ctx.today()`, `ctx.settings.report_tz`).
  - Web: Next.js `web/`. `app/qa/page.tsx` calls `prefetch(["/api/qa"])` and renders `components/pages/Qa.tsx` inside a HydrationBoundary.
- **Touched:**
  - New `metrics/defect_releases.py` and `metrics/defect_release_rules.json`.
  - `app/api.py`: a new route next to `/qa`. Jira browse links use `jira_site` from the rules JSON, not `JIRA_BASE_URL`, which can be an `api.atlassian.com/ex/jira/<cloudId>` URL for scoped tokens.
  - `web/components/pages/Qa.tsx`: split into tabs. The new views go in `web/components/pages/qa/DefectsByRelease.tsx` and `EscapeRate.tsx`.
  - `web/components/charts/Charts.tsx`: add a stacked/grouped bar chart. `BarChart` draws a single series; the recharts `ComposedChart` pattern is in `PersonCharts.tsx`.
  - `web/app/qa/page.tsx`: prefetch `/api/qa/releases`.
- **Data seams:**
  - `work_item` has type, status, `created_at` (UTC ISO) and `fetched_at`.
  - Properties: `defect_origin_12165`, `warranty_defect_11327`, `story_points_10004`, `fix_versions`, `versions` (JSON lists of `{id,name,releaseDate,released}`).
  - `link` rows: Jira link-type kinds between numeric issue ids. `kind='parent'` has `from_id` = sub-task, `to_id` = parent. Link targets that aren't synced (39 today, mostly QATL) are skipped.
- **Frozen:**
  - The `/api/qa` response shape and `qa_dashboard()`.
  - `/api/qa/export.csv` output.
  - `useApi`/`prefetch` signatures.
  - The `qa_allowlist.json`/`qa-allowlist.ts` pair. `/api/qa/releases` is already covered by the `/api/qa` prefix.
- **Tests:**
  - Python: `tests/test_metrics_qa.py`, `tests/test_app_api_qa.py`, with seed helpers in `tests/qa_seed.py` (`ticket`, `link`) and `tests/metrics_seed.py` (`prop`). New tests go in `tests/test_metrics_defect_releases.py` and `tests/test_app_api_qa_releases.py`.
  - Web: `components/pages/Qa.test.tsx` mocks `@/lib/query` `useApi`, `@/lib/filters` and Charts. `next/navigation` mocks follow `lib/set-param.test.tsx`.
- **UI component set:**
  - `@astryxdesign/core`: TabList/Tab, SegmentedControl, Collapsible/CollapsibleGroup, Card, Table, Badge (counts only), Token, StatusDot, Tooltip, Link, Heading, Text, VStack/HStack, Grid.
  - URL state: `useSetParam` and `useSearchParams` (`lib/filters.ts:26`).
- **Toolchain:**
  - `uv run pytest`.
  - `cd web && npm test && npm run typecheck`. The worktree needs `npm install` first.
  - No Python linter.

## Decisions

- Decided: live from the synced database. The probe on 2026-12-16 matched the kit for all 11 closed majors.
- Decided: releases come from ticket `fix_versions`/`versions`. Per version id, the copy on the most recently fetched ticket wins. No connector change.
- Decided: overrides stay in a checked-in JSON file. An admin editor can come later.
- Decided: tabs on `/qa`. Sprint panels are kept, and the regression-bugs-by-release panel is removed.
- Decided: a defect's created date is converted to `report_tz` for window bucketing.
- Assumption: the 3.42.0 open window can differ by about 1 from the kit (newer data, time zone).
- Prototype decides: rate badge as Token or StatusDot, and chart styling.

## Prototype scope

L2 (real data shapes matter: the counts must match the kit).
- **Keep:** the real database (read-only), `metrics/defect_releases.py` as written, a thin FastAPI route, the Next.js `/qa` page with the real component set.
- **Stub:** auth (prototype runs locally without sign-in), the Sprint QA tab (renders the existing component as-is).

## Integration outline

1. Metrics module, rules JSON and unit tests (seeded database: windows, skips, fold, caught dedupe, QATL/DISREGARD exclusion, sub-tasks, bands, before-first-window).
2. API route and API test (shape, viewer_qa access).
3. Charts: the stacked/grouped bar export.
4. The DefectsByRelease view and its tests.
5. The EscapeRate view and its tests.
6. Qa.tsx tabs with URL state, the regression panel removed, the page prefetch, and Qa.test.tsx updated.
7. Seam check: the live database matches the README numbers, plus the full Python and web suites and typecheck.
