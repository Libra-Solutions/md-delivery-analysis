import { HydrationBoundary } from "@tanstack/react-query";
import { prefetch } from "@/lib/server-api";
import { Delivery } from "@/components/pages/Delivery";

type Search = Record<string, string | string[] | undefined>;

// Same rule as parsePer in components/pages/Delivery.tsx (a server page cannot call a client module's function).
function parsePer(raw: string | string[] | undefined): number {
  const text = (Array.isArray(raw) ? raw[0] : raw) ?? "";
  return /^-?\d+$/.test(text) ? Math.min(100, Math.max(1, Number(text))) : 5;
}

export default async function Page({ searchParams }: { searchParams: Promise<Search> }) {
  const per = parsePer((await searchParams).per);
  const state = await prefetch([`/api/delivery/incidents?per=${per}`]);
  return (
    <HydrationBoundary state={state}>
      <Delivery />
    </HydrationBoundary>
  );
}
