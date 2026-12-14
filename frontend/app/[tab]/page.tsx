import { notFound } from "next/navigation";
import Home from "@/components/Home";
import { TABS } from "@/lib/tabs";
import { SeedProvider } from "@/lib/seed";
import { seedFor } from "@/lib/seedServer";

/** One pre-rendered URL per section (e.g. /paper/), so each section can be read without JavaScript.
 *  Same component and layout as the main page; only the initially selected tab differs. */
export const dynamicParams = false;

export function generateStaticParams() {
  return TABS.filter((t) => t.id !== "overview").map((t) => ({ tab: t.id }));
}

export default async function TabPage({ params }: { params: Promise<{ tab: string }> }) {
  const { tab } = await params;
  if (!TABS.some((t) => t.id === tab)) notFound();
  return <SeedProvider seed={seedFor(tab)}><Home initialTab={tab} /></SeedProvider>;
}
