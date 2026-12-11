import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const write = vi.fn();
const fixtures: Record<string, unknown> = {
  "/api/cohort": {
    members: [{ person_id: "p-ann", name: "Ann Example", level: "Mid", day0: "2026-09-19" }],
    levels: ["Mid", "Senior"],
  },
  "/api/people": {
    people: [
      { person_id: "p-ann", name: "Ann Example", status: null },
      { person_id: "p-bo", name: "Bo Example", status: null },
    ],
  },
};
vi.mock("@/lib/query", () => ({
  useApi: (path: string | null) => ({ data: path ? fixtures[path] : undefined }),
  useWrite: () => write,
  recheckVersion: vi.fn(),
}));

import { Cohort, EXPORT_PATH, TeamsFile } from "./TeamsData";

afterEach(cleanup);
beforeEach(() => {
  write.mockReset();
  write.mockResolvedValue({});
});

describe("Cohort", () => {
  it("renders cohort rows", () => {
    render(<Cohort />);
    expect(screen.getAllByText("Ann Example").length).toBeGreaterThan(0);
    expect(screen.getByText("2026-09-19")).toBeTruthy();
  });

  it("edit then save puts level and day0", async () => {
    render(<Cohort />);
    fireEvent.click(screen.getByText("Edit"));
    fireEvent.change(screen.getByLabelText(/Day 0/), { target: { value: "2026-10-01" } });
    fireEvent.click(screen.getByText("Save to cohort"));
    await waitFor(() =>
      expect(write).toHaveBeenCalledWith("/api/cohort/p-ann", "PUT", { level: "Mid", day0: "2026-10-01" }),
    );
    await screen.findByText("Saved Ann Example.");
  });

  it("save without a person explains", async () => {
    render(<Cohort />);
    fireEvent.click(screen.getByText("Save to cohort"));
    await screen.findByText("Choose a person.");
    expect(write).not.toHaveBeenCalled();
  });

  it("remove deletes after confirm", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<Cohort />);
    fireEvent.click(screen.getByText("Remove"));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/cohort/p-ann", "DELETE"));
  });

  it("remove does nothing when not confirmed", () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<Cohort />);
    fireEvent.click(screen.getByText("Remove"));
    expect(write).not.toHaveBeenCalled();
  });
});

describe("TeamsFile", () => {
  it("export link points at the export endpoint", () => {
    render(<TeamsFile />);
    const link = screen.getByText("Download teams file").closest("a");
    expect(link?.getAttribute("href")).toBe(EXPORT_PATH);
    expect(EXPORT_PATH).toBe("/api/teams/export");
  });

  it("upload posts the file and shows the lines", async () => {
    write.mockResolvedValue({ lines: ["Team Core: 2 member(s) imported", "Cohort: 1 member(s) imported"] });
    render(<TeamsFile />);
    expect(screen.getAllByLabelText(/Teams file/).length).toBeGreaterThan(0);
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    const file = new File(['{"teams": []}'], "teams.json", { type: "application/json" });
    fireEvent.change(input, { target: { files: [file] } });
    await waitFor(() =>
      expect(write).toHaveBeenCalledWith("/api/teams/import", "POST", { filename: "teams.json", content: '{"teams": []}' }),
    );
    await screen.findByText("Team Core: 2 member(s) imported");
    await screen.findByText("Cohort: 1 member(s) imported");
  });

  it("upload error is shown", async () => {
    write.mockRejectedValue(new Error("teams.json is not valid JSON."));
    render(<TeamsFile />);
    expect(screen.getAllByLabelText(/Teams file/).length).toBeGreaterThan(0);
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(input, { target: { files: [new File(["{x"], "teams.json")] } });
    await screen.findByText("teams.json is not valid JSON.");
  });
});
