"use client";

import { createContext, useCallback, useContext } from "react";
import { QueryClient, useQuery, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { api } from "@/lib/api";

export const VERSION_KEY = "__version";
export const SEVEN_DAYS = 7 * 24 * 60 * 60 * 1000;
export const VERSION_POLL_MS = 60_000;
/** First key of queries that are never cached or tied to a data version (sign-in state, the user list). */
export const LIVE_KEY = "live";

/** Version known at render time (set by the layout through Providers). */
export const VersionContext = createContext<string>("");

let activeClient: QueryClient | null = null;

export function setQueryClient(client: QueryClient | null): void {
  activeClient = client;
}

/** The QueryClient the page reads from, once Providers has mounted. */
export function getQueryClient(): QueryClient | null {
  return activeClient;
}

export function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, gcTime: SEVEN_DAYS, retry: false } },
  });
}

async function fetchVersion(): Promise<string> {
  const body = (await api("/api/version")) as { version: string };
  return body.version;
}

/** Remove every cached API query that belongs to a version other than `version`. */
export function dropStaleQueries(client: QueryClient, version: string): void {
  client.removeQueries({
    predicate: (q) => q.queryKey[0] !== VERSION_KEY && q.queryKey[0] !== LIVE_KEY && q.queryKey[0] !== version,
  });
}

export function useVersionQuery(extra: { watch?: boolean } = {}): UseQueryResult<string> {
  const initial = useContext(VersionContext);
  const client = useQueryClient();
  return useQuery(
    {
      queryKey: [VERSION_KEY],
      queryFn: fetchVersion,
      initialData: initial || undefined,
      initialDataUpdatedAt: 0,
      staleTime: extra.watch ? 0 : Infinity,
      refetchInterval: extra.watch ? VERSION_POLL_MS : false,
      refetchOnWindowFocus: extra.watch ? "always" : false,
      refetchOnMount: extra.watch ? "always" : false,
    },
    client,
  );
}

export function useDataVersion(): string {
  const q = useVersionQuery();
  return q.data ?? "";
}

export async function recheckVersion(): Promise<void> {
  const client = activeClient;
  if (!client) return;
  const next = await client.fetchQuery({ queryKey: [VERSION_KEY], queryFn: fetchVersion, staleTime: 0 });
  dropStaleQueries(client, next);
}

/** Sign-in state and the user list change without moving the data version, so they are never cached. */
export function isLivePath(path: string | null): boolean {
  return path !== null && (path.startsWith("/api/auth/") || path.startsWith("/api/admin/"));
}

/** Fetch `path` into the cache under the current data version (after a write, before navigating to what it created). */
export async function loadFresh(path: string): Promise<void> {
  const client = activeClient;
  const version = client?.getQueryData<string>([VERSION_KEY]);
  if (!client || !version) return;
  await client.fetchQuery({ queryKey: [version, path], queryFn: () => api(path), staleTime: Infinity });
}

export function useApi(path: string | null): UseQueryResult<unknown> {
  const version = useDataVersion();
  const client = useQueryClient();
  const live = isLivePath(path);
  return useQuery(
    {
      queryKey: live ? [LIVE_KEY, path] : [version, path],
      queryFn: () => api(path as string),
      enabled: path !== null && (live || version !== ""),
      staleTime: live ? 0 : Infinity,
      gcTime: live ? 0 : SEVEN_DAYS,
      refetchOnMount: live ? "always" : undefined,
      // After a write the version changes; keep showing this path's data until the new version's arrives,
      // so a write refreshes in place instead of blanking the page. Another path never borrows it.
      placeholderData: (previous, previousQuery) => (previousQuery?.queryKey[1] === path ? previous : undefined),
    },
    client,
  );
}

export function useWrite(): (path: string, method: string, body?: unknown) => Promise<unknown> {
  return useCallback(async (path: string, method: string, body?: unknown) => {
    const result = await api(path, { method, body });
    if (path !== "/api/refresh") {
      // The write already succeeded; a failed version check must not report it as failed.
      await recheckVersion().catch(() => undefined);
    }
    return result;
  }, []);
}
