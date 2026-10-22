import { AppSidebar } from "@/components/layout/AppSidebar";
import { MentorReviewWorkspace } from "@/components/apply/MentorReview";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("apply.mentor.title")} | Pathwise Prep` };
}

export default async function MentorReviewPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-y-auto">
          <MentorReviewWorkspace id={id} />
        </main>
      </div>
    </div>
  );
}
