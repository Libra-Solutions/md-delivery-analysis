"use client";

import { useEffect, useState } from "react";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { Heading } from "@astryxdesign/core/Heading";
import { Selector } from "@astryxdesign/core/Selector";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Table } from "@astryxdesign/core/Table";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { loadFresh, useApi, useWrite } from "@/lib/query";
import { useOptimisticHide } from "@/lib/optimistic";
import { useFilters, useSetParam } from "@/lib/filters";
import { Cohort, TeamsFile } from "@/components/pages/TeamsData";

type TeamRow = {
  team_id: string; name: string; repos: { repository_id: string; name?: string }[];
  members: { active: number; inactive: number; excluded: number };
};
type Repo = { repository_id: string; slug: string };
type Member = {
  person_id: string; name: string; status: string; manual?: boolean;
  last_commit: string | null; emails: string[];
};
type TeamDetail = {
  team_id: string; name: string; members: Member[];
  possible_duplicates: { name_a: string; name_b: string; reason: string }[];
};
type Unmapped = { source: string; account: string; name_hint?: string | null; activity: number };
type Person = { person_id: string; name: string };
type DupPerson = { person_id: string; name: string; emails: string[]; accounts: string[]; teams: string[]; cohort: boolean };
type DupGroup = { name: string; people: DupPerson[] };
type MergeRow = {
  merge_id: string; kept_id: string; kept_name: string | null; merged_id: string; merged_name: string | null;
  merged_at: string; accounts: string[];
};
type Membership = { person_id: string; name: string; teams: { team_id: string; name: string }[] };

function Note({ children }: { children: React.ReactNode }) {
  return <Text type="supporting" as="p">{children}</Text>;
}

function Failure({ error }: { error: unknown }) {
  return <Banner status="error" title={(error as Error).message} />;
}

function fail(e: unknown) {
  window.alert((e as Error).message);
}

function TeamList({ teams }: { teams: TeamRow[] }) {
  const setParam = useSetParam();
  const write = useWrite();
  const { team } = useFilters();
  const { hidden, removeWith } = useOptimisticHide();
  const shown = teams.filter((t) => !hidden.has(t.team_id));

  async function remove(t: TeamRow) {
    if (!window.confirm(`Delete team "${t.name}"? Its people and their accounts are kept.`)) return;
    try {
      await removeWith(t.team_id, () => write("/api/teams/" + encodeURIComponent(t.team_id), "DELETE"));
      if (team === t.team_id) setParam("team", "");
    } catch (e) {
      fail(e);
    }
  }

  const columns = [
    {
      key: "name",
      header: "Team",
      renderCell: (t: TeamRow) => <Button label={t.name} variant="ghost" onClick={() => setParam("team", t.team_id)} />,
    },
    { key: "repos", header: "Repositories", renderCell: (t: TeamRow) => t.repos.map((r) => r.name || r.repository_id).join(", ") },
    { key: "members", header: "Members", renderCell: (t: TeamRow) => String(t.members.active + t.members.inactive) },
    { key: "delete", header: "", renderCell: (t: TeamRow) => <Button label="Delete" onClick={() => remove(t)} /> },
  ];
  return (
    <Table
      data={shown}
      columns={columns}
      idKey="team_id"
      emptyState={<Note>No teams yet. Create one below from the selected repositories.</Note>}
    />
  );
}

function CreateTeam({ repos }: { repos: Repo[] }) {
  const write = useWrite();
  const setParam = useSetParam();
  const [name, setName] = useState("");
  const [off, setOff] = useState<Record<string, boolean>>({});
  const [message, setMessage] = useState("");
  const [failed, setFailed] = useState(false);

  async function create() {
    const chosen = repos.filter((r) => !off[r.repository_id]).map((r) => "bitbucket:" + r.repository_id);
    setFailed(false);
    try {
      const r = (await write("/api/teams", "POST", { name, repos: chosen })) as { team_id: string; summary: string };
      setMessage(r.summary);
      // Load the new list first: the list shows the team at once and the header does not drop it as unknown.
      await loadFresh("/api/teams").catch(() => undefined);
      setParam("team", r.team_id);
    } catch (e) {
      setMessage((e as Error).message);
      setFailed(true);
    }
  }

  return (
    <VStack gap={2}>
      <Heading level={3}>Create a team</Heading>
      <HStack gap={3} align="end" wrap="wrap">
        <TextInput label="Team name" placeholder="Team name" width={260} value={name} onChange={setName} />
        {repos.map((r) => (
          <CheckboxInput
            key={r.repository_id}
            label={r.slug}
            value={!off[r.repository_id]}
            onChange={(checked) => setOff({ ...off, [r.repository_id]: !checked })}
          />
        ))}
        <Button label="Create from these repositories" variant="primary" onClick={create} />
      </HStack>
      {message ? failed ? <Banner status="error" title={message} /> : <Text type="supporting">{message}</Text> : null}
    </VStack>
  );
}

