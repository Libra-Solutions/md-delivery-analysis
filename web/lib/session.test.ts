import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient } from "@tanstack/react-query";

const clear = vi.fn();
vi.mock("idb-keyval", () => ({ clear: () => clear() }));

import { setQueryClient } from "@/lib/query";
import { followSignOutElsewhere, leaveIfSignedOut, signOut } from "./session";

const assign = vi.fn();
let client: QueryClient;

beforeEach(() => {
  vi.stubGlobal("indexedDB", {});
  clear.mockReset();
  clear.mockResolvedValue(undefined);
  assign.mockReset();
  Object.defineProperty(window, "location", { value: { assign }, writable: true });
  client = new QueryClient();
  client.setQueryData(["/api/people"], { people: ["someone"] });
  setQueryClient(client);
});
afterEach(() => {
  setQueryClient(null);
  vi.unstubAllGlobals();
});

describe("signOut", () => {
  it("ends_the_server_session_then_forgets_and_redirects", async () => {
    const write = vi.fn().mockResolvedValue({});
    await signOut(write);
    expect(write).toHaveBeenCalledWith("/api/auth/logout", "POST");
    expect(client.getQueryData(["/api/people"])).toBeUndefined();
    expect(clear).toHaveBeenCalled();
    expect(assign).toHaveBeenCalledWith("/login");
  });

  it("a_failed_logout_keeps_everything_and_throws", async () => {
    const write = vi.fn().mockRejectedValue(new Error("Server unavailable"));
    await expect(signOut(write)).rejects.toThrow("Server unavailable");
    expect(client.getQueryData(["/api/people"])).toEqual({ people: ["someone"] });
    expect(clear).not.toHaveBeenCalled();
    expect(assign).not.toHaveBeenCalled();
  });

  it("other_tabs_drop_their_queries_and_go_to_sign_in", async () => {
    const other = new QueryClient();
    other.setQueryData(["/api/people"], { people: ["someone"] });
    const stop = followSignOutElsewhere(other);
    try {
      await signOut(vi.fn().mockResolvedValue({}));
      await vi.waitFor(() => expect(other.getQueryData(["/api/people"])).toBeUndefined());
      await vi.waitFor(() => expect(assign).toHaveBeenCalledTimes(2));
    } finally {
      stop();
    }
  });
});

describe("leaveIfSignedOut", () => {
  const at = (pathname: string, search = "") =>
    Object.defineProperty(window, "location", { value: { assign, pathname, search }, writable: true });

  it("an_ended_session_clears_data_and_goes_to_sign_in", async () => {
    at("/people", "?team=t1");
    expect(await leaveIfSignedOut({ login_required: true, signed_in: false }, client)).toBe(true);
    expect(client.getQueryData(["/api/people"])).toBeUndefined();
    expect(clear).toHaveBeenCalled();
    expect(assign).toHaveBeenCalledWith("/login?next=%2Fpeople%3Fteam%3Dt1");
  });

  it("stays_when_signed_in_when_login_is_off_or_on_the_sign_in_page", async () => {
    at("/people");
    expect(await leaveIfSignedOut({ login_required: true, signed_in: true }, client)).toBe(false);
    expect(await leaveIfSignedOut({ login_required: false, signed_in: false }, client)).toBe(false);
    expect(await leaveIfSignedOut(undefined, client)).toBe(false);
    at("/login");
    expect(await leaveIfSignedOut({ login_required: true, signed_in: false }, client)).toBe(false);
    expect(client.getQueryData(["/api/people"])).toEqual({ people: ["someone"] });
    expect(assign).not.toHaveBeenCalled();
  });
});
