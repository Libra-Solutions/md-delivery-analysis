"use client";

import { useState, type JSX, type ReactNode } from "react";
import { useSearchParams } from "next/navigation";
import { Banner } from "@astryxdesign/core/Banner";
import { Card } from "@astryxdesign/core/Card";
import { Heading } from "@astryxdesign/core/Heading";
import { Slider } from "@astryxdesign/core/Slider";
import { Text } from "@astryxdesign/core/Text";
import { VStack } from "@astryxdesign/core/VStack";
import { useSetParam } from "@/lib/filters";
import { useApi } from "@/lib/query";
import { IncidentRateChart, type Row } from "@/components/charts/IncidentRateChart";

type Incidents = { per: number; rows: Row[]; notes?: string[] };

// app/delivery/page.tsx applies the same rule to prefetch the same key.
function parsePer(raw: string | null): number {
  return raw !== null && /^-?\d+$/.test(raw) ? Math.min(100, Math.max(1, Number(raw))) : 5;
}

export function Delivery(): JSX.Element {
  const per = parsePer(useSearchParams().get("per"));
  const setParam = useSetParam();
  // The thumb follows the drag; the URL (and so the request) changes only when the user lets go.
  const [drag, setDrag] = useState<{ from: number; value: number } | null>(null);
  const q = useApi(`/api/delivery/incidents?per=${per}`);
  // useApi keeps data only for one path, so hold the last answer here to keep the chart up while a new per loads.
  const [last, setLast] = useState<Incidents>();
  const fresh = q.data as Incidents | undefined;
  if (fresh && fresh !== last) setLast(fresh);
  const data = fresh ?? last;

  let body: ReactNode;
  if (q.error) body = <Banner status="error" title={"Could not load delivery numbers: " + (q.error as Error).message} />;
  else if (!data) body = <Text type="supporting">Loading…</Text>;
  else
    body = (
      <Card padding={4}>
        <VStack gap={3}>
          <Heading level={3}>{`Bad + worst incidents per ${data.per} merged PRs, 4-week rolling`}</Heading>
          {data.notes?.map((note) => (
            <Text key={note} type="supporting">{note}</Text>
          ))}
          {data.rows.length ? <IncidentRateChart rows={data.rows} per={data.per} /> : <Text>No weeks to show yet.</Text>}
        </VStack>
      </Card>
    );

  return (
    <VStack as="main" gap={3}>
      <Heading level={2}>Delivery</Heading>
      <Slider
        label="Incidents per how many merged PRs" min={1} max={100} step={1} valueDisplay="text" width={420}
        value={drag && drag.from === per ? drag.value : per}
        onChange={(value: number) => setDrag({ from: per, value })}
        onChangeEnd={(value: number) => {
          setDrag(null);
          setParam("per", String(value));
        }}
      />
      {body}
    </VStack>
  );
}
