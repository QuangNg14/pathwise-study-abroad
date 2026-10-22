import type { Metadata } from "next";
import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getDictionary();
  return {
    title: `${t("shell.notFound.title")} | Pathwise Prep`,
    robots: { index: false },
  };
}

export default async function NotFound() {
  const { t } = await getDictionary();
  return (
    <main className="flex min-h-screen flex-1 items-center justify-center bg-background px-6">
      <div className="max-w-md text-center">
        <p className="text-sm font-semibold text-muted-foreground">404</p>
        <h1 className="mt-2 text-3xl font-bold tracking-tight">{t("shell.notFound.title")}</h1>
        <p className="mt-3 text-sm text-muted-foreground">
          {t("shell.notFound.body")}
        </p>
        <div className="mt-6 flex justify-center gap-3">
          <Link href="/" className={buttonVariants()}>
            {t("shell.notFound.home")}
          </Link>
          <Link href="/dashboard" className={buttonVariants({ variant: "outline" })}>
            {t("nav.dashboard")}
          </Link>
        </div>
      </div>
    </main>
  );
}
