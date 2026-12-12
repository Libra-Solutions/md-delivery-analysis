"use client";

import { useCallback, useState } from "react";

/**
 * In-place removals: `removeWith(id, action)` hides the row at once and runs the call; the row comes back
 * only if the call fails (the error is rethrown for the caller to show). Filter lists with `hidden.has(id)`.
 */
export function useOptimisticHide(): {
  hidden: ReadonlySet<string>;
  removeWith: (id: string, action: () => Promise<unknown>) => Promise<void>;
  unhide: (id: string) => void;
} {
  const [hidden, setHidden] = useState<ReadonlySet<string>>(new Set());
  const unhide = useCallback((id: string) => {
    setHidden((prev) => {
      if (!prev.has(id)) return prev;
      const next = new Set(prev);
      next.delete(id);
      return next;
    });
  }, []);
  const removeWith = useCallback(
    async (id: string, action: () => Promise<unknown>) => {
      setHidden((prev) => new Set(prev).add(id));
      try {
        await action();
      } catch (e) {
        unhide(id);
        throw e;
      }
    },
    [unhide],
  );
  return { hidden, removeWith, unhide };
}
