"use client";

import { useState } from "react";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Heading } from "@astryxdesign/core/Heading";
import { Selector } from "@astryxdesign/core/Selector";
import { Spinner } from "@astryxdesign/core/Spinner";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Table } from "@astryxdesign/core/Table";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useApi, useWrite, recheckVersion } from "@/lib/query";
import { ago } from "@/lib/format";
import { currentText, useSyncWatch, type Activity, type RefreshState } from "@/lib/sync";

type Repo = Activity & {
  repository_id: string; workspace: string; slug: string; status: string;
  error?: string | null; last_run: string | null; detail_done: number; detail_total: number;
};
type Project = Activity & {
  project_key: string; name: string | null; project_id: string; story_points_field: string | null;
  status: string; error?: string | null; last_run: string | null; issues: number; unmapped: string[];
};
type StatusRow = { name: string; category: string | null };
type Source = Activity & {
  connector: string; label: string; scope: string; status: string; error?: string | null;
  failed?: boolean; last_run: string | null;
};
type Refresh = RefreshState;
type Settings = {
  report_tz: string; window_days: number; overlap_hours: number; refresh_after_minutes: number;
  database: string; credentials: Record<string, boolean>;
};

function Note({ children }: { children: React.ReactNode }) {
  return <Text type="supporting" as="p">{children}</Text>;
}

function Failure({ error }: { error: unknown }) {
  return <Banner status="error" title={(error as Error).message} />;
}

/** A row's sync status: a spinner while it syncs, "Queued" while the running refresh has yet to reach it. */
function SyncStatus({ row, failed }: { row: Activity & { status: string; error?: string | null }; failed: boolean }) {
  if (row.syncing) {
    return (
      <HStack gap={1} align="center">
        <Spinner size="sm" aria-label="Syncing" />
        <Text>Syncing…</Text>
      </HStack>
    );
  }
  if (row.queued) return <Text type="supporting">Queued</Text>;
  return <Text color={failed ? "accent" : "primary"}>{row.status + (row.error ? ": " + row.error : "")}</Text>;
}

/** The add box's note: a spinner beside "Checking…" while the server checks access. */
function AddNote({ message, busy }: { message: string; busy: boolean }) {
  if (!message) return null;
  return (
    <HStack gap={1} align="center">
      {busy ? <Spinner size="sm" shade="subtle" aria-label="Checking" /> : null}
      <Text type="supporting">{message}</Text>
    </HStack>
  );
}

export function SelectionView() {
  const repos = useApi("/api/repos");
  useSyncWatch("/api/repos");
  const write = useWrite();
  const [text, setText] = useState("");
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);
  const list = (repos.data as { repos: Repo[] } | undefined)?.repos;

  async function add() {
    const value = text.trim();
    if (!value) return;
    setMessage("Checking…");
    setFailed(false);
    try {
      const r = (await write("/api/repos", "POST", {
        repo: value.indexOf(":") > 0 ? value : "bitbucket:" + value,
      })) as { workspace: string; slug: string };
      setMessage(`Added ${r.workspace}/${r.slug}.`);
      setText("");
    } catch (e) {
      setMessage((e as Error).message);
      setFailed(true);
    }
  }

  async function remove(r: Repo) {
    if (!window.confirm(`Stop syncing ${r.workspace}/${r.slug}? Stored data is kept.`)) return;
    try {
      await write("/api/repos/" + encodeURIComponent(r.repository_id), "DELETE");
    } catch (e) {
      window.alert((e as Error).message);
    }
  }

  const columns = [
    {
      key: "repo",
      header: "Repository",
      renderCell: (r: Repo) => (
        <VStack>
          <Text weight="semibold">{r.workspace}/{r.slug}</Text>
          <Text type="supporting">{r.repository_id}</Text>
        </VStack>
      ),
    },
    {
      key: "status",
      header: "Status",
      renderCell: (r: Repo) => <SyncStatus row={r} failed={r.status === "failed"} />,
    },
    { key: "last_run", header: "Last sync", renderCell: (r: Repo) => ago(r.last_run) },
    { key: "detail", header: "Review detail", renderCell: (r: Repo) => `${r.detail_done} of ${r.detail_total}` },
    {
      key: "remove",
      header: "",
      renderCell: (r: Repo) => <Button label="Remove" variant="destructive" onClick={() => remove(r)} />,
    },
  ];

  return (
    <VStack gap={3}>
      <Heading level={2}>Selection</Heading>
      <Note>
        Repositories that are synced. Add one by workspace/slug, slug (with BITBUCKET_WORKSPACE set) or UUID; access is checked first.
      </Note>
      <HStack gap={2} align="end">
        <TextInput
          label="Repository"
          placeholder="workspace/repository"
          width={360}
          value={text}
          onChange={setText}
          onEnter={add}
          status={failed ? { type: "error", message } : undefined}
        />
        <Button label="Add repository" variant="primary" onClick={add} />
        {!failed ? <AddNote message={message} busy={message === "Checking…"} /> : null}
      </HStack>
      {repos.error ? (
        <Failure error={repos.error} />
      ) : list ? (
        <Table
          data={list}
          columns={columns}
          idKey="repository_id"
          emptyState={<Note>No repositories are selected yet.</Note>}
        />
      ) : null}
      <JiraProjects />
    </VStack>
  );
}

