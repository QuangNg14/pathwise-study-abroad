"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Check, Loader2, Plus, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { meApi, profileApi, type ConsentPurpose } from "@/lib/api";
import { track } from "@/lib/analytics";
import { queryKeys } from "@/lib/query-keys";
import { cn } from "@/lib/utils";
import { useProfile } from "@/hooks/useProfile";
import { PrepPlan } from "@/components/onboarding/PrepPlan";
import { SignupConsentFields } from "@/components/consent/SignupConsent";
import { BrandLogo } from "@/components/brand/BrandMark";
import { GoalPicker } from "@/components/journey/shared";
import { JourneyProfileForm } from "@/components/journey/JourneyProfileForm";
import { journeyKeys, type JourneyGoal } from "@/lib/journey-api";
import { studyAbroadFeaturesApi } from "@/lib/study-abroad-features";
import Link from "next/link";
import { useI18n, type DictKey } from "@/lib/i18n";
import type { CareerTrack } from "@/types/resume";
import type { PrepContext, PrepMarket, PrepTimeline, SearchStage } from "@/types/profile";

const STAGES: { value: SearchStage; label: DictKey; hint: DictKey }[] = [
  { value: "exploring", label: "shell.onboarding.stage.exploring", hint: "shell.onboarding.stage.exploringHint" },
  { value: "applying", label: "shell.onboarding.stage.applying", hint: "shell.onboarding.stage.applyingHint" },
  {
    value: "interviewing",
    label: "shell.onboarding.stage.interviewing",
    hint: "shell.onboarding.stage.interviewingHint",
  },
  { value: "offer", label: "shell.onboarding.stage.offer", hint: "shell.onboarding.stage.offerHint" },
];

const TIMELINES: { value: PrepTimeline; label: DictKey }[] = [
  { value: "this_week", label: "shell.onboarding.timeline.thisWeek" },
  { value: "within_month", label: "shell.onboarding.timeline.withinMonth" },
  { value: "one_to_three_months", label: "shell.onboarding.timeline.oneToThreeMonths" },
  { value: "no_date", label: "shell.onboarding.timeline.noDate" },
];

// Field names and preset roles are saved to the profile in English; only their labels are translated.
const FIELDS: Record<string, { track: CareerTrack; label: DictKey; roles: string[] }> = {
  "Software & Data": {
    track: "swe_data",
    label: "shell.onboarding.field.softwareData",
    roles: [
      "Software Engineer",
      "Data Scientist",
      "Data Engineer",
      "Data Analyst",
      "Machine Learning Engineer",
      "DevOps / SRE",
    ],
  },
  "Product & Design": {
    track: "undetected",
    label: "shell.onboarding.field.productDesign",
    roles: ["Product Manager", "Product Designer", "Program Manager", "Product Analyst"],
  },
  Finance: {
    track: "finance",
    label: "shell.onboarding.field.finance",
    roles: ["Investment Banking", "Private Equity", "Sales & Trading", "Corporate Finance", "Quant"],
  },
  Consulting: {
    track: "undetected",
    label: "shell.onboarding.field.consulting",
    roles: ["Management Consultant", "Strategy & Operations", "Business Analyst"],
  },
  Marketing: {
    track: "undetected",
    label: "shell.onboarding.field.marketing",
    roles: ["Growth Marketing", "Product Marketing", "Brand & Content", "Marketing Analyst"],
  },
};

const PRESET_ROLES = new Set(Object.values(FIELDS).flatMap((f) => f.roles));

const ROLE_LABELS = new Map<string, DictKey>([
  ["Software Engineer", "shell.onboarding.role.softwareEngineer"],
  ["Data Scientist", "shell.onboarding.role.dataScientist"],
  ["Data Engineer", "shell.onboarding.role.dataEngineer"],
  ["Data Analyst", "shell.onboarding.role.dataAnalyst"],
  ["Machine Learning Engineer", "shell.onboarding.role.mlEngineer"],
  ["DevOps / SRE", "shell.onboarding.role.devops"],
  ["Product Manager", "shell.onboarding.role.productManager"],
  ["Product Designer", "shell.onboarding.role.productDesigner"],
  ["Program Manager", "shell.onboarding.role.programManager"],
  ["Product Analyst", "shell.onboarding.role.productAnalyst"],
  ["Investment Banking", "shell.onboarding.role.investmentBanking"],
  ["Private Equity", "shell.onboarding.role.privateEquity"],
  ["Sales & Trading", "shell.onboarding.role.salesTrading"],
  ["Corporate Finance", "shell.onboarding.role.corporateFinance"],
  ["Quant", "shell.onboarding.role.quant"],
  ["Management Consultant", "shell.onboarding.role.managementConsultant"],
  ["Strategy & Operations", "shell.onboarding.role.strategyOperations"],
  ["Business Analyst", "shell.onboarding.role.businessAnalyst"],
  ["Growth Marketing", "shell.onboarding.role.growthMarketing"],
  ["Product Marketing", "shell.onboarding.role.productMarketing"],
  ["Brand & Content", "shell.onboarding.role.brandContent"],
  ["Marketing Analyst", "shell.onboarding.role.marketingAnalyst"],
]);

