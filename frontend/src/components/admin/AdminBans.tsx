"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Loader2, ShieldOff } from "lucide-react";
import { adminApi } from "@/lib/api";
import { AdminGate } from "@/components/admin/AdminGate";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

const DURATIONS: { value: string; label: string }[] = [
  { value: "60", label: "1 hour" },
  { value: "1440", label: "1 day" },
  { value: "10080", label: "7 days" },
  { value: "43200", label: "30 days" },
  { value: "permanent", label: "Permanent" },
];

function errorDetail(error: unknown): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && typeof detail[0]?.msg === "string") return detail[0].msg;
  return "The request failed.";
}

export function AdminBans() {
  return (
    <AdminGate section="bans" deniedMessage="Abuse bans are limited to administrators.">
      <BanList />
    </AdminGate>
  );
}

function BanList() {
  const qc = useQueryClient();
  const [subject, setSubject] = useState("");
  const [reason, setReason] = useState("");
  const [duration, setDuration] = useState("1440");

  const bans = useQuery({ queryKey: ["admin-bans"], queryFn: adminApi.listBans });
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin-bans"] });

  const create = useMutation({
    mutationFn: () =>
      adminApi.createBan(
        duration === "permanent"
          ? { subject: subject.trim(), reason: reason.trim(), permanent: true }
          : { subject: subject.trim(), reason: reason.trim(), duration_minutes: Number(duration) }
      ),
    onSuccess: () => {
      setSubject("");
      setReason("");
      refresh();
    },
  });
  const lift = useMutation({ mutationFn: adminApi.liftBan, onSuccess: refresh });

  return (
    <>
      <div className="mb-6">
        <div className="mb-1 flex items-center gap-2">
          <Ban className="h-5 w-5 text-primary" />
          <h1 className="text-2xl font-bold tracking-tight">Abuse bans</h1>
        </div>
        <p className="max-w-2xl text-sm text-muted-foreground">
          Active scraping bans, newest first. Lifting a ban also resets the subject&apos;s strike count.
        </p>
      </div>

      <Card className="mb-6 p-5">
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          <label className="space-y-1">
            <span className="text-xs font-semibold uppercase text-muted-foreground">Subject</span>
            <Input
              placeholder="ip:203.0.113.7 or user:user_abc"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
              className="w-72"
              required
              minLength={4}
            />
          </label>
          <label className="space-y-1">
            <span className="text-xs font-semibold uppercase text-muted-foreground">Reason</span>
            <Input value={reason} onChange={(e) => setReason(e.target.value)} className="w-56" required maxLength={200} />
          </label>
          <label className="space-y-1">
            <span className="text-xs font-semibold uppercase text-muted-foreground">Duration</span>
            <select
              value={duration}
              onChange={(e) => setDuration(e.target.value)}
              className="block h-9 rounded-md border bg-background px-2 text-sm"
            >
              {DURATIONS.map((d) => (
                <option key={d.value} value={d.value}>
                  {d.label}
                </option>
              ))}
            </select>
          </label>
          <Button type="submit" disabled={create.isPending || subject.trim().length < 4 || !reason.trim()}>
            {create.isPending && <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />}
            Ban
          </Button>
        </form>
        {create.isError && (
          <p role="alert" className="mt-2 text-sm text-rose-600">
            {errorDetail(create.error)}
          </p>
        )}
      </Card>

      {bans.isLoading ? (
        <div className="flex items-center gap-2 py-8 text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading bans...
        </div>
      ) : (bans.data?.length ?? 0) === 0 ? (
        <Card className="p-10 text-center text-sm text-muted-foreground">No active bans.</Card>
      ) : (
        <div className="space-y-2">
          {bans.data!.map((b) => (
            <Card key={b.id} className="flex flex-wrap items-center gap-3 p-4">
              <div className="min-w-0 flex-1">
                <p className="font-mono text-sm">{b.subject}</p>
                <p className="text-xs text-muted-foreground">
                  {b.reason} · {b.strikes} strike{b.strikes === 1 ? "" : "s"} ·{" "}
                  {b.permanent
                    ? "permanent"
                    : b.banned_until
                      ? `until ${new Date(b.banned_until).toLocaleString()}`
                      : "not active"}
                  {b.last_path && ` · last ${b.last_path}`}
                </p>
              </div>
              <Button
                size="sm"
                variant="outline"
                className="gap-1.5"
                disabled={lift.isPending && lift.variables === b.id}
                onClick={() => {
                  if (window.confirm(`Lift the ban on ${b.subject}?`)) lift.mutate(b.id);
                }}
              >
                <ShieldOff className="h-3.5 w-3.5" /> Lift
              </Button>
            </Card>
          ))}
        </div>
      )}
      {lift.isError && (
        <p role="alert" className="mt-2 text-sm text-rose-600">
          {errorDetail(lift.error)}
        </p>
      )}
    </>
  );
}
