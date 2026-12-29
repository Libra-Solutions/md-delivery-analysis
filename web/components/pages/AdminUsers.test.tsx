import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const write = vi.fn();
const refetch = vi.fn();
const users = [
  { email: "boss@corp.example", is_admin: true, must_change_password: false, created_at: "2026-01-01T00:00:00Z", last_login_at: "2026-02-01T10:30:00Z", role: "admin" },
  { email: "dev@corp.example", is_admin: false, must_change_password: true, created_at: "2026-01-02T00:00:00Z", last_login_at: null, role: "viewer_all" },
  { email: "<img src=x>@corp.example", is_admin: false, must_change_password: false, created_at: "2026-01-03T00:00:00Z", last_login_at: null, role: "viewer_qa" },
];
vi.mock("@/lib/query", () => ({
  useApi: (path: string) =>
    path === "/api/auth/me" ? { data: { email: "boss@corp.example" } } : { data: { users }, refetch },
  useWrite: () => write,
}));

vi.mock("@astryxdesign/core/Selector", () => ({
  Selector: ({ label, options, value, onChange }: { label: string; options: { value: string; label: string }[]; value: string; onChange: (v: string) => void }) => (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  ),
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
    expect(screen.getAllByText("Remove")).toHaveLength(2);
    expect(screen.getAllByText("Reset password")).toHaveLength(2);
    expect(screen.getAllByText("Never")).toBeTruthy();
  });

  it("add_shows_one_time_password", async () => {
    write.mockResolvedValue({ email: "new@corp.example", password: "Temp-Pass-123" });
    render(<AdminUsersView />);
    fireEvent.change(screen.getByLabelText(/Email/), { target: { value: "new@corp.example" } });
    fireEvent.click(screen.getByText("Add user"));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/admin/users", "POST", { email: "new@corp.example", role: "viewer_all" }));
    await screen.findByText(/Temp-Pass-123/);
    expect(refetch).toHaveBeenCalled();
  });

  it("reset_confirms_then_posts", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    write.mockResolvedValue({ email: "dev@corp.example", password: "Another-Pass-1" });
    render(<AdminUsersView />);
    fireEvent.click(screen.getAllByText("Reset password")[0]);
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/admin/users/dev%40corp.example/reset", "POST"));
    await screen.findByText(/Another-Pass-1/);
  });

  it("remove_declined_does_nothing", () => {
    vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<AdminUsersView />);
    fireEvent.click(screen.getAllByText("Remove")[0]);
    expect(write).not.toHaveBeenCalled();
  });

  it("remove_deletes", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    write.mockResolvedValue({ removed: true });
    render(<AdminUsersView />);
    fireEvent.click(screen.getAllByText("Remove")[0]);
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/admin/users/dev%40corp.example", "DELETE"));
  });

  it("own_row_has_no_role_selector", () => {
    render(<AdminUsersView />);
    expect(screen.queryByLabelText("Role for boss@corp.example")).toBeNull();
    expect(screen.getByLabelText("Role for dev@corp.example")).toBeTruthy();
  });

  it("role_change_puts_encoded_path", async () => {
    write.mockResolvedValue({});
    render(<AdminUsersView />);
    fireEvent.change(screen.getByLabelText("Role for dev@corp.example"), { target: { value: "viewer_qa" } });
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/admin/users/dev%40corp.example/role", "PUT", { role: "viewer_qa" }));
  });

  it("role_change_to_viewer_delivery_puts_role", async () => {
    write.mockResolvedValue({});
    render(<AdminUsersView />);
    fireEvent.change(screen.getByLabelText("Role for dev@corp.example"), { target: { value: "viewer_delivery" } });
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/admin/users/dev%40corp.example/role", "PUT", { role: "viewer_delivery" }));
  });

  it("add_sends_chosen_role", async () => {
    write.mockResolvedValue({ email: "q@corp.example", password: "Temp-Pass-123" });
    render(<AdminUsersView />);
    fireEvent.change(screen.getByLabelText("Role"), { target: { value: "viewer_qa" } });
    fireEvent.change(screen.getByLabelText(/Email/), { target: { value: "q@corp.example" } });
    fireEvent.click(screen.getByText("Add user"));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/admin/users", "POST", { email: "q@corp.example", role: "viewer_qa" }));
  });

  it("role picker offers \"Viewer – Delivery\" and sends role viewer_delivery", async () => {
    write.mockResolvedValue({ email: "d@corp.example", password: "Temp-Pass-123" });
    render(<AdminUsersView />);
    const picker = screen.getByLabelText("Role");
    expect(within(picker).getByRole("option", { name: "Viewer \u2013 Delivery" }).getAttribute("value")).toBe("viewer_delivery");
    fireEvent.change(picker, { target: { value: "viewer_delivery" } });
    fireEvent.change(screen.getByLabelText(/Email/), { target: { value: "d@corp.example" } });
    fireEvent.click(screen.getByText("Add user"));
    await waitFor(() => expect(write).toHaveBeenCalledWith("/api/admin/users", "POST", { email: "d@corp.example", role: "viewer_delivery" }));
  });

  it("html_email_renders_as_text_and_is_encoded", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    write.mockResolvedValue({});
    const { container } = render(<AdminUsersView />);
    expect(screen.getByText("<img src=x>@corp.example")).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
    fireEvent.click(screen.getAllByText("Remove")[1]);
    await waitFor(() => expect(write).toHaveBeenCalledWith(`/api/admin/users/${encodeURIComponent("<img src=x>@corp.example")}`, "DELETE"));
  });
});
