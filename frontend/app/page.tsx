import Home from "@/components/Home";
import { SeedProvider } from "@/lib/seed";
import { seedFor } from "@/lib/seedServer";

export default function Page() {
  return <SeedProvider seed={seedFor("overview")}><Home initialTab="overview" /></SeedProvider>;
}
