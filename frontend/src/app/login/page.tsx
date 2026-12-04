import { Suspense } from "react";
import { AuthView } from "@/components/AuthView";
import { fetchMeta } from "@/lib/meta";

export const dynamic = "force-dynamic";

export default async function LoginPage() {
  const { meta } = await fetchMeta();
  return (
    <Suspense fallback={<div className="min-h-screen bg-[#070a12]" />}>
      <AuthView initialMeta={meta} />
    </Suspense>
  );
}
