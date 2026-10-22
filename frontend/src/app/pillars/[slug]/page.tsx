import { AppSidebar } from "@/components/layout/AppSidebar";
import { PillarDetail } from "@/components/pillars/PillarDetail";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("community.meta.pillar")} | Pathwise Prep` };
}

export default function PillarPage({ params }: { params: Promise<{ slug: string }> }) {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <PillarDetail params={params} />
    </div>
  );
}
