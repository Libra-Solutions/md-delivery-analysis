import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const write = vi.fn();
const refetch = vi.fn();
const users = [
  { email: "boss@corp.example", is_admin: true, must_change_password: false, created_at: "2026-01-01T00:00:00Z", last_login_at: "2026-02-01T10:30:00Z" },
  { email: "dev@corp.example", is_admin: false, must_change_password: true, created_at: "2026-01-02T00:00:00Z", last_login_at: null },
];
vi.mock("@/lib/query", () => ({
  useApi: () => ({ data: { users }, refetch }),
  useWrite: () => write,
}));

import { AdminUsersView } from "./AdminUsers";

afterEach(cleanup);
beforeEach(() => {
  write.mockReset();
  refetch.mockReset();
});

describe("AdminUsers", () => {
  it("admin_rows_have_no_buttons", () => {
    render(<AdminUsersView />);
    expect(screen.getAllByText("Remove")).toHaveLength(1);
    expect(screen.getAllByText("Reset password")).toHaveLength(1);
    expect(screen.getByText("Never")).toBeTruthy();
  });

  it("add_shows_one_time_password", async () => {
    write.mockResolvedValue({ email: "new@corp.example", password: "Temp-Pass-123" });
    render(<AdminUsersView />);
    fireEvent.change(screen.getByLabelText(/Email/), { target: { value: "new@corp.example" } });
    fireEvent.click(screen.getByText("Add user"));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/admin/users", "POST", { email: "new@corp.example" }));
    await screen.findByText(/Temp-Pass-123/);
    expect(refetch).toHaveBeenCalled();
  });

  it("reset_confirms_then_posts", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    write.mockResolvedValue({ email: "dev@corp.example", password: "Another-Pass-1" });
    render(<AdminUsersView />);
    fireEvent.click(screen.getByText("Reset password"));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/admin/users/dev%40corp.example/reset", "POST"));
    await screen.findByText(/Another-Pass-1/);
  });

  it("remove_declined_does_nothing", () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<AdminUsersView />);
    fireEvent.click(screen.getByText("Remove"));
    expect(write).not.toHaveBeenCalled();
  });

  it("remove_deletes", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    write.mockResolvedValue({ removed: true });
    render(<AdminUsersView />);
    fireEvent.click(screen.getByText("Remove"));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/admin/users/dev%40corp.example", "DELETE"));
  });
});
