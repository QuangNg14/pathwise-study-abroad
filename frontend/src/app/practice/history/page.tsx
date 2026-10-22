import { AppSidebar } from "@/components/layout/AppSidebar";
import { PracticeHistory } from "@/components/practice/PracticeHistory";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("practice.history.title")} | Pathwise Prep` };
}

export default function PracticeHistoryPage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-y-auto">
          <PracticeHistory />
        </main>
      </div>
    </div>
  );
}
