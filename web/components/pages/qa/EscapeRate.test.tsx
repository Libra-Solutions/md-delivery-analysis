import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, cleanup, within } from "@testing-library/react";

vi.mock("@/components/charts/Charts", () => ({
  LineChart: (p: { series: { label: string; points: { x: string; y: number | null }[] }[] }) => (
    <div data-testid="line" data-points={JSON.stringify(p.series[0].points)} />
  ),
  StackedBarChart: (p: { categories: string[]; series: { label: string }[]; stacked?: boolean }) => (
    <div data-testid="bars" data-stacked={String(p.stacked)} data-cats={p.categories.join(",")}
      data-series={p.series.map((s) => s.label).join(",")} />
  ),
}));

import { EscapeRate } from "./EscapeRate";
import type { ReleasesData } from "./types";

const major = (m: string, o: Record<string, unknown>) => ({
  major: m, window_start: "2026-01-01", window_end: null, current: false, trackers: [],
  caught: 0, caught_keys: [], escaped: 0, escaped_keys: [], warranty_yes: 0, warranty_yes_keys: [],
  pending: 0, pending_keys: [], rate: null, band: null, ...o,
});

const data = {
  project: "MD", browse_url: "https://keyjira.atlassian.net/browse/",
  majors: [
    major("3.39.0", { caught: 10, caught_keys: ["C-1"], escaped: 20, escaped_keys: ["E-1", "E-2"], warranty_yes: 3, warranty_yes_keys: ["E-1"], pending: 1, pending_keys: ["E-2"], rate: 0.66, band: "red" }),
    major("3.40.0", { caught: 30, caught_keys: ["C-2"], escaped: 10, escaped_keys: ["E-3"], rate: 0.3, band: "amber" }),
    major("3.41.0", { caught: 16, caught_keys: ["C-3"], escaped: 4, escaped_keys: ["E-4"], rate: 0.2, band: "green" }),
    major("3.42.0", { current: true, caught: 99, caught_keys: ["C-9"], escaped: 77, escaped_keys: ["E-9"], rate: 0.4375, band: "amber" }),
  ],
  totals: {
    caught: 56, caught_keys: ["C-1", "C-2", "C-3"], caught_majors: ["3.39.0", "3.40.0", "3.41.0"],
    escaped: 34, escaped_keys: ["E-1", "E-2", "E-3", "E-4"],
    warranty_yes: 3, warranty_yes_keys: ["E-1"], pending: 1, pending_keys: ["E-2"],
    majors_tracked: 3, rate: 0.378, band: "amber",
  },
} as unknown as ReleasesData;

afterEach(cleanup);

describe("EscapeRate", () => {
  it("lists_each_major_with_counts_and_marks_current", () => {
    render(<EscapeRate data={data} onDrill={() => {}} />);
    const row = screen.getByText("3.41.0").closest("tr")!;
    expect(within(row).getByText("16")).toBeInTheDocument();
    expect(within(row).getByText("4")).toBeInTheDocument();
    const cur = screen.getByText("3.42.0 (current)").closest("tr")!;
    expect(cur).toHaveTextContent("current");
  });

  it("total_row_excludes_current_major", () => {
    render(<EscapeRate data={data} onDrill={() => {}} />);
    const total = screen.getByText("Completed windows").closest("tr")!;
    expect(within(total).getByText("56")).toBeInTheDocument();
    expect(within(total).getByText("34")).toBeInTheDocument();
    expect(within(total).getByText("38%")).toBeInTheDocument();
    expect(within(total).queryByText("99")).toBeNull();
  });

  it("kpis_use_totals", () => {
    render(<EscapeRate data={data} onDrill={() => {}} />);
    expect(screen.getByText("Majors tracked, plus 3.42.0 (current)").previousSibling).toHaveTextContent("3");
    expect(screen.getByText("Overall escape rate").previousSibling).toHaveTextContent("38%");
  });

  it("rate_cells_show_percent_and_band", () => {
    render(<EscapeRate data={data} onDrill={() => {}} />);
    expect(screen.getByText("66%").closest("[data-band]")).toHaveAttribute("data-band", "red");
    expect(screen.getByText("30%").closest("[data-band]")).toHaveAttribute("data-band", "amber");
    expect(screen.getByText("20%").closest("[data-band]")).toHaveAttribute("data-band", "green");
  });

  it("caught_count_drills_with_caught_kind", () => {
    const onDrill = vi.fn();
    render(<EscapeRate data={data} onDrill={onDrill} />);
    const row = screen.getByText("3.41.0").closest("tr")!;
    fireEvent.click(within(row).getByRole("link", { name: "16" }));
    expect(onDrill).toHaveBeenCalledWith({ title: "3.41.0 · bugs caught", kind: "caught", keys: ["C-3"], majors: ["3.41.0"] });
  });

  it("escaped_warranty_pending_drill_with_defects_kind", () => {
    const onDrill = vi.fn();
    render(<EscapeRate data={data} onDrill={onDrill} />);
    const row = screen.getByText("3.39.0").closest("tr")!;
    fireEvent.click(within(row).getByRole("link", { name: "20" }));
    expect(onDrill).toHaveBeenLastCalledWith({ title: "3.39.0 · escaped", kind: "defects", keys: ["E-1", "E-2"] });
    fireEvent.click(within(row).getByRole("link", { name: "3" }));
    expect(onDrill).toHaveBeenLastCalledWith({ title: "3.39.0 · warranty Yes", kind: "defects", keys: ["E-1"] });
    fireEvent.click(within(row).getByRole("link", { name: "1" }));
    expect(onDrill).toHaveBeenLastCalledWith({ title: "3.39.0 · pending warranty", kind: "defects", keys: ["E-2"] });
  });

  it("charts_get_majors_and_grouped_bars", () => {
    render(<EscapeRate data={data} onDrill={() => {}} />);
    expect(screen.getByTestId("bars")).toHaveAttribute("data-stacked", "false");
    expect(screen.getByTestId("bars")).toHaveAttribute("data-series", "Bugs caught,Escaped");
    expect(screen.getByTestId("bars")).toHaveAttribute("data-cats", "3.39.0,3.40.0,3.41.0,3.42.0");
    expect(JSON.parse(screen.getByTestId("line").getAttribute("data-points")!)[0]).toEqual({ x: "3.39.0", y: 66 });
  });

  it("shows_methodology_note", () => {
    render(<EscapeRate data={data} onDrill={() => {}} />);
    expect(screen.getByText(/escaped ÷ \(caught \+ escaped\)/i)).toBeInTheDocument();
  });

  it("kpi_counts_drill_with_completed_window_keys", () => {
    const onDrill = vi.fn();
    render(<EscapeRate data={data} onDrill={onDrill} />);
    fireEvent.click(screen.getByText("Bugs caught", { selector: "span" }).previousSibling!.firstChild as Element);
    expect(onDrill).toHaveBeenLastCalledWith({
      title: "Completed windows · bugs caught", kind: "caught", keys: ["C-1", "C-2", "C-3"], majors: ["3.39.0", "3.40.0", "3.41.0"],
    });
    fireEvent.click(screen.getByText(/^Escaped defects/).previousSibling!.firstChild as Element);
    expect(onDrill).toHaveBeenLastCalledWith({
      title: "Completed windows · escaped", kind: "defects", keys: ["E-1", "E-2", "E-3", "E-4"], majors: undefined,
    });
    expect(screen.getByText("Escaped defects (3 with Warranty = Yes)")).toBeTruthy();
  });

});
