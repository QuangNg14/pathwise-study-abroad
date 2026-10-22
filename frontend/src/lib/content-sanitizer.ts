/**
 * Shared cleanup for scraped/vault prep text (full notes, role guides, discussion posts)
 * before it is rendered as Markdown. Pure string functions so they can be unit tested.
 */

export const THIRD_PARTY_DOMAINS = [
  "reddit.com",
  "redd.it",
  "leetcode.com",
  "leetcode.cn",
  "1point3acres.com",
  "tryexponent.com",
  "aced.io",
  "geeksforgeeks.org",
  "glassdoor.com",
  "teamblind.com",
  "interviewing.io",
  "pramp.com",
  "xiaohongshu.com",
  "xhslink.com",
  "rednote.com",
] as const;

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const DOMAIN_RE = `(?:[\\w-]+\\.)*(?:${THIRD_PARTY_DOMAINS.map(escapeRe).join("|")})`;
const URL_TAIL = String.raw`(?:/[^\s)\]>"'<]*)?`;
const THIRD_PARTY_URL = new RegExp(String.raw`(?:https?://)?` + DOMAIN_RE + URL_TAIL, "gi");
const URL_LIKE = /^\s*(?:https?:\/\/|www\.)/i;
const MD_LINK = /(!?)\[([^\]\n]*)\]\(\s*<?([^)\s>]*)>?(?:\s+"[^"]*")?\s*\)/g;
const FENCE = /^\s*(```|~~~)/;
const FENCE_ANYWHERE = /^\s*(```|~~~)/m;

const BOILERPLATE = [
  /^\s*our guides are created from recent, real, first-hand insights.*$/i,
  /^\s*if your experience differs, tell us here\.?\s*$/i,
];
const VAULT_SOURCE_HEADING = /^#{1,6}\s*from:\s.*\.md\s*$/i;
const WHY_IT_MATTERS = /^\s*(?:[-*>]\s*)?(?:\*\*|__)?\s*why it matters\s*:?\s*(?:\*\*|__)?\s*:?\s*/i;

