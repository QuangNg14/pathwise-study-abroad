import { AppSidebar } from "@/components/layout/AppSidebar";
import { PillarEditor } from "@/components/pillars/PillarEditor";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata() {
  const { t } = await getDictionary();
  return { title: `${t("community.meta.expertPillar")} | Pathwise Prep` };
}

export default async function ExpertPillarPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <main className="flex-1 overflow-y-auto">
        <PillarEditor slug={slug} />
      </main>
    </div>
  );
}
