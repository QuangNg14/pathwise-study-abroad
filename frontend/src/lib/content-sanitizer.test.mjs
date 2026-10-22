// Run with: npm run test:unit (Node 22.6+ strips the TypeScript types).
import { test } from "node:test";
import assert from "node:assert/strict";
import { duplicatesBody, isThirdPartyUrl, sanitizeContent, stripLinks } from "./content-sanitizer.ts";

test("URL-labelled link pairs and third-party URLs never survive", () => {
  const out = sanitizeContent(
    "Read [https://programhelp.net/oa/x/](https://programhelp.net/oa/x/) first.\n\n" +
      "Thread: https://www.reddit.com/r/cscareerquestions/abc and leetcode.com/problems/two-sum/ " +
      "plus www.1point3acres.com/bbs/1 and https://www.tryexponent.com/guides/x " +
      "geeksforgeeks.org/a glassdoor.com/Interview teamblind.com/post/1",
  );
  for (const needle of ["programhelp", "reddit.com", "leetcode.com", "1point3acres", "tryexponent", "geeksforgeeks", "glassdoor", "teamblind", "]("]) {
    assert.ok(!out.toLowerCase().includes(needle), `${needle} in ${out}`);
  }
  assert.match(out, /^Read first\./);
});

test("ordinary links keep only their label text", () => {
  assert.equal(stripLinks("FK references [user.id](http://user.id/) here"), "FK references user.id here");
  assert.equal(stripLinks("Read this link ([https://gist.github.com/a](https://gist.github.com/a))"), "Read this link ");
  assert.equal(stripLinks("call init() first"), "call init() first");
});

test("third-party URL detection", () => {
  assert.ok(isThirdPartyUrl("https://old.reddit.com/r/x"));
  assert.ok(isThirdPartyUrl("leetcode.com/problems/a"));
  assert.ok(!isThirdPartyUrl("https://example.com/leetcode.com"));
});

test("vault artifacts are removed and headings normalised", () => {
  const out = sanitizeContent(
    "## From: Adobe Final.md\n# Adobe Final notes\n## Explain rasterization? My understanding: it is fast. ## How would you use the cloud? Offload work.",
  );
  assert.ok(!out.includes("From:"));
  assert.match(out, /^## Adobe Final notes$/m);
  assert.match(out, /^## Explain rasterization\? My understanding: it is fast\.$/m);
  assert.match(out, /^## How would you use the cloud\? Offload work\.$/m);
});

test("over-long headings become a short heading plus a paragraph", () => {
  const long = "## Explain the core principles of rasterization? " + "Rasterization is fast. ".repeat(10);
  const out = sanitizeContent(long);
  assert.match(out, /^### Explain the core principles of rasterization\?\n\nRasterization is fast\./);
});

test("code fences are left untouched", () => {
  const body = "## Code\n\n```python\nurl = \"https://leetcode.com/x\"  # keep  spacing\nfoo()\n```";
  assert.ok(sanitizeContent(body).includes('url = "https://leetcode.com/x"  # keep  spacing\nfoo()'));
});

test("plain-text role guides gain headings and bullets", () => {
  const guide = [
    "Acme Corp",
    "Product Manager",
    "Acme Corp Product Manager (PM) Interview Guide",
    "",
    "Our guides are created from recent, real, first-hand insights. Example disclaimer.",
    "",
    "The Acme Corp product manager loop has several structured rounds covering product sense and analytics.",
    "",
    "Recruiter screen",
    "",
    "The recruiter screen is a short call about your background, your motivation and your timeline.",
    "",
    "Interviewers look for:",
    "",
    "Role alignment: Whether your background fits",
    "Motivation: Why Acme Corp and why now",
    "Sample questions",
    "",
    "Example questions:",
    "",
    "Design a new feature for a maps app.",
    "How would you improve a calendar app?",
    "Analytical round",
    "",
    "The analytical round covers estimation, metrics questions and sizing exercises worked from scratch.",
  ].join("\n");
  const out = sanitizeContent(guide);
  assert.ok(!out.startsWith("Acme Corp\n"), out);
  assert.ok(!out.includes("Our guides are created"));
  assert.match(out, /^### Recruiter screen$/m);
  assert.match(out, /^- \*\*Role alignment:\*\* Whether your background fits$/m);
  assert.match(out, /^### Sample questions$/m);
  assert.match(out, /^- Design a new feature for a maps app\.$/m);
  assert.match(out, /^- How would you improve a calendar app\?$/m);
  assert.match(out, /^### Analytical round$/m);
});

test("a 'Why it matters' block that repeats the body is dropped", () => {
  const body = "Practice the STAR format for every story.\n\n**Why it matters:** Practice the STAR format for every story.";
  assert.equal(sanitizeContent(body), "Practice the STAR format for every story.");
  const distinct = "Practice STAR.\n\nWhy it matters: interviewers score structure explicitly.";
  assert.ok(sanitizeContent(distinct).includes("interviewers score structure"));
});

test("duplicatesBody compares normalised text", () => {
  assert.ok(duplicatesBody("Same text.", "Intro. Same text. More."));
  assert.ok(duplicatesBody("", "anything"));
  assert.ok(!duplicatesBody("A new angle on the round.", "Different description."));
});
