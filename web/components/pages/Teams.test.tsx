import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const write = vi.fn();
const setParam = vi.fn();
const loadFresh = vi.fn();
let headerTeam = "t1";
let unmappedLoaded = true;
const fixtures: Record<string, unknown> = {
  "/api/teams": {
    teams: [{ team_id: "t1", name: "Core <b>", repos: [{ repository_id: "{r1}", name: "web" }], members: { active: 2, inactive: 1, excluded: 0 } }],
  },
  "/api/repos": { repos: [{ repository_id: "{r1}", slug: "web" }, { repository_id: "{r2}", slug: "api" }] },
  "/api/teams/t1": {
    team_id: "t1", name: "Core <b>", possible_duplicates: [],
    members: [
      { person_id: "p1", name: "Ann", status: "active", manual: false, last_commit: "2026-10-01T00:00:00Z", emails: ["a@x.io"] },
      { person_id: "p3", name: "Cy", status: "excluded", manual: true, last_commit: null, emails: [] },
      { person_id: "p4", name: "Dee", status: "inactive", manual: false, last_commit: null, emails: [] },
    ],
  },
  "/api/teams/t1/comparison": {
    team_id: "t1", custom: false,
    people: [{ person_id: "p1", name: "Ann", selected: true }, { person_id: "p2", name: "Bob", selected: true }],
  },
  "/api/people": { people: [{ person_id: "p1", name: "Ann" }, { person_id: "p3", name: "Cy" }, { person_id: "p4", name: "Dee" }, { person_id: "p5", name: "Eve" }] },
  "/api/teams/membership": {
    people: [
      { person_id: "p1", name: "Ann", teams: [{ team_id: "t2", name: "Alpha" }, { team_id: "t1", name: "Core <b>" }] },
      { person_id: "p5", name: "Eve", teams: [] },
    ],
  },
  "/api/people/duplicates": {
    groups: [{
      name: "Mike Smith",
      people: [
        { person_id: "m1", name: "Mike Smith", emails: ["mike@a.io"], accounts: [], teams: [], cohort: false },
        { person_id: "m2", name: "Mike Smith", emails: ["mike@b.io"], accounts: ["bitbucket:acc9"], teams: ["Core <b>"], cohort: true },
      ],
    }],
  },
  "/api/people/merges": {
    merges: [{
      merge_id: "g1", kept_id: "p1", kept_name: "Ann", merged_id: "x9", merged_name: "Ann B",
      merged_at: "2026-12-12T10:00:00Z", accounts: ["email:ann@b.io"],
    }],
  },
  "/api/identities/unmapped": {
    unmapped: [{ source: "bitbucket", account: "acc1", name_hint: "Zed", activity: 5 }],
    people: [{ person_id: "p1", name: "Ann" }],
  },
};
vi.mock("@/lib/query", () => ({
  useApi: (path: string | null) => ({
    data: path && (unmappedLoaded || path !== "/api/identities/unmapped") ? fixtures[path] : undefined,
  }),
  useWrite: () => write,
  recheckVersion: vi.fn(),
  loadFresh: (path: string) => loadFresh(path),
}));
vi.mock("@/lib/filters", () => ({
  useFilters: () => ({ team: headerTeam, window: "", from: "", to: "", metric: "", inactive: "", id: "" }),
  useSetParam: () => setParam,
}));

import { TeamsView } from "./Teams";

afterEach(cleanup);
beforeEach(() => {
  write.mockReset();
  write.mockResolvedValue({ team_id: "t9", summary: "added 3" });
  setParam.mockReset();
  loadFresh.mockReset();
  loadFresh.mockResolvedValue(undefined);
  headerTeam = "t1";
  unmappedLoaded = true;
});