function Members({ teamId }: { teamId: string }) {
  const detail = useApi("/api/teams/" + encodeURIComponent(teamId));
  const everyone = useApi("/api/people");
  const write = useWrite();
  const team = detail.data as TeamDetail | undefined;
  const [adding, setAdding] = useState<string | null>(null);
  const { hidden: removed, removeWith, unhide } = useOptimisticHide();
  const key = (personId: string) => teamId + ":" + personId;
  // Rosters are fully manual: Remove deletes the row. Legacy "excluded" rows from older syncs stay hidden.
  const members = (team?.members ?? []).filter((m) => m.status !== "excluded" && !removed.has(key(m.person_id)));
  const onTeam = new Set(members.map((m) => m.person_id));
  const others = ((everyone.data as { people: Person[] } | undefined)?.people ?? []).filter((p) => !onTeam.has(p.person_id));

  async function addPerson() {
    if (!adding) return;
    unhide(key(adding));
    try {
      await write(`/api/teams/${encodeURIComponent(teamId)}/members/${encodeURIComponent(adding)}`, "POST", { status: "active" });
      setAdding(null);
    } catch (e) {
      fail(e);
    }
  }

  async function remove(m: Member) {
    try {
      await removeWith(key(m.person_id), () =>
        write(`/api/teams/${encodeURIComponent(teamId)}/members/${encodeURIComponent(m.person_id)}`, "DELETE"),
      );
    } catch (e) {
      fail(e);
    }
  }

  const columns = [
    { key: "name", header: "Person", renderCell: (m: Member) => m.name },
    { key: "last", header: "Last commit", renderCell: (m: Member) => (m.last_commit ? m.last_commit.slice(0, 10) : "–") },
    { key: "emails", header: "Emails", renderCell: (m: Member) => m.emails.join(", ") },
    {
      key: "act",
      header: "",
      renderCell: (m: Member) => <Button label="Remove" onClick={() => remove(m)} />,
    },
  ];

  return (
    <VStack gap={2}>
      <Heading level={3}>{team ? "Members of " + team.name : "Members"}</Heading>
      {detail.error ? <Failure error={detail.error} /> : null}
      {team ? (
        <HStack gap={2} align="end" wrap="wrap">
          <Selector
            label="Add person"
            placeholder="Choose a person"
            value={adding ?? undefined}
            onChange={(v) => setAdding(v ?? null)}
            options={others.map((p) => ({ value: p.person_id, label: p.name }))}
            width={260}
          />
          <Button label="Add to team" variant="primary" onClick={addPerson} isDisabled={!adding} />
        </HStack>
      ) : null}
      {team ? <Table data={members} columns={columns} idKey="person_id" /> : null}
      {team && team.possible_duplicates.length ? (
        <VStack>
          <Note>Possible duplicates (merge with the teams CLI if they are the same person):</Note>
          {team.possible_duplicates.map((d, i) => (
            <Text key={i}>{`${d.name_a} and ${d.name_b} (${d.reason})`}</Text>
          ))}
        </VStack>
      ) : null}
    </VStack>
  );
}

function UnmappedRow({ u, team, teams, removeWith }: {
  u: Unmapped; team: string; teams: { team_id: string; name: string }[];
  removeWith: (id: string, action: () => Promise<unknown>) => Promise<void>;
}) {
  const write = useWrite();
  const [picked, setPicked] = useState<string | null>(null); // null: follow the header team
  const joinTeam = picked ?? team;

  async function add() {
    try {
      // The row leaves the list at once (the account is mapped); it comes back if the call fails.
      await removeWith(u.source + ":" + u.account, () =>
        write("/api/identities", "POST", {
          source: u.source, account: u.account, team_id: joinTeam, new_name: u.name_hint || u.account,
        }),
      );
    } catch (e) {
      fail(e);
    }
  }

  return (
    <HStack gap={3} align="end" wrap="wrap">
      <VStack>
        <Text weight="semibold">{u.name_hint || "Unknown name"}</Text>
        <Text type="supporting">{u.source + ":" + u.account}</Text>
      </VStack>
      <Text>{`Activity ${u.activity}`}</Text>
      <Selector
        label="Team"
        isLabelHidden
        placeholder="Choose a team"
        value={joinTeam || undefined}
        onChange={(v) => setPicked(v ?? "")}
        options={teams.map((t) => ({ value: t.team_id, label: t.name }))}
        width={200}
      />
      <Button label="Add" onClick={add} isDisabled={!joinTeam} />
    </HStack>
  );
}

