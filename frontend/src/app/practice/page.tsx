import { AppSidebar } from "@/components/layout/AppSidebar";
import { PracticeOverview } from "@/components/practice/PracticeOverview";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("practice.metaTitle")} | Pathwise Prep` };
}

export default async function PracticePage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-y-auto">
          <PracticeOverview />
        </main>
      </div>
    </div>
  );
}
