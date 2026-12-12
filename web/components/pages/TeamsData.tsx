"use client";

import { useState } from "react";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { FileInput } from "@astryxdesign/core/FileInput";
import { Heading } from "@astryxdesign/core/Heading";
import { Link } from "@astryxdesign/core/Link";
import { Selector } from "@astryxdesign/core/Selector";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Table } from "@astryxdesign/core/Table";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useApi, useWrite } from "@/lib/query";
import { useOptimisticHide } from "@/lib/optimistic";

export const EXPORT_PATH = "/api/teams/export";

type CohortMember = { person_id: string; name: string; level: string; day0: string };
type CohortData = { members: CohortMember[]; levels: string[] };
type Person = { person_id: string; name: string; status?: string | null };

function Note({ children }: { children: React.ReactNode }) {
  return <Text type="supporting" as="p">{children}</Text>;
}

function Failure({ error }: { error: unknown }) {
  return <Banner status="error" title={(error as Error).message} />;
}

export function TeamsFile() {
  const write = useWrite();
  const [file, setFile] = useState<File | null>(null);
  const [lines, setLines] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function upload(chosen: File | File[] | null) {
    const picked = Array.isArray(chosen) ? chosen[0] ?? null : chosen;
    setFile(picked);
    setLines([]);
    setError("");
    if (!picked) return;
    setBusy(true);
    try {
      const content = await picked.text();
      const result = (await write("/api/teams/import", "POST", { filename: picked.name, content })) as {
        lines?: string[];
      };
      setLines(result.lines?.length ? result.lines : ["Imported."]);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <VStack gap={2}>
      <Heading level={3}>Teams file</Heading>
      <Note>
        Download teams, people links and the AI cohort as a file; upload a file exported from another copy of the
        app (or from &quot;teams export teams.json&quot; on the CLI) to create or update them here. Existing teams and members
        are kept.
      </Note>
      <HStack gap={3} align="end" wrap="wrap">
        <Link href={EXPORT_PATH} download="teams.json">Download teams file</Link>
        <FileInput
          label="Teams file"
          accept=".json,.yaml,.yml"
          value={file}
          onChange={upload}
          isLoading={busy}
          width={360}
        />
      </HStack>
      {error ? <Banner status="error" title={error} /> : null}
      {lines.length ? (
        <VStack gap={1}>
          {lines.map((line, i) => (
            <Text key={i} as="p">{line}</Text>
          ))}
        </VStack>
      ) : null}
    </VStack>
  );
}

export function Cohort() {
  const cohort = useApi("/api/cohort");
  const people = useApi("/api/people");
  const write = useWrite();
  const data = cohort.data as CohortData | undefined;
  const { hidden, removeWith } = useOptimisticHide();
  const members = (data?.members ?? []).filter((m) => !hidden.has(m.person_id));
  const everyone = (people.data as { people: Person[] } | undefined)?.people ?? [];
  const levels = data?.levels?.length ? data.levels : ["Mid", "Senior"];
  const [who, setWho] = useState<string | undefined>(undefined);
  const [level, setLevel] = useState<string | undefined>(undefined);
  const [day0, setDay0] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function save() {
    setError("");
    setMessage("");
    if (!who) return setError("Choose a person.");
    if (!level) return setError("Choose a level.");
    if (!day0.trim()) return setError("Enter Day 0 as YYYY-MM-DD.");
    try {
      await write("/api/cohort/" + encodeURIComponent(who), "PUT", { level, day0: day0.trim() });
      const name = everyone.find((p) => p.person_id === who)?.name ?? who;
      setMessage(`Saved ${name}.`);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function remove(m: CohortMember) {
    if (!window.confirm(`Take ${m.name} out of the cohort?`)) return;
    try {
      await removeWith(m.person_id, () => write("/api/cohort/" + encodeURIComponent(m.person_id), "DELETE"));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  function edit(m: CohortMember) {
    setWho(m.person_id);
    setLevel(m.level);
    setDay0(m.day0);
    setError("");
    setMessage("");
  }

  const options = everyone.map((p) => ({ value: p.person_id, label: p.name }));
  if (who && !options.some((o) => o.value === who)) {
    const member = data?.members.find((m) => m.person_id === who);
    if (member) options.push({ value: member.person_id, label: member.name });
  }

  const columns = [
    { key: "name", header: "Person", renderCell: (m: CohortMember) => <Text weight="semibold">{m.name}</Text> },
    { key: "level", header: "Level" },
    { key: "day0", header: "Day 0" },
    {
      key: "actions",
      header: "",
      renderCell: (m: CohortMember) => (
        <HStack gap={1}>
          <Button label="Edit" onClick={() => edit(m)} />
          <Button label="Remove" variant="destructive" onClick={() => remove(m)} />
        </HStack>
      ),
    },
  ];

  return (
    <VStack gap={2}>
      <span id="ai-cohort" />
      <Heading level={3}>AI cohort</Heading>
      <Note>People tracked on the AI Teams and AI growth screens, with their level and the day they started using AI (Day 0).</Note>
      {cohort.error ? (
        <Failure error={cohort.error} />
      ) : data ? (
        <Table
          data={members}
          columns={columns}
          idKey="person_id"
          emptyState={<Note>Nobody is in the cohort yet, so the AI Teams and AI growth screens are empty.</Note>}
        />
      ) : null}
      <HStack gap={2} align="end" wrap="wrap">
        <Selector
          label="Person"
          hasSearch
          placeholder="Choose…"
          width={260}
          options={options}
          value={who}
          onChange={(v) => setWho(v ?? undefined)}
        />
        <Selector
          label="Level"
          placeholder="Choose…"
          width={140}
          options={levels.map((l) => ({ value: l, label: l }))}
          value={level}
          onChange={(v) => setLevel(v ?? undefined)}
        />
        <TextInput label="Day 0" placeholder="YYYY-MM-DD" width={160} value={day0} onChange={setDay0} onEnter={save} />
        <Button label="Save to cohort" variant="primary" onClick={save} />
        {message ? <Text type="supporting">{message}</Text> : null}
      </HStack>
      {error ? <Banner status="error" title={error} /> : null}
      {people.error ? <Failure error={people.error} /> : null}
    </VStack>
  );
}
