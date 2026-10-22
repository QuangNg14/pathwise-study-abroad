import { AppSidebar } from "@/components/layout/AppSidebar";
import { JourneyHub } from "@/components/journey/JourneyHub";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("journey.metaTitle")} | Pathwise Prep` };
}

export default function JourneyPage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <JourneyHub />
    </div>
  );
}