/** The person a merge keeps by default: on a team or in the cohort first, then the one with more linked accounts. */
function bestKeep(people: DupPerson[]): string {
  const score = (p: DupPerson) => (p.teams.length ? 4 : 0) + (p.cohort ? 2 : 0) + (p.emails.length + p.accounts.length) / 100;
  return [...people].sort((a, b) => score(b) - score(a))[0].person_id;
}

function DuplicateGroup({ group, removeWith }: {
  group: DupGroup; removeWith: (id: string, action: () => Promise<unknown>) => Promise<void>;
}) {
  const write = useWrite();
  const [keep, setKeep] = useState<string>(() => bestKeep(group.people));
  const label = (p: DupPerson) => [...p.emails, ...p.accounts].join(", ") || "no linked accounts";

  async function merge() {
    const others = group.people.filter((p) => p.person_id !== keep).map((p) => p.person_id);
    try {
      await removeWith(group.people.map((p) => p.person_id).join("+"), () =>
        write("/api/people/merge", "POST", { keep, merge: others }),
      );
    } catch (e) {
      fail(e);
    }
  }

  return (
    <HStack gap={3} align="end" wrap="wrap">
      <VStack>
        <Text weight="semibold">{group.name}</Text>
        {group.people.map((p) => (
          <Text key={p.person_id} type="supporting">
            {label(p) + (p.teams.length ? " · teams: " + p.teams.join(", ") : "") + (p.cohort ? " · in cohort" : "")}
          </Text>
        ))}
      </VStack>
      <Selector
        label="Keep" width={260} value={keep} onChange={(v) => v && setKeep(v)}
        options={group.people.map((p) => ({ value: p.person_id, label: label(p) }))}
      />
      <Button label="Merge" variant="primary" onClick={merge} />
    </HStack>
  );
}

/** People who share a name (one person, two email domains) and a by-hand merge for any two people. */
function MergePeople() {
  const duplicates = useApi("/api/people/duplicates");
  const everyone = useApi("/api/people");
  const write = useWrite();
  const { hidden, removeWith } = useOptimisticHide();
  const [from, setFrom] = useState<string | null>(null);
  const [into, setInto] = useState<string | null>(null);
  const groups = ((duplicates.data as { groups: DupGroup[] } | undefined)?.groups ?? []).filter(
    (g) => !hidden.has(g.people.map((p) => p.person_id).join("+")),
  );
  const people = (everyone.data as { people: Person[] } | undefined)?.people ?? [];
  const options = people.map((p) => ({ value: p.person_id, label: p.name }));

  async function mergeByHand() {
    if (!from || !into || from === into) return;
    try {
      await write("/api/people/merge", "POST", { keep: into, merge: [from] });
      setFrom(null);
    } catch (e) {
      fail(e);
    }
  }

  return (
    <VStack gap={2}>
      <Heading level={3}>Duplicate people</Heading>
      <Note>One person who commits from two email domains shows up twice. Merging keeps one person with every email, account, team place and cohort entry; later syncs keep them together.</Note>
      {duplicates.error ? <Failure error={duplicates.error} /> : null}
      {groups.length ? (
        groups.map((g) => <DuplicateGroup key={g.people.map((p) => p.person_id).join("+")} group={g} removeWith={removeWith} />)
      ) : duplicates.data ? (
        <Note>No two people share a name.</Note>
      ) : null}
      <HStack gap={2} align="end" wrap="wrap">
        <Selector label="Merge this person" placeholder="Choose a person" width={240} value={from ?? undefined}
          onChange={(v) => setFrom(v ?? null)} options={options.filter((o) => o.value !== into)} />
        <Selector label="Into" placeholder="Choose who to keep" width={240} value={into ?? undefined}
          onChange={(v) => setInto(v ?? null)} options={options.filter((o) => o.value !== from)} />
        <Button label="Merge people" onClick={mergeByHand} isDisabled={!from || !into} />
      </HStack>
    </VStack>
  );
}

