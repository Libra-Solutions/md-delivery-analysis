import { StrictMode } from "react";
import { act, render, waitFor } from "@testing-library/react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/api", () => ({ api: vi.fn(async (path: string) => (path === "/api/version" ? { version: "v2" } : { path })) }));
vi.mock("idb-keyval", () => ({ get: vi.fn(async () => undefined), set: vi.fn(async () => undefined), del: vi.fn(async () => undefined) }));

import { Providers } from "./Providers";
import { loadFresh, recheckVersion } from "@/lib/query";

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
});