describe("Teams", () => {
  it("renders names as text", () => {
    render(<TeamsView />);
    expect(screen.getAllByText("Core <b>").length).toBeGreaterThan(0);
  });

  it("create_team_posts", async () => {
    render(<TeamsView />);
    fireEvent.change(screen.getByLabelText("Team name"), { target: { value: "Platform" } });
    fireEvent.click(screen.getByLabelText("api"));
    fireEvent.click(screen.getByText("Create from these repositories"));
    await waitFor(() =>
      expect(write).toHaveBeenCalledWith("/api/teams", "POST", { name: "Platform", repos: ["bitbucket:{r1}"] }),
    );
    await screen.findByText("added 3");
    expect(setParam).toHaveBeenCalledWith("team", "t9");
    // The new team list is loaded before the team is selected, so the list updates and the header keeps the selection.
    expect(loadFresh).toHaveBeenCalledWith("/api/teams");
    expect(loadFresh.mock.invocationCallOrder[0]).toBeLessThan(setParam.mock.invocationCallOrder[0]);
  });

  it("lists_every_non_excluded_member_without_a_status_column_and_the_team_list_counts_members", () => {
    render(<TeamsView />);
    expect(screen.queryByText("Status")).toBeNull();
    const rows = screen.getAllByRole("row").map((r) => r.textContent ?? "");
    expect(rows.some((r) => r.includes("Ann"))).toBe(true);
    expect(rows.some((r) => r.includes("Dee"))).toBe(true); // legacy inactive row is still listed
    expect(rows.some((r) => r.includes("Cy"))).toBe(false); // legacy excluded row is hidden
    expect(screen.getAllByText("Remove")).toHaveLength(2);
    expect(screen.getByText("Members")).toBeInTheDocument();
    expect(screen.queryByText("Inactive")).toBeNull();
    expect(screen.getByText("3")).toBeInTheDocument(); // active 2 + inactive 1
  });

  it("remove_deletes_the_member_and_everyone_not_listed_can_be_added", async () => {
    render(<TeamsView />);
    fireEvent.click(screen.getAllByText("Remove")[0]);
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/teams/t1/members/p1", "DELETE"));
    expect(write).not.toHaveBeenCalledWith(expect.any(String), "POST", { status: "excluded" });
    fireEvent.click(screen.getByRole("combobox", { name: /Add person/ }));
    expect(await screen.findByRole("option", { name: "Cy" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Eve" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Ann" })).toBeInTheDocument(); // just removed, so she can be added back
    expect(screen.queryByRole("option", { name: "Dee" })).toBeNull();
  });

  it("add_posts_the_hint_name_and_the_header_team", async () => {
    render(<TeamsView />);
    expect(screen.queryByLabelText("New person name")).toBeNull();
    fireEvent.click(screen.getByText("Add"));
    await waitFor(() =>
      expect(write).toHaveBeenCalledWith("/api/identities", "POST", {
        source: "bitbucket", account: "acc1", team_id: "t1", new_name: "Zed",
      }),
    );
  });

  it("without_a_header_team_add_waits_for_a_team_picked_in_the_row", async () => {
    headerTeam = "";
    render(<TeamsView />);
    fireEvent.click(screen.getByText("Add"));
    expect(write).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("combobox", { name: /Team/ }));
    fireEvent.click(await screen.findByRole("option", { name: "Core <b>" }));
    fireEvent.click(screen.getByText("Add"));
    await waitFor(() =>
      expect(write).toHaveBeenLastCalledWith("/api/identities", "POST", {
        source: "bitbucket", account: "acc1", team_id: "t1", new_name: "Zed",
      }),
    );
  });

  it("the_row_team_follows_the_header_team_until_one_is_picked", async () => {
    headerTeam = "";
    const { rerender } = render(<TeamsView />);
    headerTeam = "t1";
    rerender(<TeamsView />);
    fireEvent.click(screen.getByText("Add"));
    await waitFor(() => expect(write).toHaveBeenLastCalledWith("/api/identities", "POST", expect.objectContaining({ team_id: "t1" })));
  });

  it("shows_a_note_while_the_unmapped_accounts_load", () => {
    unmappedLoaded = false;
    render(<TeamsView />);
    expect(screen.getByText("Loading unmapped accounts…")).toBeInTheDocument();
    expect(screen.queryByText("Add")).toBeNull();
  });

  it("delete_team_confirms_then_deletes_and_clears_the_selected_team", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    render(<TeamsView />);
    fireEvent.click(screen.getByText("Delete"));
    expect(write).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("Delete"));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/teams/t1", "DELETE"));
    await waitFor(() => expect(setParam).toHaveBeenCalledWith("team", ""));
    confirm.mockRestore();
  });
  it("add_person_offers_only_people_not_on_the_team_and_posts_them_active", async () => {
    render(<TeamsView />);
    expect(screen.queryByText("Comparison group")).toBeNull();
    fireEvent.click(screen.getByRole("combobox", { name: /Add person/ }));
    expect(screen.queryByRole("option", { name: "Ann" })).toBeNull();
    fireEvent.click(await screen.findByRole("option", { name: "Cy" }));
    fireEvent.click(screen.getByText("Add to team"));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/teams/t1/members/p3", "POST", { status: "active" }));
  });

  it("shows_who_is_in_which_team_including_people_on_none", () => {
    render(<TeamsView />);
    expect(screen.getByRole("heading", { name: "Who is in which team" })).toBeInTheDocument();
    const rows = screen.getAllByRole("row").map((r) => r.textContent ?? "");
    expect(rows.some((r) => r.includes("Ann") && r.includes("Alpha, Core <b>"))).toBe(true);
    expect(rows.some((r) => r.includes("Eve") && r.includes("No team"))).toBe(true);
  });

  it("remove_hides_the_row_at_once_and_brings_it_back_if_the_call_fails", async () => {
    let reject: (e: Error) => void = () => undefined;
    write.mockImplementation(() => new Promise((_, r) => (reject = r)));
    const alert = vi.spyOn(window, "alert").mockImplementation(() => undefined);
    render(<TeamsView />);
    const annRows = () => screen.getAllByRole("row").filter((r) => (r.textContent ?? "").includes("a@x.io"));
    expect(annRows()).toHaveLength(1);
    fireEvent.click(screen.getAllByText("Remove")[0]);
    expect(annRows()).toHaveLength(0);
    reject(new Error("boom"));
    await waitFor(() => expect(annRows()).toHaveLength(1));
    expect(alert).toHaveBeenCalledWith("boom");
    alert.mockRestore();
  });

  it("delete_team_hides_the_row_at_once_and_brings_it_back_if_the_call_fails", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    const alert = vi.spyOn(window, "alert").mockImplementation(() => undefined);
    let reject: (e: Error) => void = () => undefined;
    write.mockImplementation(() => new Promise((_, r) => (reject = r)));
    render(<TeamsView />);
    expect(screen.getAllByText("Delete")).toHaveLength(1);
    fireEvent.click(screen.getByText("Delete"));
    expect(screen.queryAllByText("Delete")).toHaveLength(0);
    reject(new Error("nope"));
    await waitFor(() => expect(screen.getAllByText("Delete")).toHaveLength(1));
    confirm.mockRestore();
    alert.mockRestore();
  });

  it("duplicates_merge_into_the_person_on_a_team_by_default", async () => {
    render(<TeamsView />);
    expect(screen.getByRole("heading", { name: "Duplicate people" })).toBeInTheDocument();
    expect(screen.getAllByText(/mike@a\.io/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/mike@b\.io/).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "Merge" }));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/people/merge", "POST", { keep: "m2", merge: ["m1"] }));
  });

  it("any_two_people_can_be_merged_by_hand", async () => {
    render(<TeamsView />);
    const merge = screen.getByRole("button", { name: "Merge people" });
    fireEvent.click(merge);
    expect(write).not.toHaveBeenCalledWith("/api/people/merge", expect.anything(), expect.anything());
    fireEvent.click(screen.getByRole("combobox", { name: /Merge this person/ }));
    fireEvent.click(await screen.findByRole("option", { name: "Eve" }));
    fireEvent.click(screen.getByRole("combobox", { name: /Into/ }));
    fireEvent.click(await screen.findByRole("option", { name: "Ann" }));
    fireEvent.click(merge);
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/people/merge", "POST", { keep: "p1", merge: ["p5"] }));
  });

  it("merged_people_are_listed_and_can_be_unmerged", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<TeamsView />);
    expect(screen.getByRole("heading", { name: "Merged people" })).toBeInTheDocument();
    const row = screen.getAllByRole("row").find((r) => (r.textContent ?? "").includes("ann@b.io"));
    expect(row?.textContent).toContain("Ann B");
    expect(row?.textContent).toContain("2026-12-12");
    fireEvent.click(screen.getByRole("button", { name: "Unmerge" }));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/people/merges/g1/undo", "POST"));
    confirm.mockRestore();
  });
});
