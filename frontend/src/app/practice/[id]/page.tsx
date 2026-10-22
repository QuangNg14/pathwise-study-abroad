import { AppSidebar } from "@/components/layout/AppSidebar";
import { PracticeProblemView } from "@/components/practice/PracticeProblemView";

export default async function PracticeProblemPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;

  return (
    <div className="flex h-screen overflow-hidden bg-background">
      <AppSidebar />
      <div className="flex flex-1 flex-col overflow-hidden">
        <main className="flex-1 overflow-y-auto">
          <PracticeProblemView problemId={id} />
        </main>
      </div>
    </div>
  );
}
