import { AppSidebar } from "@/components/layout/AppSidebar";
import { SchoolListBuilder } from "@/components/admissions/SchoolListBuilder";
import { StudioShell } from "@/components/admissions/StudioShell";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("admissions.schools.title")} | Pathwise Prep` };
}

export default function AdmissionsSchoolsPage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <StudioShell titleKey="admissions.schools.title" subtitleKey="admissions.schools.subtitle">
        <SchoolListBuilder />
      </StudioShell>
    </div>
  );
}
