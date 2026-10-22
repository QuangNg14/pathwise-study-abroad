"use client";

import {
  Info,
  AlertTriangle,
  AlertCircle,
  Lightbulb,
  CheckCircle2,
  HelpCircle,
  FileText,
  Zap,
  Terminal
} from "lucide-react";
import { cn } from "@/lib/utils";

// Translucent tints read correctly on both the light and dark palettes.
const CALLOUT_TYPES = {
  info: { icon: Info, color: "border-sky-500/30 bg-sky-500/[0.06]", accent: "text-sky-600" },
  note: { icon: FileText, color: "border-border bg-muted/50", accent: "text-muted-foreground" },
  warning: { icon: AlertTriangle, color: "border-amber-500/40 bg-amber-500/[0.07]", accent: "text-amber-600" },
  error: { icon: AlertCircle, color: "border-rose-500/30 bg-rose-500/[0.06]", accent: "text-rose-600" },
  success: { icon: CheckCircle2, color: "border-emerald-500/30 bg-emerald-500/[0.06]", accent: "text-emerald-600" },
  tip: { icon: Lightbulb, color: "border-primary/30 bg-primary/[0.06]", accent: "text-primary" },
  question: { icon: HelpCircle, color: "border-violet-500/30 bg-violet-500/[0.06]", accent: "text-violet-600" },
  important: { icon: Zap, color: "border-orange-500/30 bg-orange-500/[0.06]", accent: "text-orange-600" },
  example: { icon: Terminal, color: "border-border bg-muted/50", accent: "text-foreground" },
};

interface CalloutProps {
  type: string;
  title?: string;
  children: React.ReactNode;
}

export function Callout({ type, title, children }: CalloutProps) {
  const normalizedType = type.toLowerCase();
  const config = CALLOUT_TYPES[normalizedType as keyof typeof CALLOUT_TYPES] || CALLOUT_TYPES.note;
  const Icon = config.icon;

  return (
    <div className={cn("my-6 flex gap-3 rounded-md border border-l-4 px-4 py-3", config.color)}>
      <Icon className={cn("mt-1 h-4 w-4 shrink-0", config.accent)} aria-hidden />
      <div className="min-w-0 flex-1 text-[15px] leading-7 text-foreground">
        {title && <div className={cn("mb-1 text-sm font-semibold", config.accent)}>{title}</div>}
        <div className="[&>p]:my-2 [&>p:first-child]:mt-0 [&>p:last-child]:mb-0">{children}</div>
      </div>
    </div>
  );
}