function StatusPanel({ projectKey }: { projectKey: string }) {
  const path = `/api/projects/${encodeURIComponent(projectKey)}/statuses`;
  const q = useApi(path);
  const write = useWrite();
  const data = q.data as { statuses: StatusRow[]; categories: string[] } | undefined;

  async function map(status: string, category: string | null) {
    if (!category) return;
    try {
      await write(path, "PUT", { status, category });
    } catch (e) {
      window.alert((e as Error).message);
    }
  }

  if (q.error) return <Failure error={q.error} />;
  if (!data) return <Spinner size="sm" label="Reading statuses from Jira…" />;
  const options = data.categories.map((c) => ({ value: c, label: c }));
  return (
    <VStack gap={2}>
      <Heading level={4}>Statuses in {projectKey}</Heading>
      <Note>A sync stops while any status has no category. Done counts as completed; dropped never does.</Note>
      <Table
        data={data.statuses}
        idKey="name"
        columns={[
          {
            key: "name",
            header: "Status",
            renderCell: (s: StatusRow) => (
              <Text weight={s.category ? "normal" : "semibold"} color={s.category ? "primary" : "accent"}>{s.name}</Text>
            ),
          },
          {
            key: "category",
            header: "Category",
            renderCell: (s: StatusRow) => (
              <Selector
                label={`Category for ${s.name}`}
                isLabelHidden
                placeholder="Choose…"
                options={options}
                value={s.category ?? undefined}
                onChange={(v) => map(s.name, v)}
              />
            ),
          },
        ]}
      />
    </VStack>
  );
}

function AvailableProjects({ onPick }: { onPick: (key: string) => void }) {
  const q = useApi("/api/projects/available");
  const list = (q.data as { projects: { key: string; name: string }[] } | undefined)?.projects;
  if (q.error) return <Failure error={q.error} />;
  if (!list) return <Text type="supporting">Asking Jira…</Text>;
  return (
    <Selector
      label="Projects this token can see"
      hasSearch
      width={360}
      options={list.map((p) => ({ value: p.key, label: `${p.key} – ${p.name}` }))}
      onChange={(v) => v && onPick(v)}
    />
  );
}

