import { Suspense } from "react";
import { AppSidebar } from "@/components/layout/AppSidebar";
import { ResearchGate } from "@/components/research/ResearchShared";
import { CitationChecker } from "@/components/research/CitationChecker";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("research.citations.metaTitle")} | Pathwise Prep` };
}

export default function ResearchCitationsPage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-y-auto">
          <Suspense fallback={null}>
            <ResearchGate><CitationChecker /></ResearchGate>
          </Suspense>
        </main>
      </div>
    </div>
  );
}
