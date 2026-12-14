import { StrictMode } from "react";
import { act, render, waitFor } from "@testing-library/react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";

const session = vi.hoisted(() => ({ me: null as null | Record<string, unknown> }));
const idbClear = vi.hoisted(() => vi.fn(async () => undefined));
vi.mock("@/lib/api", () => ({
  api: vi.fn(async (path: string) =>
    path === "/api/version" ? { version: "v2" } : path === "/api/auth/me" && session.me ? session.me : { path },
  ),
}));
vi.mock("idb-keyval", () => ({
  get: vi.fn(async () => undefined),
  set: vi.fn(async () => undefined),
  del: vi.fn(async () => undefined),
  clear: idbClear,
}));

import { Providers } from "./Providers";
import { loadFresh, recheckVersion } from "@/lib/query";

afterEach(() => {
  session.me = null;
  vi.unstubAllGlobals();
});

describe("Providers", () => {
  it("version_rechecks_and_fresh_loads_reach_the_client_the_page_uses_under_strict_mode", async () => {
    let used: QueryClient | null = null;
    function Probe() {
      used = useQueryClient();
      return null;
    }
    render(
      <StrictMode>
        <Providers version="v1">
          <Probe />
        </Providers>
      </StrictMode>,
    );
    await waitFor(() => expect(used).not.toBeNull());
    await act(async () => {
      await recheckVersion();
      await loadFresh("/api/teams");
    });
    expect(used!.getQueryData(["__version"])).toBe("v2");
    expect(used!.getQueryData(["v2", "/api/teams"])).toEqual({ path: "/api/teams" });
  });

  it("an_ended_session_clears_cached_data_and_goes_to_sign_in", async () => {
    vi.stubGlobal("indexedDB", {});
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, pathname: "/people", search: "", assign });
    session.me = { login_required: true, signed_in: true, email: "a@corp.example" };
    let used: QueryClient | null = null;
    function Probe() {
      used = useQueryClient();
      return null;
    }
    render(
      <Providers version="v1">
        <Probe />
      </Providers>,
    );
    await waitFor(() => expect(used).not.toBeNull());
    await waitFor(() => expect(used!.getQueryData(["live", "/api/auth/me"])).toMatchObject({ signed_in: true }));
    used!.setQueryData(["v1", "/api/people"], { people: ["someone"] });
    expect(assign).not.toHaveBeenCalled();

    session.me = { login_required: true, signed_in: false, email: null };  // expired, reset or removed
    await act(async () => {
      await used!.refetchQueries({ queryKey: ["live", "/api/auth/me"] });
    });
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/login?next=%2Fpeople"));
    expect(used!.getQueryData(["v1", "/api/people"])).toBeUndefined();
    expect(idbClear).toHaveBeenCalled();
  });
});
