import { AppSidebar } from "@/components/layout/AppSidebar";
import { RecommendersBoard } from "@/components/apply/RecommendersBoard";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("apply.rec.title")} | Pathwise Prep` };
}

export default function RecommendersBoardPage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-hidden">
          <RecommendersBoard />
        </main>
      </div>
    </div>
  );
}
