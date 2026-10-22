"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Compass } from "lucide-react";
import { usePreferredPillar } from "@/hooks/usePreferredPillar";
import { PILLAR_SLUGS, isPillarSlug } from "@/lib/pillars";
import { cn } from "@/lib/utils";

/** Sidebar pillar picker: remembers the choice and links to that pillar's playbook. */
export function PillarSwitcher({
  pathname,
  t,
  onNavigate,
}: {
  pathname: string;
  t: (key: string) => string;
  onNavigate?: () => void;
}) {
  const router = useRouter();
  const { pillar, setPillar } = usePreferredPillar();
  const href = pillar ? `/pillars/${pillar}` : "/pillars";
  const active = pathname.startsWith("/pillars");

  return (
    <div className="space-y-1 rounded-lg border border-border/40 bg-card/60 p-2">
      <label htmlFor="pillar-switcher" className="px-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
        {t("nav.pillarSwitcher")}
      </label>
      <select
        id="pillar-switcher"
        value={pillar ?? ""}
        onChange={(e) => {
          const slug = e.target.value;
          if (!isPillarSlug(slug)) return;
          setPillar(slug);
          onNavigate?.();
          router.push(`/pillars/${slug}`);
        }}
        className="h-8 w-full rounded-md border border-input bg-transparent px-2 text-[13px] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
      >
        {!pillar && <option value="">{t("nav.choosePillar")}</option>}
        {PILLAR_SLUGS.map((slug) => (
          <option key={slug} value={slug}>
            {t(`pillar.name.${slug}`)}
          </option>
        ))}
      </select>
      <Link
        href={href}
        onClick={onNavigate}
        aria-current={active ? "page" : undefined}
        className={cn(
          "flex items-center gap-2 rounded-md px-2 py-1.5 text-[13px] transition-colors",
          active ? "bg-primary/8 font-medium text-foreground" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
        )}
      >
        <Compass className="h-4 w-4 shrink-0 opacity-70" />
        {t("nav.myPlaybook")}
      </Link>
    </div>
  );
}
