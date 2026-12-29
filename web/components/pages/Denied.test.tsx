import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const write = vi.fn();
const signOut = vi.fn();
let role: string | undefined;
vi.mock("@/lib/query", () => ({ useWrite: () => write, useApi: () => ({ data: { role } }) }));
vi.mock("@/lib/session", () => ({ signOut: (w: unknown) => signOut(w) }));

import { DeniedView } from "./Denied";

const assign = vi.fn();
afterEach(cleanup);
beforeEach(() => {
  role = undefined;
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

  it("viewer_qa_back_link_goes_to_qa", () => {
    role = "viewer_qa";
    render(<DeniedView />);
    const a = screen.getByRole("link");
    expect(a.getAttribute("href")).toBe("/qa");
    expect(a.textContent).toBe("Back to QA");
  });

  it("back link goes to /delivery for viewer_delivery", () => {
    role = "viewer_delivery";
    render(<DeniedView />);
    const a = screen.getByRole("link");
    expect(a.getAttribute("href")).toBe("/delivery");
    expect(a.textContent).toBe("Back to Delivery");
  });

  it("others_back_link_says_dashboard", () => {
    role = "viewer_all";
    render(<DeniedView />);
    expect(screen.getByRole("link").textContent).toBe("Back to the dashboard");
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
