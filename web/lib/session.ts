import { clear } from "idb-keyval";

// Drop every cached API response so the next person on this browser sees nothing of the last one.
export async function clearBrowserCache(): Promise<void> {
  if (typeof indexedDB === "undefined") return;
  try {
    await clear();
  } catch {
    // Nothing to clear if storage is unavailable.
  }
}
