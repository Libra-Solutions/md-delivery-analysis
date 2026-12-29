import { cleanup, render, screen } from "@testing-library/react";
import { cloneElement } from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

vi.mock("recharts", async (orig) => {
  const mod = await orig<typeof import("recharts")>();
  return {
    ...mod,
    // give the chart a fixed size so jsdom can render it
    ResponsiveContainer: ({ children, height }: { children: React.ReactElement<{ width?: number; height?: number }>; height: number }) =>
      <div style={{ width: 600, height }}>{cloneElement(children, { width: 600, height })}</div>,
  };
});
import { IncidentRateChart, type Row } from "./IncidentRateChart";

beforeAll(() => {
  globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as never;
});

const rows = (rates: (number | null)[]): Row[] => rates.map((rate, i) => ({
  week: new Date(Date.UTC(2026, 9, 5 + 7 * i)).toISOString().slice(0, 10),
  merged_prs: 500, incidents: 1, rate,
}));

const curves = (c: HTMLElement) => Array.from(c.querySelectorAll("path.recharts-line-curve"));
const labels = (c: HTMLElement) =>
  Array.from(c.querySelectorAll(".recharts-label-list text")).map((t) => t.textContent).filter(Boolean);

describe("IncidentRateChart", () => {
  afterEach(cleanup);

  it("draws a solid rate line on the left axis and a dotted merged line on the right axis", () => {
    const { container } = render(<IncidentRateChart per={5} rows={rows([0.5, 1, 0.75])} />);
    const [rate, merged] = curves(container);
    expect(curves(container)).toHaveLength(2);
    expect(rate.getAttribute("stroke-dasharray")).toBeNull();
    expect(merged.getAttribute("stroke-dasharray")).toBeTruthy();
    const scale = (side: string) => Math.max(
      ...Array.from(container.querySelectorAll(`text[orientation="${side}"].recharts-cartesian-axis-tick-value`))
        .map((t) => Number(t.textContent)).filter((n) => !Number.isNaN(n)),
    );
    expect(scale("left")).toBeLessThanOrEqual(1); // rate
    expect(scale("right")).toBeGreaterThanOrEqual(500); // merged PRs
  });

  it("labels only the last 5 non-null rate points, with 2 decimals", () => {
    const { container } = render(<IncidentRateChart per={5} rows={rows([0.1, 0.2, 0.3, null, 0.4, 0.5, 1, 0.6, null])} />);
    expect(labels(container)).toEqual(["0.30", "0.40", "0.50", "1.00", "0.60"]);
  });

  it("draws the value labels vertically, so neighbouring ones cannot overlap", () => {
    const { container } = render(<IncidentRateChart per={5} rows={rows([0.1, 0.12, 0.26, 0.3, 0.31, 0.3])} />);
    const texts = Array.from(container.querySelectorAll(".recharts-label-list text"));
    expect(texts).toHaveLength(5);
    for (const text of texts) expect(text.getAttribute("transform")).toMatch(/^rotate\(-90[ ,]/);
  });

  it("renders one rate point labelled 0.50", () => {
    const { container } = render(
      <IncidentRateChart per={5} rows={[{ week: "2026-12-21", merged_prs: 50, incidents: 1, rate: 0.5 }]} />,
    );
    expect(labels(container)).toEqual(["0.50"]);
  });

  it("leaves a gap for a null rate instead of drawing 0", () => {
    const { container } = render(<IncidentRateChart per={5} rows={rows([0.5, 1, null, 0.75, 0.5])} />);
    const [rate, merged] = curves(container);
    expect(rate.getAttribute("d")?.match(/M/g)).toHaveLength(2);
    expect(merged.getAttribute("d")?.match(/M/g)).toHaveLength(1);
    expect(labels(container)).toEqual(["0.50", "1.00", "0.75", "0.50"]);
  });

  it("names both series in the legend and the accessible name, using per", () => {
    render(<IncidentRateChart per={5} rows={rows([0.5, 1])} />);
    expect(screen.getByText("Bad + worst per 5 PRs, 4-week rolling")).toBeTruthy();
    expect(screen.getByText("Merged PRs (per week, right axis)")).toBeTruthy();
    expect(screen.getByRole("img", { name: /Bad \+ worst per 5 PRs.*Merged PRs/ })).toBeTruthy();
  });

  it("titles both y axes, using per, in the colour of their line", () => {
    const { container } = render(<IncidentRateChart per={7} rows={rows([0.5, 1])} />);
    const [rate, merged] = curves(container);
    const fill = (title: string) => screen.getByText(title).closest("text")!.style.fill;
    expect(fill("Incidents per 7 merged PRs (4-week rolling)")).toBe(rate.getAttribute("stroke"));
    expect(fill("Merged PRs per week")).toBe(merged.getAttribute("stroke"));
  });

  it("labels the x axis with each short month once", () => {
    const { container } = render(<IncidentRateChart per={5} rows={rows(Array(9).fill(0.5))} />);
    const x = Array.from(container.querySelectorAll(".recharts-xAxis-tick-labels text")).map((t) => t.textContent);
    expect(x).toEqual(["Oct", "Nov"]);
  });
});