const MARKETS: { value: PrepMarket; label: DictKey }[] = [
  { value: "us", label: "shell.onboarding.market.us" },
  { value: "vietnam", label: "shell.onboarding.market.vietnam" },
  { value: "remote", label: "shell.onboarding.market.remote" },
  { value: "other", label: "shell.onboarding.market.other" },
];

const COMPANY_SUGGESTIONS: Record<"us" | "vietnam", string[]> = {
  us: ["Google", "Meta", "Amazon", "Microsoft", "Apple", "Nvidia", "JP Morgan", "Goldman Sachs", "McKinsey"],
  vietnam: ["FPT Software", "VNG", "Viettel", "MoMo", "Shopee", "Grab", "Techcombank", "VinAI"],
};

const STEP_TITLES: DictKey[] = [
  "shell.onboarding.step.search",
  "shell.onboarding.step.timeline",
  "shell.onboarding.step.role",
  "shell.onboarding.step.where",
  "shell.onboarding.step.plan",
];

function Choice({
  active,
  onClick,
  children,
  className,
}: {
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "rounded-xl border px-4 py-3 text-left text-sm transition-colors",
        active
          ? "border-primary bg-primary/10 text-foreground ring-2 ring-primary/20"
          : "border-border bg-card hover:border-primary/40",
        className
      )}
    >
      {children}
    </button>
  );
}

