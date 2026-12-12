import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const write = vi.fn();
const signOut = vi.fn();
vi.mock("@/lib/query", () => ({ useWrite: () => write }));
vi.mock("@/lib/session", () => ({ signOut: (w: unknown) => signOut(w) }));

import { DeniedView } from "./Denied";

const assign = vi.fn();
afterEach(cleanup);
beforeEach(() => {
  write.mockReset();
  signOut.mockReset();
  signOut.mockResolvedValue(undefined);
  assign.mockReset();
  Object.defineProperty(window, "location", { value: { assign }, writable: true });
});

describe("Denied", () => {
  it("message_and_home_link", () => {
    render(<DeniedView />);
    expect(screen.getByText("Your account is not authorised to view this page.")).toBeTruthy();
    expect(screen.getByRole("link").getAttribute("href")).toBe("/");
  });

  it("sign_out_ends_the_session", async () => {
    render(<DeniedView />);
    fireEvent.click(screen.getByText("Sign out"));
    await waitFor(() => expect(signOut).toHaveBeenCalledWith(write));
  });

  it("failed_sign_out_is_shown_and_can_be_retried", async () => {
    signOut.mockRejectedValueOnce(new Error("Server unavailable"));
    render(<DeniedView />);
    fireEvent.click(screen.getByText("Sign out"));
    await screen.findByText("Sign out failed, try again: Server unavailable");
    fireEvent.click(screen.getByText("Sign out"));
    await waitFor(() => expect(signOut).toHaveBeenCalledTimes(2));
  });
});
