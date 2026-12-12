import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient } from "@tanstack/react-query";

const clear = vi.fn();
vi.mock("idb-keyval", () => ({ clear: () => clear() }));

import { setQueryClient } from "@/lib/query";
import { followSignOutElsewhere, signOut } from "./session";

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
