import { AppSidebar } from "@/components/layout/AppSidebar";
import { PillarHub } from "@/components/pillars/PillarHub";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("community.meta.pillars")} | Pathwise Prep` };
}

export default function PillarsPage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <PillarHub />
    </div>
  );
}
