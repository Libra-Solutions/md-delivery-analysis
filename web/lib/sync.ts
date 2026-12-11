"use client";

import { useEffect } from "react";
import { useApi } from "@/lib/query";

export const SYNC_POLL_MS = 3000;

export type Current = { connector: string; scope: string; label?: string; started_at?: string };
export type RefreshState = {
  running?: boolean; source?: string | null; full?: boolean; started_at?: string | null;
  error?: string | null; finished_at?: string | null; summary?: string | null; current?: Current[];
};

/** Rows from /api/sources, /api/repos and /api/projects carry these while a refresh runs. */
export type Activity = { syncing?: boolean; queued?: boolean };

/**
 * The running refresh, from /api/sources. While it runs, `path` (a live read such as /api/repos) is refetched
 * every 3 s so the page shows which scope is syncing. The Header passes /api/sources itself, so that read is
 * polled once for the whole app.
 */
export function useSyncWatch(path: string): { running: boolean; refresh: RefreshState | undefined; current: Current[] } {
  const sources = useApi("/api/sources");
  const watched = useApi(path);
  const refresh = (sources.data as { refresh?: RefreshState } | undefined)?.refresh;
  const running = Boolean(refresh?.running);
  const refetch = watched.refetch;

  useEffect(() => {
    if (!running || !refetch) return;
    const timer = setInterval(() => void refetch(), SYNC_POLL_MS);
    return () => clearInterval(timer);
  }, [running, refetch]);

  return { running, refresh, current: refresh?.current ?? [] };
}

/** "jira/MD, bitbucket/acme/web" for the scopes syncing now. */
export function currentText(current: Current[]): string {
  return current.map((c) => c.label || `${c.connector}/${c.scope}`).join(", ");
}
