import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, cleanup, fireEvent } from "@testing-library/react";

let result: { data?: unknown; error?: unknown } = {};
const paths: string[] = [];
let chartProps: { rows: unknown; per: number } | null = null;

let search = "";
const setParam = vi.fn();
const prefetch = vi.fn(async (_paths: string[]) => ({ mutations: [], queries: [] }));

vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(search) }));
vi.mock("@/lib/filters", () => ({ useSetParam: () => setParam }));
vi.mock("@/lib/server-api", () => ({ prefetch: (paths: string[]) => prefetch(paths) }));
vi.mock("@/lib/query", () => ({ useApi: (p: string) => (paths.push(p), result) }));
vi.mock("@/components/charts/IncidentRateChart", () => ({
  IncidentRateChart: (props: { rows: unknown; per: number }) => {
    chartProps = props;
    return <div data-testid="chart" />;
  },
}));

import { Delivery } from "./Delivery";
import Page from "@/app/delivery/page";
import { proxy } from "@/proxy";

const rows = [{ week: "2026-12-21", merged_prs: 50, incidents: 1, rate: 0.5 }];

afterEach(() => { cleanup(); result = {}; chartProps = null; paths.length = 0; search = ""; setParam.mockClear(); prefetch.mockClear(); vi.unstubAllGlobals(); });

describe("Delivery", () => {
  it("empty_rows_show_empty_state_and_no_chart", () => {
    result = { data: { rows: [], per: 5 } };
    render(<Delivery />);
    expect(screen.getByText("No weeks to show yet.")).toBeInTheDocument();
    expect(screen.queryByTestId("chart")).toBeNull();
  });

  it("error_shows_error_banner", () => {
    result = { error: new Error("boom") };
    const { container } = render(<Delivery />);
    expect(screen.getByText("Could not load delivery numbers: boom")).toBeInTheDocument();
    expect(container.querySelector(".astryx-banner")).toHaveAttribute("data-status", "error");
    expect(screen.queryByTestId("chart")).toBeNull();
  });

  it("shows_loading_before_data", () => {
    render(<Delivery />);
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    expect(paths).toContain("/api/delivery/incidents?per=5");
  });

  it("notes_are_shown_as_plain_text", () => {
    result = { data: { rows, per: 5, notes: ["Incidents = <b>MD</b> Defects."] } };
    const { container } = render(<Delivery />);
    expect(screen.getByText("Incidents = <b>MD</b> Defects.")).toBeInTheDocument();
    expect(container.querySelector("b")).toBeNull();
  });

  it("title_uses_per", () => {
    result = { data: { rows, per: 5 } };
    render(<Delivery />);
    expect(screen.getByRole("heading", { level: 3, name: "Bad + worst incidents per 5 merged PRs, 4-week rolling" })).toBeInTheDocument();
  });

  it("passes_rows_and_per_to_chart", () => {
    result = { data: { rows, per: 5 } };
    render(<Delivery />);
    expect(screen.getByTestId("chart")).toBeInTheDocument();
    expect(chartProps).toEqual({ rows, per: 5 });
  });

  it.each([["", 5], ["per=12", 12], ["per=abc", 5], ["per=", 5], ["per=0", 1], ["per=500", 100]])(
    "slider_and_request_and_prefetch_agree_for_%s", async (query, per) => {
      search = query;
      render(<Delivery />);
      expect(screen.getByRole("slider")).toHaveAttribute("aria-valuenow", String(per));
      expect(paths).toContain(`/api/delivery/incidents?per=${per}`);
      await Page({ searchParams: Promise.resolve(Object.fromEntries(new URLSearchParams(query))) });
      expect(prefetch).toHaveBeenCalledWith([`/api/delivery/incidents?per=${per}`]);
    },
  );

  it("moving_the_slider_sets_per", () => {
    render(<Delivery />);
    fireEvent.keyDown(screen.getByRole("slider"), { key: "ArrowRight" });
    expect(setParam).toHaveBeenCalledWith("per", "6");
  });

  it("url_controls_the_slider_after_a_commit", () => {
    const view = render(<Delivery />);
    fireEvent.keyDown(screen.getByRole("slider"), { key: "ArrowRight" });
    search = "per=6";
    view.rerender(<Delivery />);
    search = "";
    paths.length = 0;
    view.rerender(<Delivery />);
    expect(screen.getByRole("slider")).toHaveAttribute("aria-valuenow", "5");
    expect(paths).toContain("/api/delivery/incidents?per=5");
  });

  it("keeps_the_chart_while_a_new_per_loads", () => {
    result = { data: { rows, per: 5 } };
    const view = render(<Delivery />);
    result = {};
    search = "per=12";
    view.rerender(<Delivery />);
    expect(screen.getByTestId("chart")).toBeInTheDocument();
    expect(screen.queryByText("Loading…")).toBeNull();
  });

  it("proxy_lets_a_delivery_viewer_request_with_a_query_string", async () => {
    const me = { login_required: true, signed_in: true, email: "d@acme.example", is_admin: false, role: "viewer_delivery", must_change_password: false };
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => me })));
    for (const path of ["/api/delivery/incidents?per=12", "/delivery?per=12"]) {
      const url = "http://localhost" + path;
      const res = await proxy({ nextUrl: new URL(url), url, method: "GET", headers: new Headers() } as never);
      expect(res.headers.get("x-middleware-next"), path).toBe("1");
    }
  });
});
