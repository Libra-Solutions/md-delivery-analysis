import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const write = vi.fn();
const fixtures: Record<string, unknown> = {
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

import { EXPORT_PATH, TeamsFile } from "./TeamsData";

afterEach(cleanup);
beforeEach(() => {
  write.mockReset();
  write.mockResolvedValue({});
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
