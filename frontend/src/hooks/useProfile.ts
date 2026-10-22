"use client";

import { useQuery } from "@tanstack/react-query";
import { profileApi } from "@/lib/api";
import { queryKeys } from "@/lib/query-keys";

export function useProfile() {
  return useQuery({
    queryKey: queryKeys.profile.current,
    queryFn: profileApi.get,
    staleTime: 5 * 60_000,
  });
}
