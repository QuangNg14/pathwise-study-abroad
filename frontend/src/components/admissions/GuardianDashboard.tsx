"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  admissionsKeys,
  errorKey,
  guardianApi,
  type GuardianLinkItem,
  type InviteResult,
} from "@/lib/admissions-api";
import { useI18n } from "@/lib/i18n";

function useDate() {
  const { locale } = useI18n();
  const fmt = new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { dateStyle: "medium" });
  return (iso: string) => fmt.format(new Date(iso));
}

export function GuardianDashboard() {
  return (
    <div className="space-y-8">
      <div className="grid gap-6 lg:grid-cols-2">
        <InviteCard />
        <AcceptCard />
      </div>
      <LinksList />
    </div>
  );
}

function InviteCard() {
  const { t } = useI18n();
  const formatDate = useDate();
  const queryClient = useQueryClient();
  const [confirmAdult, setConfirmAdult] = useState(false);
  const [viewDeadlines, setViewDeadlines] = useState(true);
  const [invite, setInvite] = useState<InviteResult | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const create = useMutation({
    mutationFn: () =>
      guardianApi.invite({
        confirm_adult: confirmAdult,
        permissions: { view_progress: true, view_deadlines: viewDeadlines },
      }),
    onSuccess: (result) => {
      setInvite(result);
      setCopied(false);
      setError(null);
      queryClient.invalidateQueries({ queryKey: admissionsKeys.links });
    },
    onError: (err) => setError(errorKey(err)),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };

  return (
    <Card className="p-5">
      <form onSubmit={submit} className="space-y-4" aria-labelledby="guardian-heading">
        <h2 id="guardian-heading" className="text-lg font-semibold">
          {t("admissions.parent.guardianHeading")}
        </h2>
        <p className="text-sm text-muted-foreground">{t("admissions.parent.guardianBody")}</p>
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-0.5 h-4 w-4"
            checked={confirmAdult}
            required
            onChange={(e) => setConfirmAdult(e.target.checked)}
          />
          {t("admissions.parent.confirmAdult")}
        </label>
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-0.5 h-4 w-4"
            checked={viewDeadlines}
            onChange={(e) => setViewDeadlines(e.target.checked)}
          />
          {t("admissions.parent.viewDeadlines")}
        </label>
        <Button type="submit" className="gap-1.5" disabled={!confirmAdult || create.isPending}>
          <KeyRound className="h-4 w-4" aria-hidden />
          {create.isPending ? t("admissions.parent.creating") : t("admissions.parent.create")}
        </Button>
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {t(error)}
          </p>
        )}
      </form>
      {invite && (
        <div className="mt-4 rounded-md border bg-muted/40 p-4" role="status">
          <p className="text-sm font-medium">{t("admissions.parent.codeLabel")}</p>
          <p className="mt-1 select-all font-mono text-2xl tracking-widest">{invite.code}</p>
          <p className="mt-1 text-xs text-muted-foreground">
            {t("admissions.parent.expires", { date: formatDate(invite.expires_at) })}
          </p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="mt-2 gap-1.5"
            onClick={() => {
              void navigator.clipboard?.writeText(invite.code).then(() => setCopied(true));
            }}
          >
            <Copy className="h-3.5 w-3.5" aria-hidden />
            {copied ? t("admissions.parent.copied") : t("admissions.parent.copy")}
          </Button>
        </div>
      )}
    </Card>
  );
}

function AcceptCard() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const accept = useMutation({
    mutationFn: guardianApi.accept,
    onSuccess: () => {
      setCode("");
      setError(null);
      queryClient.invalidateQueries({ queryKey: admissionsKeys.links });
      queryClient.invalidateQueries({ queryKey: admissionsKeys.status });
    },
    onError: (err) => setError(errorKey(err)),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (code.trim()) accept.mutate(code.trim());
  };

  return (
    <Card className="p-5">
      <form onSubmit={submit} className="space-y-4" aria-labelledby="student-heading">
        <h2 id="student-heading" className="text-lg font-semibold">
          {t("admissions.parent.studentHeading")}
        </h2>
        <p className="text-sm text-muted-foreground">{t("admissions.parent.studentBody")}</p>
        <div className="space-y-1.5">
          <label htmlFor="invite-code" className="text-sm font-medium">
            {t("admissions.parent.codeInput")}
          </label>
          <Input
            id="invite-code"
            value={code}
            autoComplete="one-time-code"
            autoCapitalize="characters"
            spellCheck={false}
            maxLength={40}
            className="font-mono uppercase tracking-widest"
            onChange={(e) => setCode(e.target.value)}
          />
        </div>
        <Button type="submit" disabled={!code.trim() || accept.isPending}>
          {accept.isPending ? t("admissions.parent.accepting") : t("admissions.parent.accept")}
        </Button>
        {accept.isSuccess && (
          <p role="status" className="text-sm text-emerald-700 dark:text-emerald-400">
            {t("admissions.parent.accepted")}
          </p>
        )}
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {t(error)}
          </p>
        )}
      </form>
    </Card>
  );
}

