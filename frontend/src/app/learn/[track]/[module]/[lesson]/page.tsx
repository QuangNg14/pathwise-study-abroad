import { LearningSidebar } from "@/components/learn/LearningSidebar";
import { LessonView } from "@/components/learn/LessonView";

export default async function LessonPage({
  params,
}: {
  params: Promise<{ track: string; module: string; lesson: string }>;
}) {
  const { track, module, lesson } = await params;

  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <LearningSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-hidden flex">
          <LessonView slug={lesson} trackSlug={track} moduleSlug={module} />
        </main>
      </div>
    </div>
  );
}
