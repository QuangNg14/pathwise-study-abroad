"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { adminApi } from "@/lib/api";
import { cn } from "@/lib/utils";

export type AdminSection = "contributions" | "reports" | "solutions" | "feedback" | "users" | "bans";

type AdminMe = Awaited<ReturnType<typeof adminApi.me>>;

const SECTIONS: { id: AdminSection; href: string; label: string }[] = [
  { id: "contributions", href: "/admin", label: "Contributions" },
  { id: "feedback", href: "/admin/feedback", label: "Feedback" },
  { id: "users", href: "/admin/users", label: "Users & roles" },
  { id: "bans", href: "/admin/bans", label: "Bans" },
];

/** Mirrors the server-side role checks so the UI only offers sections the API will serve. */
export function canAccess(me: AdminMe | undefined, section: AdminSection): boolean {
  if (!me) return false;
  if (me.is_admin) return true;
  const roles = new Set(me.roles.map((r) => r.role));
  switch (section) {
    case "contributions":
    case "reports":
    case "feedback":
      return me.can_review_contributions;
    case "solutions":
      return me.can_review_contributions || roles.has("pillar_expert");
    default:
      return false;
  }
}

export function useAdminMe() {
  return useQuery({ queryKey: ["admin-me"], queryFn: adminApi.me });
}

export function AdminNav({ className }: { className?: string }) {
  const pathname = usePathname();
  const me = useAdminMe();
  const visible = SECTIONS.filter((s) => canAccess(me.data, s.id));
  if (visible.length < 2) return null;

  return (
    <nav aria-label="Admin sections" className={cn("mb-6 flex flex-wrap gap-1 border-b pb-2", className)}>
      {visible.map((s) => {
        const active = s.href === "/admin" ? pathname === "/admin" : pathname?.startsWith(s.href);
        return (
          <Link
            key={s.id}
            href={s.href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
              active ? "bg-primary/10 text-primary" : "text-muted-foreground hover:bg-muted hover:text-foreground"
            )}
          >
            {s.label}
          </Link>
        );
      })}
    </nav>
  );
}