function LinksList() {
  const { t } = useI18n();
  const { data, isLoading, isError } = useQuery({
    queryKey: admissionsKeys.links,
    queryFn: guardianApi.links,
  });
  const items = data?.items ?? [];

  return (
    <section aria-labelledby="links-heading" className="space-y-3">
      <h2 id="links-heading" className="text-lg font-semibold">
        {t("admissions.parent.linksHeading")}
      </h2>
      {isLoading ? (
        <Skeleton className="h-16 w-full" />
      ) : isError ? (
        <p role="alert" className="text-sm text-destructive">
          {t("admissions.loadError")}
        </p>
      ) : items.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("admissions.parent.linksEmpty")}</p>
      ) : (
        <ul className="space-y-3">
          {items.map((link) => (
            <li key={link.id}>
              <LinkCard link={link} />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function LinkCard({ link }: { link: GuardianLinkItem }) {
  const { t } = useI18n();
  const formatDate = useDate();
  const queryClient = useQueryClient();
  const [showOverview, setShowOverview] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const withdraw = useMutation({
    mutationFn: () => guardianApi.withdraw(link.id),
    onSuccess: () => {
      setShowOverview(false);
      setError(null);
      queryClient.invalidateQueries({ queryKey: admissionsKeys.links });
      queryClient.invalidateQueries({ queryKey: admissionsKeys.status });
      queryClient.invalidateQueries({ queryKey: admissionsKeys.activities });
      queryClient.invalidateQueries({ queryKey: admissionsKeys.honors });
    },
    onError: (err) => setError(errorKey(err)),
  });
  const canWithdraw = link.status === "pending" || link.status === "active";
  const canView = link.role === "guardian" && link.status === "active" && !!link.student_user_id;

  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-medium">{t(`admissions.parent.role.${link.role}`)}</span>
            <Badge variant={link.status === "active" ? "default" : "secondary"}>
              {t(`admissions.parent.status.${link.status}`)}
            </Badge>
          </div>
          {link.counterpart_email && (
            <p className="text-sm text-muted-foreground">
              {t("admissions.parent.counterpart", { email: link.counterpart_email })}
            </p>
          )}
          {link.verified_at && (
            <p className="text-xs text-muted-foreground">
              {t("admissions.parent.since", { date: formatDate(link.verified_at) })}
            </p>
          )}
          {link.status === "pending" && link.invite_expires_at && (
            <p className="text-xs text-muted-foreground">
              {t("admissions.parent.expires", { date: formatDate(link.invite_expires_at) })}
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {canView && (
            <Button
              variant="outline"
              size="sm"
              aria-expanded={showOverview}
              onClick={() => setShowOverview((v) => !v)}
            >
              {showOverview ? t("admissions.parent.hideOverview") : t("admissions.parent.viewOverview")}
            </Button>
          )}
          {canWithdraw && (
            <Button
              variant="outline"
              size="sm"
              className="text-destructive"
              disabled={withdraw.isPending}
              onClick={() => {
                if (window.confirm(t("admissions.parent.withdrawConfirm"))) withdraw.mutate();
              }}
            >
              {withdraw.isPending ? t("admissions.parent.withdrawing") : t("admissions.parent.withdraw")}
            </Button>
          )}
        </div>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {t(error)}
        </p>
      )}
      {showOverview && link.student_user_id && <Overview studentId={link.student_user_id} />}
    </Card>
  );
}

function Overview({ studentId }: { studentId: string }) {
  const { t } = useI18n();
  const formatDate = useDate();
  const { data, isLoading, error } = useQuery({
    queryKey: admissionsKeys.overview(studentId),
    queryFn: () => guardianApi.overview(studentId),
    retry: false,
  });

  if (isLoading) return <Skeleton className="mt-4 h-24 w-full" />;
  if (error || !data) {
    return (
      <p role="alert" className="mt-4 text-sm text-destructive">
        {t(errorKey(error))}
      </p>
    );
  }
  const counts = Object.entries(data.counts) as [keyof typeof data.counts, number][];
  return (
    <section aria-label={t("admissions.parent.overviewHeading")} className="mt-4 space-y-3 border-t pt-4">
      <h3 className="text-sm font-semibold">{t("admissions.parent.overviewHeading")}</h3>
      <p className="text-xs text-muted-foreground">{t("admissions.parent.overviewPrivacy")}</p>
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {counts.map(([key, value]) => (
          <div key={key} className="rounded-md border p-3">
            <dt className="text-xs text-muted-foreground">{t(`admissions.parent.count.${key}`)}</dt>
            <dd className="text-xl font-semibold tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      <div>
        <h4 className="text-sm font-medium">{t("admissions.parent.deadlines")}</h4>
        {data.deadlines === null ? (
          <p className="text-sm text-muted-foreground">{t("admissions.parent.deadlinesHidden")}</p>
        ) : data.deadlines.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("admissions.parent.noDeadlines")}</p>
        ) : (
          <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
            {data.deadlines.map((d) => (
              <li key={`${d.institution}-${d.program}-${d.round}-${d.deadline}`}>
                {t("admissions.parent.deadlineItem", {
                  institution: d.institution,
                  program: d.program,
                  round: d.round,
                  date: formatDate(d.deadline),
                })}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
