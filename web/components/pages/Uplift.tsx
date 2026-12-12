"use client";

import { useState, type ReactNode } from "react";
import NextLink from "next/link";
import { useSearchParams } from "next/navigation";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { Heading } from "@astryxdesign/core/Heading";
import { HStack } from "@astryxdesign/core/HStack";
import { Link } from "@astryxdesign/core/Link";
import { Selector } from "@astryxdesign/core/Selector";
import { Table, type TableColumn } from "@astryxdesign/core/Table";
import { Text } from "@astryxdesign/core/Text";
import { VStack } from "@astryxdesign/core/VStack";
import { useApi } from "@/lib/query";
import { filterQuery, useFilters, useSetParam } from "@/lib/filters";
import { UpliftChart } from "@/components/charts/UpliftCharts";

type Option = { value: string; label: string; size?: number | null };
type Side = { count: number; of: number } | null | undefined;
type Block = { value: number | null; median: number | null; partial?: boolean };
type Person = {
  person_id: string; name: string; day_reached: number;
  at_or_above_median?: { before?: Side; after?: Side }; grid: Block[]; points: unknown;
};
type Cohort = {
  compare?: { value: string; label: string; note?: string };
  coverage?: Record<string, string | null>; people: Person[];
};

export function coverageLine(c: Record<string, string | null> | undefined): string {
  return Object.keys(c ?? {}).map((k) => k.replace(/_/g, " ") + ": " + (c?.[k] || "–")).join(" · ");
}

/** The "Compare against" choice lives in the URL as compare= (everyone when absent). */
export function useCompare() {
  const params = useSearchParams();
  return { compare: params.get("compare") ?? "" };
}

/** Compare-against selector: Everyone or one of the teams. */
export function ComparePicker({ info }: { info?: { value: string; label: string; note?: string } }) {
  const { compare } = useCompare();
  const setParam = useSetParam();
  const options = useApi("/api/uplift/compare-options");
  const list = (options.data as { options?: Option[] } | undefined)?.options ?? [];
  const value = compare || "everyone";
  const items = list.map((o) => ({
    value: o.value,
    label: o.size === null || o.size === undefined ? o.label : `${o.label} (${o.size})`,
  }));
  // An older link may carry a base that is no longer offered: show it so the selector is not blank.
  if (list.length && !items.some((i) => i.value === value) && info?.value === value) items.push({ value, label: info.label });
  return (
    <VStack gap={2}>
      <Selector
        label="Compare against" options={items} value={value}
        onChange={(v) => setParam("compare", !v || v === "everyone" ? "" : v)}
      />
      {info?.note ? <Text color="secondary">{info.note}</Text> : null}
    </VStack>
  );
}

const ofCount = (side: Side) => (side ? `${side.count} of ${side.of}` : "–");

type GridRow = Record<string, unknown> & { id: string; person: Person };

/** Shown when the chosen team (or every team) has nobody on it: these screens chart team members. */
export function NoMembers() {
  return (
    <Text color="secondary">
      Nobody is on this team yet. Add members on the <Link as={NextLink} href="/teams">Teams</Link> page.
    </Text>
  );
}

/** Level of the expectation thresholds on the person screens (Mid unless chosen). */
export function useLevel(): string {
  return useSearchParams().get("level") ?? "";
}

export function LevelPicker() {
  const level = useLevel();
  const setParam = useSetParam();
  return (
    <Selector
      label="Level" width={140}
      options={[{ value: "Mid", label: "Mid" }, { value: "Senior", label: "Senior" }]}
      value={level || "Mid"}
      onChange={(v) => setParam("level", !v || v === "Mid" ? "" : v)}
    />
  );
}

function BlockGrid({ people }: { people: Person[] }) {
  if (!people.length) return <NoMembers />;
  const width = Math.max(...people.map((p) => p.grid.length));
  const data: GridRow[] = people.map((p) => ({ id: p.person_id, person: p }));
  const columns: TableColumn<GridRow>[] = [
    { key: "name", header: "Person", renderCell: ({ person }) => person.name },
    ...Array.from({ length: width }, (_, i) => ({
      key: "block" + i, header: "Block " + i,
      renderCell: ({ person }: GridRow) => {
        const b = person.grid[i];
        const text = !b ? "–" : (b.value === null ? "–" : String(b.value)) + (b.partial ? " (running)" : "");
        const good = b && b.value !== null && b.median !== null && b.value >= b.median;
        return <Text color={good ? "accent" : "primary"} data-kind={good ? "good" : ""}>{text}</Text>;
      },
    })),
  ];
  return <Table<GridRow> data={data} columns={columns} idKey="id" />;
}

export function Uplift() {
  const { compare } = useCompare();
  const filters = useFilters();
  const cohort = useApi("/api/uplift/cohort" + filterQuery(filters, { compare }));
  const d = cohort.data as Cohort | undefined;

  let body: ReactNode;
  if (cohort.error) body = <Banner status="error" title={(cohort.error as Error).message} />;
  else if (!d) body = <Text color="secondary">Loading the team… this can take a minute.</Text>;
  else {
    body = (
      <VStack gap={3}>
        <Text color="secondary">{"Data covered up to " + coverageLine(d.coverage)}</Text>
        {d.people.map((p) => (
          <Card key={p.person_id}>
            <VStack gap={1}>
              <Heading level={3}>
                <Link as={NextLink} href={"/uplift/person" + filterQuery(filters, { id: p.person_id, compare })}>{p.name}</Link>
              </Heading>
              <Text color="secondary">
                {`Day ${p.day_reached} of 90 since their first Claude use · blocks at or above the median of the comparison group, before Day 0: ${ofCount(p.at_or_above_median?.before)}, after: ${ofCount(p.at_or_above_median?.after)}`}
              </Text>
              <UpliftChart cohort={p.points} compare={compare} />
            </VStack>
          </Card>
        ))}
        <Card>
          <VStack gap={2}>
            <Heading level={3}>Blocks at a glance</Heading>
            <BlockGrid people={d.people} />
          </VStack>
        </Card>
      </VStack>
    );
  }

  return (
    <VStack as="main" gap={3}>
      <Heading level={2}>AI Teams</Heading>
      <ComparePicker info={d?.compare} />
      {body}
    </VStack>
  );
}