export function JiraProjects() {
  const projects = useApi("/api/projects");
  useSyncWatch("/api/projects");
  const write = useWrite();
  const [text, setText] = useState("");
  const [points, setPoints] = useState("");
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);
  const [browsing, setBrowsing] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const list = (projects.data as { projects: Project[] } | undefined)?.projects;

  async function add() {
    const value = text.trim();
    if (!value) return;
    setMessage("Checking…");
    setFailed(false);
    try {
      const body: Record<string, string> = { project: value };
      if (points.trim()) body.points_field = points.trim();
      const r = (await write("/api/projects", "POST", body)) as {
        project_key: string; name: string | null; unmapped: string[];
      };
      let note = `Added ${r.project_key}${r.name ? " (" + r.name + ")" : ""}.`;
      if (r.unmapped?.length) {
        note += " Map these statuses before syncing: " + r.unmapped.join(", ") + ".";
        setOpen(r.project_key);
      }
      setMessage(note);
      setText("");
      setPoints("");
    } catch (e) {
      setMessage((e as Error).message);
      setFailed(true);
    }
  }

  async function remove(p: Project) {
    if (!window.confirm(`Stop syncing ${p.project_key}? Stored data is kept.`)) return;
    try {
      await write("/api/projects/" + encodeURIComponent(p.project_key), "DELETE");
      if (open === p.project_key) setOpen(null);
    } catch (e) {
      window.alert((e as Error).message);
    }
  }

  const columns = [
    {
      key: "project",
      header: "Project",
      renderCell: (p: Project) => (
        <VStack>
          <Text weight="semibold">{p.project_key}</Text>
          <Text type="supporting">{p.name ?? ""}</Text>
        </VStack>
      ),
    },
    {
      key: "status",
      header: "Status",
      renderCell: (p: Project) => <SyncStatus row={p} failed={p.status === "failed"} />,
    },
    { key: "last_run", header: "Last sync", renderCell: (p: Project) => ago(p.last_run) },
    { key: "issues", header: "Issues", renderCell: (p: Project) => String(p.issues) },
    { key: "points", header: "Points field", renderCell: (p: Project) => p.story_points_field || "none" },
    {
      key: "unmapped",
      header: "Unmapped statuses",
      renderCell: (p: Project) => (p.unmapped.length ? p.unmapped.join(", ") : "–"),
    },
    {
      key: "actions",
      header: "",
      renderCell: (p: Project) => (
        <HStack gap={1}>
          <Button
            label={open === p.project_key ? "Hide statuses" : "Statuses"}
            onClick={() => setOpen(open === p.project_key ? null : p.project_key)}
          />
          <Button label="Remove project" variant="destructive" onClick={() => remove(p)} />
        </HStack>
      ),
    },
  ];

  return (
    <VStack gap={3}>
      <Heading level={3}>Jira projects</Heading>
      <Note>
        Jira projects whose issues are synced. Enter a project key (MD), jira:KEY, or paste any Jira link to the project or
        one of its issues. Access is checked and the story points field is picked from how many issues fill it, unless you
        name one.
      </Note>
      <HStack gap={2} align="end">
        <TextInput
          label="Jira project"
          placeholder="MD, jira:MD or https://your-site.atlassian.net/browse/MD-123"
          width={420}
          value={text}
          onChange={setText}
          onEnter={add}
          status={failed ? { type: "error", message } : undefined}
        />
        <TextInput
          label="Story points field"
          placeholder="auto-detect"
          width={200}
          value={points}
          onChange={setPoints}
          onEnter={add}
        />
        <Button label="Add project" variant="primary" onClick={add} />
        {!failed ? <AddNote message={message} busy={message === "Checking…"} /> : null}
      </HStack>
      <HStack gap={2} align="end">
        {browsing ? (
          <AvailableProjects onPick={setText} />
        ) : (
          <Button label="List Jira projects" onClick={() => setBrowsing(true)} />
        )}
      </HStack>
      {projects.error ? (
        <Failure error={projects.error} />
      ) : list ? (
        <Table
          data={list}
          columns={columns}
          idKey="project_key"
          emptyState={<Note>No Jira projects are selected yet, so the Jira sync has nothing to do.</Note>}
        />
      ) : null}
      {open ? <StatusPanel projectKey={open} /> : null}
    </VStack>
  );
}

function stateText(refresh: Refresh): string {
  if (refresh.running) {
    const now = currentText(refresh.current ?? []);
    return `Refreshing${refresh.source ? " " + refresh.source : ""}${refresh.full ? " (full)" : ""} since ${ago(refresh.started_at ?? null)}…` +
      (now ? ` now: ${now}` : "");
  }
  if (refresh.error) return "Last refresh failed: " + refresh.error;
  if (refresh.finished_at) return `Last refresh ${ago(refresh.finished_at)}: ${refresh.summary || "done"}`;
  return "No refresh has run since the app started.";
}

