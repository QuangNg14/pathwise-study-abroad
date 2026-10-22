// Run with: npm run test:unit (Node 22.6+ strips the TypeScript types).
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  breadcrumbLd,
  faqPageLd,
  itemListLd,
  organizationLd,
  serializeJsonLd,
  webApplicationLd,
  websiteLd,
} from "./structured-data.ts";

const ORIGIN = "https://www.pathwiseprep.com";

function assertNode(node, type) {
  assert.equal(node["@context"], "https://schema.org");
  assert.equal(node["@type"], type);
  // Round-trips as plain JSON (no undefined, functions or cycles).
  assert.deepEqual(JSON.parse(JSON.stringify(node)), node);
}

test("organization and website share an @id graph and the search action has a valid template", () => {
  const org = organizationLd(ORIGIN, "Pathwise Prep", "support@pathwiseprep.com");
  assertNode(org, "Organization");
  assert.equal(org.url, ORIGIN);
  assert.match(org.logo, /^https:\/\//);

  const site = websiteLd(ORIGIN, "Pathwise Prep", "/interview-questions?q=");
  assertNode(site, "WebSite");
  assert.equal(site.publisher["@id"], org["@id"]);
  const action = site.potentialAction;
  assert.equal(action["@type"], "SearchAction");
  assert.equal(action.target.urlTemplate, `${ORIGIN}/interview-questions?q={search_term_string}`);
  assert.equal(action["query-input"], "required name=search_term_string");

  assert.equal(websiteLd(ORIGIN, "Pathwise Prep").potentialAction, undefined);
});

test("web application offer is free and labels the beta", () => {
  const beta = webApplicationLd(ORIGIN, "Pathwise Prep", "desc", true);
  assertNode(beta, "WebApplication");
  assert.equal(beta.offers["@type"], "Offer");
  assert.equal(beta.offers.price, "0");
  assert.equal(beta.offers.priceCurrency, "USD");
  assert.match(beta.offers.description, /beta/i);
  assert.doesNotMatch(webApplicationLd(ORIGIN, "P", "d", false).offers.description, /beta/i);
});

test("breadcrumb items are 1-indexed absolute URLs", () => {
  const ld = breadcrumbLd(ORIGIN, [
    { name: "Home", path: "/" },
    { name: "Interview questions", path: "/interview-questions" },
    { name: "Google", path: "/interview-questions/google" },
  ]);
  assertNode(ld, "BreadcrumbList");
  assert.deepEqual(
    ld.itemListElement.map((i) => [i["@type"], i.position, i.item]),
    [
      ["ListItem", 1, ORIGIN],
      ["ListItem", 2, `${ORIGIN}/interview-questions`],
      ["ListItem", 3, `${ORIGIN}/interview-questions/google`],
    ],
  );
});

test("FAQPage marks every visible question with an accepted answer", () => {
  const ld = faqPageLd([
    { question: "Q1?", answer: "A1" },
    { question: "Q2?", answer: "A2" },
  ]);
  assertNode(ld, "FAQPage");
  assert.equal(ld.mainEntity.length, 2);
  for (const q of ld.mainEntity) {
    assert.equal(q["@type"], "Question");
    assert.ok(q.name);
    assert.equal(q.acceptedAnswer["@type"], "Answer");
    assert.ok(q.acceptedAnswer.text);
  }
});

test("item list counts its elements", () => {
  const ld = itemListLd(ORIGIN, "Companies", [{ name: "Google", path: "/interview-questions/google" }]);
  assertNode(ld, "ItemList");
  assert.equal(ld.numberOfItems, 1);
  assert.equal(ld.itemListElement[0].url, `${ORIGIN}/interview-questions/google`);
});

test("serialized JSON-LD cannot close the script tag and still parses", () => {
  const ld = faqPageLd([{ question: "</script><script>alert(1)</script>", answer: "a" }]);
  const out = serializeJsonLd([ld, breadcrumbLd(ORIGIN, [{ name: "Home", path: "/" }])]);
  assert.doesNotMatch(out, /<\//);
  assert.doesNotMatch(out, /</);
  const parsed = JSON.parse(out);
  assert.equal(parsed[0].mainEntity[0].name, "</script><script>alert(1)</script>");
});
