import { WorkspaceClient } from "@/components/WorkspaceClient";
import { fetchMeta } from "@/lib/meta";

export const dynamic = "force-dynamic";

export default async function WorkspacePage() {
  const { meta } = await fetchMeta();
  return <WorkspaceClient initialMeta={meta} />;
}