export function SourcesView() {
  const sources = useApi("/api/sources");
  const repos = useApi("/api/repos");
  const { running } = useSyncWatch("/api/repos");
  const write = useWrite();
  const data = sources.data as
    | { sources: Source[]; configured: string[]; waiting: string[]; refresh: Refresh }
    | undefined;
  const detail: Record<string, string> = {};
  for (const r of (repos.data as { repos: Repo[] } | undefined)?.repos ?? []) {
    detail[r.repository_id] = `${r.detail_done} of ${r.detail_total}`;
  }

  async function refresh(body: Record<string, unknown>) {
    try {
      await write("/api/refresh", "POST", body);
      await recheckVersion();
    } catch (e) {
      window.alert("Refresh failed: " + (e as Error).message);
    }
  }

  const columns = [
    { key: "connector", header: "Source" },
    { key: "label", header: "Scope" },
    {
      key: "status",
      header: "Status",
      renderCell: (s: Source) => <SyncStatus row={s} failed={Boolean(s.failed)} />,
    },
    { key: "last_run", header: "Last sync", renderCell: (s: Source) => ago(s.last_run) },
    { key: "detail", header: "Review detail", renderCell: (s: Source) => detail[s.scope] || "–" },
    {
      key: "resync",
      header: "",
      renderCell: (s: Source) => (
        <Button
          label="Full resync"
          isDisabled={running}
          onClick={() => {
            if (window.confirm(`Clear the ${s.connector} cursor and sync its whole window again?`)) {
              refresh({ source: s.connector, full: true });
            }
          }}
        />
      ),
    },
  ];

  return (
    <VStack gap={3}>
      <Heading level={2}>Sources</Heading>
      <HStack gap={2} align="center">
        <Button
          label={running ? "Refreshing…" : "Refresh now"}
          variant="primary"
          isLoading={running}
          isDisabled={running}
          onClick={() => refresh({})}
        />
        {data ? <Text type="supporting">{stateText(data.refresh)}</Text> : null}
      </HStack>
      {sources.error ? (
        <Failure error={sources.error} />
      ) : data ? (
        <>
          <Table
            data={data.sources}
            columns={columns}
            idKey={(s: Source) => s.connector + s.scope}
            emptyState={
              <Note>
                {data.configured.length ? "Nothing synced yet. Use Refresh now." : "No connectors are configured. Put BITBUCKET in .env."}
              </Note>
            }
          />
          {data.sources.length && data.waiting.length ? <Note>Not connected yet: {data.waiting.join(", ")}.</Note> : null}
        </>
      ) : null}
      <Note>
        A full resync clears a source&apos;s cursor so the next sync walks its whole window again. Stored data is kept.
      </Note>
    </VStack>
  );
}

type SettingRow = { name: string; value: string };

export function SettingsView() {
  const q = useApi("/api/settings");
  const s = q.data as Settings | undefined;
  const rows: SettingRow[] = s
    ? [
        { name: "Report time zone", value: s.report_tz },
        { name: "Default window", value: s.window_days + " days" },
        { name: "Re-sync overlap", value: s.overlap_hours + " hours" },
        { name: "Refresh after", value: s.refresh_after_minutes + " minutes (REFRESH_AFTER_MINUTES)" },
        { name: "Database", value: s.database },
        ...Object.keys(s.credentials).map((n) => ({ name: n, value: s.credentials[n] ? "present" : "missing" })),
      ]
    : [];
  return (
    <VStack gap={3}>
      <Heading level={2}>Settings</Heading>
      {q.error ? (
        <Failure error={q.error} />
      ) : s ? (
        <Table
          data={rows}
          idKey="name"
          columns={[
            { key: "name", header: "Setting" },
            { key: "value", header: "Value" },
          ]}
        />
      ) : null}
      <Note>
        Change these in .env and restart the app. Jira projects, their story points field and status mapping are set on the Selection page.
      </Note>
    </VStack>
  );
}

export function AskView() {
  return (
    <VStack gap={3}>
      <Heading level={2}>Ask</Heading>
      <Note>
        Ask questions about the data in plain language. This arrives with the MCP and Ask spec: Claude will answer using the same metrics as these screens and show the query it used.
      </Note>
    </VStack>
  );
}
