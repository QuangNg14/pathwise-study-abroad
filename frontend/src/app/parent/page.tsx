import { AppSidebar } from "@/components/layout/AppSidebar";
import { GuardianDashboard } from "@/components/admissions/GuardianDashboard";
import { StudioShell } from "@/components/admissions/StudioShell";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("admissions.parent.metaTitle")} | Pathwise Prep` };
}

export default function ParentPage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <StudioShell titleKey="admissions.parent.title" subtitleKey="admissions.parent.subtitle">
        <GuardianDashboard />
      </StudioShell>
    </div>
  );
}
