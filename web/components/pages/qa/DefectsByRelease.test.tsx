import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { DefectsByRelease } from "./DefectsByRelease";
import type { ReleasesData } from "./types";

const chart = vi.fn();
vi.mock("@/components/charts/Charts", () => ({
  StackedBarChart: (p: unknown) => {
    chart(p);
    return <span data-testid="stacked" />;
  },
}));

const rel = (name: string, major: string, keys: string[], sp: number, current = false) => ({
  name, major, date: "2026-01-01", window_start: "2026-01-01", window_end: current ? null : "2026-02-01",
  current, defects: keys.length, defect_keys: keys, sp,
});
const def = (key: string, release: string, major: string, origin: string, status: string, sp: number | null) => ({
  key, summary: key, status, created: "2026-01-02", origin, warranty: null, sp, release, major,
});

const data = {
  project: "MD", today: "2026-12-17", as_of: null, browse_url: "https://j/browse/",
  releases: [
    rel("3.30.0", "3.30.0", ["MD-1", "MD-2", "MD-3"], 6),
    rel("3.30.1", "3.30.0", ["MD-4"], 1),
    rel("3.31.0", "3.31.0", [], 0, true),
  ],
  majors: [],
  totals: { caught: 0, escaped: 0, rate: null, band: null },
  defects: [
    def("MD-1", "3.30.0", "3.30.0", "MoveDocs", "Done", 2),
    def("MD-2", "3.30.0", "3.30.0", "MoveDocs", "Open", 4),
    def("MD-3", "3.30.0", "3.30.0", "C3", "Done", null),
    def("MD-4", "3.30.1", "3.30.0", "MoveDocs", "Done", 1),
    def("MD-9", null as unknown as string, null as unknown as string, "C3", "Done", 5),
  ],
  caught: [],
  before_first_window: ["MD-9"],
} as unknown as ReleasesData;

const setup = () => {
  const onDrill = vi.fn();
  render(<DefectsByRelease data={data} onDrill={onDrill} />);
  return onDrill;
};

afterEach(cleanup);

describe("DefectsByRelease", () => {
  it("shows KPIs and the before-first-window note", () => {
    setup();
    const kpi = (label: string, value: string) =>
      screen.getAllByText(label).some((el) => el.parentElement?.textContent === value + label);
    expect(kpi("Defects", "4")).toBe(true); // defects with a release
    expect(kpi("Story points", "7")).toBe(true);
    expect(kpi("MoveDocs", "75%")).toBe(true); // 3 of 4
    expect(kpi("C3", "25%")).toBe(true);
    expect(kpi("Most defects", "3.30.0 (3)")).toBe(true);
    expect(screen.getByText(/before the first release window/)).toBeTruthy();
  });

  it("stacks the chart by origin per release, then per major", () => {
    setup();
    let p = chart.mock.calls.at(-1)![0];
    expect(p.categories).toEqual(["3.30.0", "3.30.1", "3.31.0 (current)"]);
    expect(p.series).toEqual([
      { label: "MoveDocs", values: [2, 1, 0] },
      { label: "C3", values: [1, 0, 0] },
    ]);
    fireEvent.click(screen.getByRole("radio", { name: "Major release" }));
    p = chart.mock.calls.at(-1)![0];
    expect(p.categories).toEqual(["3.30.0", "3.31.0 (current)"]);
    expect(p.series[0].values).toEqual([3, 0]);
  });

  it("acceptance 5: families collapse, Expand all and Collapse all", () => {
    setup();
    const openCount = () => screen.queryAllByRole("button", { expanded: true }).length;
    const fam = screen.getByRole("button", { name: /3\.30\.0 · 4 defects/ });
    expect(fam.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(fam);
    expect(fam.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(screen.getByRole("button", { name: "Expand all" }));
    expect(fam.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Collapse all" }));
    expect(openCount()).toBe(0);
    expect(fam.getAttribute("aria-expanded")).toBe("false");
  });

  it("acceptance 6: major mode is one row per major, no families", () => {
    setup();
    fireEvent.click(screen.getByRole("radio", { name: "Major release" }));
    expect(screen.queryByRole("button", { name: "Expand all" })).toBeNull();
    expect(screen.queryByRole("button", { expanded: true })).toBeNull();
    const rows = screen.getAllByRole("row").map((r) => r.textContent ?? "");
    expect(rows.some((t) => t.startsWith("3.30.0") && t.includes("4"))).toBe(true);
    expect(rows.some((t) => t.startsWith("3.30.1"))).toBe(false);
  });

  it("acceptance 7: origin, status and table counts drill with defect keys", () => {
    const onDrill = setup();
    const originTable = screen.getByRole("heading", { name: "By origin" }).closest("div")!.parentElement!;
    fireEvent.click(within(originTable).getByRole("link", { name: "3" }));
    expect(onDrill).toHaveBeenLastCalledWith({ title: "Origin · MoveDocs", kind: "defects", keys: ["MD-1", "MD-2", "MD-4"] });

    const statusTable = screen.getByRole("heading", { name: "By status" }).closest("div")!.parentElement!;
    fireEvent.click(within(statusTable).getByRole("link", { name: "1" }));
    expect(onDrill).toHaveBeenLastCalledWith({ title: "Status · Open", kind: "defects", keys: ["MD-2"] });

    fireEvent.click(screen.getByRole("radio", { name: "Major release" }));
    const links = screen.getAllByRole("link", { name: "4" });
    fireEvent.click(links[links.length - 1]);
    expect(onDrill).toHaveBeenLastCalledWith({ title: "3.30.0 · defects", kind: "defects", keys: ["MD-1", "MD-2", "MD-3", "MD-4"] });
  });
});
