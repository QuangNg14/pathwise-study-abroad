import type { TranslateKey, TranslateVars } from "@/lib/i18n-dict";

type Translate = (key: TranslateKey, vars?: TranslateVars) => string;

// The API composes member pseudonyms and the team badge in English (app/services/discussions.py).
export function badgeLabel(badge: string, t: Translate): string {
  return badge === "Pathwise Prep Team" ? t("community.discussion.teamBadge") : badge;
}

export function memberName(name: string, t: Translate): string {
  if (name === "Deleted member") return t("community.discussion.deletedMember");
  const id = /^Member (\w+)$/.exec(name)?.[1];
  return id ? t("community.discussion.member", { id }) : name;
}
