import Link from "next/link";
import { AppSidebar } from "@/components/layout/AppSidebar";
import { LearningTracksGrid } from "@/components/learn/LearningTracksGrid";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("learn.metaTitle")} | Pathwise Prep` };
}

export default async function LearnPage() {
  const { t } = await getDictionary();

  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <header className="flex h-14 shrink-0 items-center justify-between border-b bg-card px-6">
          <div>
            <h1 className="text-sm font-semibold">{t("learn.pageTitle")}</h1>
            <p className="text-xs text-muted-foreground">
              {t("learn.pageSubtitle")}
            </p>
          </div>
          <Link
            href="/library/flashcards"
            className="text-xs font-medium text-primary hover:underline"
          >
            {t("shell.learn.flashcardsLink")}
          </Link>
        </header>
        <main className="flex-1 overflow-y-auto p-6">
          <LearningTracksGrid />
        </main>
      </div>
    </div>
  );
}