export function OnboardingClient() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { t } = useI18n();
  const [step, setStep] = useState(0);
  const [stage, setStage] = useState<SearchStage | null>(null);
  const [timeline, setTimeline] = useState<PrepTimeline | null>(null);
  const [field, setField] = useState<string | null>(null);
  const [roles, setRoles] = useState<string[]>([]);
  const [customRole, setCustomRole] = useState("");
  const [markets, setMarkets] = useState<PrepMarket[]>([]);
  const [companies, setCompanies] = useState<string[]>([]);
  const [companyInput, setCompanyInput] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<DictKey | null>(null);
  const [agreeTerms, setAgreeTerms] = useState(false);
  const [agreeCrossBorder, setAgreeCrossBorder] = useState(false);
  const [newsletter, setNewsletter] = useState(false);
  const { data: consentState } = useQuery({ queryKey: queryKeys.me.consents, queryFn: meApi.consents });
  const { data: profile } = useProfile();
  const [prefilled, setPrefilled] = useState(false);
  const [consentPrefilled, setConsentPrefilled] = useState(false);
  const [skipping, setSkipping] = useState(false);
  const { data: studyAbroad } = useQuery({
    queryKey: journeyKeys.features,
    queryFn: studyAbroadFeaturesApi.get,
    staleTime: 5 * 60_000,
    retry: false,
  });
  // The goal question exists only while the journey pillar is open to this user.
  const journeyEnabled = !!studyAbroad?.pillars.journey;
  const [goal, setGoal] = useState<JourneyGoal | null>(null);
  const [goalChoice, setGoalChoice] = useState<JourneyGoal | null>(null);
  const askGoal = journeyEnabled && goal === null && step === 0;
  const journeyGoal = journeyEnabled && goal !== null && goal !== "job" ? goal : null;
  const signupConsented = !!consentState?.active.terms && !!consentState?.active.cross_border_transfer;

  // Boxes start unticked; they reflect a consent only when one is already on record.
  if (consentState && !consentPrefilled) {
    setAgreeTerms(consentState.active.terms);
    setAgreeCrossBorder(consentState.active.cross_border_transfer);
    setNewsletter(consentState.active.marketing_email);
    setConsentPrefilled(true);
  }

  // Revisiting onboarding ("Update my answers") starts from the saved answers.
  if (profile && !prefilled) {
    const saved = profile.prep_context;
    if (profile.onboarding_completed || saved?.search_stage) {
      setStage(saved?.search_stage ?? null);
      setTimeline(saved?.timeline ?? null);
      setField(saved?.field && saved.field in FIELDS ? saved.field : null);
      setMarkets(saved?.markets ?? []);
      setRoles(profile.target_roles ?? []);
      setCompanies(profile.target_companies ?? []);
    }
    setPrefilled(true);
  }

  const context: PrepContext = { search_stage: stage, timeline, field, markets };

  const roleLabel = (role: string) => {
    const key = ROLE_LABELS.get(role);
    return key ? t(key) : role;
  };

  function toggle<T>(list: T[], item: T, set: (v: T[]) => void) {
    set(list.includes(item) ? list.filter((x) => x !== item) : [...list, item]);
  }

  function addCompany(name: string) {
    const clean = name.trim();
    if (clean && !companies.includes(clean)) setCompanies([...companies, clean].slice(0, 10));
    setCompanyInput("");
  }

  function addCustomRole() {
    const clean = customRole.trim();
    if (clean && !roles.includes(clean)) setRoles([...roles, clean]);
    setCustomRole("");
  }

  async function save(completedOnly = false) {
    setSaving(true);
    setError(null);
    try {
      await profileApi.update(
        completedOnly
          ? { onboarding_completed: true }
          : {
              target_roles: roles,
              target_companies: companies,
              career_track: field ? FIELDS[field]?.track ?? "undetected" : "undetected",
              prep_context: context,
              onboarding_completed: true,
            }
      );
      await queryClient.invalidateQueries({ queryKey: queryKeys.profile.current });
      track("onboarding_complete", { skipped: completedOnly, track: completedOnly ? null : field ?? null });
      return true;
    } catch {
      setError("shell.onboarding.saveFailed");
      return false;
    } finally {
      setSaving(false);
    }
  }

  async function finish() {
    const purposes: ConsentPurpose[] = ["terms", "cross_border_transfer"];
    if (newsletter) purposes.push("marketing_email");
    setSaving(true);
    setError(null);
    try {
      // Consent goes first: the server refuses profile details until it is on record.
      const state = await meApi.grantConsents(purposes);
      queryClient.setQueryData(queryKeys.me.consents, state);
    } catch {
      setError("shell.onboarding.consentFailed");
      setSaving(false);
      return;
    }
    if (await save()) setStep(4);
  }

  async function leave() {
    await save(true);
    router.push("/dashboard");
  }

  async function skip() {
    if (consentState?.active.terms && consentState.active.cross_border_transfer) {
      await leave();
    } else {
      setError(null);
      setSkipping(true);
    }
  }

  async function agreeAndSkip() {
    setSaving(true);
    setError(null);
    try {
      const state = await meApi.grantConsents(["terms", "cross_border_transfer"]);
      queryClient.setQueryData(queryKeys.me.consents, state);
    } catch {
      setError("shell.onboarding.consentFailed");
      setSaving(false);
      return;
    }
    await leave();
  }

  async function grantSignupForJourney() {
    if (signupConsented) return true;
    setError(null);
    try {
      const state = await meApi.grantConsents(["terms", "cross_border_transfer"]);
      queryClient.setQueryData(queryKeys.me.consents, state);
      return true;
    } catch {
      setError("journey.saveError");
      return false;
    }
  }

  async function finishJourney() {
    try {
      await profileApi.update({ onboarding_completed: true });
      await queryClient.invalidateQueries({ queryKey: queryKeys.profile.current });
    } catch {
      // The journey profile is saved; the dashboard asks for onboarding again if this failed.
    }
    track("onboarding_complete", { skipped: false, track: null, goal: journeyGoal });
    router.push("/journey");
  }

  const canContinue = [
    stage !== null,
    timeline !== null,
    roles.length > 0,
    markets.length > 0 && agreeTerms && agreeCrossBorder,
    true,
  ][step];

  const suggestions = [
    ...(markets.includes("us") || markets.includes("remote") ? COMPANY_SUGGESTIONS.us : []),
    ...(markets.includes("vietnam") ? COMPANY_SUGGESTIONS.vietnam : []),
  ].filter((c) => !companies.includes(c));

  return (
    <div className="min-h-screen bg-background flex flex-col">
      <header className="flex items-center justify-between border-b px-6 py-4 sm:px-8">
        <Link href="/" aria-label={t("shell.homeAria")}>
          <BrandLogo />
        </Link>
        <div className="flex items-center gap-4">
          <ol className="hidden gap-1.5 sm:flex" aria-label={t("shell.onboarding.progress")}>
            {STEP_TITLES.map((title, i) => (
              <li
                key={title}
                aria-current={i === step ? "step" : undefined}
                className={cn("h-1 w-8 rounded-full", i <= step ? "bg-primary" : "bg-border")}
              >
                <span className="sr-only">{t(title)}</span>
              </li>
            ))}
          </ol>
          {step < 4 && !skipping && (
            <button
              type="button"
              onClick={skip}
              disabled={saving}
              className="text-sm font-medium text-muted-foreground hover:text-foreground"
            >
              {t("shell.onboarding.skip")}
            </button>
          )}
        </div>
      </header>

      <main className="flex flex-1 justify-center px-6 py-10 sm:py-16">
        {skipping ? (
          <section className="w-full max-w-xl space-y-6" aria-labelledby="skip-consent-title">
            <div>
              <h1 id="skip-consent-title" className="text-3xl font-bold">
                {t("shell.onboarding.skipTitle")}
              </h1>
              <p className="mt-2 text-sm text-muted-foreground">
                {t("shell.onboarding.skipBody")}
              </p>
            </div>
            <fieldset className="space-y-3 rounded-xl border p-4">
              <legend className="px-1 text-base font-semibold">{t("shell.onboarding.required")}</legend>
              <SignupConsentFields
                agreeTerms={agreeTerms}
                agreeCrossBorder={agreeCrossBorder}
                onTermsChange={setAgreeTerms}
                onCrossBorderChange={setAgreeCrossBorder}
              />
            </fieldset>
            {error && (
              <p role="alert" className="text-sm text-destructive">
                {t(error)}
              </p>
            )}
            <div className="flex gap-3">
              <Button
                variant="outline"
                className="h-12 rounded-xl"
                onClick={() => setSkipping(false)}
                disabled={saving}
              >
                <ArrowLeft className="mr-1 h-4 w-4" />
                {t("shell.onboarding.backToQuestions")}
              </Button>
              <Button
                className="h-12 flex-1 rounded-xl text-base"
                disabled={!agreeTerms || !agreeCrossBorder || saving}
                onClick={agreeAndSkip}
              >
                {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : t("shell.onboarding.agreeAndGo")}
              </Button>
            </div>
          </section>
        ) : askGoal ? (
          <section className="w-full max-w-xl space-y-6" aria-labelledby="goal-title">
            <div>
              <p className="text-xs font-semibold uppercase tracking-widest text-primary">{t("journey.onb.kicker")}</p>
              <h1 id="goal-title" className="mt-2 text-3xl font-bold">
                {t("journey.goalQuestion")}
              </h1>
              <p className="mt-2 text-sm text-muted-foreground">{t("journey.goalIntro")}</p>
            </div>
            <GoalPicker value={goalChoice} onChange={setGoalChoice} name="onboarding-goal" />
            <Button
              className="h-12 w-full rounded-xl text-base"
              disabled={!goalChoice}
              onClick={() => setGoal(goalChoice)}
            >
              {t("journey.continue")}
              <ArrowRight className="ml-1 h-4 w-4" />
            </Button>
          </section>
        ) : journeyGoal ? (
          <section className="w-full max-w-xl space-y-6" aria-labelledby="journey-onboarding-title">
            <div>
              <p className="text-xs font-semibold uppercase tracking-widest text-primary">{t("journey.onb.kicker")}</p>
              <h1 id="journey-onboarding-title" className="mt-2 text-3xl font-bold">
                {t(`journey.goal.${journeyGoal}`)}
              </h1>
              <p className="mt-2 text-sm text-muted-foreground">{t(`journey.goalHint.${journeyGoal}`)}</p>
            </div>
            <JourneyProfileForm
              initialGoal={journeyGoal}
              showGoalPicker={false}
              extra={
                signupConsented ? null : (
                  <fieldset className="space-y-3 rounded-xl border p-4">
                    <legend className="px-1 text-base font-semibold">{t("journey.onb.signupConsent")}</legend>
                    <SignupConsentFields
                      agreeTerms={agreeTerms}
                      agreeCrossBorder={agreeCrossBorder}
                      onTermsChange={setAgreeTerms}
                      onCrossBorderChange={setAgreeCrossBorder}
                    />
                  </fieldset>
                )
              }
              extraReady={signupConsented || (agreeTerms && agreeCrossBorder)}
              beforeSave={grantSignupForJourney}
              submitLabel={t("journey.onb.save")}
              onSaved={finishJourney}
              onBack={() => {
                setError(null);
                setGoal(null);
              }}
            />
            {error && (
              <p role="alert" className="text-sm text-destructive">
                {t(error)}
              </p>
            )}
          </section>
        ) : (
        <div className="w-full max-w-xl space-y-8">
          <p className="text-xs font-semibold uppercase tracking-widest text-primary">
            {t("shell.onboarding.stepOf", { n: step + 1, total: STEP_TITLES.length, title: t(STEP_TITLES[step]) })}
          </p>

          {step === 0 && (
            <section className="space-y-6">
              <div>
                <h1 className="text-3xl font-bold">{t("shell.onboarding.stageTitle")}</h1>
                <p className="mt-2 text-sm text-muted-foreground">
                  {t("shell.onboarding.stageSubtitle")}
                </p>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                {STAGES.map((s) => (
                  <Choice key={s.value} active={stage === s.value} onClick={() => setStage(s.value)}>
                    <span className="block font-semibold">{t(s.label)}</span>
                    <span className="mt-0.5 block text-xs text-muted-foreground">{t(s.hint)}</span>
                  </Choice>
                ))}
              </div>
            </section>
          )}

          {step === 1 && (
            <section className="space-y-6">
              <h1 className="text-3xl font-bold">
                {stage === "interviewing"
                  ? t("shell.onboarding.timelineInterview")
                  : stage === "offer"
                    ? t("shell.onboarding.timelineOffer")
                    : t("shell.onboarding.timelineDefault")}
              </h1>
              <div className="grid gap-3 sm:grid-cols-2">
                {TIMELINES.map((option) => (
                  <Choice key={option.value} active={timeline === option.value} onClick={() => setTimeline(option.value)}>
                    <span className="font-semibold">{t(option.label)}</span>
                  </Choice>
                ))}
              </div>
            </section>
          )}

          {step === 2 && (
            <section className="space-y-6">
              <h1 className="text-3xl font-bold">{t("shell.onboarding.roleTitle")}</h1>
              <div className="flex flex-wrap gap-2">
                {Object.keys(FIELDS).map((f) => (
                  <Choice
                    key={f}
                    active={field === f}
                    onClick={() => {
                      setField(f);
                      // Keep custom roles; drop presets that belong to other fields.
                      setRoles(roles.filter((r) => !PRESET_ROLES.has(r) || FIELDS[f].roles.includes(r)));
                    }}
                    className="rounded-full px-4 py-2"
                  >
                    {t(FIELDS[f].label)}
                  </Choice>
                ))}
              </div>
              {field && (
                <div className="flex flex-wrap gap-2">
                  {FIELDS[field].roles.map((r) => (
                    <Choice
                      key={r}
                      active={roles.includes(r)}
                      onClick={() => toggle(roles, r, setRoles)}
                      className="rounded-full px-3 py-1.5 text-xs"
                    >
                      {roleLabel(r)}
                    </Choice>
                  ))}
                </div>
              )}
              <form
                className="flex gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  addCustomRole();
                }}
              >
                <Input
                  aria-label={t("shell.onboarding.anotherRole")}
                  placeholder={t("shell.onboarding.anotherRolePlaceholder")}
                  value={customRole}
                  maxLength={60}
                  onChange={(e) => setCustomRole(e.target.value)}
                />
                <Button type="submit" variant="outline" size="icon" aria-label={t("shell.onboarding.addRole")}>
                  <Plus className="h-4 w-4" />
                </Button>
              </form>
              {roles.filter((r) => !field || !FIELDS[field].roles.includes(r)).length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {roles
                    .filter((r) => !field || !FIELDS[field].roles.includes(r))
                    .map((r) => (
                      <span key={r} className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-3 py-1 text-xs">
                        {roleLabel(r)}
                        <button
                          type="button"
                          aria-label={t("shell.onboarding.remove", { name: roleLabel(r) })}
                          onClick={() => toggle(roles, r, setRoles)}
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </span>
                    ))}
                </div>
              )}
            </section>
          )}

          {step === 3 && (
            <section className="space-y-6">
              <h1 className="text-3xl font-bold">{t("shell.onboarding.whereTitle")}</h1>
              <div className="grid gap-3 sm:grid-cols-2">
                {MARKETS.map((m) => (
                  <Choice key={m.value} active={markets.includes(m.value)} onClick={() => toggle(markets, m.value, setMarkets)}>
                    <span className="flex items-center justify-between font-semibold">
                      {t(m.label)}
                      {markets.includes(m.value) && <Check className="h-4 w-4 text-primary" />}
                    </span>
                  </Choice>
                ))}
              </div>
              <div className="space-y-3">
                <h2 className="text-base font-semibold">{t("shell.onboarding.dreamCompanies")}</h2>
                <form
                  className="flex gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    addCompany(companyInput);
                  }}
                >
                  <Input
                    aria-label={t("shell.onboarding.companyName")}
                    placeholder={t("shell.onboarding.companyPlaceholder")}
                    value={companyInput}
                    maxLength={60}
                    onChange={(e) => setCompanyInput(e.target.value)}
                  />
                  <Button type="submit" variant="outline" size="icon" aria-label={t("shell.onboarding.addCompany")}>
                    <Plus className="h-4 w-4" />
                  </Button>
                </form>
                <div className="flex flex-wrap gap-2">
                  {companies.map((c) => (
                    <span key={c} className="inline-flex items-center gap-1 rounded-full bg-primary/10 px-3 py-1 text-xs">
                      {c}
                      <button
                        type="button"
                        aria-label={t("shell.onboarding.remove", { name: c })}
                        onClick={() => toggle(companies, c, setCompanies)}
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </span>
                  ))}
                  {suggestions.slice(0, 10).map((c) => (
                    <button
                      key={c}
                      type="button"
                      onClick={() => addCompany(c)}
                      className="rounded-full border border-dashed px-3 py-1 text-xs text-muted-foreground hover:border-primary hover:text-foreground"
                    >
                      + {c}
                    </button>
                  ))}
                </div>
              </div>
              <fieldset className="space-y-3 rounded-xl border p-4">
                <legend className="px-1 text-base font-semibold">{t("shell.onboarding.consentLegend")}</legend>
                <SignupConsentFields
                  agreeTerms={agreeTerms}
                  agreeCrossBorder={agreeCrossBorder}
                  onTermsChange={setAgreeTerms}
                  onCrossBorderChange={setAgreeCrossBorder}
                />
                <label className="flex items-start gap-3 text-sm">
                  <input
                    type="checkbox"
                    className="mt-0.5 h-4 w-4 accent-primary"
                    checked={newsletter}
                    onChange={(e) => setNewsletter(e.target.checked)}
                  />
                  <span>
                    {t("shell.onboarding.newsletter")}{" "}
                    <span className="text-muted-foreground">{t("shell.onboarding.newsletterNote")}</span>
                  </span>
                </label>
                <p className="text-xs text-muted-foreground">
                  {t("shell.onboarding.withdrawNote")}
                </p>
              </fieldset>
            </section>
          )}

          {step === 4 && (
            <section className="space-y-6">
              <div>
                <h1 className="text-3xl font-bold">{t("shell.onboarding.readyTitle")}</h1>
                <p className="mt-2 text-sm text-muted-foreground">
                  {t("shell.onboarding.readyBody")}
                </p>
              </div>
              <PrepPlan context={context} companies={companies} />
              <Button className="h-12 w-full rounded-xl text-base" onClick={() => router.push("/dashboard")}>
                {t("shell.onboarding.goDashboard")}
                <ArrowRight className="ml-1 h-4 w-4" />
              </Button>
            </section>
          )}

          {error && (
            <p role="alert" className="text-sm text-destructive">
              {t(error)}
            </p>
          )}

          {step < 4 && (
            <div className="flex gap-3">
              {(step > 0 || (journeyEnabled && goal === "job")) && (
                <Button
                  variant="outline"
                  className="h-12 rounded-xl"
                  onClick={() => (step > 0 ? setStep(step - 1) : setGoal(null))}
                >
                  <ArrowLeft className="mr-1 h-4 w-4" />
                  {t("shell.onboarding.back")}
                </Button>
              )}
              <Button
                className="h-12 flex-1 rounded-xl text-base"
                disabled={!canContinue || saving}
                onClick={() => (step === 3 ? finish() : setStep(step + 1))}
              >
                {saving ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : step === 3 ? (
                  t("shell.onboarding.buildPlan")
                ) : (
                  <>
                    {t("shell.onboarding.continue")}
                    <ArrowRight className="ml-1 h-4 w-4" />
                  </>
                )}
              </Button>
            </div>
          )}
        </div>
        )}
      </main>
    </div>
  );
}
