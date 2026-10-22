"use client";

import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, ChevronLeft, ChevronRight, Loader2, Lock, Plus, Search, UserCog, UserPlus, X } from "lucide-react";
import {
  adminApi,
  type AdminRole,
  type AdminUser,
  type AdminUserFilters,
  type AdminUserPage,
  type AdminUserPatch,
  type RoleGrant,
  type UserTierValue,
} from "@/lib/api";
import { pillarsApi } from "@/lib/pillars-api";
import { useI18n, type DictKey } from "@/lib/i18n";
import { AdminGate } from "@/components/admin/AdminGate";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

type Translate = ReturnType<typeof useI18n>["t"];
type Notify = (kind: "success" | "error", message: string) => void;

const USERS_KEY = ["admin-users"] as const;
const PAGE_SIZE = 25;
const TIERS: UserTierValue[] = ["free", "pathwise", "pro", "team", "max"];

const ROLES: { value: AdminRole; label: DictKey; desc: DictKey; scoped?: boolean }[] = [
  { value: "admin", label: "admin.role.admin", desc: "admin.role.admin.desc" },
  { value: "content_moderator", label: "admin.role.content_moderator", desc: "admin.role.content_moderator.desc" },
  { value: "data_moderator", label: "admin.role.data_moderator", desc: "admin.role.data_moderator.desc" },
  { value: "pillar_expert", label: "admin.role.pillar_expert", desc: "admin.role.pillar_expert.desc", scoped: true },
  { value: "pathwise_team", label: "admin.role.pathwise_team", desc: "admin.role.pathwise_team.desc" },
  { value: "pathwise_mentor", label: "admin.role.pathwise_mentor", desc: "admin.role.pathwise_mentor.desc" },
];

function roleLabel(t: Translate, role: string): string {
  const def = ROLES.find((r) => r.value === role);
  return def ? t(def.label) : role;
}

function grantLabel(t: Translate, g: Pick<RoleGrant, "role" | "scope">): string {
  return g.scope ? `${roleLabel(t, g.role)} (${g.scope})` : roleLabel(t, g.role);
}

function errorDetail(error: unknown, fallback: string): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const msgs = detail.map((d) => (d as { msg?: unknown })?.msg).filter((m): m is string => typeof m === "string");
    if (msgs.length) return msgs.join("; ");
  }
  return fallback;
}

export function AdminUsers() {
  const { t } = useI18n();
  return (
    <AdminGate section="users" deniedMessage={t("admin.users.denied")}>
      <UsersAdmin />
    </AdminGate>
  );
}

interface Toast {
  id: number;
  kind: "success" | "error";
  message: string;
}

let toastSeq = 0;

