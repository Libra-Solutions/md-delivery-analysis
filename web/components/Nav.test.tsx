import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

let pathname = "/";
let team = "";
vi.mock("next/navigation", () => ({ usePathname: () => pathname }));
vi.mock("@/lib/filters", () => ({
  useFilters: () => ({ team }),
  filterQuery: (f: { team?: string }) => (f.team ? `?team=${f.team}` : ""),
}));

import { Nav, TopBar } from "./Nav";

afterEach(cleanup);
beforeEach(() => {
  pathname = "/";
  team = "";
});

describe("Nav", () => {
  it("links_keep_team_and_window", () => {
    team = "core";
    render(<Nav />);
    for (const a of screen.getAllByRole("link")) expect(a.getAttribute("href")).toMatch(/\?team=core$/);
  });

  it("people_active_on_people_path", () => {
    pathname = "/people";
    render(<Nav />);
    expect(screen.getByRole("link", { name: "People" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "Dashboard" }).getAttribute("aria-current")).toBeNull();
  });

  it("people_links_to_the_people_list_and_is_active_on_person", () => {
    pathname = "/person";
    render(<Nav />);
    const a = screen.getByRole("link", { name: "People" });
    expect(a.getAttribute("href")).toBe("/people");
    expect(a.getAttribute("aria-current")).toBe("page");
  });

  it("analytics_links_in_the_side_nav_and_setup_links_in_the_top_nav", () => {
    render(<Nav />);
    expect(screen.getAllByRole("link").map((a) => a.textContent)).toEqual([
      "Dashboard", "People", "AI Teams", "AI Growth", "Rankings", "QA",
    ]);
    expect(screen.queryByRole("link", { name: "Ask" })).toBeNull();
  });

  it("setup_links_sit_in_the_top_nav_keep_the_query_and_mark_the_current_page", () => {
    team = "core";
    pathname = "/teams";
    render(<TopBar />);
    const links = screen.getAllByRole("link");
    expect(links.map((a) => a.textContent)).toEqual(["Selection", "Teams", "Sources", "Settings"]);
    for (const a of links) expect(a.getAttribute("href")).toMatch(/\?team=core$/);
    expect(screen.getByRole("link", { name: "Teams" }).getAttribute("aria-current")).toBe("page");
  });
});
