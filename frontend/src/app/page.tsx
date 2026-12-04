import { LandingPageClient } from "@/components/LandingPageClient";
import { fetchHealth, fetchMeta } from "@/lib/meta";

export const dynamic = "force-dynamic";

export default async function HomePage() {
  const [{ meta, error }, health] = await Promise.all([fetchMeta(), fetchHealth()]);
  return <LandingPageClient initialMeta={meta} initialHealth={health} initialError={error} />;
}
