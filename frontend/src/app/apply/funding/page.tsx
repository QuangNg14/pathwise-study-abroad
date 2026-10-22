import { AppSidebar } from "@/components/layout/AppSidebar";
import { FundingComparator } from "@/components/apply/FundingComparator";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("apply.funding.title")} | Pathwise Prep` };
}

export default function FundingComparatorPage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-hidden">
          <FundingComparator />
        </main>
      </div>
    </div>
  );
}
