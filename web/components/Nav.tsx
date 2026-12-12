"use client";

import NextLink from "next/link";
import { usePathname } from "next/navigation";
import { SideNav, SideNavItem, SideNavSection } from "@astryxdesign/core/SideNav";
import { TopNav, TopNavHeading, TopNavItem } from "@astryxdesign/core/TopNav";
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

function isActive(href: string, path: string): boolean {
  if (href === "/people") return path === "/people" || path.startsWith("/people/") || path === "/person";
  return path === href;
}

function useLinkTarget(): { path: string; query: string } {
  return { path: usePathname() ?? "/", query: filterQuery(useFilters()) };
}

/** Side nav: the analytics pages. */
export function Nav() {
  const { path, query } = useLinkTarget();
  return (
    <SideNav>
      <SideNavSection title="Analytics" isHeaderHidden>
        {MAIN_LINKS.map((it) => (
          <SideNavItem key={it.href} as={NextLink} label={it.label} href={`${it.href}${query}`} isSelected={isActive(it.href, path)} />
        ))}
      </SideNavSection>
    </SideNav>
  );
}

/** Top bar: the app name and the setup pages. */
export function TopBar() {
  const { path, query } = useLinkTarget();
  return (
    <TopNav
      label="Setup"
      heading={<TopNavHeading heading="Delivery Analytics" />}
      endContent={SETUP_LINKS.map((it) => (
        <TopNavItem key={it.href} as={NextLink} label={it.label} href={`${it.href}${query}`} isSelected={isActive(it.href, path)} />
      ))}
    />
  );
}
