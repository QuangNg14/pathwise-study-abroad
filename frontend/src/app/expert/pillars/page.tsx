import { AppSidebar } from "@/components/layout/AppSidebar";
import { ExpertPillarIndex } from "@/components/pillars/ExpertPillarIndex";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("community.expert.title")} | Pathwise Prep` };
}

export default function ExpertPillarsPage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <main className="flex-1 overflow-y-auto">
        <ExpertPillarIndex />
      </main>
    </div>
  );
}
