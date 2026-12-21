"use client";

import { useMemo, useState, type ReactNode } from "react";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Collapsible, CollapsibleGroup } from "@astryxdesign/core/Collapsible";
import { Heading } from "@astryxdesign/core/Heading";
import { HStack } from "@astryxdesign/core/HStack";
import { Link } from "@astryxdesign/core/Link";
import { SegmentedControl, SegmentedControlItem } from "@astryxdesign/core/SegmentedControl";
import { Table, TableBody, TableCell, TableHeader, TableHeaderCell, TableRow } from "@astryxdesign/core/Table";
import { Text } from "@astryxdesign/core/Text";
import { VStack } from "@astryxdesign/core/VStack";
import { StackedBarChart } from "@/components/charts/Charts";
import type { DefectRow, Drill, ReleaseRow, ReleasesData } from "./types";

type Mode = "every" | "major";
type Group = { name: string; keys: string[]; sp: number; current: boolean };

const sumSp = (rows: DefectRow[]) => rows.reduce((a, d) => a + (d.sp ?? 0), 0);
const spText = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1));
const share = (n: number, total: number) => (total ? Math.round((n / total) * 100) + "%" : "–");

function Stat({ value, label }: { value: string; label: string }) {
  return (
    <VStack gap={0.5}>
      <Text type="large" weight="bold" as="span">{value}</Text>
      <Text type="supporting" as="span">{label}</Text>
    </VStack>
  );
}

