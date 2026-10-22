import { AppSidebar } from "@/components/layout/AppSidebar";
import { MentorReviewList } from "@/components/apply/MentorReview";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("apply.mentor.title")} | Pathwise Prep` };
}

export default function MentorReviewListPage() {
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-y-auto">
          <MentorReviewList />
        </main>
      </div>
    </div>
  );
}
