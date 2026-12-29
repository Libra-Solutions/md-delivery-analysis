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
import type { Drill, GroupingView, ReleasesData, WindowSummary } from "./types";

type Mode = "every" | "major";
type Group = { name: string; keys: string[]; sp: number; current: boolean; by_origin: Record<string, number> };

const spText = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1));
const share = (r: number | null) => (r === null ? "–" : Math.round(r * 100) + "%");

function Stat({ value, label, note }: { value: ReactNode; label: string; note?: string }) {
  return (
    <VStack gap={0.5}>
      <Text type="large" weight="bold" as="span">{value}</Text>
      <Text type="supporting" as="span">{label}</Text>
      {note && <Text type="supporting" as="span">{note}</Text>}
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
  const familyNames = useMemo(() => data.families.map((f) => f.major), [data.families]);
  // Track the collapsed families, so a family that appears after a refetch starts open like the rest.
  const [collapsed, setCollapsed] = useState<string[]>([]);
  const open = familyNames.filter((f) => !collapsed.includes(f));
  const setOpen = (next: string[]) => setCollapsed(familyNames.filter((f) => !next.includes(f)));
  const view: GroupingView = mode === "major" ? data.major_view : data;
  const k = view.kpis;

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

  const toGroup = (name: string, w: WindowSummary & { current: boolean }): Group => ({
    name, keys: w.defect_keys, sp: w.sp, current: w.current, by_origin: w.by_origin,
  });
  const everyGroups: Group[] = data.releases.map((r) => toGroup(r.name, r));
  const majorGroups: Group[] = data.majors.map((m) => toGroup(m.major, m));
  const chartGroups = mode === "major" ? majorGroups : everyGroups;
  const label = (g: Group) => g.name + (g.current ? " (current)" : "");
  const origins = view.by_origin.map((o) => o.name);
  const series = origins.map((origin) => ({ label: origin, values: chartGroups.map((g) => g.by_origin[origin] ?? 0) }));

  const byRelease = new Map(everyGroups.map((g) => [g.name, g]));
  const families = data.families.map((f) => ({
    major: f.major,
    group: toGroup(f.major, f),
    patches: f.releases.map((n) => byRelease.get(n)).filter((g): g is Group => Boolean(g)),
  }));
  const allOpen = open.length === familyNames.length;
  const top = k.top;
  const note = view.before_first_window.length;

  return (

    <VStack gap={3}>
      <HStack gap={6} wrap="wrap">
        <Stat value={count(String(k.total), "All defects in release windows", k.total_keys)} label="Defects" />
        <Stat
          value={spText(k.sp)}
          label="Story points"
          note={k.sp_per_defect === null ? undefined : `avg ${k.sp_per_defect} SP per defect`}
        />
        <Stat value={count(share(k.movedocs_share), "Origin · MoveDocs", k.movedocs_keys)} label="MoveDocs" />
        <Stat value={count(share(k.c3_share), "Origin · C3", k.c3_keys)} label="C3" />
        <Stat
          value={top ? count(`${top.name} (${top.defects})`, top.name + " · defects", top.defect_keys) : "–"}
          label={mode === "major" ? "Most defects (major)" : "Most defects (release)"}
        />
      </HStack>

      <Panel title="Defects by release" subtitle="Created in each release window, stacked by origin">
        <StackedBarChart categories={chartGroups.map(label)} series={series} unit="defects" />
        {note > 0 && (
          <Text type="supporting">
            {count(String(note), `Created before the first ${mode === "major" ? "major " : ""}release window`, view.before_first_window)}{" "}
            defects were created before the first {mode === "major" ? "major " : ""}release window and are not counted above.
          </Text>
        )}
      </Panel>

      <HStack gap={3} align="start" wrap="wrap">
        <Panel title="By origin">
          <Tbl
            headers={["Origin", "Defects"]}
            rows={view.by_origin.map((o) => [o.name, count(String(o.count), "Origin · " + o.name, o.keys)])}
          />
          {view.other_origins.length > 0 && (
            <Text type="supporting">Other groups these Jira origins: {view.other_origins.join(", ")}.</Text>
          )}
        </Panel>
        <Panel title="By status">
          <Tbl
            headers={["Status", "Defects"]}
            rows={view.by_status.map((t) => [t.name, count(String(t.count), "Status · " + t.name, t.keys)])}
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
              <Button label="Expand all" onClick={() => setOpen(familyNames)} isDisabled={allOpen} />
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
