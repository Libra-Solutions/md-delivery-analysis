"use client";

import type { ReactNode } from "react";
import { Card } from "@astryxdesign/core/Card";
import { Heading } from "@astryxdesign/core/Heading";
import { HStack } from "@astryxdesign/core/HStack";
import { Link } from "@astryxdesign/core/Link";
import { Table, TableBody, TableCell, TableHeader, TableHeaderCell, TableRow } from "@astryxdesign/core/Table";
import { Text } from "@astryxdesign/core/Text";
import { Token, type TokenColor } from "@astryxdesign/core/Token";
import { VStack } from "@astryxdesign/core/VStack";
import { fmt } from "@/lib/format";
import { LineChart, StackedBarChart } from "@/components/charts/Charts";
import type { Drill, MajorRow, ReleasesData } from "./types";

const BAND_COLOUR: Record<string, TokenColor> = { red: "red", amber: "orange", green: "green" };
const HEADERS = ["Release", "Bugs caught", "Escaped", "Warranty Yes", "Pending", "Escape rate"];

function RateToken({ rate, band }: { rate: number | null; band: string | null }) {
  if (rate === null || rate === undefined) return <Text as="span">–</Text>;
  return <Token label={fmt(rate, "ratio")} color={band ? BAND_COLOUR[band] : "default"} data-band={band ?? ""} />;
}

function Stat({ value, label }: { value: ReactNode; label: string }) {
  return (
    <VStack gap={0.5}>
      {typeof value === "string" ? <Text type="large" weight="bold" as="span">{value}</Text> : value}
      <Text type="supporting" as="span">{label}</Text>
    </VStack>
  );
}

export function EscapeRate({ data, onDrill }: { data: ReleasesData; onDrill: (d: Drill) => void }) {
  const majors: MajorRow[] = data.majors ?? [];
  const completed = majors.filter((m) => !m.current);
  const totals = data.totals;
  const sum = (f: (m: MajorRow) => number) => completed.reduce((a, m) => a + f(m), 0);
  const flat = (f: (m: MajorRow) => string[]) => completed.flatMap(f);

  const count = (n: number, title: string, kind: Drill["kind"], keys: string[]): ReactNode =>
    n > 0 && keys.length > 0 ? (
      <Link href="#qa-detail" onClick={(e) => { e.preventDefault(); onDrill({ title, kind, keys }); }}>{String(n)}</Link>
    ) : (
      String(n)
    );

  const row = (label: string, m: {
    caught: number; caught_keys: string[]; escaped: number; escaped_keys: string[];
    warranty_yes: number; warranty_yes_keys: string[]; pending: number; pending_keys: string[];
    rate: number | null; band: string | null;
  }): ReactNode[] => [
    label,
    count(m.caught, `${label} · bugs caught`, "caught", m.caught_keys),
    count(m.escaped, `${label} · escaped`, "defects", m.escaped_keys),
    count(m.warranty_yes, `${label} · warranty Yes`, "defects", m.warranty_yes_keys),
    count(m.pending, `${label} · pending warranty`, "defects", m.pending_keys),
    <RateToken key="rate" rate={m.rate} band={m.band} />,
  ];

  const rows = majors.map((m) => row(m.current ? `${m.major} (current)` : m.major, m));
  const totalRow = row("Completed windows", {
    caught: totals?.caught ?? 0, caught_keys: flat((m) => m.caught_keys),
    escaped: totals?.escaped ?? 0, escaped_keys: flat((m) => m.escaped_keys),
    warranty_yes: sum((m) => m.warranty_yes), warranty_yes_keys: flat((m) => m.warranty_yes_keys),
    pending: sum((m) => m.pending), pending_keys: flat((m) => m.pending_keys),
    rate: totals?.rate ?? null, band: totals?.band ?? null,
  });

  const cats = majors.map((m) => m.major);
  return (
    <VStack gap={3}>
      <HStack gap={6} wrap="wrap">
        <Stat value={String(completed.length)} label="Majors tracked" />
        <Stat value={String(totals?.caught ?? 0)} label="Bugs caught" />
        <Stat value={String(totals?.escaped ?? 0)} label="Escaped defects" />
        <Stat value={<RateToken rate={totals?.rate ?? null} band={totals?.band ?? null} />} label="Overall escape rate" />
      </HStack>

      <Card padding={4}>
        <VStack gap={3}>
          <Heading level={3}>Escape rate by major release</Heading>
          <LineChart series={[{ label: "Escape rate %", points: majors.map((m) => ({ x: m.major, y: m.rate === null ? null : Math.round(m.rate * 1000) / 10 })) }]} />
        </VStack>
      </Card>

      <Card padding={4}>
        <VStack gap={3}>
          <Heading level={3}>Caught vs escaped</Heading>
          <StackedBarChart
            categories={cats}
            stacked={false}
            series={[
              { label: "Bugs caught", values: majors.map((m) => m.caught) },
              { label: "Escaped", values: majors.map((m) => m.escaped) },
            ]}
          />
        </VStack>
      </Card>

      <Card padding={4}>
        <VStack gap={3}>
          <Heading level={3}>By release</Heading>
          <Table>
            <TableHeader>
              <TableRow isHeaderRow>
                {HEADERS.map((h) => <TableHeaderCell key={h}>{h}</TableHeaderCell>)}
              </TableRow>
            </TableHeader>
            <TableBody>
              {[...rows, totalRow].map((r, i) => (
                <TableRow key={i}>
                  {r.map((cell, j) => <TableCell key={j}>{cell}</TableCell>)}
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <Text type="supporting">
            Each major release covers its window, from the X.Y.0 release date to the next major's date, patches included.
            Escaped = defects created in that window. Caught = tickets linked to the release's regression trackers, plus their
            sub-tasks. Escape rate = escaped ÷ (caught + escaped). Bands: red at 45% or more, amber 25% to 45%, green below 25%.
            The current major is still open, so it is left out of the Completed windows total.
          </Text>
        </VStack>
      </Card>
    </VStack>
  );
}
