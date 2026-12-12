import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useOptimisticHide } from "./optimistic";

describe("useOptimisticHide", () => {
  it("hides_at_once_keeps_hidden_on_success_and_unhides_on_failure", async () => {
    const { result } = renderHook(() => useOptimisticHide());
    let finish: () => void = () => undefined;
    let pending!: Promise<void>;
    act(() => {
      pending = result.current.removeWith("a", () => new Promise<void>((r) => (finish = r)));
    });
    expect(result.current.hidden.has("a")).toBe(true);
    await act(async () => {
      finish();
      await pending;
    });
    expect(result.current.hidden.has("a")).toBe(true);
    let caught: unknown;
    await act(async () => {
      await result.current.removeWith("b", async () => { throw new Error("x"); }).catch((e) => (caught = e));
    });
    expect((caught as Error).message).toBe("x");
    expect(result.current.hidden.has("b")).toBe(false);
    act(() => result.current.unhide("a"));
    expect(result.current.hidden.has("a")).toBe(false);
  });
});
