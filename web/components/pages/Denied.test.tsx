import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const write = vi.fn();
const clear = vi.fn();
vi.mock("@/lib/query", () => ({ useWrite: () => write }));
vi.mock("@/lib/session", () => ({ clearBrowserCache: () => clear() }));

import { DeniedView } from "./Denied";

const assign = vi.fn();
afterEach(cleanup);
beforeEach(() => {
  write.mockReset();
  write.mockResolvedValue({});
  assign.mockReset();
  Object.defineProperty(window, "location", { value: { assign }, writable: true });
});

describe("Denied", () => {
  it("message_and_home_link", () => {
    render(<DeniedView />);
    expect(screen.getByText("Your account is not authorised to view this page.")).toBeTruthy();
    expect(screen.getByRole("link").getAttribute("href")).toBe("/");
  });

  it("sign_out_clears_and_redirects", async () => {
    render(<DeniedView />);
    fireEvent.click(screen.getByText("Sign out"));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/login"));
    expect(write).toHaveBeenCalledWith("/api/auth/logout", "POST");
    expect(clear).toHaveBeenCalled();
  });
});
