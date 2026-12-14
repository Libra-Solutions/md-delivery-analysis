"use client";

import type { ReactNode } from "react";
import { usePathname } from "next/navigation";
import { AppShell } from "@astryxdesign/core/AppShell";
import { VStack } from "@astryxdesign/core/Stack";
import { Theme } from "@astryxdesign/core/theme";
import { themes } from "@/astryx-themes";
import { Header } from "@/components/Header";
import { Nav, TopBar } from "@/components/Nav";

export const BARE_PATHS = ["/login", "/account/password", "/denied"];

export function isBare(path: string): boolean {
  return BARE_PATHS.some((p) => path === p || path.startsWith(p + "/"));
}

function isLogin(path: string): boolean {
  return path === "/login" || path.startsWith("/login/");
}

export function Chrome({ children }: { children: ReactNode }) {
  const path = usePathname() ?? "/";
  if (isBare(path)) {
    return (
      <Theme theme={themes.movedocs}>
        <AppShell contentPadding={isLogin(path) ? 0 : 4}>
          {isLogin(path) ? children : <VStack gap={4}>{children}</VStack>}
        </AppShell>
      </Theme>
    );
  }
  return (
    <AppShell topNav={<TopBar />} sideNav={<Nav />} contentPadding={4}>
      <VStack gap={4}>
        <Header />
        {children}
      </VStack>
    </AppShell>
  );
}
