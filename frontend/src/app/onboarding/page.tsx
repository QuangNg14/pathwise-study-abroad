import { auth } from "@clerk/nextjs/server";
import { redirect } from "next/navigation";
import { OnboardingClient } from "./OnboardingClient";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("pages.onboarding.meta")} | Pathwise Prep` };
}

export default async function OnboardingPage() {
  // Dev-mode bypass: skip Clerk auth for local development
  if (process.env.NODE_ENV !== "development") {
    const { userId } = await auth();
    if (!userId) redirect("/sign-in");
  }

  return <OnboardingClient />;
}
