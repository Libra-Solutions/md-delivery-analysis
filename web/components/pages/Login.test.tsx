import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const write = vi.fn();
vi.mock("@/lib/query", () => ({ useWrite: () => write, useApi: () => ({ data: undefined }) }));

import { LoginView, safeNext } from "./Login";

const assign = vi.fn();
afterEach(cleanup);
beforeEach(() => {
  write.mockReset();
  assign.mockReset();
  Object.defineProperty(window, "location", { value: { assign, search: "?next=/people", origin: "http://localhost:8000" }, writable: true });
});

function fill() {
  fireEvent.change(screen.getByLabelText(/Email/), { target: { value: "a@corp.example" } });
  fireEvent.change(screen.getByLabelText(/Password/), { target: { value: "pw" } });
  fireEvent.click(screen.getByText("Sign in"));
}

describe("Login", () => {
  it("success_goes_to_next", async () => {
    write.mockResolvedValue({ must_change_password: false });
    render(<LoginView />);
    fill();
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/people"));
    expect(write).toHaveBeenCalledWith("/api/auth/login", "POST", { email: "a@corp.example", password: "pw" });
  });

  it("forced_change_goes_to_password_page", async () => {
    write.mockResolvedValue({ must_change_password: true });
    render(<LoginView />);
    fill();
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/account/password"));
  });

  it("error_message_shown", async () => {
    write.mockRejectedValue(new Error("Wrong email or password"));
    render(<LoginView />);
    fill();
    await screen.findByText("Wrong email or password");
    expect(assign).not.toHaveBeenCalled();
  });

  it("brand_panel_is_hidden_and_labelled_sample", () => {
    const { container } = render(<LoginView />);
    const panel = container.querySelector('[aria-hidden="true"]');
    expect(panel).not.toBeNull();
    expect(panel?.textContent).toContain("Sample");
    expect(panel?.querySelector("input, button")).toBeNull();
  });

  it("headline_word_stays_still_with_reduced_motion", () => {
    vi.useFakeTimers();
    window.matchMedia = ((q: string) => ({ matches: q.includes("reduce"), addEventListener() {}, removeEventListener() {} })) as unknown as typeof window.matchMedia;
    render(<LoginView />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Delivery you can see in velocity");
    act(() => { vi.advanceTimersByTime(10000); });
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Delivery you can see in velocity");
    vi.useRealTimers();
  });

  it("headline_word_rotates_once_and_stops_within_5s", () => {
    vi.useFakeTimers();
    window.matchMedia = ((q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} })) as unknown as typeof window.matchMedia;
    render(<LoginView />);
    const heading = () => screen.getByRole("heading", { level: 1 }).textContent;
    act(() => { vi.advanceTimersByTime(2100); });
    expect(heading()).toBe("Delivery you can see in quality");
    act(() => { vi.advanceTimersByTime(2000); });
    expect(heading()).toBe("Delivery you can see in clarity"); // last word reached at 4 s (WCAG 2.2.2: under 5 s)
    act(() => { vi.advanceTimersByTime(30000); });
    expect(heading()).toBe("Delivery you can see in clarity"); // and it stays there
    expect(vi.getTimerCount()).toBe(0);
    vi.useRealTimers();
  });

  it("safeNext_rejects_offsite", () => {
    expect(safeNext("//evil.example")).toBe("/");
    expect(safeNext("https://evil.example")).toBe("/");
    expect(safeNext(null)).toBe("/");
    expect(safeNext("/qa?team=1")).toBe("/qa?team=1");
    expect(safeNext("/\t/evil.example")).toBe("/");
    expect(safeNext("/\n/evil.example")).toBe("/");
    expect(safeNext("/\r/evil.example")).toBe("/");
    expect(safeNext("/\\evil.example")).toBe("/");
    expect(safeNext("/a/..//evil.example")).toBe("/");
  });
});
