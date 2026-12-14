import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

let pathname = "/";
vi.mock("next/navigation", () => ({ usePathname: () => pathname }));
vi.mock("@/components/Header", () => ({ Header: () => <p>HEADER</p> }));
const shellProps: { contentPadding?: number }[] = [];
vi.mock("@astryxdesign/core/AppShell", () => ({
  AppShell: (props: { contentPadding?: number; topNav?: React.ReactNode; sideNav?: React.ReactNode; children: React.ReactNode }) => {
    shellProps.push({ contentPadding: props.contentPadding });
    return (
      <main>
        {props.topNav}
        {props.sideNav}
        {props.children}
      </main>
    );
  },
}));

vi.mock("@/components/Nav", () => ({ Nav: () => <p>NAV</p>, TopBar: () => <p>TOPBAR</p> }));

import { Chrome } from "./Chrome";

afterEach(cleanup);

describe("Chrome", () => {
  it("app_pages_get_nav_and_header", () => {
    pathname = "/people";
    render(<Chrome>body</Chrome>);
    expect(screen.getByText("HEADER")).toBeTruthy();
    expect(screen.getByText("NAV")).toBeTruthy();
    expect(screen.getByText("TOPBAR")).toBeTruthy();
  });

  it.each(["/login", "/account/password", "/denied"])("%s_is_bare", (p) => {
    pathname = p;
    render(<Chrome>body</Chrome>);
    expect(screen.queryByText("HEADER")).toBeNull();
    expect(screen.queryByText("NAV")).toBeNull();
    expect(screen.queryByText("TOPBAR")).toBeNull();
    expect(screen.getByText("body")).toBeTruthy();
  });

  it.each([
    ["/login", 0],
    ["/denied", 4],
    ["/account/password", 4],
  ])("%s_content_padding_is_%i", (p, pad) => {
    pathname = p;
    shellProps.length = 0;
    render(<Chrome>body</Chrome>);
    expect(shellProps.at(-1)?.contentPadding).toBe(pad);
  });
});
