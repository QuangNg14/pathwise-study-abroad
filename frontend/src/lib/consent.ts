/**
 * Cookie/analytics consent. Essential cookies (Clerk session, locale) need no consent;
 * optional categories stay off until the visitor opts in, and any third-party script
 * that sets cookies or records sessions must check them before loading.
 */

export type ConsentCategory = "analytics";

export type ConsentChoice = {
  analytics: boolean;
  /** Bump CONSENT_VERSION when categories or wording change so visitors are asked again. */
  version: number;
  updatedAt: string;
};

export const CONSENT_STORAGE_KEY = "pw-consent";
export const CONSENT_VERSION = 1;
/** Fired on window with the new ConsentChoice (or null when cleared) as `detail`. */
export const CONSENT_CHANGED_EVENT = "pw:consent-changed";

export function parseConsent(raw: string | null | undefined): ConsentChoice | null {
  if (!raw) return null;
  try {
    const value: unknown = JSON.parse(raw);
    if (!value || typeof value !== "object") return null;
    const v = value as Partial<ConsentChoice>;
    if (typeof v.analytics !== "boolean" || v.version !== CONSENT_VERSION) return null;
    return {
      analytics: v.analytics,
      version: v.version,
      updatedAt: typeof v.updatedAt === "string" ? v.updatedAt : "",
    };
  } catch {
    return null;
  }
}

function storage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}

/** The stored choice, or null when the visitor has not decided yet (or on the server). */
export function getConsent(): ConsentChoice | null {
  return parseConsent(storage()?.getItem(CONSENT_STORAGE_KEY));
}

export function hasConsentChoice(): boolean {
  return getConsent() !== null;
}

/** True only after an explicit opt-in; false on the server and before a choice is made. */
export function hasAnalyticsConsent(): boolean {
  return getConsent()?.analytics === true;
}

export function setConsent(choice: { analytics: boolean }): ConsentChoice {
  const value: ConsentChoice = {
    analytics: choice.analytics,
    version: CONSENT_VERSION,
    updatedAt: new Date().toISOString(),
  };
  storage()?.setItem(CONSENT_STORAGE_KEY, JSON.stringify(value));
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent<ConsentChoice | null>(CONSENT_CHANGED_EVENT, { detail: value }));
  }
  return value;
}

export function clearConsent(): void {
  storage()?.removeItem(CONSENT_STORAGE_KEY);
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent<ConsentChoice | null>(CONSENT_CHANGED_EVENT, { detail: null }));
  }
}

/** Calls `listener` whenever consent changes in this tab or another tab. Returns an unsubscribe. */
export function onConsentChange(listener: (choice: ConsentChoice | null) => void): () => void {
  if (typeof window === "undefined") return () => {};
  const local = (e: Event) => listener((e as CustomEvent<ConsentChoice | null>).detail);
  const crossTab = (e: StorageEvent) => {
    if (e.key === CONSENT_STORAGE_KEY || e.key === null) listener(parseConsent(e.newValue));
  };
  window.addEventListener(CONSENT_CHANGED_EVENT, local);
  window.addEventListener("storage", crossTab);
  return () => {
    window.removeEventListener(CONSENT_CHANGED_EVENT, local);
    window.removeEventListener("storage", crossTab);
  };
}