function Panel({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return (
    <Card padding={4}>
      <VStack gap={3}>
        <Heading level={3}>{title}</Heading>
        {subtitle && <Text type="supporting">{subtitle}</Text>}
        {children}
      </VStack>
    </Card>
  );
}

function Tbl({ headers, rows }: { headers: string[]; rows: ReactNode[][] }) {
  return (
    <Table>
      <TableHeader>
        <TableRow isHeaderRow>
          {headers.map((h) => (
            <TableHeaderCell key={h}>{h}</TableHeaderCell>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((row, i) => (
          <TableRow key={i}>
            {row.map((cell, j) => (
              <TableCell key={j}>{cell}</TableCell>
            ))}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function DefectsByRelease({ data, onDrill }: { data: ReleasesData; onDrill: (d: Drill) => void }) {
  const [mode, setMode] = useState<Mode>("every");
  const releases: ReleaseRow[] = data.releases;
  const majorNames = useMemo(() => Array.from(new Set(releases.map((r) => r.major))), [releases]);
  const [open, setOpen] = useState<string[]>(majorNames);

  const placed: DefectRow[] = data.defects.filter((d) => d.release !== null);
  const total = placed.length;

  const count = (text: string, title: string, keys: string[]): ReactNode =>
    keys.length ? (
      <Link
        href="#qa-detail"
        onClick={(e) => {
          e.preventDefault();
          onDrill({ title, kind: "defects", keys });
        }}
      >
        {text}
      </Link>
    ) : (
      text
    );

  const tally = (pick: (d: DefectRow) => string) => {
    const m = new Map<string, DefectRow[]>();
    for (const d of placed) m.set(pick(d), [...(m.get(pick(d)) ?? []), d]);
    return Array.from(m.entries()).sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0]));
  };
  const byOrigin = tally((d) => d.origin || "Unknown");
  const byStatus = tally((d) => d.status || "Unknown");
  const originShare = (name: string) => share(byOrigin.find(([o]) => o === name)?.[1].length ?? 0, total);

  const top = releases.reduce<ReleaseRow | null>((a, r) => (r.defects > (a?.defects ?? 0) ? r : a), null);

  const everyGroups: Group[] = releases.map((r) => ({
    name: r.name,
    keys: r.defect_keys,
    sp: r.sp ?? 0,
    current: r.current,
  }));
  const majorGroups: Group[] = majorNames.map((m) => {
    const rows = placed.filter((d) => d.major === m);
    return {
      name: m,
      keys: rows.map((d) => d.key),
      sp: sumSp(rows),
      current: releases.some((r) => r.major === m && r.current),
    };
  });
  const chartGroups = mode === "major" ? majorGroups : everyGroups;
  const label = (g: Group) => g.name + (g.current ? " (current)" : "");
  const bucket = (g: Group) => new Set(g.keys);
  const series = byOrigin.map(([origin]) => ({
    label: origin,
    values: chartGroups.map((g) => {
      const keys = bucket(g);
      return placed.filter((d) => (d.origin || "Unknown") === origin && keys.has(d.key)).length;
    }),
  }));

  const families = majorNames.map((m) => ({
    major: m,
    group: majorGroups.find((g) => g.name === m) as Group,
    patches: everyGroups.filter((_, i) => releases[i].major === m),
  }));
  const allOpen = open.length === majorNames.length;

  const note = data.before_first_window.length;

  return (
    <VStack gap={3}>
      <HStack gap={6} wrap="wrap">
        <Stat value={String(total)} label="Defects" />
        <Stat value={spText(sumSp(placed))} label="Story points" />
        <Stat value={originShare("MoveDocs")} label="MoveDocs" />
        <Stat value={originShare("C3")} label="C3" />
        <Stat value={top && top.defects ? `${top.name} (${top.defects})` : "–"} label="Most defects" />
      </HStack>

      <Panel title="Defects by release" subtitle="Created in each release window, stacked by origin">
        <StackedBarChart categories={chartGroups.map(label)} series={series} unit="defects" />
        {note > 0 && (
          <Text type="supporting">
            {count(String(note), "Created before the first release window", data.before_first_window)} defects were
            created before the first release window and are not counted above.
          </Text>
        )}
      </Panel>

      <HStack gap={3} align="start" wrap="wrap">
        <Panel title="By origin">
          <Tbl
            headers={["Origin", "Defects"]}
            rows={byOrigin.map(([o, rows]) => [o, count(String(rows.length), "Origin · " + o, rows.map((d) => d.key))])}
          />
        </Panel>
        <Panel title="By status">
          <Tbl
            headers={["Status", "Defects"]}
            rows={byStatus.map(([s, rows]) => [s, count(String(rows.length), "Status · " + s, rows.map((d) => d.key))])}
          />
        </Panel>
      </HStack>

      <Panel title="Releases">
        <HStack gap={2} align="center" wrap="wrap">
          <SegmentedControl label="Release grouping" value={mode} onChange={(v) => setMode(v as Mode)}>
            <SegmentedControlItem value="every" label="Every release" />
            <SegmentedControlItem value="major" label="Major release" />
          </SegmentedControl>
          {mode === "every" && (
            <>
              <Button label="Expand all" onClick={() => setOpen(majorNames)} isDisabled={allOpen} />
              <Button label="Collapse all" onClick={() => setOpen([])} isDisabled={open.length === 0} />
            </>
          )}
        </HStack>
        {mode === "major" ? (
          <Tbl
            headers={["Release", "Defects", "Story points"]}
            rows={majorGroups.map((g) => [label(g), count(String(g.keys.length), g.name + " · defects", g.keys), spText(g.sp)])}
          />
        ) : (
          <CollapsibleGroup type="multiple" value={open} onChange={(v) => setOpen(v as string[])} chevronPosition="start" hasDividers>
            {families.map((f) => (
              <Collapsible
                key={f.major}
                value={f.major}
                trigger={`${label(f.group)} · ${f.group.keys.length} defects · ${spText(f.group.sp)} SP`}
              >
                <Tbl
                  headers={["Release", "Defects", "Story points"]}
                  rows={[
                    ["All " + f.major + " releases", count(String(f.group.keys.length), f.major + " · all defects", f.group.keys), spText(f.group.sp)],
                    ...f.patches.map((p) => [label(p), count(String(p.keys.length), p.name + " · defects", p.keys), spText(p.sp)]),
                  ]}
                />
              </Collapsible>
            ))}
          </CollapsibleGroup>
        )}
      </Panel>
    </VStack>
  );
}
