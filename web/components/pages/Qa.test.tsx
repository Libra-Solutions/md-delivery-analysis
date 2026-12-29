import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, cleanup } from "@testing-library/react";

const data = {
  project: "PROJ", window: { start: "2026-01-01", end: "2026-06-30" }, unsprinted_tested: 2,
  headline: { sprint: { name: "S2", fail_rate: 0.25, escape_rate: 0.1 } },
  sprints: [
    { name: "S1", in_progress: false, tested: 8, failed: 2, failed_keys: ["A-1", "A-2"], fail_rate: 0.25, sub_bugs_per_story: 0.5, defects: 1, defect_keys: ["D-1"], bugs: 2, sub_bugs: 1, escape_rate: 0.1 },
    { name: "S2", in_progress: true, tested: 4, failed: 0, failed_keys: [], fail_rate: 0, sub_bugs_per_story: null, defects: 0, defect_keys: [], bugs: 0, sub_bugs: 0, escape_rate: null },
  ],
  months: [{ month: "2026-01", defects: 1, defect_keys: ["D-1"], bugs: 2, sub_bugs: 1, escape_rate: 0.25 }],
  releases: [{ release: "1.02", in_progress: false, bugs: 3, bug_keys: ["B-1"], regression_stories: ["R-1", "R-2"] }],
};

const rel = { project: "MD", year_start: "2026-01-01", today: "2026-12-17", defects: [], caught: [] };
let view = "";
const setParam = vi.fn();
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(view ? `view=${view}` : "") }));
vi.mock("@/lib/query", () => ({ useApi: (p: string) => ({ data: p === "/api/qa" ? data : p === "/api/qa/releases" ? rel : undefined }) }));
vi.mock("./qa/DefectsByRelease", () => ({ DefectsByRelease: ({ onDrill }: { onDrill: (d: unknown) => void }) => <button onClick={() => onDrill({ title: "T", kind: "defects", keys: [] })}>defects-view</button> }));
vi.mock("./qa/EscapeRate", () => ({ EscapeRate: () => <div>escape-view</div> }));
vi.mock("./qa/TicketList", () => ({ TicketList: () => <div>ticket-list</div> }));
vi.mock("@/lib/filters", () => ({
  useFilters: () => ({ team: "t1", window: "30d", from: "", to: "", metric: "", inactive: "", id: "" }),
  useSetParam: () => setParam,
  filterQuery: (f: { team: string; window: string }) => `?team=${f.team}&window=${f.window}`,
}));
vi.mock("@/lib/format", () => ({
  fmt: (v: number | null | undefined, unit?: string) => (v === null || v === undefined ? "–" : unit === "ratio" ? Math.round(v * 100) + "%" : String(v)),
}));
vi.mock("@/components/charts/Charts", () => ({ LineChart: () => <div data-testid="line" />, BarChart: () => <div data-testid="bar" /> }));

import { Qa } from "./Qa";

afterEach(() => { cleanup(); view = ""; setParam.mockClear(); });

describe("Qa", () => {
  it("shows_fail_rate_by_sprint", () => {
    view = "sprints";
    render(<Qa />);
    expect(screen.getAllByText("S1").length).toBe(2);
    expect(screen.getAllByText("S2 (in progress)").length).toBe(2);
    expect(screen.getByText("QA fail rate · S2")).toBeInTheDocument();
    expect(screen.getAllByText("25%").length).toBeGreaterThan(0);
    expect(screen.getByText(/2 tested Stories had no sprint/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("link", { name: "2" }));
    expect(screen.getByText("A-1, A-2")).toBeInTheDocument();
  });

  it("csv_link_keeps_filters", () => {
    view = "sprints";
    render(<Qa />);
    expect(screen.getByRole("link", { name: "Download CSV" })).toHaveAttribute("href", "/api/qa/export.csv?team=t1&window=30d");
  });

  it("defaults_to_defects_and_opens_drill", () => {
    render(<Qa />);
    expect(screen.getByRole("tab", { name: "Defects by release" })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(screen.getByText("defects-view"));
    expect(screen.getByText("ticket-list")).toBeInTheDocument();
  });

  it("release_views_state_their_scope", () => {
    render(<Qa />);
    expect(screen.getByText(/Jira project MD, every release from 2026-01-01 to 2026-12-17\. The team and window pickers above do not apply here\./)).toBeInTheDocument();
  });

  it("selected_tab_controls_its_panel", () => {
    view = "escape";
    render(<Qa />);
    const tab = screen.getByRole("tab", { name: "Escape rate" });
    const panel = screen.getByRole("tabpanel");
    expect(tab).toHaveAttribute("aria-controls", panel.id);
    expect(panel).toHaveAttribute("aria-labelledby", tab.id);
    expect(panel).toContainElement(screen.getByText("escape-view"));
  });

  it("view_param_selects_escape_tab", () => {
    view = "escape";
    render(<Qa />);
    expect(screen.getByRole("tab", { name: "Escape rate" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("escape-view")).toBeInTheDocument();
  });

  it("clicking_tab_sets_view_param", () => {
    render(<Qa />);
    fireEvent.click(screen.getByRole("tab", { name: "Sprint QA" }));
    expect(setParam).toHaveBeenCalledWith("view", "sprints");
  });

  it("old_sprint_view_link_still_opens_sprint_qa", () => {
    view = "sprint";
    render(<Qa />);
    expect(screen.getByRole("tab", { name: "Sprint QA" })).toHaveAttribute("aria-selected", "true");
  });

  it("sprint_tab_drops_regression_panel", () => {
    view = "sprints";
    render(<Qa />);
    expect(screen.queryByText("Regression bugs by release")).toBeNull();
  });
});
