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

const origins = (m: number, c: number) => ({ MoveDocs: m, C3: c, "CMS Integration": 0, Other: 0, "Not set": 0 });
const rel = (name: string, major: string, keys: string[], sp: number, by: Record<string, number>, current = false) => ({
  name, major, date: "2026-01-01", window_start: "2026-01-01", window_end: current ? null : "2026-02-01",
  current, defects: keys.length, defect_keys: keys, sp, by_origin: by,
});
const def = (key: string, release: string, major: string, origin: string, status: string, sp: number | null) => ({
  key, summary: key, status, created: "2026-01-02", origin, origin_group: origin, warranty: null, sp, release, major,
});
const win = (major: string, keys: string[], sp: number, by: Record<string, number>, current = false) => ({
  major, defects: keys.length, defect_keys: keys, sp, by_origin: by, current,
});

// Every number below is what the server sends; the view only renders it.
const data = {
  project: "MD", today: "2026-12-17", as_of: null, browse_url: "https://j/browse/",
  origin_groups: ["MoveDocs", "C3", "CMS Integration", "Other", "Not set"],
  releases: [
    rel("3.30.0", "3.30.0", ["MD-1", "MD-2", "MD-3"], 6, origins(2, 1)),
    rel("3.30.1", "3.30.0", ["MD-4"], 1, origins(1, 0)),
    rel("3.31.0", "3.31.0", [], 0, origins(0, 0), true),
  ],
  families: [
    { ...win("3.30.0", ["MD-1", "MD-2", "MD-3", "MD-4"], 7, origins(3, 1)), releases: ["3.30.0", "3.30.1"] },
    { ...win("3.31.0", [], 0, origins(0, 0), true), releases: ["3.31.0"] },
  ],
  majors: [win("3.30.0", ["MD-1", "MD-2", "MD-3", "MD-4"], 7, origins(3, 1)), win("3.31.0", [], 0, origins(0, 0), true)],
  totals: { caught: 0, escaped: 0, rate: null, band: null },
  kpis: {
    total: 4, total_keys: ["MD-1", "MD-2", "MD-3", "MD-4"], sp: 7, sp_per_defect: 1.8,
    movedocs: 3, movedocs_keys: ["MD-1", "MD-2", "MD-4"], movedocs_share: 0.75,
    c3: 1, c3_keys: ["MD-3"], c3_share: 0.25,
    top: { name: "3.30.0", defects: 3, defect_keys: ["MD-1", "MD-2", "MD-3"], current: false },
  },
  major_view: {
    kpis: {
      total: 4, total_keys: ["MD-1", "MD-2", "MD-3", "MD-4"], sp: 7, sp_per_defect: 1.8,
      movedocs: 3, movedocs_keys: ["MD-1", "MD-2", "MD-4"], movedocs_share: 0.75,
      c3: 1, c3_keys: ["MD-3"], c3_share: 0.25,
      top: { name: "3.30.0", defects: 4, defect_keys: ["MD-1", "MD-2", "MD-3", "MD-4"], current: false },
    },
    by_origin: [{ name: "MoveDocs", count: 3, keys: ["MD-1", "MD-2", "MD-4"] }, { name: "C3", count: 1, keys: ["MD-3"] }],
    other_origins: [],
    by_status: [{ name: "Done", count: 3, keys: ["MD-1", "MD-3", "MD-4"] }, { name: "Open", count: 1, keys: ["MD-2"] }],
    before_first_window: ["MD-9"],
  },
  by_origin: [
    { name: "MoveDocs", count: 3, keys: ["MD-1", "MD-2", "MD-4"] },
    { name: "C3", count: 1, keys: ["MD-3"] },
  ],
  other_origins: [],
  by_status: [
    { name: "Done", count: 3, keys: ["MD-1", "MD-3", "MD-4"] },
    { name: "Open", count: 1, keys: ["MD-2"] },
  ],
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
      screen.getAllByText(label).some((el) => el.parentElement?.textContent?.startsWith(value + label));
    expect(kpi("Defects", "4")).toBe(true); // defects with a release
    expect(kpi("Story points", "7")).toBe(true);
    expect(kpi("MoveDocs", "75%")).toBe(true); // 3 of 4
    expect(kpi("C3", "25%")).toBe(true);
    expect(kpi("Most defects (release)", "3.30.0 (3)")).toBe(true);
    expect(screen.getByText("avg 1.8 SP per defect")).toBeTruthy();
    expect(screen.getByText(/before the first release window/)).toBeTruthy();
  });

  it("stacks the chart by origin per release, then per major", () => {
    setup();
    let p = chart.mock.calls.at(-1)![0];
    expect(p.categories).toEqual(["3.30.0", "3.30.1", "3.31.0 (current)"]);
    expect(p.series).toEqual([
      { label: "MoveDocs", values: [2, 1, 0] },
      { label: "C3", values: [1, 0, 0] },
    ]); // straight from each release's by_origin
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

  it("KPI counts drill: total, origin shares and most defects", () => {
    const onDrill = setup();
    fireEvent.click(screen.getAllByRole("link", { name: "4" })[0]);
    expect(onDrill).toHaveBeenLastCalledWith({ title: "All defects in release windows", kind: "defects", keys: ["MD-1", "MD-2", "MD-3", "MD-4"] });
    fireEvent.click(screen.getByRole("link", { name: "75%" }));
    expect(onDrill).toHaveBeenLastCalledWith({ title: "Origin · MoveDocs", kind: "defects", keys: ["MD-1", "MD-2", "MD-4"] });
    fireEvent.click(screen.getByRole("link", { name: "3.30.0 (3)" }));
    expect(onDrill).toHaveBeenLastCalledWith({ title: "3.30.0 · defects", kind: "defects", keys: ["MD-1", "MD-2", "MD-3"] });
    fireEvent.click(screen.getByRole("radio", { name: "Major release" }));
    expect(screen.getByText("Most defects (major)")).toBeTruthy();
    expect(screen.getByRole("link", { name: "3.30.0 (4)" })).toBeTruthy();
  });

  it("names the Jira origins folded into Other", () => {
    render(<DefectsByRelease data={{ ...data, other_origins: ["Vendor X"] }} onDrill={vi.fn()} />);
    expect(screen.getByText("Other groups these Jira origins: Vendor X.")).toBeTruthy();
  });

  it("major mode switches KPIs, tallies and the earlier-defects note to the major view", () => {
    const major = {
      ...data.major_view,
      kpis: { ...data.major_view.kpis, total: 2, total_keys: ["MD-1", "MD-2"] },
      by_status: [{ name: "Blocked", count: 2, keys: ["MD-1", "MD-2"] }],
      before_first_window: ["MD-8", "MD-9"],
    };
    const onDrill = vi.fn();
    render(<DefectsByRelease data={{ ...data, major_view: major }} onDrill={onDrill} />);
    expect(screen.queryByText("Blocked")).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "Major release" }));
    expect(screen.getByText("Blocked")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("link", { name: "2" })[0]);
    expect(onDrill).toHaveBeenLastCalledWith({ title: "All defects in release windows", kind: "defects", keys: ["MD-1", "MD-2"] });
    expect(screen.getByText(/before the first major release window/)).toBeTruthy();
  });

  it("a family that appears after a refetch starts open", () => {
    const { rerender } = render(<DefectsByRelease data={data} onDrill={vi.fn()} />);
    const more = {
      ...data,
      families: [...data.families, { major: "3.32.0", defects: 0, defect_keys: [], sp: 0, by_origin: {}, current: false, releases: [] }],
    } as ReleasesData;
    rerender(<DefectsByRelease data={more} onDrill={vi.fn()} />);
    expect(screen.getByRole("button", { name: /3\.32\.0 · 0 defects/ }).getAttribute("aria-expanded")).toBe("true");
    const expand = screen.getByRole("button", { name: "Expand all" });
    expect((expand as HTMLButtonElement).disabled || expand.getAttribute("aria-disabled") === "true").toBe(true);
  });
});
