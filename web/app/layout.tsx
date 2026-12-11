import type { ReactNode } from "react";
import "./globals.css";
import { Theme } from "@astryxdesign/core/theme";
import { themes, defaultThemeSlug } from "@/astryx-themes";
import { Providers } from "@/components/Providers";
import { Chrome } from "@/components/Chrome";
import { serverApi } from "@/lib/server-api";

export const metadata = { title: "Delivery Analytics" };
export const dynamic = "force-dynamic";

async function currentVersion(): Promise<string> {
  try {
    const body = (await serverApi("/api/version")) as { version: string };
    return body.version;
  } catch {
    return "";
  }
}

export default async function RootLayout({ children }: { children: ReactNode }) {
  const version = await currentVersion();
  return (
    <html lang="en">
      <body>
        <Providers version={version}>
          <Theme theme={themes[defaultThemeSlug]}>
            <Chrome>{children}</Chrome>
          </Theme>
        </Providers>
      </body>
    </html>
  );
}
