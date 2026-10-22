"use client";

import { useState } from "react";
import Link from "next/link";
import { useAuth } from "@clerk/nextjs";
import { BadgeCheck, ChevronDown, ExternalLink, Lock, ShieldQuestion } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Markdown } from "@/components/ui/markdown";
import { BETA_MODE } from "@/lib/beta";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import type { PillarEntry, PillarLink } from "@/types/pillar";

export function VerificationBadge({ verified }: { verified: boolean }) {
  const { t } = useI18n();
  return verified ? (
    <Badge variant="secondary" className="gap-1 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400">
      <BadgeCheck className="h-3 w-3" />
      {t("pillar.verified")}
    </Badge>
  ) : (
    <Badge variant="outline" className="gap-1 font-medium text-muted-foreground" title={t("pillar.unverifiedHint")}>
      <ShieldQuestion className="h-3 w-3" />
      {t("pillar.unverified")}
    </Badge>
  );
}

function LinkChip({ link }: { link: PillarLink }) {
  const external = /^https?:\/\//.test(link.ref);
  const label = link.label || link.ref;
  const className =
    "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs text-muted-foreground hover:bg-muted hover:text-foreground";
  return external ? (
    <a href={link.ref} target="_blank" rel="noopener noreferrer nofollow" className={className}>
      {label}
      <ExternalLink className="h-3 w-3" />
    </a>
  ) : (
    <Link href={link.ref.startsWith("/") ? link.ref : `/${link.ref}`} className={className}>
      {label}
    </Link>
  );
}

function LockedNotice({ entry }: { entry: PillarEntry }) {
  const { t } = useI18n();
  const { isSignedIn } = useAuth();
  const level = entry.required_level ?? entry.min_level;
  const paid = level === "pro" || level === "max";
  const cta = !isSignedIn
    ? { href: "/sign-in", label: t("pillar.signIn") }
    : paid && !BETA_MODE
      ? { href: "/pricing", label: t("pillar.upgrade") }
      : { href: "/explore", label: t("pillar.contribute") };
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-md border border-dashed bg-muted/30 px-3 py-2 text-xs text-muted-foreground">
      <Lock className="h-3.5 w-3.5" />
      <span>
        {isSignedIn
          ? t("pillar.lockedLevel", { level: t(`pillar.level.${level}`) })
          : t("pillar.lockedSignIn")}
      </span>
      <Link href={cta.href} className="font-medium text-primary hover:underline">
        {cta.label}
      </Link>
    </div>
  );
}

export function PillarEntryCard({ entry }: { entry: PillarEntry }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const body = entry.locked ? null : entry.body_md;

  return (
    <Card className="space-y-2 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <VerificationBadge verified={entry.verified} />
        {entry.min_level !== "free" && (
          <Badge variant="outline" className="text-[10px] uppercase tracking-wide">
            {t(`pillar.level.${entry.min_level}`)}
          </Badge>
        )}
      </div>
      <h3 className="text-sm font-semibold leading-snug">{entry.title}</h3>
      {entry.summary && <p className="text-xs leading-relaxed text-muted-foreground">{entry.summary}</p>}

      {entry.locked && <LockedNotice entry={entry} />}
      {body && (
        <>
          <button
            type="button"
            onClick={() => setOpen((v) => !v)}
            aria-expanded={open}
            className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
          >
            {open ? t("pillar.showLess") : t("pillar.read")}
            <ChevronDown className={cn("h-3 w-3 transition-transform", open && "rotate-180")} />
          </button>
          {open && (
            <div className="space-y-3 border-t pt-3">
              <Markdown>{body}</Markdown>
              {entry.links.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                    {t("pillar.related")}
                  </span>
                  {entry.links.map((link) => (
                    <LinkChip key={`${link.kind}:${link.ref}`} link={link} />
                  ))}
                </div>
              )}
              {!entry.verified && (
                <p className="text-[11px] italic text-muted-foreground">{t("pillar.unverifiedHint")}</p>
              )}
            </div>
          )}
        </>
      )}
    </Card>
  );
}
