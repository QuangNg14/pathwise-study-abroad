import { Suspense } from "react";
import { AppSidebar } from "@/components/layout/AppSidebar";
import { ResearchGate } from "@/components/research/ResearchShared";
import { OutreachBoard } from "@/components/research/OutreachBoard";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("research.outreach.metaTitle")} | Pathwise Prep` };
}

export default function ResearchOutreachPage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-y-auto">
          <Suspense fallback={null}>
            <ResearchGate><OutreachBoard /></ResearchGate>
          </Suspense>
        </main>
      </div>
    </div>
  );
}
