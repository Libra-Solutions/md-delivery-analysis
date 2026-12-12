import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  usePathname: () => "/uplift",
  useSearchParams: () => new URLSearchParams("team=core&compare=team%3Aa"),
}));

import { useSetParam } from "./filters";

afterEach(() => vi.restoreAllMocks());

describe("useSetParam", () => {
  it("updates_the_url_in_place_without_a_server_round_trip", () => {
    const history = vi.spyOn(window.history, "replaceState");
    const { result } = renderHook(() => useSetParam());
    result.current("compare", "team:b");
    expect(history).toHaveBeenCalledWith(null, "", "/uplift?team=core&compare=team%3Ab");
    result.current("compare", "");
    expect(history).toHaveBeenLastCalledWith(null, "", "/uplift?team=core");
    expect(replace).not.toHaveBeenCalled();
  });

  it("setting_a_value_the_url_already_has_does_nothing", () => {
    const history = vi.spyOn(window.history, "replaceState");
    const { result } = renderHook(() => useSetParam());
    result.current("compare", "team:a");
    result.current("window", "");
    expect(history).not.toHaveBeenCalled();
  });
});
