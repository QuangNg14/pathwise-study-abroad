/**
 * Utilities for cleaning and processing Pathwise Vault Markdown content.
 */

const FENCED_CODE = /(^[ \t]*(`{3,}|~{3,})[^\n]*\n[\s\S]*?^[ \t]*\2[ \t]*$)/m;

/** Applies a line-based transform to prose only, so `# comment` lines inside code survive. */
function mapOutsideCode(markdown: string, transform: (prose: string) => string): string {
  const parts = markdown.split(FENCED_CODE);
  const out: string[] = [];
  // split() with two capture groups yields [prose, block, fence, prose, block, fence, ...].
  for (let i = 0; i < parts.length; i += 3) {
    out.push(transform(parts[i]));
    if (i + 1 < parts.length) out.push(parts[i + 1]);
  }
  return out.join("");
}

/**
 * Removes Obsidian-specific syntax and artifacts.
 */
export function cleanMarkdown(content: string): string {
  if (!content) return "";

  let cleaned = content.trim();

  // 1. Remove triple-dash frontmatter if present at the start
  if (cleaned.startsWith("---")) {
    const nextDash = cleaned.indexOf("---", 3);
    if (nextDash !== -1 && nextDash < 2000) {
      cleaned = cleaned.substring(nextDash + 3).trim();
    }
  }

  cleaned = mapOutsideCode(cleaned, (prose) =>
    prose
      // 2. Remove ALL H1s (since the title is in the Hero)
      .replace(/^#\s+.+$/gm, "")
      // 3. Remove "Table of Contents" or "Contents" sections
      .replace(/^#+\s*(Table\s+of\s+)?Contents?.*?\n+([\s\S]*?)(?=^---|^#|$(?![\s\S]))/gim, ""),
  );

  // 4. Remove artifacts: UUIDs, random hex strings, or "Buổi X" labels that might leak
  // Catch UUIDs
  cleaned = cleaned.replace(/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}[^\s]*/gi, "");
  // Catch trailing dots from UUID exports
  cleaned = cleaned.replace(/[0-9a-f]{8}-[0-9a-f]{4}-…/gi, "");

  cleaned = mapOutsideCode(cleaned, (prose) =>
    prose
      // 5. Transform Obsidian image embeds ![[...]] to standard images
      .replace(/!\[\[([^\]|]+\|)?([^\]]+)\]\]/g, "![Illustration]($2)")
      // 6. Remove Obsidian [[links]] but keep the text
      .replace(/\[\[([^\]|]+\|)?([^\]]+)\]\]/g, "$2")
      // 8. Clean up multiple consecutive newlines
      .replace(/\n{3,}/g, "\n\n"),
  );

  // 7. Remove initial horizontal rules
  cleaned = cleaned.trim().replace(/^---\n+/, "");

  return cleaned.trim();
}

/** Shallowest heading level used in the body (2-6), so lessons written with `###` sections still read as sections. */
export function topHeadingLevel(markdown: string): number {
  let top = 6;
  mapOutsideCode(markdown, (prose) => {
    for (const match of prose.matchAll(/^(#{2,6})\s+\S/gm)) {
      top = Math.min(top, match[1].length);
    }
    return prose;
  });
  return Math.max(2, top);
}

/**
 * Parses Obsidian callout syntax.
 */
export function parseCallout(line: string): { type: string; title: string; isCallout: boolean } {
  const match = line.match(/^\[!(\w+)\]\s*(.*)$/);
  if (match) {
    return {
      type: match[1].toLowerCase(),
      title: match[2].trim(),
      isCallout: true,
    };
  }
  return { type: "", title: "", isCallout: false };
}

/**
 * Reduces markdown to plain text for truncated card previews.
 */
export function stripMarkdown(content: string | null | undefined): string {
  if (!content) return "";
  return content
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/<[^>]+>/g, " ")
    .replace(/^\s{0,3}(?:[-*_]\s*){3,}$/gm, " ")
    .replace(/^\s{0,3}#{1,6}\s+/gm, "")
    .replace(/^\s{0,3}>\s?/gm, "")
    .replace(/^\s*(?:[-*+]|\d+[.)])\s+/gm, "")
    .replace(/^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-*:?\s*$/gm, " ")
    .replace(/\|/g, " ")
    .replace(/(\*\*|__)(.+?)\1/g, "$2")
    .replace(/(\*|_)(\S(?:.*?\S)?)\1/g, "$2")
    .replace(/~~(.+?)~~/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
}