/** Merges that can be undone; Unmerge brings the person back with their accounts, teams and cohort entry. */
function MergedPeople() {
  const merges = useApi("/api/people/merges");
  const write = useWrite();
  const { hidden, removeWith } = useOptimisticHide();
  const rows = ((merges.data as { merges: MergeRow[] } | undefined)?.merges ?? []).filter((m) => !hidden.has(m.merge_id));

  async function undo(m: MergeRow) {
    if (!window.confirm(`Unmerge ${m.merged_name ?? m.merged_id} from ${m.kept_name ?? m.kept_id}?`)) return;
    try {
      await removeWith(m.merge_id, () => write(`/api/people/merges/${encodeURIComponent(m.merge_id)}/undo`, "POST"));
    } catch (e) {
      fail(e);
    }
  }

  const columns = [
    { key: "merged", header: "Merged person", renderCell: (m: MergeRow) => m.merged_name ?? m.merged_id },
    { key: "into", header: "Into", renderCell: (m: MergeRow) => m.kept_name ?? m.kept_id },
    { key: "accounts", header: "Emails and accounts moved", renderCell: (m: MergeRow) => m.accounts.join(", ") || "–" },
    { key: "when", header: "Merged", renderCell: (m: MergeRow) => m.merged_at.slice(0, 10) },
    { key: "undo", header: "", renderCell: (m: MergeRow) => <Button label="Unmerge" onClick={() => undo(m)} /> },
  ];
  return (
    <VStack gap={2}>
      <Heading level={3}>Merged people</Heading>
      <Note>Unmerge brings a person back with their emails, accounts, team places and cohort entry. Their AI and credit numbers follow at the next sync.</Note>
      {merges.error ? <Failure error={merges.error} /> : merges.data ? (
        <Table data={rows} columns={columns} idKey="merge_id" emptyState={<Note>No merges yet.</Note>} />
      ) : null}
    </VStack>
  );
}

function WhoIsWhere() {
  const membership = useApi("/api/teams/membership");
  const people = (membership.data as { people: Membership[] } | undefined)?.people;
  const columns = [
    { key: "name", header: "Person", renderCell: (p: Membership) => p.name },
    {
      key: "teams",
      header: "Teams",
      renderCell: (p: Membership) => (p.teams.length ? p.teams.map((t) => t.name).join(", ") : <Text type="supporting">No team</Text>),
    },
  ];
  return (
    <VStack gap={2}>
      <Heading level={3}>Who is in which team</Heading>
      {membership.error ? <Failure error={membership.error} /> : people ? <Table data={people} columns={columns} idKey="person_id" /> : null}
    </VStack>
  );
}

export function TeamsView() {
  const { team } = useFilters();
  const teams = useApi("/api/teams");
  const repos = useApi("/api/repos");
  const unmapped = useApi("/api/identities/unmapped");
  const list = (teams.data as { teams: TeamRow[] } | undefined)?.teams;
  const repoList = (repos.data as { repos: Repo[] } | undefined)?.repos ?? [];
  const un = unmapped.data as { unmapped: Unmapped[]; people: Person[] } | undefined;
  const mapped = useOptimisticHide();
  const left = (un?.unmapped ?? []).filter((u) => !mapped.hidden.has(u.source + ":" + u.account));

  return (
    <VStack gap={4}>
      <Heading level={2}>Teams</Heading>
      {teams.error ? <Failure error={teams.error} /> : list ? <TeamList teams={list} /> : null}
      <CreateTeam repos={repoList} />
      {team ? (
        <>
          <Members teamId={team} />
        </>
      ) : (
        <Note>Pick a team in the header to see and edit its members.</Note>
      )}
      <WhoIsWhere />
      <MergePeople />
      <MergedPeople />
      <VStack gap={2}>
        <Heading level={3}>Unmapped accounts</Heading>
        <Note>Every committer is matched to a person automatically after each sync, but syncs never change a team. These are the accounts left (for example reviewers without commits); their activity is counted in an &quot;Unmapped&quot; row until you add them to a team.</Note>
        {unmapped.error ? (
          <Failure error={unmapped.error} />
        ) : un ? (
          left.length ? (
            left.map((u) => (
              <UnmappedRow key={u.source + ":" + u.account} u={u} team={team} teams={list ?? []} removeWith={mapped.removeWith} />
            ))
          ) : (
            <Note>Every account with activity is mapped to a person.</Note>
          )
        ) : (
          <Note>Loading unmapped accounts…</Note>
        )}
      </VStack>
      <Cohort />
      <TeamsFile />
    </VStack>
  );
}