function UsersAdmin() {
  const { t } = useI18n();
  const [toasts, setToasts] = useState<Toast[]>([]);
  const dismiss = (id: number) => setToasts((all) => all.filter((x) => x.id !== id));
  const notify: Notify = (kind, message) => {
    const id = ++toastSeq;
    setToasts((all) => [...all.slice(-3), { id, kind, message }]);
    window.setTimeout(() => dismiss(id), kind === "error" ? 8000 : 4000);
  };

  const [term, setTerm] = useState("");
  const [filters, setFilters] = useState<AdminUserFilters>({ q: "", role: "", tier: "" });
  const [page, setPage] = useState(0);
  const applyFilters = (next: AdminUserFilters) => {
    setFilters(next);
    setPage(0);
  };

  const query = { ...filters, limit: PAGE_SIZE, offset: page * PAGE_SIZE };
  const users = useQuery({
    queryKey: [...USERS_KEY, query],
    queryFn: () => adminApi.listUsers(query),
    placeholderData: keepPreviousData,
  });

  return (
    <>
      <div className="mb-6">
        <div className="mb-1 flex items-center gap-2">
          <UserCog className="h-5 w-5 text-primary" />
          <h1 className="text-2xl font-bold tracking-tight">{t("admin.users.title")}</h1>
        </div>
        <p className="max-w-2xl text-sm text-muted-foreground">{t("admin.users.subtitle")}</p>
      </div>

      <div className="mb-6 grid gap-4 lg:grid-cols-2">
        <AddByEmail
          onFound={(email) => {
            setTerm(email);
            applyFilters({ q: email, role: "", tier: "" });
          }}
        />
        <RoleReference />
      </div>

      <form
        className="mb-4 flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          applyFilters({ ...filters, q: term.trim() });
        }}
      >
        <label htmlFor="user-search" className="sr-only">
          {t("admin.users.searchLabel")}
        </label>
        <Input
          id="user-search"
          className="h-9 w-64"
          placeholder={t("admin.users.searchPlaceholder")}
          value={term}
          onChange={(e) => setTerm(e.target.value)}
        />
        <Button type="submit" size="sm" className="gap-1.5">
          <Search className="h-4 w-4" /> {t("admin.users.search")}
        </Button>
        <select
          aria-label={t("admin.users.roleFilter")}
          value={filters.role}
          onChange={(e) => applyFilters({ ...filters, role: e.target.value as AdminRole | "" })}
          className="h-9 rounded-md border bg-background px-2 text-sm"
        >
          <option value="">{t("admin.users.allRoles")}</option>
          {ROLES.map((r) => (
            <option key={r.value} value={r.value}>
              {t(r.label)}
            </option>
          ))}
        </select>
        <select
          aria-label={t("admin.users.tierFilter")}
          value={filters.tier}
          onChange={(e) => applyFilters({ ...filters, tier: e.target.value as UserTierValue | "" })}
          className="h-9 rounded-md border bg-background px-2 text-sm"
        >
          <option value="">{t("admin.users.allTiers")}</option>
          {TIERS.map((tier) => (
            <option key={tier} value={tier}>
              {tier}
            </option>
          ))}
        </select>
        <label className="flex h-9 items-center gap-1.5 text-sm">
          <input
            type="checkbox"
            checked={!!filters.talent_pool}
            onChange={(e) => applyFilters({ ...filters, talent_pool: e.target.checked })}
          />
          {t("admin.users.talentPool")}
        </label>
        {(filters.q || filters.role || filters.tier || filters.talent_pool) && (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            onClick={() => {
              setTerm("");
              applyFilters({ q: "", role: "", tier: "", talent_pool: false });
            }}
          >
            {t("admin.users.clear")}
          </Button>
        )}
      </form>

      {users.isPending ? (
        <div className="flex items-center gap-2 py-8 text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" /> {t("admin.users.loading")}
        </div>
      ) : users.isError ? (
        <Card className="p-8 text-center text-sm text-rose-600">{errorDetail(users.error, t("admin.users.failed"))}</Card>
      ) : users.data.items.length === 0 ? (
        <Card className="p-8 text-center text-sm text-muted-foreground">
          {t("admin.users.empty")}
          {page > 0 && (
            <div className="mt-3">
              <Button
                size="sm"
                variant="outline"
                disabled={users.isPlaceholderData}
                onClick={() => setPage(Math.max(0, Math.ceil(users.data.total / PAGE_SIZE) - 1))}
              >
                <ChevronLeft className="h-4 w-4" /> {t("admin.users.prev")}
              </Button>
            </div>
          )}
        </Card>
      ) : (
        <UsersTable
          page={users.data}
          fetching={users.isFetching}
          stale={users.isPlaceholderData}
          notify={notify}
          onPage={setPage}
          current={page}
        />
      )}

      <div aria-live="polite" className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-80 flex-col gap-2">
        {toasts.map((toast) => (
          <div
            key={toast.id}
            role={toast.kind === "error" ? "alert" : "status"}
            className={cn(
              "pointer-events-auto flex items-start gap-2 rounded-md border px-3 py-2 text-sm shadow-md",
              toast.kind === "error"
                ? "border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-900 dark:bg-rose-950 dark:text-rose-100"
                : "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950 dark:text-emerald-100"
            )}
          >
            <span className="flex-1">{toast.message}</span>
            <button
              type="button"
              aria-label={t("admin.users.dismiss")}
              className="rounded p-0.5 hover:bg-black/5"
              onClick={() => dismiss(toast.id)}
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
      </div>
    </>
  );
}

function UsersTable({
  page,
  fetching,
  stale,
  notify,
  onPage,
  current,
}: {
  page: AdminUserPage;
  fetching: boolean;
  stale: boolean;
  notify: Notify;
  onPage: (page: number) => void;
  current: number;
}) {
  const { t, locale } = useI18n();
  const [open, setOpen] = useState<string | null>(null);
  const from = page.offset + 1;
  const to = page.offset + page.items.length;

  return (
    <Card className={cn("overflow-hidden", fetching && "opacity-70")}>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="border-b bg-muted/40 text-left text-xs uppercase text-muted-foreground">
            <tr>
              <th className="px-3 py-2 font-semibold">{t("admin.users.colUser")}</th>
              <th className="px-3 py-2 font-semibold">{t("admin.users.colTier")}</th>
              <th className="px-3 py-2 text-right font-semibold">{t("admin.users.colCredits")}</th>
              <th className="px-3 py-2 font-semibold">{t("admin.users.colRoles")}</th>
              <th className="px-3 py-2 font-semibold">{t("admin.users.colJoined")}</th>
              <th className="px-3 py-2 text-right font-semibold">
                <span className="sr-only">{t("admin.users.colActions")}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {page.items.map((user) => (
              <UserRow
                key={user.id}
                user={user}
                open={open === user.id}
                onToggle={() => setOpen(open === user.id ? null : user.id)}
                notify={notify}
                locale={locale}
              />
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-between gap-2 border-t px-3 py-2 text-xs text-muted-foreground">
        <span>{t("admin.users.showing", { from, to, total: page.total })}</span>
        <div className="flex gap-1">
          <Button size="sm" variant="ghost" disabled={stale || current === 0} onClick={() => onPage(current - 1)}>
            <ChevronLeft className="h-4 w-4" /> {t("admin.users.prev")}
          </Button>
          <Button size="sm" variant="ghost" disabled={stale || to >= page.total} onClick={() => onPage(current + 1)}>
            {t("admin.users.next")} <ChevronRight className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </Card>
  );
}

function UserRow({
  user,
  open,
  onToggle,
  notify,
  locale,
}: {
  user: AdminUser;
  open: boolean;
  onToggle: () => void;
  notify: Notify;
  locale: string;
}) {
  const { t } = useI18n();
  const revoke = useUserMutation(user, notify, {
    mutationFn: (g: RoleGrant) => adminApi.revokeRole(user.id, g.role as AdminRole, g.scope),
    optimistic: (u, g) => ({
      ...u,
      roles: u.roles.filter((r) => !(r.source === "grant" && r.role === g.role && r.scope === g.scope)),
    }),
    success: (g) => t("admin.users.revoked", { role: grantLabel(t, g), email: user.email }),
  });

  return (
    <>
      <tr className="border-b align-top last:border-0">
        <td className="px-3 py-2">
          <p className="font-medium">{user.email}</p>
          <p className="text-xs text-muted-foreground">
            {user.name}
            {user.banned && (
              <span className="ml-1 rounded bg-rose-100 px-1.5 py-0.5 text-[11px] font-semibold text-rose-700 dark:bg-rose-950 dark:text-rose-200">
                {t("admin.users.banned")}
              </span>
            )}
          </p>
        </td>
        <td className="px-3 py-2">
          <p>{user.tier}</p>
          {user.tier_expires_at && (
            <p className="text-xs text-muted-foreground">
              {t("admin.users.until", { date: new Date(user.tier_expires_at).toLocaleDateString(locale) })}
            </p>
          )}
        </td>
        <td className="px-3 py-2 text-right tabular-nums">{user.credits_remaining.toLocaleString(locale)}</td>
        <td className="px-3 py-2">
          <div className="flex flex-wrap gap-1.5">
            {user.roles.length === 0 && <span className="text-xs text-muted-foreground">{t("admin.users.noRoles")}</span>}
            {user.roles.map((g) => (
              <RoleChip
                key={`${g.source}:${g.role}:${g.scope}`}
                grant={g}
                disabled={revoke.isPending}
                onRevoke={() => {
                  if (window.confirm(t("admin.users.confirmRevoke", { role: grantLabel(t, g), email: user.email }))) {
                    revoke.mutate(g);
                  }
                }}
              />
            ))}
          </div>
        </td>
        <td className="px-3 py-2 text-xs text-muted-foreground">
          {user.created_at ? new Date(user.created_at).toLocaleDateString(locale) : "-"}
        </td>
        <td className="px-3 py-2 text-right">
          <Button size="sm" variant="outline" aria-expanded={open} onClick={onToggle}>
            {open ? t("admin.users.close") : t("admin.users.manage")}
          </Button>
        </td>
      </tr>
      {open && (
        <tr className="border-b bg-muted/20">
          <td colSpan={6} className="px-3 py-4">
            <ManagePanel user={user} notify={notify} />
          </td>
        </tr>
      )}
    </>
  );
}

function RoleChip({ grant, disabled, onRevoke }: { grant: RoleGrant; disabled: boolean; onRevoke: () => void }) {
  const { t } = useI18n();
  const label = grantLabel(t, grant);
  if (grant.source !== "grant") {
    const note = grant.source === "env" ? t("admin.users.sourceEnv") : t("admin.users.sourceFlag");
    return (
      <span
        title={note}
        className="inline-flex items-center gap-1 rounded-full border border-dashed bg-muted/30 px-2 py-0.5 text-xs text-muted-foreground"
      >
        <Lock className="h-3 w-3" aria-hidden />
        {label}
        <span className="text-[10px] uppercase">{grant.source === "env" ? "env" : "is_admin"}</span>
        <span className="sr-only">{note}</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border bg-muted/40 px-2 py-0.5 text-xs">
      {label}
      <button
        type="button"
        aria-label={t("admin.users.revoke", { role: label })}
        className="rounded-full p-0.5 hover:bg-muted disabled:opacity-50"
        disabled={disabled}
        onClick={onRevoke}
      >
        <X className="h-3 w-3" />
      </button>
    </span>
  );
}

/** Mutation that patches the cached user optimistically, toasts the outcome and refetches. */
function useUserMutation<V>(
  user: AdminUser,
  notify: Notify,
  opts: {
    mutationFn: (vars: V) => Promise<unknown>;
    optimistic: (user: AdminUser, vars: V) => AdminUser;
    success: (vars: V) => string;
  }
) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const { mutationFn, optimistic, success } = opts;
  return useMutation({
    mutationFn,
    onMutate: async (vars: V) => {
      await qc.cancelQueries({ queryKey: USERS_KEY });
      const snapshot = qc.getQueriesData<AdminUserPage>({ queryKey: USERS_KEY });
      qc.setQueriesData<AdminUserPage>({ queryKey: USERS_KEY }, (page) =>
        page ? { ...page, items: page.items.map((u) => (u.id === user.id ? optimistic(u, vars) : u)) } : page
      );
      return { snapshot };
    },
    onError: (error, _vars, context) => {
      context?.snapshot.forEach(([key, data]) => qc.setQueryData(key, data));
      notify("error", errorDetail(error, t("admin.users.failed")));
    },
    onSuccess: (_data, vars) => notify("success", success(vars)),
    onSettled: () => qc.invalidateQueries({ queryKey: USERS_KEY }),
  });
}

function ManagePanel({ user, notify }: { user: AdminUser; notify: Notify }) {
  const { t } = useI18n();
  const pillars = useQuery({ queryKey: ["pillars"], queryFn: pillarsApi.list, staleTime: 10 * 60_000 });

  const [role, setRole] = useState<AdminRole>("content_moderator");
  const [scope, setScope] = useState("");
  const [tier, setTier] = useState<UserTierValue>(user.tier);
  const [expires, setExpires] = useState(user.tier_expires_at ? user.tier_expires_at.slice(0, 10) : "");
  const [creditMode, setCreditMode] = useState<"set" | "adjust">("adjust");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");

  const scoped = ROLES.find((r) => r.value === role)?.scoped ?? false;
  const envAdmin = user.roles.some((g) => g.source === "env");
  const saved = () => t("admin.users.saved", { email: user.email });

  const grant = useUserMutation(user, notify, {
    mutationFn: (g: { role: AdminRole; scope: string }) => adminApi.grantRole(user.id, g.role, g.scope),
    optimistic: (u, g) =>
      u.roles.some((r) => r.source === "grant" && r.role === g.role && r.scope === g.scope)
        ? u
        : { ...u, roles: [...u.roles, { ...g, source: "grant", granted_by: null, granted_at: null }] },
    success: (g) => t("admin.users.granted", { role: grantLabel(t, g), email: user.email }),
  });
  const update = useUserMutation(user, notify, {
    mutationFn: (patch: AdminUserPatch) => adminApi.updateUser(user.id, patch),
    optimistic: (u, patch) => {
      const next = { ...u };
      if (patch.tier) {
        next.tier = patch.tier;
        next.tier_expires_at = patch.tier === "free" ? null : (patch.tier_expires_at ?? null);
      }
      if (patch.credits !== undefined) next.credits_remaining = patch.credits;
      if (patch.credits_delta !== undefined) next.credits_remaining = u.credits_remaining + patch.credits_delta;
      if (patch.is_admin !== undefined) {
        next.is_admin = patch.is_admin;
        const others = u.roles.filter((r) => r.source !== "is_admin");
        next.roles = patch.is_admin
          ? [...others, { role: "admin", scope: "", source: "is_admin", granted_by: null, granted_at: null }]
          : others;
      }
      return next;
    },
    success: saved,
  });

  const parsedAmount = Number(amount);
  const amountValid =
    amount.trim() !== "" &&
    Number.isInteger(parsedAmount) &&
    (creditMode === "set" ? parsedAmount >= 0 : parsedAmount !== 0);

  return (
    <div className="grid gap-5 md:grid-cols-2">
      <section aria-label={t("admin.users.grantSection")}>
        <p className="mb-2 text-xs font-semibold uppercase text-muted-foreground">{t("admin.users.grantSection")}</p>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label={t("admin.users.roleToGrant")}
            value={role}
            onChange={(e) => setRole(e.target.value as AdminRole)}
            className="h-9 rounded-md border bg-background px-2 text-sm"
          >
            {ROLES.map((r) => (
              <option key={r.value} value={r.value}>
                {t(r.label)}
              </option>
            ))}
          </select>
          {scoped && (
            <select
              aria-label={t("admin.users.pillarScope")}
              value={scope}
              onChange={(e) => setScope(e.target.value)}
              className="h-9 rounded-md border bg-background px-2 text-sm"
            >
              <option value="">{t("admin.users.allPillars")}</option>
              {pillars.data?.pillars.map((p) => (
                <option key={p.slug} value={p.slug}>
                  {p.name}
                </option>
              ))}
            </select>
          )}
          <Button
            size="sm"
            variant="outline"
            className="gap-1.5"
            disabled={grant.isPending}
            onClick={() => {
              if (role === "admin" && !window.confirm(t("admin.users.confirmGrantAdmin", { email: user.email }))) return;
              grant.mutate({ role, scope: scoped ? scope : "" });
            }}
          >
            {grant.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
            {t("admin.users.grant")}
          </Button>
        </div>
      </section>

      <section aria-label={t("admin.users.tierSection")}>
        <p className="mb-2 text-xs font-semibold uppercase text-muted-foreground">{t("admin.users.tierSection")}</p>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label={t("admin.users.tierLabel")}
            value={tier}
            onChange={(e) => setTier(e.target.value as UserTierValue)}
            className="h-9 rounded-md border bg-background px-2 text-sm"
          >
            {TIERS.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
          {tier !== "free" && (
            <label className="flex items-center gap-1.5 text-sm text-muted-foreground">
              {t("admin.users.tierUntil")}
              <Input
                type="date"
                className="h-9 w-40"
                value={expires}
                min={new Date().toISOString().slice(0, 10)}
                onChange={(e) => setExpires(e.target.value)}
              />
            </label>
          )}
          <Button
            size="sm"
            variant="outline"
            disabled={update.isPending}
            onClick={() =>
              update.mutate({
                tier,
                tier_expires_at: tier !== "free" && expires ? new Date(`${expires}T23:59:59Z`).toISOString() : null,
              })
            }
          >
            {t("admin.users.saveTier")}
          </Button>
          {tier !== "free" && !expires && <span className="text-xs text-muted-foreground">{t("admin.users.noEndDate")}</span>}
        </div>
      </section>

      <section aria-label={t("admin.users.creditsSection")}>
        <p className="mb-2 text-xs font-semibold uppercase text-muted-foreground">{t("admin.users.creditsSection")}</p>
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (!amountValid) return;
            const patch: AdminUserPatch =
              creditMode === "set" ? { credits: parsedAmount } : { credits_delta: parsedAmount };
            if (note.trim()) patch.note = note.trim();
            update.mutate(patch, {
              onSuccess: () => {
                setAmount("");
                setNote("");
              },
            });
          }}
        >
          <select
            aria-label={t("admin.users.creditsMode")}
            value={creditMode}
            onChange={(e) => setCreditMode(e.target.value as "set" | "adjust")}
            className="h-9 rounded-md border bg-background px-2 text-sm"
          >
            <option value="adjust">{t("admin.users.creditsAdjust")}</option>
            <option value="set">{t("admin.users.creditsSet")}</option>
          </select>
          <Input
            type="number"
            step={1}
            min={creditMode === "set" ? 0 : undefined}
            aria-label={t("admin.users.creditsAmount")}
            placeholder={creditMode === "set" ? String(user.credits_remaining) : "+10"}
            className="h-9 w-24"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
          />
          <Input
            aria-label={t("admin.users.creditsNote")}
            placeholder={t("admin.users.creditsNote")}
            maxLength={200}
            className="h-9 w-48"
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          <Button type="submit" size="sm" variant="outline" disabled={!amountValid || update.isPending}>
            {t("admin.users.saveCredits")}
          </Button>
        </form>
      </section>

      <section aria-label={t("admin.users.adminSection")}>
        <p className="mb-2 text-xs font-semibold uppercase text-muted-foreground">{t("admin.users.adminSection")}</p>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>{user.is_admin ? t("admin.users.adminFlagOn") : t("admin.users.adminFlagOff")}</span>
          <Button
            size="sm"
            variant="outline"
            disabled={update.isPending}
            onClick={() => {
              const key = user.is_admin ? "admin.users.confirmFlagOff" : "admin.users.confirmFlagOn";
              if (window.confirm(t(key, { email: user.email }))) update.mutate({ is_admin: !user.is_admin });
            }}
          >
            {user.is_admin ? t("admin.users.turnOff") : t("admin.users.turnOn")}
          </Button>
        </div>
        <p className="mt-1 text-xs text-muted-foreground">{t("admin.users.adminFlagHint")}</p>
        {envAdmin && <p className="mt-1 text-xs text-amber-700 dark:text-amber-300">{t("admin.users.adminEnvNote")}</p>}
      </section>
    </div>
  );
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function AddByEmail({ onFound }: { onFound: (email: string) => void }) {
  const { t } = useI18n();
  const [email, setEmail] = useState("");
  const [result, setResult] = useState<{ kind: "found" | "missing" | "invalid" | "error"; text: string } | null>(null);

  const lookup = useMutation({
    mutationFn: (target: string) => adminApi.listUsers({ q: target, limit: 10 }),
    onSuccess: (page, target) => {
      const match = page.items.find((u) => u.email.toLowerCase() === target);
      if (match) {
        setResult({ kind: "found", text: t("admin.users.addFound", { email: match.email }) });
        onFound(match.email);
      } else {
        setResult({ kind: "missing", text: t("admin.users.addNotFound", { email: target }) });
      }
    },
    onError: (error) => setResult({ kind: "error", text: errorDetail(error, t("admin.users.failed")) }),
  });

  return (
    <Card className="p-4">
      <div className="mb-1 flex items-center gap-2">
        <UserPlus className="h-4 w-4 text-primary" />
        <h2 className="text-sm font-semibold">{t("admin.users.addTitle")}</h2>
      </div>
      <p className="mb-3 text-xs text-muted-foreground">{t("admin.users.addHint")}</p>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          const target = email.trim().toLowerCase();
          if (!EMAIL_RE.test(target)) {
            setResult({ kind: "invalid", text: t("admin.users.addInvalid") });
            return;
          }
          lookup.mutate(target);
        }}
      >
        <label htmlFor="add-by-email" className="sr-only">
          {t("admin.users.addLabel")}
        </label>
        <Input
          id="add-by-email"
          type="email"
          className="h-9"
          placeholder={t("admin.users.addPlaceholder")}
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        <Button type="submit" size="sm" disabled={lookup.isPending}>
          {lookup.isPending && <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />}
          {t("admin.users.addFind")}
        </Button>
      </form>
      {result && (
        <p
          role={result.kind === "found" ? "status" : "alert"}
          className={cn(
            "mt-2 text-xs",
            result.kind === "found"
              ? "text-emerald-700 dark:text-emerald-300"
              : result.kind === "missing"
                ? "text-amber-700 dark:text-amber-300"
                : "text-rose-600"
          )}
        >
          {result.text}
        </p>
      )}
    </Card>
  );
}

function RoleReference() {
  const { t } = useI18n();
  return (
    <Card className="p-4">
      <details>
        <summary className="flex cursor-pointer items-center gap-2 text-sm font-semibold">
          <BookOpen className="h-4 w-4 text-primary" /> {t("admin.ref.title")}
        </summary>
        <dl className="mt-3 space-y-2 text-xs">
          {ROLES.map((r) => (
            <div key={r.value}>
              <dt className="font-semibold">
                {t(r.label)} <code className="text-[11px] text-muted-foreground">{r.value}</code>
              </dt>
              <dd className="text-muted-foreground">{t(r.desc)}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 text-xs text-muted-foreground">{t("admin.ref.legacy")}</p>
      </details>
    </Card>
  );
}
