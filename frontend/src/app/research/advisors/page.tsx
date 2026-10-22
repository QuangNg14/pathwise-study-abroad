import { AppSidebar } from "@/components/layout/AppSidebar";
import { ResearchGate } from "@/components/research/ResearchShared";
import { AdvisorFinder } from "@/components/research/AdvisorFinder";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("research.advisors.metaTitle")} | Pathwise Prep` };
}

export default function ResearchAdvisorsPage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-y-auto">
          <ResearchGate><AdvisorFinder /></ResearchGate>
        </main>
      </div>
    </div>
  );
}
