<p align="center">
  <img src="docs/assets/logo.svg" alt="Delivery Analytics: a factory built from equations" width="760">
</p>

<h1 align="center">Delivery Analytics</h1>

<p align="center"><b>What did each developer deliver, what did the AI cost, and was it worth it?</b><br>
A local app that turns Bitbucket, Jira and Claude Code usage into one number per person: <i>impact per dollar</i>.</p>

---

## What it does

Counting commits and pull requests does not show who moved the product forward, and it gets *less* useful once people work with AI tools, because volume rises for everyone. Delivery Analytics measures what was **delivered**:

- **Delivery.** A finished ticket is worth its story points, scaled by how much of the codebase the change touched, and credited to the people whose pull requests delivered it.
- **Participation.** A review comment that made the author change the code earns the reviewer a share of that pull request. Approvals count for half a comment.
- **Cost.** Claude usage is attributed to the tickets a person worked on, so you can read **impact per dollar**.
- **Trend.** Rolling 30-day charts against a team median, so one large ticket does not hide a quiet month.

It runs on your machine, reads from Bitbucket, Jira and Anthropic, never writes to them, and answers on localhost only. It is a **calibration aid for check-ins, not a verdict**: it cannot see pairing, mentoring, prompt quality or how someone takes feedback.

```mermaid
flowchart LR
    BB[Bitbucket<br>commits, PRs, review comments] --> S[(SQLite)]
    JI[Jira<br>tickets, story points, status history] --> S
    CL[Claude usage<br>cost per person per day] --> S
    GIT[Local read-only clone<br>tree-sitter import graph] --> S
    S --> M[Impact model]
    M --> UI[Browser app<br>people, charts, rankings]
    M --> CSV[CSV export]
```

## How impact is calculated

Every ticket with story points is valued, then shared between the pull request authors (**Delivery**) and the reviewers whose comments led to a change (**Participation**).

**Impact = Delivery + Participation** &nbsp;·&nbsp; **Impact per dollar = Impact / Claude cost**

```
File weight          w(f)  = 1 + log2(1 + number of files that import f) + 1 if f is an entry or root file
Relative weight      r(f)  = w(f) / median file weight in the repository
Ticket scope         S(t)  = sum of w(f) over each distinct file changed by the ticket's pull requests
Scope factor         F(t)  = S(t) / median ticket scope over the previous 90 days   (1 with fewer than 5 tickets)
Ticket value         V(t)  = story points x F(t)
Pull request value   V(p)  = V(t) x S(p) / sum of S over the ticket's pull requests

For each review comment that led to a change in the code:
  Reviewer credit    0.05  x V(p) x r(f)     (one reviewer's total on a pull request is capped at V(p))
  Author penalty     0.005 x V(p) x r(f)

Delivery(P)       = sum over pull requests P authored of  V(p) x max(0, 1 - 0.005 x sum r(f))
Participation(P)  = sum over others' pull requests of     V(p) x min(1, 0.05  x sum r(f))
```

In plain words: a change to a file that many others import is worth more than a change to a leaf file; fixing a reviewer's catch in a core file costs more than in a leaf file; and a commit is not impact, a pull request is. A comment counts as acted on when a later commit changes the same file within 10 lines of it before the pull request closes.

**Who gets the points.** Jira `Dev1` and `Dev2` first: when both are set and differ, `Dev1` gets 75% and `Dev2`, usually the reviewer, 25%; one alone gets the whole ticket. Then Claude-era evidence, then linked pull request authors, then the assignee. A ticket counts from the first time it reached **Dev Done** or later, and the Jira sync also pulls tickets from other projects when a team member is Dev1, Dev2, QA1 or QA2.

**QA points** are separate. The same delivered tickets credit their Jira `QA1` and `QA2` people (half each when both are set and differ) in their own **QA points done** column, so testers' work shows without lowering anyone's developer velocity.

