"use client";
import { useEffect, useRef } from "react";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading } from "@astryxdesign/core/Heading";
import { Link } from "@astryxdesign/core/Link";
import { HStack, VStack } from "@astryxdesign/core/Stack";
import { Table } from "@astryxdesign/core/Table";
import { Text } from "@astryxdesign/core/Text";
import type { CaughtRow, DefectRow, Drill, ReleasesData } from "./types";

type Row = { key: string; summary: string; status: string; detail: string };

function rowsFor(drill: Drill, data: ReleasesData): Row[] {
  const defects = new Map<string, DefectRow>(data.defects.map((d) => [d.key, d]));
  // A ticket can be caught in more than one major, each time via that major's tracker.
  const caught = new Map<string, CaughtRow>(data.caught.map((c) => [`${c.major} ${c.key}`, c]));
  const caughtByKey = new Map<string, CaughtRow>(data.caught.map((c) => [c.key, c]));
  return drill.keys.map((key, i) => {
    if (drill.kind === "defects") {
      const d = defects.get(key);
      return { key, summary: d?.summary ?? "", status: d?.status ?? "", detail: d ? `${d.origin} · SP ${d.sp ?? 0}` : "" };
    }
    const major = drill.majors?.[i];
    const c = major ? caught.get(`${major} ${key}`) : caughtByKey.get(key);
    return { key, summary: c?.summary ?? "", status: c?.status ?? "", detail: c ? `via ${c.via} · ${c.link_type}` : "" };
  });
}

export function TicketList({ drill, data, onClose }: { drill: Drill; data: ReleasesData; onClose: () => void }) {
  const rows = rowsFor(drill, data);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }, [drill]);
  const columns = [
    {
      key: "key",
      header: "Key",
      renderCell: (r: Row) => (
        <Link href={data.browse_url + r.key} target="_blank" rel="noopener noreferrer">{r.key}</Link>
      ),
    },
    { key: "summary", header: "Summary", renderCell: (r: Row) => r.summary },
    { key: "status", header: "Status", renderCell: (r: Row) => r.status },
    { key: "detail", header: drill.kind === "defects" ? "Origin · SP" : "Found via", renderCell: (r: Row) => r.detail },
  ];
  return (
    <Card padding={4} id="qa-detail" ref={ref}>
      <VStack gap={3} align="stretch">
        <HStack gap={2} align="center" justify="between">
          <VStack gap={1}>
            <Heading level={3}>{drill.title}</Heading>
            <Text type="supporting">{rows.length} tickets</Text>
          </VStack>
          <Button label="Close" variant="secondary" onClick={onClose} />
        </HStack>
        <Table data={rows.map((r, i) => ({ ...r, id: `${i} ${r.key}` }))} columns={columns} idKey="id" emptyState={<Text type="supporting" as="p">No tickets.</Text>} />
      </VStack>
    </Card>
  );
}
