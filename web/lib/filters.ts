"use client";

import { usePathname, useSearchParams } from "next/navigation";
import type { Filters } from "./filter-query";

export { filterQuery, windowOptions, type Filters } from "./filter-query";

export function useFilters(): Filters {
  const params = useSearchParams();
  const get = (name: string) => params.get(name) ?? "";
  return {
    team: get("team"),
    window: get("window"),
    from: get("from"),
    to: get("to"),
    metric: get("metric"),
    inactive: get("inactive"),
    id: get("id"),
  };
}

/**
 * Change one URL parameter in place. The App Router keeps useSearchParams in sync with history.replaceState,
 * so filters update at once and each page fetches only the data it needs, with no server render of the page.
 */
export function useSetParam(): (name: string, value: string) => void {
  const pathname = usePathname();
  const params = useSearchParams();
  return (name: string, value: string) => {
    const next = new URLSearchParams(params.toString());
    if (value) {
      next.set(name, value);
    } else {
      next.delete(name);
    }
    const text = next.toString();
    // Same URL: nothing to do. A replaceState counts as a navigation, so repeating it can loop re-renders.
    if (text === params.toString()) return;
    window.history.replaceState(null, "", pathname + (text ? `?${text}` : ""));
  };
}
