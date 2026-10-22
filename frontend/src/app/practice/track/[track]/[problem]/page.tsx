import { InterviewSessionLoader } from "@/components/practice/InterviewSessionLoader";

export default async function PracticeProblemPage({
  params,
  searchParams,
}: {
  params: Promise<{ track: string; problem: string }>;
  searchParams: Promise<{ session?: string }>;
}) {
  const { track, problem } = await params;
  const { session } = await searchParams;

  return (
    <div className="h-screen overflow-hidden bg-background">
      <InterviewSessionLoader
        trackSlug={track}
        problemId={problem}
        existingSessionId={session ?? null}
      />
    </div>
  );
}
