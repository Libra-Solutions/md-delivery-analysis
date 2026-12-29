"use client";

import type { JSX } from "react";
import { CartesianGrid, ComposedChart, LabelList, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis, type LabelProps } from "recharts";
import { seriesColour } from "@/components/charts/Charts";

export type Row = { week: string; merged_prs: number; incidents: number; rate: number | null };

const LABELLED_POINTS = 5;

/** "2026-12-21" -> "Dec". UTC so the browser's zone cannot move the week into another month. */
const month = (week: string) =>
  new Date(week + "T00:00:00Z").toLocaleDateString("en-US", { month: "short", timeZone: "UTC" });

/** Reads upward from just above the point, so the labels of neighbouring weeks cannot overlap. */
const verticalLabel = ({ x, y, value }: LabelProps) =>
  value === undefined ? null : (
    <text
      x={x} y={y} transform={`rotate(-90 ${x} ${y})`} textAnchor="start" dominantBaseline="central"
      fontSize={11} fill={seriesColour(0)}
    >
      {value}
    </text>
  );

export function IncidentRateChart({ rows, per }: { rows: Row[]; per: number }): JSX.Element {
  const rateName = `Bad + worst per ${per} PRs, 4-week rolling`;
  const mergedName = "Merged PRs (per week, right axis)";
  const rateTitle = `Incidents per ${per} merged PRs (4-week rolling)`;
  const mergedTitle = "Merged PRs per week";
  const labelled = new Set(rows.filter((r) => r.rate !== null).slice(-LABELLED_POINTS).map((r) => r.week));
  // One tick per month (its first week shown), so a month name is not repeated for every week.
  const monthStarts = rows.filter((r, i) => i === 0 || month(r.week) !== month(rows[i - 1].week)).map((r) => r.week);
  // Only formats the server's numbers for display; nothing is computed here.
  const data = rows.map((r) => ({ ...r, label: labelled.has(r.week) ? r.rate!.toFixed(2) : undefined }));
  return (
    <div role="img" aria-label={`${rateName}; ${mergedName}`}>
      <ResponsiveContainer width="100%" height={360}>
        <ComposedChart data={data} margin={{ top: 44, right: 8, left: 0, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey="week" ticks={monthStarts} tickFormatter={month} />
          <YAxis
            yAxisId="left" tick={{ fill: seriesColour(0) }}
            label={{ value: rateTitle, angle: -90, position: "insideLeft", style: { textAnchor: "middle", fill: seriesColour(0) } }}
          />
          <YAxis
            yAxisId="right" orientation="right" tick={{ fill: seriesColour(1) }}
            label={{ value: mergedTitle, angle: 90, position: "insideRight", style: { textAnchor: "middle", fill: seriesColour(1) } }}
          />
          <Tooltip labelFormatter={(week) => `Week of ${week}`} />
          <Legend />
          <Line
            yAxisId="left" type="monotone" dataKey="rate" name={rateName} stroke={seriesColour(0)} strokeWidth={2}
            dot={{ r: 2 }} connectNulls={false} isAnimationActive={false}
          >
            <LabelList dataKey="label" position="top" content={verticalLabel} />
          </Line>
          <Line
            yAxisId="right" type="monotone" dataKey="merged_prs" name={mergedName} stroke={seriesColour(1)}
            strokeWidth={2} strokeDasharray="2 4" dot={false} isAnimationActive={false}
          />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
