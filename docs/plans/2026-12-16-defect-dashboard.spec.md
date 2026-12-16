# Spec: defect dashboard on the QA page

## Intent

The MD Defect Dashboard is a static HTML file. Someone rebuilds it by hand from a Jira pull (`MD_Defect_Dashboard_build_kit`), so it goes stale and lives outside the app. QA and delivery leads want the same two views live on `/qa`, computed from the Jira data the app already syncs, with the kit's numbers as the reference.

## Goals

- `/qa` shows **Defects by release** and **Escape rate** views. They use the kit's rules from its README ("How the numbers are calculated").
- Numbers come from the synced database at request time. There's no separate pull, no build step and no Jira call.
- Every count opens the list of tickets behind it, with links to Jira.
- The existing sprint and month QA panels stay, in their own view.

## Non-goals

- No writes to Jira. No new Jira API calls in the sync.
- No admin UI for release overrides in this feature. They live in a checked-in JSON file.
- The kit's "changes since previous pull" report and staleness banner are not ported.
- No per-person numbers.

## Constraints

- Read-only over `work_item`, `property` and `link`. No migration.
- `/api/qa` keeps its current response shape, and `/api/qa/export.csv` keeps its current output.
- `viewer_qa` can reach the new endpoint (it's under `/api/qa/`), with no allowlist change.
- The UI is built from `@astryxdesign/core` and recharts, following web/AGENTS.md (no raw div, tokens only, Badge for counts only).

## Done looks like

| # | Check |
|---|---|
| A1 | `GET /api/qa/releases` returns releases, the per-major escape rows and the defect list. On the live database, the caught and escaped counts for 3.30.0–3.41.0 equal the kit README table (31/9, 32/36, 68/16, 15/11, 17/4, 10/11, 21/16, 11/15, 11/21, 19/16, 16/7). |
| A2 | DISREGARD defects are counted nowhere. Defects created before the first window are listed apart and counted in no release. |
| A3 | The release list is released, dated, numeric fix versions from 2026-01-01 to today, with names normalized (`3.42` becomes `3.42.0`, a trailing `(note)` is dropped). Skips are applied (3.32.0, 3.41.3, 3.30.01, 3.29.01). The newest window is marked current. |
| A4 | Caught = tickets linked to the release's regression trackers (pinned, plus summary `3.XX regression[ round N| lite]` Stories), plus their sub-tasks. `QATL-*`, DISREGARD and the trackers themselves are excluded. Duplicates are removed per release. 3.32 trackers fold into 3.33.0. |
| A5 | Escape rate = escaped ÷ (caught + escaped). Bands: red ≥45%, amber 25–45%, green <25%. The current window is shown but left out of the totals. |
| A6 | Defects by release: KPIs (total, SP, MoveDocs %, C3 %, most defects), a stacked-by-origin chart, origin and status breakdowns, and a release table. The table toggles between every release (collapsible families, Expand/Collapse all) and majors only. |
| A7 | Escape rate: KPIs (majors tracked, caught, escaped, overall rate with band), a rate-by-release chart, a caught-vs-escaped chart, a per-release table with a completed-windows total row, and a methodology note. |
| A8 | Clicking any count lists its tickets: key (linked to Jira), summary, status, and origin/SP or link-via. |
| A9 | The view is kept in the URL (`?view=defects|escape|sprints`). Reload keeps the tab. |
| A10 | Existing Python and web tests pass, and `npm run typecheck` is clean. |

## Decided

- Endpoint `GET /api/qa/releases`, module `delivery_analysis/metrics/defect_releases.py`.
- Rules file `delivery_analysis/metrics/defect_release_rules.json` holds the kit's `settings.json` content: `jira_site` (for browse links), `year_start`, `fields`, `release_overrides`, `regression_tickets`.
- Releases come from `fix_versions`/`versions` properties on synced MD tickets. Per version id, the copy on the most recently fetched ticket wins.
- A defect's window uses its created date in `report_tz`.
- Views are `TabList` tabs on `/qa`. The old "Regression bugs by release" panel is removed; the Escape rate view replaces it.

## Left to the builder / plan

- The exact chart components, and whether the rate badge is a Token or a StatusDot.
- The JSON field names inside the response, as long as they match between the API and the UI tests.

## Diagrams

```mermaid
flowchart LR
  S[(SQLite: work_item, property, link)] --> M[metrics/defect_releases.py]
  R[defect_release_rules.json] --> M
  M --> A["GET /api/qa/releases"]
  A --> P["/qa page"]
  P --> T1[Defects by release]
  P --> T2[Escape rate]
  P --> T3["Sprint QA (existing panels)"]
```
