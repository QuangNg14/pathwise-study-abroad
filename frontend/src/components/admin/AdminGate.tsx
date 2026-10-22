"use client";

import Link from "next/link";
import { Loader2, Lock } from "lucide-react";
import { BackToDashboard } from "@/components/layout/BackToDashboard";
import { AdminNav, canAccess, useAdminMe, type AdminSection } from "@/components/admin/AdminNav";

const OTHER_SECTIONS: { id: AdminSection; href: string; label: string }[] = [
  { id: "contributions", href: "/admin", label: "Contribution review" },
  { id: "users", href: "/admin/users", label: "Users & roles" },
];

export function AdminDenied({ message }: { message: string }) {
  const me = useAdminMe();
  const elsewhere = OTHER_SECTIONS.filter((s) => canAccess(me.data, s.id));
  return (
    <div className="container mx-auto max-w-md px-6 py-24 text-center">
      <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-muted">
        <Lock className="h-6 w-6 text-muted-foreground" />
      </div>
      <h1 className="text-xl font-bold">Restricted</h1>
      <p className="mt-1 text-sm text-muted-foreground">{message}</p>
      {elsewhere.length > 0 && (
        <div className="mt-4 flex flex-wrap justify-center gap-3 text-sm">
          {elsewhere.map((s) => (
            <Link key={s.id} href={s.href} className="text-primary hover:underline">
              {s.label}
            </Link>
          ))}
        </div>
      )}
      <BackToDashboard className="mt-5 text-primary hover:text-primary" />
    </div>
  );
}

/** Loading and access states for an admin section; the API enforces the same roles. */
export function AdminGate({
  section,
  deniedMessage,
  children,
}: {
  section: AdminSection;
  deniedMessage: string;
  children: React.ReactNode;
}) {
  const me = useAdminMe();
  if (me.isLoading) {
    return (
      <div className="container mx-auto flex max-w-5xl items-center gap-2 px-6 py-16 text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" /> Checking access...
      </div>
    );
  }
  if (!canAccess(me.data, section)) return <AdminDenied message={deniedMessage} />;
  return (
    <div className="container mx-auto max-w-5xl px-6 py-10">
      <BackToDashboard className="mb-4" />
      <AdminNav />
      {children}
    </div>
  );
}
