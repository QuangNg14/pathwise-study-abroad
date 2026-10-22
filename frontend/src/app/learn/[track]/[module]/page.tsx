import { LearningSidebar } from "@/components/learn/LearningSidebar";
import { TrackDetail } from "@/components/learn/TrackDetail";

export default async function ModulePage({
  params,
}: {
  params: Promise<{ track: string; module: string }>;
}) {
  const { track } = await params;

  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <LearningSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-y-auto">
          <TrackDetail slug={track} />
        </main>
      </div>
    </div>
  );
}
