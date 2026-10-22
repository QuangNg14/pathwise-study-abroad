import { AppSidebar } from "@/components/layout/AppSidebar";
import { PracticeTrackProblems } from "@/components/practice/PracticeTrackProblems";

export default async function PracticeTrackPage({
  params,
}: {
  params: Promise<{ track: string }>;
}) {
  const { track } = await params;

  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-y-auto">
          <PracticeTrackProblems trackSlug={track} />
        </main>
      </div>
    </div>
  );
}
