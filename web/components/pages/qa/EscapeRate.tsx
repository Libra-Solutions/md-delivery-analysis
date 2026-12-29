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

function Stat({ value, label, plain = false }: { value: ReactNode; label: string; plain?: boolean }) {
  return (
    <VStack gap={0.5}>
      {plain ? value : <Text type="large" weight="bold" as="span">{value}</Text>}
      <Text type="supporting" as="span">{label}</Text>
    </VStack>
  );
}

export function EscapeRate({ data, onDrill }: { data: ReleasesData; onDrill: (d: Drill) => void }) {
  const majors: MajorRow[] = data.majors ?? [];
  const totals = data.totals;
  const current = majors.find((m) => m.current);

  const count = (n: number, title: string, kind: Drill["kind"], keys: string[], caughtIn?: string[]): ReactNode =>
    n > 0 && keys.length > 0 ? (
      <Link href="#qa-detail" onClick={(e) => { e.preventDefault(); onDrill({ title, kind, keys, majors: caughtIn }); }}>
        {String(n)}
      </Link>
    ) : (
      String(n)
    );

  const row = (label: string, m: {
    caught: number; caught_keys: string[]; escaped: number; escaped_keys: string[];
    warranty_yes: number; warranty_yes_keys: string[]; pending: number; pending_keys: string[];
    rate: number | null; band: string | null;
  }, caughtIn: string[]): ReactNode[] => [
    label,
    count(m.caught, `${label} · bugs caught`, "caught", m.caught_keys, caughtIn),
    count(m.escaped, `${label} · escaped`, "defects", m.escaped_keys),
    count(m.warranty_yes, `${label} · warranty Yes`, "defects", m.warranty_yes_keys),
    count(m.pending, `${label} · pending warranty`, "defects", m.pending_keys),
    <RateToken key="rate" rate={m.rate} band={m.band} />,
  ];

  const rows = majors.map((m) =>
    row(m.current ? `${m.major} (current)` : m.major, m, m.caught_keys.map(() => m.major)),
  );
  const totalRow = row("Completed windows", totals, totals.caught_majors);

  const cats = majors.map((m) => m.major);
  return (
    <VStack gap={3}>
      <HStack gap={6} wrap="wrap">
        <Stat
          value={String(totals.majors_tracked)}
          label={current ? `Majors tracked, plus ${current.major} (current)` : "Majors tracked"}
        />
        <Stat
          value={count(totals.caught, "Completed windows · bugs caught", "caught", totals.caught_keys, totals.caught_majors)}
          label="Bugs caught"
        />
        <Stat
          value={count(totals.escaped, "Completed windows · escaped", "defects", totals.escaped_keys)}
          label={`Escaped defects (${totals.warranty_yes} with Warranty = Yes)`}
        />
        <Stat value={<RateToken rate={totals.rate} band={totals.band} />} label="Overall escape rate" plain />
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
            Escaped = defects created in that window. Caught = tickets linked to the release's regression trackers, plus the
            trackers' sub-tasks. Escape rate = escaped ÷ (caught + escaped). Bands: red at 45% or more, amber 25% to 45%, green below 25%.
            The current major is still open, so it is left out of the Completed windows total.
          </Text>
        </VStack>
      </Card>
    </VStack>
  );
}
