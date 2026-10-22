"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2, X } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import {
  LINE_KINDS,
  applyApi,
  applyKeys,
  type AidLine,
  type Assistantship,
  type CompareOffer,
  type CompareView,
  type Level,
  type LineKind,
} from "@/lib/apply-api";
import { ApplyHeader, QueryState, SELECT_CLASS } from "./ApplyShared";

const COLUMNS: Record<CompareView, string[]> = {
  net_cost: ["costs", "gift_aid", "stipend", "net_cost", "loans", "work"],
  phd_funding: ["stipend", "other_income", "cost_of_living", "fees", "tuition_gap", "net_stipend", "net_per_month", "loans"],
};
const BOTTOM_LINE: Record<CompareView, string> = { net_cost: "net_cost", phd_funding: "net_stipend" };

export function FundingComparator() {
  const { t } = useI18n();
  const [view, setView] = useState<CompareView>("net_cost");
  const offers = useQuery({ queryKey: applyKeys.offers, queryFn: applyApi.offers });
  const compare = useQuery({ queryKey: applyKeys.compare(view), queryFn: () => applyApi.compare(view) });
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: applyApi.deleteOffer,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: applyKeys.offers }),
  });

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <ApplyHeader title={t("apply.funding.title")} subtitle={t("apply.funding.subtitle")} />
      <div className="flex-1 space-y-6 overflow-y-auto px-6 py-6">
        <QueryState isLoading={offers.isLoading} error={offers.error} />
        {offers.data && offers.data.length > 0 && (
          <ul className="flex flex-wrap gap-2">
            {offers.data.map((o) => (
              <li key={o.id} className="flex items-center gap-2 rounded-md border px-3 py-1.5 text-xs">
                <span className="font-medium">{o.label}</span>
                <span className="text-muted-foreground">
                  {t(`apply.level.${o.level}`)}, {o.currency}, {t("apply.funding.years", { n: o.duration_years })}
                </span>
                <button
                  type="button"
                  aria-label={t("apply.funding.remove")}
                  onClick={() => remove.mutate(o.id)}
                  className="text-muted-foreground hover:text-destructive"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}

        <section aria-label={t("apply.funding.compare")} className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="mr-2 text-sm font-semibold">{t("apply.funding.compare")}</h2>
            {(["net_cost", "phd_funding"] as const).map((v) => (
              <Button key={v} size="sm" variant={view === v ? "default" : "outline"} onClick={() => setView(v)}>
                {t(`apply.funding.view.${v}`)}
              </Button>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">{t(`apply.funding.viewHelp.${view}`)}</p>
          {compare.data?.mixed_currency && (
            <p className="text-xs text-amber-700">{t("apply.funding.mixedCurrency")}</p>
          )}
          {compare.data && compare.data.offers.length === 0 && (
            <p className="text-sm text-muted-foreground">{t("apply.funding.noneForView")}</p>
          )}
          <div className="space-y-4">
            {(compare.data?.offers ?? []).map((o) => (
              <OfferTable key={o.offer_id} offer={o} view={view} />
            ))}
          </div>
        </section>

        {offers.data && <NewOffer />}
      </div>
    </div>
  );
}

function OfferTable({ offer, view }: { offer: CompareOffer; view: CompareView }) {
  const { t, locale } = useI18n();
  const money = (value: unknown) =>
    `${Number(value ?? 0).toLocaleString(locale === "vi" ? "vi-VN" : "en-US", { maximumFractionDigits: 2 })} ${offer.currency}`;
  const columns = COLUMNS[view];
  return (
    <Card className="overflow-x-auto p-4 text-sm">
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
        <p className="font-medium">{offer.label}</p>
        <p className="text-xs text-muted-foreground">
          {t(`apply.assistantship.${offer.assistantship}`)}
          {offer.years_guaranteed !== null
            ? `, ${t("apply.funding.guaranteedYears", { n: offer.years_guaranteed })}`
            : `, ${t("apply.funding.guaranteeUnknown")}`}
        </p>
      </div>
      <table className="w-full min-w-[640px] text-xs">
        <thead>
          <tr className="border-b text-left text-muted-foreground">
            <th className="py-1 pr-2 font-medium">{t("apply.funding.year")}</th>
            {columns.map((c) => (
              <th key={c} className="py-1 pr-2 text-right font-medium">
                {t(`apply.funding.col.${c}`)}
              </th>
            ))}
            <th className="py-1 text-right font-medium">{t("apply.funding.guaranteed")}</th>
          </tr>
        </thead>
        <tbody>
          {offer.years.map((y) => (
            <tr key={y.year} className="border-b last:border-0">
              <td className="py-1 pr-2">{y.year}</td>
              {columns.map((c) => (
                <td
                  key={c}
                  className={cn("py-1 pr-2 text-right tabular-nums", c === BOTTOM_LINE[view] && "font-semibold")}
                >
                  {money(y[c])}
                </td>
              ))}
              <td className="py-1 text-right">
                {y.guaranteed === null ? "?" : y.guaranteed ? t("apply.funding.yes") : t("apply.funding.no")}
              </td>
            </tr>
          ))}
          <tr className="font-semibold">
            <td className="py-1 pr-2">{t("apply.funding.total")}</td>
            {columns.map((c) => (
              <td key={c} className="py-1 pr-2 text-right tabular-nums">
                {c === "net_per_month" ? "" : money(offer.totals[c])}
              </td>
            ))}
            <td />
          </tr>
        </tbody>
      </table>
      {offer.notes.some((n) => n.code === "aid_not_guaranteed") && (
        <p className="mt-2 text-xs text-amber-700">
          {t(`apply.funding.worstCase.${view}`, { amount: money(offer.totals.if_unguaranteed_aid_lost) })}
        </p>
      )}
      <ul className="mt-2 space-y-0.5 text-xs text-muted-foreground">
        {offer.notes.map((n, i) => (
          <li key={i}>
            {t(`apply.funding.note.${n.code}`, { year: n.year, from: n.from_year ?? "" })}
          </li>
        ))}
        {offer.renewal_conditions && <li>{t("apply.funding.renewal", { text: offer.renewal_conditions })}</li>}
        {offer.assumptions && <li>{t("apply.funding.assumptions", { text: offer.assumptions })}</li>}
      </ul>
    </Card>
  );
}

function NewOffer() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [label, setLabel] = useState("");
  const [level, setLevel] = useState<Level>("master");
  const [currency, setCurrency] = useState("USD");
  const [duration, setDuration] = useState(2);
  const [assistantship, setAssistantship] = useState<Assistantship>("none");
  const [guaranteed, setGuaranteed] = useState("");
  const [renewal, setRenewal] = useState("");
  const [assumptions, setAssumptions] = useState("");
  const [lines, setLines] = useState<AidLine[]>([{ year_index: 0, kind: "tuition", amount: "" }]);

  const create = useMutation({
    mutationFn: () =>
      applyApi.createOffer({
        program_id: null,
        label: label.trim(),
        level,
        currency: currency.trim().toUpperCase(),
        duration_years: duration,
        assistantship,
        years_guaranteed: guaranteed === "" ? null : Number(guaranteed),
        renewal_conditions: renewal.trim() || null,
        assumptions: assumptions.trim() || null,
        lines: lines.filter((l) => l.amount !== "" && l.year_index < duration),
      }),
    onSuccess: () => {
      setLabel("");
      setLines([{ year_index: 0, kind: "tuition", amount: "" }]);
      queryClient.invalidateQueries({ queryKey: applyKeys.offers });
    },
  });

  const setLine = (index: number, patch: Partial<AidLine>) =>
    setLines((prev) => prev.map((l, i) => (i === index ? { ...l, ...patch } : l)));

  return (
    <form
      className="space-y-3 rounded-lg border p-4"
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
    >
      <h2 className="text-sm font-semibold">{t("apply.funding.add")}</h2>
      <div className="grid gap-2 sm:grid-cols-3">
        <Input required value={label} onChange={(e) => setLabel(e.target.value)} placeholder={t("apply.funding.label")} aria-label={t("apply.funding.label")} maxLength={200} />
        <select aria-label={t("apply.funding.level")} value={level} onChange={(e) => setLevel(e.target.value as Level)} className={SELECT_CLASS}>
          {(["bachelor", "master", "phd"] as const).map((l) => (
            <option key={l} value={l}>
              {t(`apply.level.${l}`)}
            </option>
          ))}
        </select>
        <Input value={currency} onChange={(e) => setCurrency(e.target.value)} placeholder="USD" aria-label={t("apply.funding.currency")} maxLength={3} pattern="[A-Za-z]{3}" />
        <label className="flex items-center gap-2 text-xs">
          {t("apply.funding.duration")}
          <Input type="number" min={1} max={8} value={duration} onChange={(e) => setDuration(Math.min(8, Math.max(1, Number(e.target.value) || 1)))} className="h-9 w-20" />
        </label>
        <select aria-label={t("apply.funding.assistantshipLabel")} value={assistantship} onChange={(e) => setAssistantship(e.target.value as Assistantship)} className={SELECT_CLASS}>
          {(["none", "ta", "ra", "fellowship"] as const).map((a) => (
            <option key={a} value={a}>
              {t(`apply.assistantship.${a}`)}
            </option>
          ))}
        </select>
        <Input type="number" min={0} max={8} value={guaranteed} onChange={(e) => setGuaranteed(e.target.value)} placeholder={t("apply.funding.guaranteedPlaceholder")} aria-label={t("apply.funding.guaranteedPlaceholder")} />
      </div>
      <Textarea value={renewal} onChange={(e) => setRenewal(e.target.value)} placeholder={t("apply.funding.renewalPlaceholder")} aria-label={t("apply.funding.renewalPlaceholder")} maxLength={2000} />
      <Textarea value={assumptions} onChange={(e) => setAssumptions(e.target.value)} placeholder={t("apply.funding.assumptionsPlaceholder")} aria-label={t("apply.funding.assumptionsPlaceholder")} maxLength={2000} />

      <fieldset className="space-y-2">
        <legend className="text-xs font-medium">{t("apply.funding.lines")}</legend>
        <p className="text-xs text-muted-foreground">{t("apply.funding.linesHelp")}</p>
        {lines.map((line, index) => (
          <div key={index} className="flex flex-wrap items-center gap-2">
            <select aria-label={t("apply.funding.year")} value={line.year_index} onChange={(e) => setLine(index, { year_index: Number(e.target.value) })} className={SELECT_CLASS}>
              {Array.from({ length: duration }, (_, y) => (
                <option key={y} value={y}>
                  {t("apply.funding.yearN", { n: y + 1 })}
                </option>
              ))}
            </select>
            <select aria-label={t("apply.funding.kind")} value={line.kind} onChange={(e) => setLine(index, { kind: e.target.value as LineKind })} className={SELECT_CLASS}>
              {LINE_KINDS.map((k) => (
                <option key={k} value={k}>
                  {t(`apply.funding.lineKind.${k}`)}
                </option>
              ))}
            </select>
            <Input type="number" min={0} step="0.01" value={line.amount} onChange={(e) => setLine(index, { amount: e.target.value })} placeholder="0" aria-label={t("apply.funding.amount")} className="h-9 w-36" />
            <button type="button" aria-label={t("apply.funding.removeLine")} onClick={() => setLines((prev) => prev.filter((_, i) => i !== index))} className="text-muted-foreground hover:text-destructive">
              <X className="h-4 w-4" />
            </button>
          </div>
        ))}
        <Button type="button" size="sm" variant="outline" onClick={() => setLines((prev) => [...prev, { year_index: 0, kind: "living", amount: "" }])}>
          <Plus className="h-3.5 w-3.5" />
          {t("apply.funding.addLine")}
        </Button>
      </fieldset>
      <Button type="submit" size="sm" disabled={create.isPending || !label.trim()}>
        {t("apply.funding.save")}
      </Button>
      {create.isError && <p className="text-xs text-destructive">{t("apply.error.generic")}</p>}
    </form>
  );
}
