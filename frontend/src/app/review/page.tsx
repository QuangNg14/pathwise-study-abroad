import { auth } from "@clerk/nextjs/server";
import { redirect } from "next/navigation";
import { AppSidebar } from "@/components/layout/AppSidebar";
import { ReviewQueue } from "@/components/points/ReviewQueue";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("pages.review.meta")} | Pathwise Prep` };
}

export default async function ReviewPage() {
  if (process.env.NODE_ENV !== "development") {
    const { userId } = await auth();
    if (!userId) redirect("/sign-in");
  }
  const { t } = await getDictionary();

  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <header className="flex h-14 shrink-0 items-center border-b bg-card px-6">
          <div>
            <h1 className="text-sm font-semibold">{t("pages.review.title")}</h1>
            <p className="text-xs text-muted-foreground">{t("pages.review.subtitle")}</p>
          </div>
        </header>
        <main className="flex-1 overflow-y-auto">
          <ReviewQueue />
        </main>
      </div>
    </div>
  );
}
