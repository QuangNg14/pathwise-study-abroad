import { test } from "node:test";
import assert from "node:assert/strict";
import { canVerifyPillar, defaultPillarFor, editablePillars, isPillarSlug, PILLAR_SLUGS } from "./pillars.ts";

test("target roles pick the pillar before the onboarding field", () => {
  assert.equal(defaultPillarFor("Software & Data", ["Data Engineer"]), "data");
  assert.equal(defaultPillarFor("Software & Data", ["Software Engineer"]), "software-engineering");
  assert.equal(defaultPillarFor("Product & Design", ["Product Designer"]), "graphic-design");
  assert.equal(defaultPillarFor("Product & Design", ["Product Manager"]), "product-management");
  assert.equal(defaultPillarFor("Finance", ["Investment Banking"]), "finance-ib");
  assert.equal(defaultPillarFor(null, ["Management Consultant"]), "consulting");
  assert.equal(defaultPillarFor(null, ["Growth Marketing"]), "marketing");
});

test("falls back to the field, then null", () => {
  assert.equal(defaultPillarFor("Consulting", ["Something else"]), "consulting");
  assert.equal(defaultPillarFor("Marketing"), "marketing");
  assert.equal(defaultPillarFor(null, []), null);
  assert.equal(defaultPillarFor("Unknown", []), null);
});

test("editable pillars follow role scopes", () => {
  assert.deepEqual(editablePillars([]), []);
  assert.deepEqual(editablePillars([{ role: "pillar_expert", scope: "data" }]), ["data"]);
  assert.deepEqual(editablePillars([{ role: "pillar_expert", scope: "" }]), [...PILLAR_SLUGS]);
  assert.deepEqual(editablePillars([{ role: "content_moderator", scope: "" }]), [...PILLAR_SLUGS]);
  assert.deepEqual(editablePillars([{ role: "pathwise_team", scope: "" }]), []);
});

test("slug guard", () => {
  assert.ok(isPillarSlug("finance-ib"));
  assert.ok(!isPillarSlug("finance"));
  assert.ok(!isPillarSlug(undefined));
});

test("only pillar experts for the slug and admins verify", () => {
  assert.ok(canVerifyPillar([{ role: "pillar_expert", scope: "data" }], "data"));
  assert.ok(!canVerifyPillar([{ role: "pillar_expert", scope: "data" }], "marketing"));
  assert.ok(canVerifyPillar([{ role: "pillar_expert", scope: "" }], "marketing"));
  assert.ok(!canVerifyPillar([{ role: "content_moderator", scope: "" }], "data"));
  assert.ok(canVerifyPillar([{ role: "admin", scope: "" }], "data"));
});