/**
 * Helpers for parsing JSON out of streamed LLM responses.
 *
 * Models frequently wrap JSON in ```json … ``` fences or add a sentence of
 * prose around it. `extractJson` strips that wrapping so `JSON.parse` succeeds,
 * avoiding the ugly fallback where raw quoted/comma'd lines leak into the UI.
 */

/** Strip markdown fences / surrounding prose and return the inner JSON string. */
export function extractJson(raw: string): string {
  let t = (raw ?? "").trim();

  // ```json … ``` or ``` … ```
  const fence = t.match(/^```(?:json|javascript|js)?\s*([\s\S]*?)\s*```$/i);
  if (fence) t = fence[1].trim();

  // Otherwise grab the outermost array/object if there's leading/trailing prose.
  const start = t.search(/[[{]/);
  const end = Math.max(t.lastIndexOf("]"), t.lastIndexOf("}"));
  if (start >= 0 && end > start) t = t.slice(start, end + 1);

  return t;
}

/** Parse JSON from an LLM response, tolerating fences/prose. Returns null on failure. */
export function tryParseJson<T = unknown>(raw: string): T | null {
  try {
    return JSON.parse(extractJson(raw)) as T;
  } catch {
    return null;
  }
}

/** Clean a single line of a degenerate "array" (strip bullets, quotes, trailing commas). */
export function cleanListLine(line: string): string {
  return line
    .replace(/^\s*[-*\d.]+\s*/, "") // leading list markers
    .replace(/,\s*$/, "") // trailing comma
    .replace(/^["'`]+|["'`]+$/g, "") // wrapping quotes
    .trim();
}
