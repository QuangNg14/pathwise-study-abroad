"use client";

import { useState, useEffect } from "react";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

interface TocHeading {
  id: string;
  text: string;
  level: number;
}

interface LessonToCProps {
  content: string;
  className?: string;
}

const SCROLL_ROOT_ID = "lesson-content";

/** Right-rail reading progress and "On this page" links, read from the rendered headings so ids always match. */
export function LessonToC({ content, className }: LessonToCProps) {
  const { t } = useI18n();
  const [headings, setHeadings] = useState<TocHeading[]>([]);
  const [activeId, setActiveId] = useState<string>("");
  const [scrollPct, setScrollPct] = useState(0);

  useEffect(() => {
    const root = document.getElementById(SCROLL_ROOT_ID);
    if (!root) return;
    const selector = "article h2[id], article h3[id]";
    setHeadings( // eslint-disable-line react-hooks/set-state-in-effect
      Array.from(root.querySelectorAll<HTMLElement>(selector)).map((el) => ({
        id: el.id,
        text: (el.querySelector("[data-heading-text]")?.textContent ?? el.textContent ?? "").trim(),
        level: Number(el.tagName.slice(1)),
      })),
    );

    const handleScroll = () => {
      const max = root.scrollHeight - root.clientHeight;
      setScrollPct(max > 0 ? Math.min(100, Math.round((root.scrollTop / max) * 100)) : 0);

      const top = root.getBoundingClientRect().top;
      const elements = root.querySelectorAll<HTMLElement>(selector);
      let current = elements[0]?.id ?? "";
      for (const el of elements) {
        if (el.getBoundingClientRect().top - top <= 96) current = el.id;
      }
      setActiveId(current);
    };

    root.addEventListener("scroll", handleScroll, { passive: true });
    handleScroll();
    return () => root.removeEventListener("scroll", handleScroll);
  }, [content]);

  return (
    <aside className={cn("w-64 shrink-0 flex-col border-l bg-background", className)}>
      <div className="border-b px-5 py-4">
        <div className="mb-2 flex items-center justify-between text-xs">
          <span className="font-medium text-muted-foreground">{t("learn.readingProgress")}</span>
          <span className="tabular-nums font-medium text-foreground">{scrollPct}%</span>
        </div>
        <div className="h-1 w-full overflow-hidden rounded-sm bg-muted">
          <div
            className="h-full bg-primary transition-[width] duration-150 ease-out"
            style={{ width: `${scrollPct}%` }}
          />
        </div>
      </div>

      {headings.length > 0 && (
        <nav aria-label={t("learn.onThisPage")} className="flex-1 overflow-y-auto px-5 py-4">
          <p className="mb-3 text-xs font-semibold text-foreground">{t("learn.onThisPage")}</p>
          <ul className="space-y-0.5 border-l">
            {headings.map((h) => (
              <li key={h.id}>
                <a
                  href={`#${h.id}`}
                  aria-current={activeId === h.id ? "location" : undefined}
                  onClick={(e) => {
                    e.preventDefault();
                    document.getElementById(h.id)?.scrollIntoView({ behavior: "smooth", block: "start" });
                    history.replaceState(null, "", `#${h.id}`);
                  }}
                  className={cn(
                    "-ml-px block border-l py-1 text-[13px] leading-snug transition-colors",
                    h.level <= 2 ? "pl-3" : "pl-6",
                    activeId === h.id
                      ? "border-primary font-medium text-primary"
                      : "border-transparent text-muted-foreground hover:border-muted-foreground/40 hover:text-foreground",
                  )}
                >
                  {h.text}
                </a>
              </li>
            ))}
          </ul>
        </nav>
      )}
    </aside>
  );
}
