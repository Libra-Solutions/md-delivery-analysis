import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

let isAdmin = false;
let role: string | undefined;
vi.mock("@/lib/query", () => ({ useApi: () => ({ data: { is_admin: isAdmin, role } }) }));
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
  isAdmin = false;
  role = undefined;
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
      "Dashboard", "People", "AI Teams", "AI Growth", "Rankings", "QA", "Delivery",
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

  it("users_link_only_for_admins", () => {
    render(<TopBar />);
    expect(screen.queryByRole("link", { name: "Users" })).toBeNull();
    cleanup();
    isAdmin = true;
    render(<TopBar />);
    expect(screen.getByRole("link", { name: "Users" }).getAttribute("href")).toMatch(/^\/admin\/users/);
  });

  it("viewer_qa_sees_only_qa_in_the_side_nav_and_selection_in_the_top_bar", () => {
    role = "viewer_qa";
    render(<Nav />);
    expect(screen.getAllByRole("link").map((a) => a.textContent)).toEqual(["QA"]);
    cleanup();
    render(<TopBar />);
    expect(screen.getAllByRole("link").map((a) => a.textContent)).toEqual(["Selection"]);
  });

  it("viewer_qa_never_sees_users_even_with_is_admin", () => {
    role = "viewer_qa";
    isAdmin = true;
    render(<TopBar />);
    expect(screen.queryByRole("link", { name: "Users" })).toBeNull();
  });

  it("viewer_all_sees_everything_but_users", () => {
    role = "viewer_all";
    render(<Nav />);
    expect(screen.getAllByRole("link")).toHaveLength(7);
    cleanup();
    render(<TopBar />);
    expect(screen.getAllByRole("link")).toHaveLength(4);
    expect(screen.queryByRole("link", { name: "Users" })).toBeNull();
  });

  it("admin_role_sees_users", () => {
    role = "admin";
    isAdmin = true;
    render(<TopBar />);
    expect(screen.getAllByRole("link")).toHaveLength(5);
    expect(screen.getByRole("link", { name: "Users" })).toBeTruthy();
  });

  it("viewer_delivery sees Delivery and QA in the side nav, Selection only in the top bar, no Users", () => {
    role = "viewer_delivery";
    isAdmin = true;
    team = "core";
    render(<Nav />);
    const links = screen.getAllByRole("link");
    expect(links.map((a) => a.textContent)).toEqual(["QA", "Delivery"]);
    expect(links[1].getAttribute("href")).toBe("/delivery?team=core");
    cleanup();
    render(<TopBar />);
    expect(screen.getAllByRole("link").map((a) => a.textContent)).toEqual(["Selection"]);
  });

  it("admin and viewer_all see Delivery plus all previous links", () => {
    for (const r of ["admin", "viewer_all"]) {
      role = r;
      pathname = "/delivery";
      render(<Nav />);
      expect(screen.getAllByRole("link").map((a) => a.textContent)).toEqual([
        "Dashboard", "People", "AI Teams", "AI Growth", "Rankings", "QA", "Delivery",
      ]);
      expect(screen.getByRole("link", { name: "Delivery" }).getAttribute("aria-current")).toBe("page");
      cleanup();
    }
  });

  it("viewer_qa sees no Delivery link", () => {
    role = "viewer_qa";
    render(<Nav />);
    expect(screen.queryByRole("link", { name: "Delivery" })).toBeNull();
  });
});
