"use client";

import { useQuery } from "@tanstack/react-query";
import { Activity, Loader2 } from "lucide-react";
import { adminApi } from "@/lib/api";
import { Card } from "@/components/ui/card";

const ACTION_LABELS = { visit: "Visited", practice: "Practiced", mock: "Mock interview", export: "Exported resume" };

// null means the cohort's window hasn't finished (or predates tracking), so it's unknown.
function pct(part: number | null, whole: number) {
  return whole && part !== null ?  `${Math.round((part / whole) * 100)}%` : "-";
}

export function AdminRetention() {
  const me = useQuery({ queryKey: ["admin-me"], queryFn: adminApi.me });
  const retention = useQuery({
    queryKey: ["admin-retention"],
    queryFn: () => adminApi.retention(8),
    enabled: me.data?.is_admin === true,
  });

  if (!me.data?.is_admin) return null;
  const data = retention.data;

  return (
    <div className="container mx-auto max-w-5xl px-6 pb-10">
      <Card className="p-5">
        <div className="mb-4">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-primary" />
            <h2 className="text-lg font-semibold tracking-tight">Retention</h2>
          </div>
          <p className="text-sm text-muted-foreground">
            Signed-in activity by UTC day, staff and seed accounts excluded.
            {data?.tracking_since ? ` Tracking since ${data.tracking_since}.` : " No activity recorded yet."}
          </p>
        </div>

        {retention.isLoading ? (
          <div className="flex items-center gap-2 py-6 text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" /> Loading...
          </div>
        ) : retention.isError || !data ? (
          <p role="alert" className="text-sm text-destructive">
            Could not load retention.
          </p>
        ) : (
          <div className="grid gap-6 lg:grid-cols-2">
            <div>
              <div className="mb-4 grid grid-cols-3 gap-3 text-center">
                {(
                  [
                    ["Today", data.dau],
                    ["7 days", data.wau],
                    ["30 days", data.mau],
                  ] as const
                ).map(([label, n]) => (
                  <div key={label} className="rounded-md border p-3">
                    <div className="text-2xl font-semibold tabular-nums">{n}</div>
                    <div className="text-xs text-muted-foreground">Active, {label}</div>
                  </div>
                ))}
              </div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                Last 30 days
              </h3>
              <table className="w-full text-sm">
                <tbody>
                  {(Object.keys(ACTION_LABELS) as (keyof typeof ACTION_LABELS)[]).map((a) => (
                    <tr key={a} className="border-b last:border-0">
                      <td className="py-1 pr-2">{ACTION_LABELS[a]}</td>
                      <td className="py-1 text-right tabular-nums">{data.actions_30d[a].users} users</td>
                      <td className="py-1 text-right tabular-nums text-muted-foreground">
                        {data.actions_30d[a].total} times
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                Signup cohorts (by week)
              </h3>
              {data.cohorts.length === 0 ? (
                <p className="text-sm text-muted-foreground">No signups in the last 8 weeks</p>
              ) : (
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-xs text-muted-foreground">
                      <th className="py-1 font-medium">Week</th>
                      <th className="py-1 text-right font-medium">Signups</th>
                      <th className="py-1 text-right font-medium" title="Practiced, did a mock or exported">
                        Activated
                      </th>
                      <th className="py-1 text-right font-medium" title="Active on days 1-7 after signup">
                        Week 1
                      </th>
                      <th className="py-1 text-right font-medium" title="Active on days 8-30 after signup">
                        Month 1
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.cohorts.map((c) => (
                      <tr key={c.week} className="border-b last:border-0 tabular-nums">
                        <td className="py-1">{c.week}</td>
                        <td className="py-1 text-right">{c.signups}</td>
                        <td className="py-1 text-right">{pct(c.activated, c.signups)}</td>
                        <td className="py-1 text-right">{pct(c.returned_week1, c.signups)}</td>
                        <td className="py-1 text-right">{pct(c.returned_month1, c.signups)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
