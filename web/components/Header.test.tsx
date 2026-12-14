import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, act, cleanup } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";

const state = vi.hoisted(() => ({
  sources: {} as unknown,
  refetch: vi.fn(),
  write: vi.fn(),
  recheck: vi.fn(),
  signOut: vi.fn(),
  me: {} as unknown,
  setParam: vi.fn(),
  filters: { team: "", window: "", from: "", to: "", metric: "", inactive: "", id: "" } as Record<string, string>,
}));

vi.mock("@/lib/query", () => ({
  useApi: (path: string) =>
    path === "/api/teams"
      ? { data: { teams: [{ team_id: "t1", name: "Team One" }] } }
      : path === "/api/auth/me"
        ? { data: state.me }
        : { data: state.sources, refetch: state.refetch },
  useWrite: () => state.write,
  recheckVersion: state.recheck,
}));
vi.mock("@/lib/filters", () => ({
  useFilters: () => state.filters,
  useSetParam: () => state.setParam,
  windowOptions: () => [["", "Team default"], ["30d", "Last 30 days"], ["custom", "Custom dates"]],
}));
vi.mock("@/lib/session", () => ({ signOut: (w: unknown) => state.signOut(w) }));
vi.mock("@/lib/format", () => ({ ago: (iso: string | null) => (iso ? "5 min ago" : "never") }));

import { Header } from "./Header";

const sources = (running: boolean) => ({
  sources: [
    { connector: "jira", failed: false, age_minutes: 10, last_run: "x", error: null },
    { connector: "bitbucket", failed: false, age_minutes: 500, last_run: "y", error: null },
    { connector: "claude_usage", failed: true, age_minutes: 1, last_run: "z", error: "boom <b>" },
  ],
  configured: ["jira", "bitbucket", "claude_usage"],
  waiting: ["confluence"],
  refresh_after_minutes: 60,
  refresh: { running },
});

afterEach(cleanup);

beforeEach(() => {
  vi.clearAllMocks();
  state.write.mockResolvedValue({});
  state.filters = { team: "", window: "", from: "", to: "", metric: "", inactive: "", id: "" };
  state.sources = sources(false);
});

describe("Header", () => {
  it("custom_dates_only_for_custom_window", () => {
    const { unmount } = render(<Header />);
    expect(screen.queryByLabelText("From")).toBeNull();
    unmount();
    state.filters.window = "custom";
    render(<Header />);
    expect(screen.getByLabelText("From")).toBeInTheDocument();
    expect(screen.getByLabelText("To")).toBeInTheDocument();
  });

  it("chip_kinds_from_sources", () => {
    render(<Header />);
    const kind = (t: string) => screen.getByText(t).closest("[data-kind]")?.getAttribute("data-kind");
    expect(kind("jira synced 5 min ago")).toBe("fresh");
    expect(kind("bitbucket synced 5 min ago")).toBe("stale");
    expect(kind("claude_usage failed")).toBe("failed");
    expect(screen.getByText("claude_usage failed").closest("[data-error]")).toHaveAttribute("data-error", "boom <b>");
    expect(kind("confluence not connected")).toBe("waiting");
  });

  it("finished_refresh_rechecks_version", () => {
    state.sources = sources(true);
    const { rerender } = render(<Header />);
    expect(screen.getByText("refreshing")).toBeInTheDocument();
    expect(state.recheck).not.toHaveBeenCalled();
    state.sources = sources(false);
    rerender(<Header />);
    expect(state.recheck).toHaveBeenCalledTimes(1);
  });

  it("refreshing_badge_names_the_current_scope_with_a_spinner", () => {
    state.sources = { ...sources(true), refresh: { running: true, current: [{ connector: "jira", scope: "MD", label: "jira/MD" }] } };
    render(<Header />);
    expect(screen.getByText("refreshing jira/MD")).toBeInTheDocument();
    expect(screen.getByLabelText("Sync running")).toBeInTheDocument();
  });

  it("polls_only_while_running", () => {
    vi.useFakeTimers();
    try {
      state.sources = sources(false);
      const idle = render(<Header />);
      state.refetch.mockClear();
      act(() => { vi.advanceTimersByTime(9000); });
      expect(state.refetch).not.toHaveBeenCalled();
      idle.unmount();
      state.sources = sources(true);
      render(<Header />);
      state.refetch.mockClear();
      act(() => { vi.advanceTimersByTime(9000); });
      expect(state.refetch).toHaveBeenCalledTimes(3);
    } finally {
      vi.useRealTimers();
    }
  });

  it("auto_refresh_posts_only_stale_once", () => {
    const { rerender } = render(<Header />);
    rerender(<Header />);
    expect(state.write).toHaveBeenCalledTimes(1);
    expect(state.write).toHaveBeenCalledWith("/api/refresh", "POST", { only_stale: true });
  });

  it("refresh_failure_shows_message", async () => {
    render(<Header />);
    state.write.mockRejectedValueOnce(new Error("nope"));
    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText("Refresh failed: nope")).toBeInTheDocument();
  });
  it("a_team_in_the_url_that_no_longer_exists_is_cleared", () => {
    state.filters.team = "gone";
    render(<Header />);
    expect(state.setParam).toHaveBeenCalledWith("team", "");
  });

  it("a_known_team_in_the_url_is_kept", () => {
    state.filters.team = "t1";
    render(<Header />);
    expect(state.setParam).not.toHaveBeenCalledWith("team", "");
  });
});

describe("Header sign out", () => {
  afterEach(() => {
    state.me = {};
  });

  it("hidden_when_not_signed_in", () => {
    render(<Header />);
    expect(screen.queryByText("Sign out")).toBeNull();
  });

  it("failed_sign_out_is_shown_and_sign_out_stays", async () => {
    state.me = { signed_in: true, email: "a@corp.example" };
    state.signOut.mockRejectedValueOnce(new Error("Server unavailable"));
    render(<Header />);
    fireEvent.click(screen.getByText("Sign out"));
    expect(await screen.findByText("Sign out failed, try again: Server unavailable")).toBeInTheDocument();
    expect(screen.getByText("Sign out")).toBeInTheDocument();
  });
});
