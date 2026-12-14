import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const write = vi.fn();
let forced = true;
vi.mock("@/lib/query", () => ({
  useWrite: () => write,
  useApi: () => ({ data: { must_change_password: forced } }),
}));

import { PasswordView } from "./Password";

const assign = vi.fn();
afterEach(cleanup);
beforeEach(() => {
  write.mockReset();
  assign.mockReset();
  forced = true;
  Object.defineProperty(window, "location", { value: { assign }, writable: true });
});

const type = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

describe("Password", () => {
  it("forced_note_shown", () => {
    render(<PasswordView />);
    expect(screen.getByText("Choose a new password before you continue.")).toBeTruthy();
  });

  it("mismatch_blocks_submit", () => {
    render(<PasswordView />);
    type(/Current/, "old");
    type(/^New password/, "a-long-enough-pass");
    type(/Confirm/, "different-pass-word");
    fireEvent.click(screen.getByText("Change password", { selector: "button *, button" }));
    expect(write).not.toHaveBeenCalled();
  });

  it("success_posts_and_goes_home", async () => {
    write.mockResolvedValue({ changed: true });
    render(<PasswordView />);
    type(/Current/, "old");
    type(/^New password/, "a-long-enough-pass");
    type(/Confirm/, "a-long-enough-pass");
    fireEvent.click(screen.getByRole("button", { name: "Change password" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/"));
    expect(write).toHaveBeenCalledWith("/api/auth/password", "POST", { current_password: "old", new_password: "a-long-enough-pass" });
  });

  it("server_error_shown", async () => {
    write.mockRejectedValue(new Error("Current password is wrong"));
    render(<PasswordView />);
    type(/Current/, "old");
    type(/^New password/, "a-long-enough-pass");
    type(/Confirm/, "a-long-enough-pass");
    fireEvent.click(screen.getByRole("button", { name: "Change password" }));
    await screen.findByText("Current password is wrong");
  });
});
