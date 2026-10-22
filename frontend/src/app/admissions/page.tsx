import { AppSidebar } from "@/components/layout/AppSidebar";
import { AdmissionsStudio } from "@/components/admissions/AdmissionsStudio";
import { StudioShell } from "@/components/admissions/StudioShell";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("admissions.metaTitle")} | Pathwise Prep` };
}

export default function AdmissionsPage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <StudioShell titleKey="admissions.title" subtitleKey="admissions.subtitle">
        <AdmissionsStudio />
      </StudioShell>
    </div>
  );
}
