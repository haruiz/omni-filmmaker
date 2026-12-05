import { getInitialProduction } from "@/features/production/services/server";
import { TimelinePage } from "@/features/production/components/TimelinePage";
export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <TimelinePage id={id} initial={await getInitialProduction(id)} />;
}
