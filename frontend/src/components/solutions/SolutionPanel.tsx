"use client";

import { AlertTriangle, BadgeCheck, Gauge, MessageSquare, Wand } from "lucide-react";
import type { QuestionSolution } from "@/types/solution";
import { MarkdownContent } from "@/components/content/MarkdownContent";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { useI18n } from "@/lib/i18n";

/** Solution markdown with the shared explicit element styles (the typography plugin is not loaded). */
export function SolutionMarkdown({ children }: { children: string }) {
  return <MarkdownContent content={children} compact className="max-w-none" />;
}

const Markdown = SolutionMarkdown;

export function SolutionStatusBadge({ solution }: { solution: QuestionSolution }) {
  const { t } = useI18n();
  const verified = solution.status === "expert_approved";
  return (
    <Badge
      variant="outline"
      className={cn(
        "gap-1 text-[10px] font-medium",
        verified
          ? "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-300"
          : "border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-300"
      )}
    >
      {verified ? <BadgeCheck className="h-3 w-3" /> : <Wand className="h-3 w-3" />}
      {verified ? t("solutions.verified") : t("solutions.pending")}
    </Badge>
  );
}

function Section({ title, icon, children }: { title: string; icon?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div>
      <h3 className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
        {icon}
        {title}
      </h3>
      {children}
    </div>
  );
}

/** Worked solution with its review status; `compact` drops the card chrome for inline lists. */
export function SolutionPanel({
  solution,
  title,
  compact = false,
}: {
  solution: QuestionSolution;
  title?: string;
  compact?: boolean;
}) {
  const { t } = useI18n();
  const body = (
    <div className="space-y-5" data-testid="question-solution">
      <div className="flex flex-wrap items-center gap-2">
        {!compact && <h2 className="text-base font-semibold">{title ?? t("solutions.solution")}</h2>}
        <SolutionStatusBadge solution={solution} />
        {solution.language && (
          <Badge variant="secondary" className="text-[10px]">
            {solution.language}
          </Badge>
        )}
      </div>

      <Section title={t("solutions.approach")}>
        <Markdown>{solution.approach}</Markdown>
      </Section>

      <Section title={compact ? t("solutions.answer") : t("solutions.solution")}>
        <Markdown>{solution.solution_md}</Markdown>
      </Section>

      {solution.complexity && (
        <Section title={t("solutions.complexity")} icon={<Gauge className="h-3.5 w-3.5" />}>
          <Markdown>{solution.complexity}</Markdown>
        </Section>
      )}

      {solution.pitfalls && (
        <Section title={t("solutions.pitfalls")} icon={<AlertTriangle className="h-3.5 w-3.5" />}>
          <Markdown>{solution.pitfalls}</Markdown>
        </Section>
      )}

      {solution.follow_ups.length > 0 && (
        <Section title={t("solutions.followups")} icon={<MessageSquare className="h-3.5 w-3.5" />}>
          <ul className="space-y-1.5">
            {solution.follow_ups.map((fu, i) => (
              <li key={i} className="flex items-start gap-2 text-sm text-muted-foreground">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-purple-400" />
                {fu}
              </li>
            ))}
          </ul>
        </Section>
      )}
    </div>
  );

  return compact ? body : <Card className="p-5">{body}</Card>;
}
