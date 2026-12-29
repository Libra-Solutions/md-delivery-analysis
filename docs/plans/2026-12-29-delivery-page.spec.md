# Spec: delivery-page

## Intent

Delivery leadership wants one view of quality against throughput: are serious production defects falling while we merge more pull requests? A new **Delivery** page shows that trend, and a new **Viewer – Delivery** role lets someone see it (and QA) without seeing the rest of the app.

## Goals

- A `/delivery` page with one dual-axis weekly chart:
  - solid line, left axis: **bad + worst incidents per 5 merged PRs, 4-week rolling**
  - dotted line, right axis: **merged PRs per week**
  - the last 5 points of the solid line carry value labels (2 decimals)
- A new role `viewer_delivery` (label "Viewer – Delivery") that can reach `/delivery`, `/qa`, and what those pages need, and nothing else.
- Admin and Viewer – All see Delivery in the side nav too. Viewer – QA does not.

## Non-goals

- No new incident source (PagerDuty, Statuspage, etc.); incidents come from Jira data already synced.
- No team filter on the chart (Jira data has no team scoping).
- No change to the QA page, existing roles' access, or existing metrics.

## Constraints

- Numbers are computed in Python, never in the browser.
- Existing API routes, role names and the viewer_qa allowlist stay as they are.
- The role CHECK constraint is SQLite; changing it needs a new migration that rebuilds `app_user` and keeps every row.
- Tests use made-up people on `*.example` domains.

## Done looks like

| # | Check |
|---|---|
| A1 | `GET /api/delivery/incidents` returns `{weeks, per, priorities, rows:[{week, merged_prs, incidents, rate}], notes}`; `week` is a Monday ISO date, oldest first, ends at the last full week. |
| A2 | `rate` for week W = incidents in W-3..W ÷ merged PRs in W-3..W × `per`, rounded to 2 decimals; `null` when that merged sum is 0. The first displayed week already has its 3 lead-in weeks. |
| A3 | An incident is a Jira `work_item` in project MD, type `Defect`, status not DISREGARD, Jira `priority` in `Highest` or `High` (override: `INCIDENT_PRIORITIES` env, comma-separated), counted by `created_at` week. Merged PRs = Bitbucket `MERGED` by `merged_at` week. |
| A4 | `weeks` query param, default 52, 4–156; `per` query param (base), default 5, 1–10000; out of range → 400. |
| A5 | A viewer_delivery user can open `/delivery` and `/qa` and their APIs; any other page sends them to Denied, any other API is 403. `/` and `/login` send them to `/delivery`. |
| A6 | Admins can create a user with role Viewer – Delivery and change a role to it (web admin screen and `delivery-analysis users add --role viewer_delivery`). Existing users keep their roles after the migration. |
| A7 | Side nav: viewer_delivery sees Delivery and QA only; admin and viewer_all see Delivery as well as everything they saw before; viewer_qa sees no Delivery link. |
| A8 | The chart shows a solid left-axis line, a dotted right-axis line (thousands not required; plain counts), a legend naming both series, and labels on the last 5 rate points. Empty data shows an empty state, not a broken chart. |
| A9 | Every existing test still passes. |

## Decided

- Role key `viewer_delivery`, label "Viewer – Delivery". Allowlist file `delivery_allowlist.json` beside `qa_allowlist.json` = QA allowlist + page `/delivery` + API prefix `/api/delivery`; mirrored in `web/lib/delivery-allowlist.ts` with a drift test.
- Endpoint `GET /api/delivery/incidents`; page `web/app/delivery/page.tsx` + client `web/components/pages/Delivery.tsx`.
- Severity mapping: Highest = worst, High = bad (Jira priority). Shown on the page as a note: "Incidents = MD Defects with priority Highest or High, by created week."

## Left to the builder / plan

- Module name for the compute function, chart component layout, test file names, migration SQL details.

## Diagrams

```mermaid
flowchart LR
  WI[(work_item + property priority)] --> C[delivery.incidents_weekly]
  CR[(change_request MERGED)] --> C
  C --> API[/GET /api/delivery/incidents/]
  API --> P[/delivery page/]
  R{role} -->|viewer_delivery| G[delivery allowlist]
  G --> P
  G --> Q[/qa page/]
```

## Addendum (2026-12-29, live data)

| # | Check |
|---|---|
| A14 | Weeks before the first week with any merged PR are not returned. `rate` is null for a week unless all 4 weeks of its window fall on or after the first *full* week of PR data (the week after the week holding the earliest merged PR). A note names the week PR data starts. With no merged PRs at all, rows are returned as before with null rates. |
| A15 | Value labels on the last 5 rate points are drawn vertically (rotated -90°) so neighbouring labels never overlap. |
