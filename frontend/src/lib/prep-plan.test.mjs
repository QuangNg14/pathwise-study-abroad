// Run with: npm run test:unit (Node 22.6+ strips the TypeScript types in prep-plan.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import { buildPrepPlan, localizePlanStep } from "./prep-plan.ts";

const STAGES = ["exploring", "applying", "interviewing", "offer", null];
const TIMELINES = ["this_week", "within_month", "one_to_three_months", "no_date", null];
const MARKET_SETS = [[], ["vietnam"], ["remote"], ["vietnam", "remote"], ["us"]];
const COMPANY_SETS = [[], ["Google"], ["Unknown Startup"]];
const KNOWN = ["Google", "Shopee"];

const plan = (stage, timeline = "no_date", markets = [], companies = []) =>
  buildPrepPlan({
    context: { search_stage: stage, timeline, field: null, markets },
    companies,
    knownCompanies: KNOWN,
  });
const hrefs = (steps) => steps.map((s) => s.href);

test("every combination yields exactly 3 distinct, linkable steps", () => {
  let combos = 0;
  for (const stage of STAGES)
    for (const timeline of TIMELINES)
      for (const markets of MARKET_SETS)
        for (const companies of COMPANY_SETS) {
          const steps = plan(stage, timeline, markets, companies);
          combos++;
          assert.equal(steps.length, 3, `${stage}/${timeline}/${markets}/${companies}`);
          assert.equal(new Set(steps.map((s) => s.title)).size, 3);
          for (const s of steps) assert.match(s.href, /^(\/[a-z]|https:\/\/www\.referralhub\.dev\/$)/);
        }
  assert.equal(combos, 375);
});

test("first step per start path", () => {
  const first = STAGES.map((stage) => plan(stage).at(0).href);
  assert.deepEqual(first, ["/learn", "/dashboard", "/questions", "/jobs", "/dashboard"]);
});

test("exploring learns first, then looks at roles, then fixes the resume", () => {
  assert.deepEqual(hrefs(plan("exploring")), ["/learn", "/jobs", "/dashboard"]);
});

test("applying prioritises resume and referrals, then a known target company", () => {
  assert.deepEqual(hrefs(plan("applying")), ["/dashboard", "https://www.referralhub.dev/", "/jobs"]);
  assert.deepEqual(hrefs(plan("applying", "no_date", [], ["google"])), ["/dashboard", "https://www.referralhub.dev/", "/companies/Google"]);
});

test("interviewing soon rehearses before studying", () => {
  assert.deepEqual(hrefs(plan("interviewing", "this_week")), ["/practice", "/questions", "/jobs"]);
  assert.deepEqual(hrefs(plan("interviewing", "within_month", [], ["Google"])), ["/companies/Google", "/practice", "/questions"]);
});

test("interviewing later builds depth before the mock", () => {
  assert.deepEqual(hrefs(plan("interviewing", "one_to_three_months")), ["/questions", "/learn", "/practice"]);
  assert.deepEqual(hrefs(plan("interviewing", "no_date", [], ["Google"])), ["/companies/Google", "/questions", "/learn"]);
});

test("an unknown target company falls back to generic steps instead of a broken guide link", () => {
  assert.deepEqual(hrefs(plan("interviewing", "this_week", [], ["Unknown Startup"])), ["/practice", "/questions", "/jobs"]);
});

test("offer stage never suggests drilling questions", () => {
  for (const timeline of TIMELINES) {
    const steps = plan("offer", timeline);
    assert.deepEqual(hrefs(steps), ["/jobs", "https://www.referralhub.dev/", "/dashboard"]);
  }
  assert.deepEqual(hrefs(plan("offer", null, [], ["Google"])), ["/companies/Google", "/jobs", "https://www.referralhub.dev/"]);
});

test("markets change the job step copy", () => {
  const title = (markets) => plan("exploring", null, markets).find((s) => s.href === "/jobs").title;
  assert.equal(title(["vietnam"]), "Browse roles in Vietnam");
  assert.equal(title(["remote"]), "Browse remote roles");
  assert.equal(title(["vietnam", "remote"]), "Browse Vietnam and remote roles");
  assert.equal(title(["us"]), "Shortlist 10 roles to target");
});

test("skipped onboarding gets a sensible default", () => {
  assert.deepEqual(hrefs(plan(null, null)), ["/dashboard", "/jobs", "/questions"]);
});

test("Vietnamese copy localizes every step without changing links", () => {
  const steps = [
    ...plan("offer", null, [], ["Google"]),
    ...plan("interviewing", "this_week"),
    ...plan("applying"),
    ...plan("exploring", null, ["vietnam", "remote"]),
  ];
  for (const step of steps) {
    const vi = localizePlanStep(step, "vi");
    assert.equal(vi.href, step.href);
    assert.notEqual(vi.title, step.title);
    assert.ok(vi.title && vi.why && vi.cta);
  }
  const company = steps.find((s) => s.id === "company");
  assert.match(localizePlanStep(company, "vi").title, /Google/);
  assert.equal(localizePlanStep(company, "en"), company);
});
