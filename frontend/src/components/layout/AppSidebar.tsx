"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@clerk/nextjs";
import {
  PenSquare,
  Code2,
  ShieldCheck,
  MessageSquareText,
  ChevronDown,
  Compass,
  CalendarDays,
  Sparkles,
  GraduationCap,
  Mail,
  Quote,
  FolderKanban,
  UserCheck,
  School,
  Menu,
  X,
  type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { adminApi } from "@/lib/api";
import { studyAbroadFeaturesApi, type StudyAbroadPillar } from "@/lib/study-abroad-features";
import { BrandLogo } from "@/components/brand/BrandMark";
import { UserStatusBar } from "./UserStatusBar";
import { LanguageToggle } from "./LanguageToggle";
import { PillarSwitcher } from "./PillarSwitcher";
import { editablePillars } from "@/lib/pillars";
import { useI18n } from "@/lib/i18n";

type NavItem = {
  href: string;
  labelKey: string;
  icon: LucideIcon;
  // Extra path prefixes that should highlight this item (merged or legacy routes).
  match?: string[];
  // Study-abroad items show only while their pillar is enabled for the caller.
  pillar?: StudyAbroadPillar;
  mentorOnly?: boolean;
};

type NavGroup = {
  id: string;
  labelKey: string;
  items: NavItem[];
  collapsible?: boolean;
};

// Interview practice sits under the study-abroad pillars, which show while their flag is on.
const NAV_GROUPS: NavGroup[] = [
  {
    id: "interviews",
    labelKey: "pillar.stage.ace_interviews",
    items: [{ href: "/practice", labelKey: "nav.practice", icon: Code2 }],
  },
];

const STUDY_ABROAD_GROUP: NavGroup = {
  id: "study_abroad",
  labelKey: "group.studyAbroad",
  items: [
    { href: "/journey", labelKey: "nav.journey", icon: Compass, pillar: "journey" },
    { href: "/scholarships", labelKey: "nav.scholarships", icon: CalendarDays, pillar: "journey" },
    { href: "/learn/ai-work", labelKey: "nav.aiWork", icon: Sparkles, pillar: "ai_work" },
    {
      href: "/research/advisors",
      labelKey: "nav.researchAdvisors",
      icon: GraduationCap,
      pillar: "research",
    },
    { href: "/research/outreach", labelKey: "nav.researchOutreach", icon: Mail, pillar: "research" },
    { href: "/research/citations", labelKey: "nav.researchCitations", icon: Quote, pillar: "research" },
    { href: "/apply", labelKey: "nav.studyApply", icon: FolderKanban, pillar: "applications" },
    {
      href: "/mentor/reviews",
      labelKey: "nav.mentorReviews",
      icon: UserCheck,
      pillar: "applications",
      mentorOnly: true,
    },
    { href: "/admissions", labelKey: "nav.admissions", icon: School, pillar: "undergrad" },
  ],
};

function studyAbroadGroup(
  pillars: Partial<Record<StudyAbroadPillar, boolean>> | undefined,
  isMentor: boolean,
): NavGroup | null {
  const items = STUDY_ABROAD_GROUP.items.filter(
    (item) => item.pillar && pillars?.[item.pillar] && (!item.mentorOnly || isMentor),
  );
  return items.length ? { ...STUDY_ABROAD_GROUP, items } : null;
}

function isActive(pathname: string, item: NavItem): boolean {
  if (item.href === "/dashboard") return pathname === "/dashboard";
  return [item.href, ...(item.match ?? [])].some((p) => pathname.startsWith(p));
}

function NavLink({
  item,
  pathname,
  t,
  onNavigate,
}: {
  item: NavItem;
  pathname: string;
  t: (key: string) => string;
  onNavigate?: () => void;
}) {
  const Icon = item.icon;
  const active = isActive(pathname, item);
  return (
    <Link href={item.href} onClick={onNavigate} aria-current={active ? "page" : undefined}>
      <div
        className={cn(
          "flex items-center gap-3 rounded-lg px-3 py-2 text-[13px] font-light transition-all duration-200",
          active
            ? "bg-primary/8 text-foreground font-medium"
            : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
        )}
      >
        <Icon className="h-4 w-4 shrink-0 opacity-70" />
        {t(item.labelKey)}
      </div>
    </Link>
  );
}

function NavSection({
  group,
  pathname,
  t,
  onNavigate,
}: {
  group: NavGroup;
  pathname: string;
  t: (key: string) => string;
  onNavigate?: () => void;
}) {
  const containsActive = group.items.some((item) => isActive(pathname, item));
  const [open, setOpen] = useState(!group.collapsible || containsActive);
  const expanded = open || containsActive;
  const labelClass =
    "px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground";

  return (
    <div className="space-y-0.5">
      {group.collapsible ? (
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={expanded}
          aria-controls={`nav-group-${group.id}`}
          className={cn(labelClass, "flex w-full items-center justify-between hover:text-foreground")}
        >
          {t(group.labelKey)}
          <ChevronDown
            className={cn("h-3 w-3 transition-transform", expanded ? "rotate-0" : "-rotate-90")}
          />
        </button>
      ) : (
        // full muted-foreground, not /60: at 10px the reduced opacity falls to 2.6:1 contrast
        <p className={labelClass}>{t(group.labelKey)}</p>
      )}
      {expanded && (
        <div id={`nav-group-${group.id}`} className="space-y-0.5">
          {group.items.map((item) => (
            <NavLink key={item.href} item={item} pathname={pathname} t={t} onNavigate={onNavigate} />
          ))}
        </div>
      )}
    </div>
  );
}

function SidebarBody({
  pathname,
  t,
  isAdmin,
  isExpert,
  extraGroups,
  onNavigate,
}: {
  pathname: string;
  t: (key: string) => string;
  isAdmin: boolean;
  isExpert: boolean;
  extraGroups: NavGroup[];
  onNavigate?: () => void;
}) {
  return (
    <>
      {/* Logo */}
      <div className="flex h-14 items-center justify-between gap-2 border-b border-border/30 px-4">
        <Link href="/" aria-label={t("shell.homeAria")} onClick={onNavigate} className="min-w-0">
          <BrandLogo size={24} className="min-w-0 gap-2" />
        </Link>
        <LanguageToggle compact />
      </div>

      {/* Navigation */}
      <nav className="flex-1 px-3 py-4 space-y-4 overflow-y-auto">
        <PillarSwitcher pathname={pathname} t={t} onNavigate={onNavigate} />

        {[...extraGroups, ...NAV_GROUPS].map((group) => (
          <NavSection
            key={group.id}
            group={group}
            pathname={pathname}
            t={t}
            onNavigate={onNavigate}
          />
        ))}

        {isExpert && (
          <NavLink
            item={{ href: "/expert/pillars", labelKey: "nav.expert", icon: PenSquare }}
            pathname={pathname}
            t={t}
            onNavigate={onNavigate}
          />
        )}

        {/* Admin-only */}
        {isAdmin && (
          <div className="space-y-0.5">
            <Link href="/admin" onClick={onNavigate}>
              <div
                className={cn(
                  "flex items-center gap-3 rounded-lg px-3 py-2 text-[13px] font-light transition-all duration-200",
                  pathname.startsWith("/admin")
                    ? "bg-primary/8 text-foreground font-medium"
                    : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                )}
              >
                <ShieldCheck className="h-4 w-4 shrink-0 opacity-70" />
                {t("nav.admin")}
              </div>
            </Link>
          </div>
        )}
      </nav>

      <div className="border-t border-border/30 px-3 py-2">
        <Link
          href={`/feedback?page=${encodeURIComponent(pathname)}`}
          onClick={onNavigate}
          className="flex items-center gap-3 rounded-md px-3 py-1.5 text-[12px] text-muted-foreground transition-colors hover:bg-muted/60 hover:text-foreground"
        >
          <MessageSquareText className="h-4 w-4 shrink-0 opacity-70" />
          {t("nav.feedback")}
        </Link>
      </div>

      {/* Compact user footer */}
      <UserStatusBar />
    </>
  );
}

export function AppSidebar() {
  const pathname = usePathname();
  const { t } = useI18n();
  const { isSignedIn } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const { data: adminMe } = useQuery({
    queryKey: ["admin-me"],
    queryFn: adminApi.me,
    staleTime: 5 * 60_000,
    retry: false,
    enabled: !!isSignedIn || process.env.NODE_ENV === "development",
  });
  const isAdmin = !!adminMe?.is_admin;
  const isExpert = editablePillars(adminMe?.roles ?? []).length > 0;
  const { data: studyAbroad } = useQuery({
    queryKey: ["journey-features"],
    queryFn: studyAbroadFeaturesApi.get,
    staleTime: 5 * 60_000,
    retry: false,
    enabled: !!isSignedIn || process.env.NODE_ENV === "development",
  });
  const isMentor = isAdmin || (adminMe?.roles ?? []).some((r) => r.role === "pathwise_mentor");
  const studyAbroadNav = studyAbroadGroup(studyAbroad?.pillars, isMentor);
  const extraGroups = studyAbroadNav ? [studyAbroadNav] : [];

  // Lock body scroll while the mobile drawer is open.
  useEffect(() => {
    if (typeof document === "undefined") return;
    document.body.style.overflow = mobileOpen ? "hidden" : "";
    return () => {
      document.body.style.overflow = "";
    };
  }, [mobileOpen]);

  return (
    <>
      {/* Desktop rail */}
      <aside className="hidden md:flex h-full w-60 shrink-0 flex-col border-r border-border/40 bg-wash/80 backdrop-blur-sm">
        <SidebarBody
          pathname={pathname}
          t={t}
          isAdmin={isAdmin}
          isExpert={isExpert}
          extraGroups={extraGroups}
        />
      </aside>

      {/* Mobile hamburger trigger */}
      <button
        type="button"
        aria-label={t("nav.openMenu")}
        onClick={() => setMobileOpen(true)}
        className="md:hidden fixed left-4 bottom-4 z-40 flex h-12 w-12 items-center justify-center rounded-full border border-border/40 bg-primary text-primary-foreground shadow-lg shadow-primary/25"
      >
        <Menu className="h-5 w-5" />
      </button>

      {/* Mobile drawer + overlay */}
      {mobileOpen && (
        <div className="md:hidden fixed inset-0 z-50">
          <div
            className="absolute inset-0 bg-black/40 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="absolute left-0 top-0 flex h-full w-[80vw] max-w-[280px] flex-col border-r border-border/40 bg-wash shadow-xl">
            <button
              type="button"
              aria-label={t("nav.closeMenu")}
              onClick={() => setMobileOpen(false)}
              className="absolute right-3 top-3.5 z-10 flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground hover:bg-muted/60 hover:text-foreground"
            >
              <X className="h-4 w-4" />
            </button>
            <SidebarBody
              pathname={pathname}
              t={t}
              isAdmin={isAdmin}
              isExpert={isExpert}
              extraGroups={extraGroups}
              onNavigate={() => setMobileOpen(false)}
            />
          </aside>
        </div>
      )}
    </>
  );
}
