import { AppSidebar } from "@/components/layout/AppSidebar";
import { ResearchGate } from "@/components/research/ResearchShared";
import { LabFitCard } from "@/components/research/LabFitCard";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("research.lab.metaTitle")} | Pathwise Prep` };
}

export default async function ResearchAdvisorPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-y-auto">
          <ResearchGate><LabFitCard id={id} /></ResearchGate>
        </main>
      </div>
    </div>
  );
}
