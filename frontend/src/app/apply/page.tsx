import { AppSidebar } from "@/components/layout/AppSidebar";
import { ApplyBoard } from "@/components/apply/ApplyBoard";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("apply.title")} | Pathwise Prep` };
}

export default function ApplyBoardPage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-hidden">
          <ApplyBoard />
        </main>
      </div>
    </div>
  );
}
