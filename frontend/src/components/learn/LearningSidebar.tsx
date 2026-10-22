"use client";

import { useQuery } from "@tanstack/react-query";
import { 
  ChevronDown, 
  ChevronRight, 
  CheckCircle2, 
  Circle, 
  Lock,
  ArrowLeft
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, useEffect } from "react";
import { learningApi } from "@/lib/api";
import { AI_WORK_CAREER_TRACK, type CourseTrackDetail } from "@/lib/ai-work-api";
import { queryKeys } from "@/lib/query-keys";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { BackToDashboard } from "@/components/layout/BackToDashboard";
import { useI18n } from "@/lib/i18n";

export function LearningSidebar() {
  const { t } = useI18n();
  const params = useParams();
  const trackSlug = params.track as string;
  const currentModuleSlug = params.module as string | undefined;
  const currentLessonSlug = params.lesson as string | undefined;

  const { data: track, isLoading } = useQuery({
    queryKey: queryKeys.learning.track(trackSlug),
    queryFn: () => learningApi.getTrack(trackSlug),
    enabled: !!trackSlug,
  });

  const [openModules, setOpenModules] = useState<Record<string, boolean>>({});

  // Auto-open the module containing the current lesson, or the current module itself
  useEffect(() => {
    if (track) {
      let targetModuleSlug: string | undefined;

      if (currentLessonSlug) {
        const activeModule = track.modules.find(m =>
          m.lessons.some(l => l.slug === currentLessonSlug)
        );
        targetModuleSlug = activeModule?.slug;
      } else if (currentModuleSlug) {
        targetModuleSlug = currentModuleSlug;
      }

      if (targetModuleSlug) {
        setOpenModules(prev => { // eslint-disable-line react-hooks/set-state-in-effect
          // Don't re-render if already open
          if (prev[targetModuleSlug!]) return prev;
          return { ...prev, [targetModuleSlug!]: true };
        });
      }
    }
  }, [track, currentLessonSlug, currentModuleSlug]);

  if (isLoading || !track) {
    return (
      <aside className="hidden w-64 border-r bg-muted/10 animate-pulse lg:flex lg:flex-col">
        <div className="p-4 border-b h-14" />
        <div className="flex-1 p-4 space-y-4">
          <div className="h-4 bg-muted rounded w-3/4" />
          <div className="h-4 bg-muted rounded w-1/2" />
          <div className="space-y-2 pt-4">
            <div className="h-8 bg-muted rounded" />
            <div className="h-8 bg-muted rounded" />
            <div className="h-8 bg-muted rounded" />
          </div>
        </div>
      </aside>
    );
  }

  // Course tracks (AI@Work) open their non-free lessons for Pro or a course pass.
  const courseAccess =
    track.career_track === AI_WORK_CAREER_TRACK && (track as CourseTrackDetail).has_access === true;

  return (
    <aside className="hidden h-full w-64 shrink-0 overflow-hidden border-r bg-muted/10 lg:flex lg:flex-col">
      {/* Header */}
      <div className="shrink-0 space-y-2 border-b bg-background/50 px-4 py-3 backdrop-blur-sm">
        <BackToDashboard className="text-xs" />
        <Link
          href="/learn"
          className="flex items-center gap-2 text-sm font-medium hover:text-primary transition-colors"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>{t("learn.allTracks")}</span>
        </Link>
      </div>

      {/* Track Info */}
      <div className="p-4 border-b bg-background/30 shrink-0">
        <div className="flex items-center gap-2 mb-1">
          <span className="text-lg">{track.icon || "📚"}</span>
          <h2 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
            {track.title}
          </h2>
        </div>
      </div>

      {/* Modules & Lessons */}
      <ScrollArea className="flex-1 px-2 py-4">
        <div className="space-y-1">
          {track.modules.map((module) => {
            const isOpen = openModules[module.slug];
            const isActiveModule =
              module.lessons.some(l => l.slug === currentLessonSlug) ||
              module.slug === currentModuleSlug;

            return (
              <Collapsible
                key={module.id}
                open={isOpen}
                onOpenChange={(open) => setOpenModules(prev => ({ ...prev, [module.slug]: open }))}
                className="space-y-1"
              >
                <CollapsibleTrigger asChild>
                  <Button
                    variant="ghost"
                    size="sm"
                    className={cn(
                      "w-full justify-between font-medium text-xs h-9 px-2 hover:bg-muted/80",
                      isActiveModule && !isOpen && "text-primary bg-primary/5"
                    )}
                  >
                    <div className="flex items-center gap-2 truncate">
                      {isOpen ? (
                        <ChevronDown className="h-3.5 w-3.5 shrink-0" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5 shrink-0" />
                      )}
                      <span className="truncate">{module.title}</span>
                    </div>
                    {!module.is_free && !courseAccess && <Lock className="h-3 w-3 shrink-0 opacity-60" />}
                  </Button>
                </CollapsibleTrigger>
                
                <CollapsibleContent className="space-y-0.5 ml-3 border-l pl-2">
                  {module.lessons.map((lesson) => {
                    const isActive = lesson.slug === currentLessonSlug;
                    const lessonHref = `/learn/${trackSlug}/${module.slug}/${lesson.slug}`;
                    const open = lesson.is_free || courseAccess;
                    
                    return (
                      <Link 
                        key={lesson.id} 
                        href={open ? lessonHref : "#"}
                        className={cn(
                          "flex items-center gap-2 px-2 py-1.5 rounded-md text-[13px] transition-colors",
                          isActive 
                            ? "bg-primary/10 text-primary font-medium" 
                            : "text-muted-foreground hover:text-foreground hover:bg-muted/50",
                          !open && "opacity-50 cursor-not-allowed"
                        )}
                      >
                        {lesson.is_completed ? (
                          <CheckCircle2 className="h-3.5 w-3.5 text-green-500 shrink-0" />
                        ) : (
                          <Circle className="h-3.5 w-3.5 shrink-0" />
                        )}
                        <span className="truncate">{lesson.title}</span>
                        {!open && <Lock className="h-3 w-3 shrink-0 ml-auto" />}
                      </Link>
                    );
                  })}
                </CollapsibleContent>
              </Collapsible>
            );
          })}
        </div>
      </ScrollArea>
    </aside>
  );
}
