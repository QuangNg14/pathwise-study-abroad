"use client";

import { useMutation } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { apiErrorMessage, mockInterviewApi } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { InterviewSession } from "@/components/practice/InterviewSession";
import { useI18n } from "@/lib/i18n";

/**
 * Handles both flows:
 *   - `?session=<id>` already present: render the session directly
 *   - No session in URL: create one for this problem and replace URL with the new ?session=...
 */
export function InterviewSessionLoader({
  trackSlug,
  problemId,
  existingSessionId,
}: {
  trackSlug: string;
  problemId: string;
  existingSessionId: string | null;
}) {
  const router = useRouter();
  const { t } = useI18n();
  const createdRef = useRef(false);
  // Kept in state from the mutation-level callbacks: under StrictMode the effect-fired
  // mutate loses its observer, so create.isError never flips on the first attempt.
  const [startError, setStartError] = useState<unknown>(null);

  const create = useMutation({
    mutationFn: () => mockInterviewApi.createSession(problemId),
    onMutate: () => setStartError(null),
    onSuccess: (session) => {
      router.replace(`/practice/track/${trackSlug}/${problemId}?session=${session.id}`);
    },
    onError: (error) => setStartError(error),
  });

  useEffect(() => {
    if (!existingSessionId && !createdRef.current) {
      createdRef.current = true;
      create.mutate();
    }
  }, [existingSessionId, create]);

  if (!existingSessionId && startError) {
    return (
      <div className="h-full grid place-items-center p-6">
        <div role="alert" className="max-w-sm text-center space-y-3">
          <p className="text-sm font-medium">{t("practice.session.startFailed")}</p>
          <p className="text-xs text-muted-foreground">
            {apiErrorMessage(startError, t("practice.session.actionFailed"))}
          </p>
          <div className="flex items-center justify-center gap-3">
            <Button size="sm" onClick={() => create.mutate()}>
              {t("practice.session.retry")}
            </Button>
            <Link
              href={`/practice/track/${trackSlug}`}
              className="text-xs text-muted-foreground hover:text-foreground"
            >
              {t("practice.session.backToProblems")}
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (!existingSessionId) {
    return (
      <div className="h-full grid place-items-center text-sm text-muted-foreground gap-2">
        <Loader2 className="h-5 w-5 animate-spin" />
        <span>{t("practice.session.starting")}</span>
      </div>
    );
  }

  return <InterviewSession sessionId={existingSessionId} trackSlug={trackSlug} />;
}
