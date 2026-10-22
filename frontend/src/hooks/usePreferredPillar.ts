"use client";

import { useCallback, useSyncExternalStore } from "react";
import { useAuth } from "@clerk/nextjs";
import { useQuery } from "@tanstack/react-query";
import { profileApi } from "@/lib/api";
import { defaultPillarFor, isPillarSlug, type PillarSlug } from "@/lib/pillars";
import { queryKeys } from "@/lib/query-keys";

const STORAGE_KEY = "pathwise:pillar";
const listeners = new Set<() => void>();

function subscribe(cb: () => void) {
  listeners.add(cb);
  window.addEventListener("storage", cb);
  return () => {
    listeners.delete(cb);
    window.removeEventListener("storage", cb);
  };
}

function readStored(): PillarSlug | null {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return isPillarSlug(value) ? value : null;
  } catch {
    return null;
  }
}

export function rememberPillar(slug: string) {
  if (!isPillarSlug(slug) || readStored() === slug) return;
  try {
    window.localStorage.setItem(STORAGE_KEY, slug);
  } catch {
    // Storage blocked: the choice lasts until reload via the onboarding default.
  }
  listeners.forEach((cb) => cb());
}

/** The pillar the user last chose, else the one implied by their onboarding answers. */
export function usePreferredPillar(): {
  pillar: PillarSlug | null;
  setPillar: (slug: PillarSlug) => void;
} {
  const { isSignedIn } = useAuth();
  const stored = useSyncExternalStore(subscribe, readStored, () => null);
  const { data: profile } = useQuery({
    queryKey: queryKeys.profile.current,
    queryFn: profileApi.get,
    staleTime: 5 * 60_000,
    enabled: !!isSignedIn && !stored,
  });
  const fallback = profile
    ? defaultPillarFor(profile.prep_context?.field, profile.target_roles ?? [])
    : null;
  const setPillar = useCallback((slug: PillarSlug) => rememberPillar(slug), []);
  return { pillar: stored ?? fallback, setPillar };
}
