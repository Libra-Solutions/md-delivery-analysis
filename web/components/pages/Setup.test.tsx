import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const write = vi.fn();
const fixtures: Record<string, unknown> = {
  "/api/repos": {
    repos: [{ repository_id: "{abc/1}", workspace: "acme", slug: "web", status: "ok", last_run: null, detail_done: 3, detail_total: 4 }],
  },
  "/api/projects": {
    projects: [{
      project_key: "MD", name: "Move Docs", project_id: "10001", story_points_field: "customfield_10004",
      status: "never", last_run: null, issues: 0, unmapped: ["Brand New"],
    }],
  },
  "/api/projects/available": { projects: [{ key: "OPS", name: "Operations" }] },
  "/api/projects/MD/statuses": {
    statuses: [{ name: "Brand New", category: null }, { name: "Done", category: "done" }],
    categories: ["todo", "in_progress", "in_review", "done", "dropped"],
  },
  "/api/settings": {
    report_tz: "Europe/London", window_days: 90, overlap_hours: 2, refresh_after_minutes: 30,
    database: "data/da.sqlite", credentials: { BITBUCKET: true, JIRA: false },
  },
};
vi.mock("@/lib/query", () => ({
  useApi: (path: string | null) => ({ data: path ? fixtures[path] : undefined }),
  useWrite: () => write,
  recheckVersion: vi.fn(),
}));

import { SelectionView, SettingsView } from "./Setup";

afterEach(cleanup);
beforeEach(() => {
  write.mockReset();
  write.mockResolvedValue({ workspace: "acme", slug: "api" });
});

describe("Setup", () => {
  it("add_repo_posts_and_rechecks", async () => {
    render(<SelectionView />);
    fireEvent.change(screen.getByLabelText(/Repository/), { target: { value: "acme/api" } });
    fireEvent.click(screen.getByText("Add repository"));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/repos", "POST", { repo: "bitbucket:acme/api" }));
    await screen.findByText("Added acme/api.");
  });

  it("remove_repo_deletes", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<SelectionView />);
    fireEvent.click(screen.getByText("Remove"));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/repos/" + encodeURIComponent("{abc/1}"), "DELETE"));
  });

  it("add_project_posts_and_reports_unmapped_statuses", async () => {
    write.mockResolvedValue({ project_key: "MD", name: "Move Docs", unmapped: ["Brand New"] });
    render(<SelectionView />);
    fireEvent.change(screen.getByLabelText(/Jira project/), { target: { value: "MD" } });
    fireEvent.click(screen.getByText("Add project"));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/projects", "POST", { project: "MD" }));
    await screen.findByText(/Added MD \(Move Docs\)\. Map these statuses before syncing: Brand New\./);
    expect(screen.getByText("Statuses in MD")).toBeTruthy();
  });

  it("add_project_sends_an_explicit_points_field", async () => {
    write.mockResolvedValue({ project_key: "MD", name: "Move Docs", unmapped: [] });
    render(<SelectionView />);
    fireEvent.change(screen.getByLabelText(/Jira project/), { target: { value: "https://acme.atlassian.net/browse/MD-1" } });
    fireEvent.change(screen.getByLabelText(/Story points field/), { target: { value: "customfield_11168" } });
    fireEvent.click(screen.getByText("Add project"));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/projects", "POST", {
      project: "https://acme.atlassian.net/browse/MD-1", points_field: "customfield_11168",
    }));
    await screen.findByText("Added MD (Move Docs).");
  });

  it("add_project_failure_is_shown", async () => {
    write.mockRejectedValue(new Error("Project ZZ was not found, or this token cannot browse it."));
    render(<SelectionView />);
    fireEvent.change(screen.getByLabelText(/Jira project/), { target: { value: "ZZ" } });
    fireEvent.click(screen.getByText("Add project"));
    await screen.findByText(/Project ZZ was not found/);
  });

  it("project_list_and_remove", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<SelectionView />);
    expect(screen.getByText("Move Docs")).toBeTruthy();
    expect(screen.getAllByText("Brand New").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByText("Remove project"));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/projects/MD", "DELETE"));
  });

  it("statuses_panel_lists_jira_statuses", () => {
    render(<SelectionView />);
    fireEvent.click(screen.getByText("Statuses"));
    expect(screen.getByText("Statuses in MD")).toBeTruthy();
    expect(screen.getByText("Done")).toBeTruthy();
  });

  it("listing_jira_projects_shows_a_picker", () => {
    render(<SelectionView />);
    fireEvent.click(screen.getByText("List Jira projects"));
    expect(screen.getAllByText("Projects this token can see").length).toBeGreaterThan(0);
  });

  it("settings_values_shown", () => {
    render(<SettingsView />);
    expect(screen.getByText("Europe/London")).toBeTruthy();
    expect(screen.getByText("90 days")).toBeTruthy();
    expect(screen.getByText("missing")).toBeTruthy();
  });
});