export function isThirdPartyUrl(url: string): boolean {
  return new RegExp(`^${String.raw`(?:https?://)?`}${DOMAIN_RE}`, "i").test(url.trim());
}

/** Links become their label; URL-labelled links, empty links and third-party URLs disappear. */
export function stripLinks(text: string): string {
  let out = text.replace(MD_LINK, (_m, bang: string, label: string, url: string) => {
    if (bang) return isThirdPartyUrl(url) ? "" : _m;
    const clean = label.trim();
    if (!clean || URL_LIKE.test(clean)) return "";
    return clean;
  });
  out = out.replace(THIRD_PARTY_URL, "");
  // Remnants such as "Read this link ()" once the URL inside is gone.
  out = out.replace(/(^|\s)\(\s*\)/gm, "$1").replace(/(\S)[ \t]{2,}/g, "$1 ");
  return out;
}

function normalizeWords(s: string): string {
  return s
    .toLowerCase()
    .replace(/[*_`>#\-[\]()]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/** Drops "Why it matters:" paragraphs whose text already appears elsewhere in the body. */
export function dropDuplicateWhyItMatters(text: string): string {
  const blocks = text.split(/\n{2,}/);
  const kept = blocks.filter((block, i) => {
    if (!WHY_IT_MATTERS.test(block)) return true;
    const rest = normalizeWords(block.replace(WHY_IT_MATTERS, ""));
    if (!rest) return false;
    const others = normalizeWords(blocks.filter((_, j) => j !== i).join(" "));
    return !others.includes(rest);
  });
  return kept.join("\n\n");
}

/** True when ``why`` adds nothing beyond ``body`` (empty, equal, or contained in it). */
export function duplicatesBody(why: string | null | undefined, body: string | null | undefined): boolean {
  const w = normalizeWords(why ?? "");
  if (!w) return true;
  const b = normalizeWords(body ?? "");
  return b.includes(w) || (w.includes(b) && b.length > 0 && b.length / w.length > 0.8);
}

const MD_STRUCTURE = /^(?:#{1,6}\s|\s*[-*+]\s|\s*\d+[.)]\s|\s*>|\s*\|)/m;

function isHeadingCandidate(line: string): boolean {
  const s = line.trim();
  if (s.length < 3 || s.length > 70) return false;
  if (/[.!?:;,]$/.test(s) || s.includes(": ")) return false;
  if (!/^[A-Z0-9]/.test(s)) return false;
  return s.split(/\s+/).length <= 9;
}

const LABEL_LINE = /^([A-Z][^:.!?]{1,48}):\s+(\S.*)$/;

/**
 * Role guides arrive as plain text (one line per paragraph, list item or heading).
 * Rebuild just enough Markdown structure to read well: headings, labelled bullets,
 * and bullet lists after a line ending in ":".
 */
export function structurePlainText(text: string): string {
  const lines = text.split("\n");
  const nonEmpty = lines.map((l) => l.trim()).filter(Boolean);
  // Leading title fragments ("Google", "Product Manager", "... Interview Guide") repeat the page header.
  let skip = 0;
  while (skip < nonEmpty.length && skip < 4 && nonEmpty[skip].length <= 80 && !/[.!?]$/.test(nonEmpty[skip])) skip++;
  if (skip >= nonEmpty.length || nonEmpty[skip].length <= 80) skip = 0;

  type Block = { kind: "h" | "li" | "p"; text: string };
  const blocks: Block[] = [];
  let listMode = false;
  let seen = 0;
  const nextNonEmpty = (from: number) => {
    for (let j = from; j < lines.length; j++) if (lines[j].trim()) return lines[j].trim();
    return "";
  };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    if (!line) continue;
    if (seen++ < skip) continue;
    const next = nextNonEmpty(i + 1);
    const label = LABEL_LINE.exec(line);
    if (isHeadingCandidate(line) && next) {
      const leadsSection = next.length > 80 || next.endsWith(":") || LABEL_LINE.test(next);
      if (!listMode || leadsSection) {
        blocks.push({ kind: "h", text: line });
        listMode = false;
        continue;
      }
    }
    if (label && line.length <= 400) {
      blocks.push({ kind: "li", text: `**${label[1].trim()}:** ${label[2].trim()}` });
      continue;
    }
    if (listMode && line.length <= 300) {
      blocks.push({ kind: "li", text: line });
      continue;
    }
    blocks.push({ kind: "p", text: line });
    listMode = line.endsWith(":") && line.length <= 160;
  }

  let out = "";
  blocks.forEach((b, i) => {
    const prev = blocks[i - 1];
    const sep = !prev ? "" : prev.kind === "li" && b.kind === "li" ? "\n" : "\n\n";
    out += sep + (b.kind === "h" ? `### ${b.text}` : b.kind === "li" ? `- ${b.text}` : b.text);
  });
  return out;
}

function fixHeadings(line: string): string {
  const m = /^(#{1,6})\s+(.*)$/.exec(line);
  if (!m) return line;
  const level = Math.max(2, m[1].length);
  const text = m[2].trim();
  if (text.length <= 120) return `${"#".repeat(level)} ${text}`;
  // A whole paragraph marked as a heading: keep a leading question as the heading.
  const q = text.indexOf("? ");
  if (q > 0 && q < 200) return `### ${text.slice(0, q + 1)}\n\n${text.slice(q + 2).trim()}`;
  return text;
}

/** Applies ``fn`` to the text outside fenced code blocks only. */
function outsideFences(text: string, fn: (chunk: string) => string): string {
  const parts: string[] = [];
  let buf: string[] = [];
  let inFence = false;
  for (const line of text.split("\n")) {
    if (FENCE.test(line)) {
      if (!inFence) {
        parts.push(fn(buf.join("\n")));
        buf = [line];
      } else {
        buf.push(line);
        parts.push(buf.join("\n"));
        buf = [];
      }
      inFence = !inFence;
      continue;
    }
    buf.push(line);
  }
  parts.push(inFence ? buf.join("\n") : fn(buf.join("\n")));
  return parts.filter((p) => p !== "").join("\n");
}

export function sanitizeContent(raw: string | null | undefined): string {
  if (!raw) return "";
  const text = raw.replace(/\r\n?/g, "\n");
  const result = outsideFences(text, (chunk) => {
    let s = chunk.replace(/\u00a0/g, " ");
    s = s
      .split("\n")
      .filter((l) => !VAULT_SOURCE_HEADING.test(l) && !BOILERPLATE.some((re) => re.test(l)))
      .join("\n");
    s = stripLinks(s);
    // "...end of answer. ## Next question" squeezed onto one line.
    s = s.replace(/([.!?:)"'])[ \t]+(#{2,6}[ \t]+\S)/g, "$1\n\n$2");
    s = s.split("\n").map(fixHeadings).join("\n");
    return s;
  });
  const structured = MD_STRUCTURE.test(result) || FENCE_ANYWHERE.test(result) ? result : structurePlainText(result);
  return dropDuplicateWhyItMatters(structured)
    .replace(/[ \t]+$/gm, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}
