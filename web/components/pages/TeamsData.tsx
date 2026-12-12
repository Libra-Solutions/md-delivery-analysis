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
        Download teams and people links as a file; upload a file exported from another copy of the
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
