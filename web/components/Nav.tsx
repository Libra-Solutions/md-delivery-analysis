"use client";

import NextLink from "next/link";
import { usePathname } from "next/navigation";
import { SideNav, SideNavItem, SideNavSection } from "@astryxdesign/core/SideNav";
import { TopNav, TopNavHeading, TopNavItem } from "@astryxdesign/core/TopNav";
import { useApi } from "@/lib/query";
import { filterQuery, useFilters } from "@/lib/filters";

type Item = { href: string; label: string };

export const MAIN_LINKS: Item[] = [
  { href: "/", label: "Dashboard" },
  { href: "/people", label: "People" },
  { href: "/uplift", label: "AI Teams" },
  { href: "/ai-year", label: "AI Growth" },
  { href: "/rankings", label: "Rankings" },
  { href: "/qa", label: "QA" },
];

export const SETUP_LINKS: Item[] = [
  { href: "/selection", label: "Selection" },
  { href: "/teams", label: "Teams" },
  { href: "/sources", label: "Sources" },
  { href: "/settings", label: "Settings" },
];

const ADMIN_LINK: Item = { href: "/admin/users", label: "Users" };

function isActive(href: string, path: string): boolean {
  if (href === "/people") return path === "/people" || path.startsWith("/people/") || path === "/person";
  return path === href;
}

function useLinkTarget(): { path: string; query: string } {
  return { path: usePathname() ?? "/", query: filterQuery(useFilters()) };
}

type Me = { is_admin?: boolean; role?: string | null } | undefined;

function useMe(): Me {
  return useApi("/api/auth/me").data as Me;
}

/** A viewer_qa account sees only QA and Selection; filtered at render, the link lists stay whole. */
const isQaOnly = (me: Me) => me?.role === "viewer_qa";
/** Users is for role admin, or an older `me` without a role and with is_admin. */
const canSeeUsers = (me: Me) => me?.role === "admin" || (me?.role == null && !!me?.is_admin);

/** Side nav: the analytics pages. */
export function Nav() {
  const { path, query } = useLinkTarget();
  const me = useMe();
  const links = isQaOnly(me) ? MAIN_LINKS.filter((l) => l.href === "/qa") : MAIN_LINKS;
  return (
    <SideNav>
      <SideNavSection title="Analytics" isHeaderHidden>
        {links.map((it) => (
          <SideNavItem key={it.href} as={NextLink} label={it.label} href={`${it.href}${query}`} isSelected={isActive(it.href, path)} />
        ))}
      </SideNavSection>
    </SideNav>
  );
}

/** Top bar: the app name and the setup pages (plus Users for admins). */
export function TopBar() {
  const { path, query } = useLinkTarget();
  const me = useMe();
  const qa = isQaOnly(me);
  const setup = qa ? SETUP_LINKS.filter((l) => l.href === "/selection") : SETUP_LINKS;
  const links = !qa && canSeeUsers(me) ? [...setup, ADMIN_LINK] : setup;
  return (
    <TopNav
      label="Setup"
      heading={<TopNavHeading heading="Delivery Analytics" />}
      endContent={links.map((it) => (
        <TopNavItem key={it.href} as={NextLink} label={it.label} href={`${it.href}${query}`} isSelected={isActive(it.href, path)} />
      ))}
    />
  );
}
