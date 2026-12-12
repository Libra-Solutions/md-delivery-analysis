import { clear } from "idb-keyval";
import type { QueryClient } from "@tanstack/react-query";
import { getQueryClient } from "@/lib/query";

const CHANNEL = "delivery-analysis-session";
const SIGNED_OUT = "signed_out";

// Drop every cached API response so the next person on this browser sees nothing of the last one.
export async function clearBrowserCache(): Promise<void> {
  if (typeof indexedDB === "undefined") return;
  try {
    await clear();
  } catch {
    // Nothing to clear if storage is unavailable.
  }
}

/** Drop a client's queries first, so its persister has nothing left to write back after the stored cache is cleared. */
export async function forget(client: QueryClient | null): Promise<void> {
  if (client) {
    await client.cancelQueries();
    client.clear();
  }
  await clearBrowserCache();
}

/**
 * End the session on the server, then forget it in this tab and every other open tab, and go to sign-in.
 * Throws when the server did not end the session: the cookie still works, so carrying on would only look signed out.
 */
export async function signOut(write: (path: string, method: string) => Promise<unknown>): Promise<void> {
  await write("/api/auth/logout", "POST");
  if (typeof BroadcastChannel !== "undefined") {
    const channel = new BroadcastChannel(CHANNEL);
    channel.postMessage(SIGNED_OUT);
    channel.close();
  }
  await forget(getQueryClient());
  window.location.assign("/login");
}

/** When another tab signs out, forget this tab's data too and go to sign-in. Returns the unsubscribe. */
export function followSignOutElsewhere(client: QueryClient): () => void {
  if (typeof BroadcastChannel === "undefined") return () => {};
  const channel = new BroadcastChannel(CHANNEL);
  channel.onmessage = (event) => {
    if (event.data !== SIGNED_OUT) return;
    void forget(client).then(() => window.location.assign("/login"));
  };
  return () => channel.close();
}
