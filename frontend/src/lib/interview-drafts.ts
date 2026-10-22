/** Unsubmitted mock interview answers, kept per session so a refresh does not lose them. */

type DraftStorage = Pick<Storage, "getItem" | "setItem" | "removeItem">;

export const DRAFTS_KEY_PREFIX = "mock-interview-drafts:";

function browserStorage(): DraftStorage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

export function loadDrafts(
  sessionId: string,
  storage: DraftStorage | null = browserStorage()
): Record<string, string> {
  try {
    const parsed: unknown = JSON.parse(storage?.getItem(DRAFTS_KEY_PREFIX + sessionId) ?? "{}");
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    return Object.fromEntries(
      Object.entries(parsed).filter((entry): entry is [string, string] => typeof entry[1] === "string")
    );
  } catch {
    return {};
  }
}

export function saveDrafts(
  sessionId: string,
  drafts: Record<string, string>,
  storage: DraftStorage | null = browserStorage()
): void {
  try {
    storage?.setItem(DRAFTS_KEY_PREFIX + sessionId, JSON.stringify(drafts));
  } catch {
    // Quota or privacy mode: drafts stay in memory only.
  }
}

export function clearDrafts(sessionId: string, storage: DraftStorage | null = browserStorage()): void {
  try {
    storage?.removeItem(DRAFTS_KEY_PREFIX + sessionId);
  } catch {
    // Same as saveDrafts.
  }
}
