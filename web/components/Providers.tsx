"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { PersistQueryClientProvider } from "@tanstack/react-query-persist-client";
import { createAsyncStoragePersister } from "@tanstack/query-async-storage-persister";
import { del, get, set } from "idb-keyval";
import { api } from "@/lib/api";
import {
  LIVE_KEY,
  SEVEN_DAYS,
  VERSION_POLL_MS,
  VERSION_KEY,
  VersionContext,
  dropStaleQueries,
  makeQueryClient,
  setQueryClient,
  useVersionQuery,
} from "@/lib/query";
import { followSignOutElsewhere, leaveIfSignedOut } from "@/lib/session";

const BUILD_ID = process.env.NEXT_PUBLIC_BUILD_ID ?? "dev";

const hasIdb = () => typeof indexedDB !== "undefined";

// Same component tree on server and client; storage is a no-op without IndexedDB.
function createPersister() {
  return createAsyncStoragePersister({
    storage: {
      getItem: async (key) => (hasIdb() ? ((await get(key)) ?? null) : null),
      setItem: async (key, value) => {
        if (hasIdb()) await set(key, value);
      },
      removeItem: async (key) => {
        if (hasIdb()) await del(key);
      },
    },
  });
}

/** Polls the data version (mount, focus, every 60 s) and drops queries of old versions. */
function VersionWatcher({ client }: { client: ReturnType<typeof makeQueryClient> }) {
  const q = useVersionQuery({ watch: true });
  const version = q.data;
  useEffect(() => {
    if (version) dropStaleQueries(client, version);
  }, [client, version]);
  return null;
}

/** Rechecks the session (mount, focus, every 60 s); when it has ended, clears cached data and goes to sign-in. */
function SessionGuard({ client }: { client: ReturnType<typeof makeQueryClient> }) {
  const me = useQuery(
    {
      queryKey: [LIVE_KEY, "/api/auth/me"],
      queryFn: () => api("/api/auth/me"),
      staleTime: 0,
      refetchInterval: VERSION_POLL_MS,
      refetchOnWindowFocus: "always",
    },
    client,
  );
  useEffect(() => {
    void leaveIfSignedOut(me.data as { login_required?: boolean; signed_in?: boolean } | undefined, client);
  }, [client, me.data]);
  return null;
}

export function Providers({ version, children }: { version: string; children: ReactNode }) {
  const [client] = useState(makeQueryClient);
  // Register in an effect, not in the initializer: under StrictMode the initializer runs twice and React keeps only
  // one result, so registering there could point recheckVersion/loadFresh at a client the page never reads.
  useEffect(() => {
    setQueryClient(client);
    return () => setQueryClient(null);
  }, [client]);
  useEffect(() => followSignOutElsewhere(client), [client]);
  const [persister] = useState(createPersister);

  const inner = (
    <VersionContext.Provider value={version}>
      <VersionWatcher client={client} />
      <SessionGuard client={client} />
      {children}
    </VersionContext.Provider>
  );

  return (
    <PersistQueryClientProvider
      client={client}
      persistOptions={{
        persister,
        buster: BUILD_ID,
        maxAge: SEVEN_DAYS,
        dehydrateOptions: { shouldDehydrateQuery: (q) => q.queryKey[0] !== VERSION_KEY && q.queryKey[0] !== LIVE_KEY && q.state.status === "success" },
      }}
      onSuccess={() => dropStaleQueries(client, client.getQueryData<string>([VERSION_KEY]) ?? version)}
    >
      {inner}
    </PersistQueryClientProvider>
  );
}