Reviewing is also reported separately: **PRs reviewed** (others' pull requests where you left at least one comment) and **Review value** (comments plus half a point per approval).

## What you get

| Screen | What it shows |
|---|---|
| **People** | Opens the Person view on the last person you looked at; "All people" opens the sortable matrix of Impact, Delivery and Participation |
| **Person** | A person dropdown, rolling 30-day charts against the team median (impact, delivery, participation, impact per dollar, speed, durability, PRs reviewed, review value), a "Who counts as the team?" picker, CSV download, and the tickets and pull requests behind each number |
| **Dashboard** | Throughput, time to merge, lead time, review load and work in progress |
| **Rankings** | Team members ordered by any metric, with trend and sample size |
| **Selection, Teams, Sources, Settings** | Choose repositories and projects, edit teams, see sync status, review settings (credential names only) |

## QA dashboard

The **QA** page (`/qa`) shows three numbers for Jira project MD from 2026-06-01 to today, by sprint,
month and release only, never by person.

| Number | How it is counted |
|---|---|
| QA fail rate (per sprint) | Stories that reached In QA, and the share moved from Ready for QA or In QA back to In Progress, To Do or Code Review. Also Sub-bugs per tested Story. |
| Escape defect rate (per sprint and month) | Defects ÷ (Defects + Bugs + Sub-bugs) created during the sprint or month. |
| Regression bugs (per release) | Bugs linked by any link type to the release's `X.XX Regression` stories (rounds and "lite" included), whenever the bug was filed. |

A ticket counts in the last sprint in its Sprint field. Status names, the sprint prefix and the title
pattern are constants at the top of `delivery_analysis/metrics/qa.py`. `/api/qa/export.csv` downloads the
same tables. **Save as PDF** on the page prints a clean copy (no menu, light colours, one chart per page
section) through the browser's print dialog.

## Delivery page

`/delivery` shows one weekly chart: **bad + worst incidents per N merged PRs, 4-week rolling** (solid line,
left axis) against **merged PRs per week** (dotted line, right axis). An incident is an MD `Defect` (not
DISREGARD) with Jira priority Highest or High, counted by the week it was created; set
`INCIDENT_PRIORITIES` (comma-separated) to change the priorities. Merged PRs are Bitbucket pull requests by
merge week. The rate for a week is incidents in that week and the three before it, divided by merged PRs in
the same four weeks, times N. The slider picks N (1–100, default 5) and keeps it in the URL (`?per=10`).
The series ends at the last full week. API: `GET /api/delivery/incidents?weeks=52&per=5` (weeks 4–156,
per 1–10000, anything else is 400). The `viewer_delivery` role sees this page and the QA pages only.

## Quick start

You need [uv](https://docs.astral.sh/uv/) and `git`. The project pins **Python 3.13** because the tree-sitter packages have no wheels for newer versions yet; the package supports 3.9 and later and falls back to flat file weights without tree-sitter.

```
uv sync
cp .env.example .env                       (Windows: copy), then fill in the values
uv run delivery-analysis doctor            shows which credentials are present (names only)

uv run delivery-analysis repos add bitbucket:WORKSPACE/REPO     select a repository (checks access first)
uv run delivery-analysis projects add jira:KEY                  select a Jira project (or use the app's Selection page)
uv run delivery-analysis teams discover --repo bitbucket:REPO --save NAME   build a team from commits

uv run delivery-analysis sync              sync every configured source
uv run delivery-analysis code build        clone, build the code graph, rebuild impact
uv run delivery-analysis serve             start the API on http://127.0.0.1:8000 (API only; see Development for the pages)
```

### Development and build

The pages are a Next.js app (React 19 and Astryx) in `web/`. Node 22.13 or later is required.

```
scripts/dev.sh                             FastAPI on 8001 and Next dev on http://localhost:8000
cd web && npm ci && npm run build          production build (standalone output in web/.next/standalone)
cd web && npx vitest run                   frontend tests
RUN_SLOW=1 uv run pytest tests/test_start_script.py     smoke test of scripts/start.sh (needs the build)
```

| Variable in `.env` | Used for |
|---|---|
| `BITBUCKET` (and optional `BITBUCKET_WORKSPACE`) | Atlassian API token with `read:repository:bitbucket` and `read:pullrequest:bitbucket`; also used by git to clone |
| `ATLASSIAN`, `ATLASSIAN_EMAIL` (and `JIRA_BASE_URL`) | Jira read access; a scoped token needs `JIRA_BASE_URL=https://api.atlassian.com/ex/jira/<cloudId>` |
| `ANTHROPIC_ADMIN` (or `ANTHROPIC`) | Claude usage and cost; the Enterprise per-user cost report needs the `read:analytics` scope |
| `BITBUCKET_BUDGET` (optional) | Bitbucket requests per sync, default 900, at most 20000. Pull request detail costs about 4 requests each, so raise it to clear a backlog in fewer syncs. The client still slows down and stops when Bitbucket rate limits the token. For one run only, use `backfill --budget N`, or `backfill --until-done` (see below). |

Values are never printed or stored by the app. Data lives in `delivery.sqlite` in the results folder (`GITHUB_ANALYSIS_RESULTS`, default `~/github-analysis-results`); clones sit beside it, read-only. Tests: `uv run pytest` (no network, no real credentials, made-up people only).

## AI uplift dashboard

The **AI uplift** page (`/uplift`) compares each direct report's delivery before and after their Day 0.

1. Set each direct report's level and Day 0 (replace `NAME` with the person's name as it appears in the app):
   ```
   uv run delivery-analysis cohort set "NAME" --level Mid --day0 YYYY-MM-DD
   ```
2. Fetch deeper history once, then rebuild the code graph:
   ```
   uv run delivery-analysis backfill --days 450
   uv run delivery-analysis code build
   ```
3. With `uv run delivery-analysis serve` running, open http://127.0.0.1:8000/uplift.

The graphs use 30-day blocks around Day 0. For each block they show the median and average of everyone in the cohort, and for the person the median and average before and after Day 0.

A backfill does not fetch stored history again. Each sync records the date range it fetched. A backfill uses those ranges, plus any earlier backfill, to find which parts of the requested window are stored:

- **No gaps:** only new data is read.
- **A hole:** reading starts at the first hole, so older stored history isn't read again.
- **Nothing stored:** the whole window is read.

For Bitbucket data fetched before ranges were recorded, three weeks or more without a stored pull request counts as a hole.

Sources that are not set up keep their saved position. Use `--force` to fetch everything again.

To clear a large backlog in one go, run `uv run delivery-analysis backfill --only bitbucket --until-done`. It drops the request budget and paces itself against Bitbucket's rate limit:

- each time Bitbucket says to wait, it waits (Retry-After, else a pause that grows to 5 minutes) and then carries on;
- near the limit, it spreads its calls out;
- it stops when everything is fetched or after `--max-hours` (default 8); whatever is left carries over.

Only one sync runs at a time on a database. While a backfill or `sync` runs, the app's refresh is skipped and says so; a `sync` or backfill started meanwhile waits for the other to finish, for up to 2 hours.

A run cut short by the Bitbucket request budget continues on the next run. Repositories that haven't finished syncing go first, so another repository's backlog can't use up the budget.

On the AI uplift and AI year graphs, a block or month where nobody in the comparison group has anything shows as **no data**, not 0. It is left out of the before and after figures. It usually means the selected repositories, or the fetched history, don't cover that stretch.

### AI year

The **AI year** page (`/ai-year`) shows each direct report's last twelve calendar months, split at their AI start. The AI start is their first day with Claude cost. The month the AI start falls in counts as since AI.

- **Graphs:** story points, PRs merged and reviews given, with the same lines and Compare against picker as AI uplift.
- **By sprint:** the switch swaps calendar months for the sprints of the Jira board most of the person's tickets were sprinted on, over the last year. The comparison group is measured over the same sprints, the sprint of the AI start counts as since AI, and the running sprint stays out of the medians. Sprint dates come from each ticket's sprint field and are refreshed after every sync.
- **AI effect:** for each graph, the change from before to since AI, next to the comparison group's change.
- **Expectations:** the level expectations, judged separately on Before AI and Since AI, with the 30/60/90 verdict words.

A person with no linked Claude use is shown for the whole year, with no before-and-after split.

## What building it taught us

1. **Participation belongs inside impact.** Reviewing that changes the code is part of what gets delivered.
2. **Platform counts are the wrong headline.** Aggregate impact beats "PRs merged" or "commits".
3. **Review evidence is thin.** In the repository we measured, 87 to 100 percent of each person's review events were approvals, and fewer than one comment in twenty led to a code change. Participation is small and noisy.
4. **Counting rules decide the answer.** Counting from Dev Done and crediting Dev1 and Dev2 brought the app within 8 points of a delivery director's velocity table for all six people checked.
5. **Work outside the selected repositories is invisible**, unless a person is Dev1 or Dev2 on the ticket.
6. **AI trailers on commits measure a tool setting as much as behaviour.** Compare a person with their own earlier self, never as a score.
7. **The app measures the project it lives in.** Tickets that describe the app carry story points and can move the numbers they describe.
8. **Recent weeks look low**, because work waiting in Dev Done is understated until it moves on.

More in [docs/](docs/README.md) and [AGENTS.md](AGENTS.md).

## Hosting (container / Azure App Service)

The hosted app asks everyone to sign in with an email and password, and only people on its allowlist can use it. Login is on whenever `PUBLIC_HOSTS` is set; on a laptop (no `PUBLIC_HOSTS`) the app stays open on localhost as before.

- **First administrator.** On its first start with login on, the app creates `admin@localhost` with a one-time password and prints it to the console log (in Azure, `AppServiceConsoleLogs` in Log Analytics: search for `Created the administrator`). Sign in with it and choose your own password (at least 12 characters). It is printed only while no administrator exists. Or, from the container console, run `delivery-analysis users add you@company.com --admin`.
- **Everyone else.** The administrator adds people on the **Users** page (`/admin/users`). Each new person gets a one-time password, shown once, to pass on; they choose their own at first sign-in. **Reset** gives a new one-time password and signs the person out; **Remove** takes them off the list and signs them out at once. Emails are compared case-insensitively.
- Anyone else sees "Wrong email or password, or this email is not authorised". A signed-in person who is not the administrator sees a "Not authorised" page on `/admin/*`, and every `/api/*` call is refused by FastAPI itself (401 signed out, 403 not allowed), not only hidden in the pages.
- **Roles.** Each person has one role: `admin` (everything, including Admin), `viewer_all` (the default: every page except Admin), `viewer_qa` (only the QA pages, Selection and their own password; everything else is refused with "You are not authorised to view this.") and `viewer_delivery` (the Delivery page plus everything `viewer_qa` sees; they land on `/delivery`). The administrator picks the role on the **Users** page. From the console: `delivery-analysis users add qa@corp.example --role viewer_qa`; `--admin` is shorthand for `--role admin`, and combining `--admin` with another role is an error.
- **Bootstrap administrator.** Instead of the printed `admin@localhost` password, set the App Service settings `BOOTSTRAP_ADMIN_EMAIL` (for example `admin@corp.example`) and `BOOTSTRAP_ADMIN_PASSWORD` (a short password such as `admin` works but is weak, so set a strong one on the hosted app or change it after the first sign-in). At start-up the app creates that administrator only when no admin exists yet; it never changes an existing account. Remove the password setting once you have signed in.
- From the console: `delivery-analysis users list` (shows each role), `users reset EMAIL`, `users remove EMAIL`.
- Sessions last 7 days and are stored in the database (only a hash of the cookie). Five wrong passwords for one email lock it for 15 minutes.
- App Service Authentication (Easy Auth) is not needed for this login; if it stays on, people sign in twice.

`Dockerfile` builds the web app: `podman build -t delivery-analytics .`, then `podman run -p 8000:8000 -v da-data:/home/data delivery-analytics`. The container runs two processes under `scripts/start.sh`: the Next server on port 8000 (pages, and a rewrite of `/api/*`) and FastAPI on `127.0.0.1:8001` (API only). If either stops, the script stops the other and exits non-zero, so the host restarts the container. The database is kept in `/home/data`. Set these app settings:

| Setting | Value |
|---------|-------|
| `PUBLIC_HOSTS` | Hostnames the app answers on over https, comma separated, for example `delivery.movedocs.com,<app>.azurewebsites.net` |
| `WEBSITES_PORT` | `8000` |
| `WEBSITES_ENABLE_APP_SERVICE_STORAGE` | `true`, so the database survives restarts |
| `ATLASSIAN`, `ATLASSIAN_EMAIL`, `JIRA_BASE_URL`, `BITBUCKET`, `BITBUCKET_WORKSPACE`, `ANTHROPIC`, `ANTHROPIC_ADMIN` | As in `.env.example`, ideally Key Vault references |
| `LOGIN_REQUIRED` | Optional. `1` forces the sign-in on (also on a laptop), `0` turns it off. Default: on when `PUBLIC_HOSTS` is set |
| `LOG_LEVEL` | Optional. `INFO` (default) logs each refresh, each repository or project synced with its counts, Bitbucket budget use and rate-limit waits; `DEBUG` adds per-batch detail. Credential values are replaced with `***` |
| `BACKFILL_DAYS` | Optional. A whole number from 1 to 3650, for example `400`: at start, fetches that many days (here a year and more) of Jira and Bitbucket history in the background, skipping what is stored. Its output is prefixed `backfill:` in the console log. Remove the setting once it is done |
| `BACKFILL_MAX_HOURS` | Optional. Time limit for that backfill. Default `8` |

`delivery-analysis serve` writes sync progress to stdout, so it appears in the container console log (in Azure, `AppServiceConsoleLogs` in Log Analytics). A quiet stretch during a sync is explained by a `still syncing` line every minute, a `rate limited ... waiting` line, or a `stopped early` reason on the repository's summary line.

`scripts/start.sh` creates a random `INTERNAL_API_TOKEN` at each start and gives it to both processes: the Next server's own page renders use it to read from FastAPI, and the Next `/api` proxy drops any copy a browser sends. You do not need to set it.

Teams and the AI uplift cohort need no command line on the host. Teams are created and filled by hand on the **Teams** page. To bring over the teams, identity links and cohort you built on a laptop, run `uv run delivery-analysis teams export teams.json` there (or use **Download teams file** on the laptop's Teams page), then open the hosted app's **Setup > Teams** page and choose the file in the **Teams file** picker. The image has no PyYAML, so upload JSON. The cohort can also be edited on that page.

Run one instance only, because SQLite cannot be shared between instances. The image sets `SQLITE_JOURNAL_MODE=DELETE`, because WAL mode is unsafe on the network storage behind `/home`. `BIND_HOST` (default `127.0.0.1`, `0.0.0.0` in the image) sets the listen address.

---

## Setup and sync details

The commands above are the short path. These sections add the detail for each source.

### Teams from commit history

`delivery-analysis` builds team rosters from who actually committed, so it works for any org.

| Command | What it does |
|---------|--------------|
| `uv run delivery-analysis teams discover --repo bitbucket:REPO --since 90d` | Show who committed to the repository in the window. Saves nothing. Possible duplicates and bots are flagged |
| `uv run delivery-analysis teams discover --repo bitbucket:REPO --save NAME` | Create a team with that name and load its roster |
| `uv run delivery-analysis teams import FILE [--repo bitbucket:REPO]` | Load teams, identity links and the AI uplift cohort from a `.json` or `.yaml` file |
| `uv run delivery-analysis teams export FILE [--team NAME]` | Write teams (repositories, active members and their accounts) and the cohort to a `.json` or `.yaml` file |

After every sync (`delivery-analysis sync`, or **Refresh now** in the web app), every committer email and account without a person gets one (bots are marked excluded; an identity you linked by hand never moves). A sync never creates a team and never adds, removes or deactivates a team member: a team holds only the people you add on the **Teams** page (or import), and **Remove** there really removes. Creating a team from the web app selects its repositories and starts it empty. The `teams discover --save` command above still builds a roster from commits. `config/teams.yaml` is a local, git-ignored file; see `config/teams.example.yaml`.

The teams file is JSON (or YAML with PyYAML installed). Each team has a `name`, optional `repos` (`bitbucket:workspace/slug`) and `window_days`, and `members` with `name` and any of `emails`, `user` (GitHub login) and `accounts` (`{"bitbucket": [...], "jira": [...]}`). An optional top-level `cohort` lists people with `level` (`Mid` or `Senior`) and `day0` (`YYYY-MM-DD`). On import, a team is matched by name, then by having exactly the same repositories (so a team discovered on the hosted app takes in a laptop team of a different name), and is otherwise created; a repository that is not selected in that app is skipped with a message. People are matched by any email or account and linked by hand (discovery never moves those links); cohort entries are matched by email or account, then by exact name. The whole file is checked before anything is written. Importing the same file again changes nothing.

In the web app, **Setup > Teams** has the same flow: **Download teams file** saves the export, the **Teams file** picker imports a `.json` file, and **AI uplift cohort** lists the cohort and adds (person, level, Day 0) or removes people, like `cohort set`, `cohort list` and `cohort remove`.

### Bitbucket sync

`delivery-analysis` can sync commits, pull requests, and review activity from Bitbucket Cloud into the local database.

1. Create an Atlassian API token with `read:repository:bitbucket` and `read:pullrequest:bitbucket` and put it in `.env` as `BITBUCKET`. Optionally set `BITBUCKET_WORKSPACE` so you can use bare repo names (see `.env.example`).
2. Select a repository (this checks access first): `uv run delivery-analysis repos add bitbucket:WORKSPACE/REPO`
3. Sync: `uv run delivery-analysis sync --source bitbucket`
4. See status and detail progress: `uv run delivery-analysis repos list`
5. Build a team from the commits: `uv run delivery-analysis teams discover --repo bitbucket:REPO --save TeamName`
6. Clone the repository and build the code-weighted impact: `uv run delivery-analysis code build` (add `--repo bitbucket:REPO` for one repository). It clones read-only into the results folder, reads which files each commit changed, weighs files with a tree-sitter import graph, and rebuilds the impact tables. Review comments are fetched with the pull request detail, one request per pull request, so a first backfill of a large repository takes about one budgeted run.

The first sync covers the last 90 days. Pull request detail (merge time, review comments and approvals, file counts) is fetched in budgeted batches, newest first, so large repositories fill in over several syncs without hitting Bitbucket's rate limit. `repos list` shows how far detail has got. Assigned reviewers and whether each has approved are stored on every pull request.

### Jira sync

`delivery-analysis` can sync issues, status history, story points and issue links from a Jira Cloud project into the local database.

1. Put an Atlassian API token in `.env` as `ATLASSIAN` and the account email as `ATLASSIAN_EMAIL` (`JIRA_BASE_URL` defaults to `https://YOUR-SITE.atlassian.net`; a scoped token needs `https://api.atlassian.com/ex/jira/<cloudId>`).
2. Select a project (this checks access, picks the story points field by how many issues fill it, and seeds the status map). In the web app, open **Setup > Selection**, enter the project under **Jira projects** and choose **Add project**; it accepts a key (`MD`), `jira:MD`, an issue key (`MD-123`) or a Jira link such as `https://YOUR-SITE.atlassian.net/browse/MD-123` or `.../jira/software/projects/MD/boards/1`. **List Jira projects** shows the projects the token can see, and **Story points field** overrides the detected field. From the command line: `uv run delivery-analysis projects add jira:MD`
3. Map any status the defaults do not know: on the Selection page choose **Statuses** next to the project and pick a category for each status, or run `uv run delivery-analysis projects map jira:MD "Some Status" in_review` (categories: `todo`, `in_progress`, `in_review`, `done`, `dropped`). A sync stops with the list of unmapped statuses until they are mapped.
4. Sync: `uv run delivery-analysis sync --source jira`, then `uv run delivery-analysis projects list` to see status, issue count and points field.

`COMPLETED` is done and `DISREGARD` is `dropped` (never counted as done). Cycle time starts at the first `In Progress`. Epics, Initiatives and sub-tasks are stored but flagged `counts_for_impact = 0`. Pull requests are linked to issues when the issue key (for example `MD-12`) appears in the title or branch name; the sync prints "N of M pull requests have an issue key".

Points follow the delivery director's velocity rule: the Jira `Dev1` and `Dev2` fields are read first, a ticket counts from the first time it reached Dev Done or later, and the sync also pulls tickets from projects that are not selected when a team member is Dev1, Dev2, QA1 or QA2. QA1 and QA2 feed only the separate QA points metric. Change which statuses count as delivered with `DELIVERED_STATUSES`.

---

