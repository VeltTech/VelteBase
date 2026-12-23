"use client";

import Link from "next/link";
import { ArrowRightIcon, ShieldCheckIcon, ShieldWarningIcon } from "@phosphor-icons/react";
import { usePoll } from "@/hooks/use-poll";
import { api, projectPath } from "@/lib/api";
import { moment } from "@/lib/format";
import { ago, PROTECTION, type Backups, type LimitedBackups } from "@/lib/recovery";
import { cn } from "@/lib/utils";

export function useProtection(projectRef: string) {
  const found = usePoll<Backups | LimitedBackups>(
    "protection:" + projectRef,
    () => api<Backups | LimitedBackups>(`projects/${projectRef}/backups`),
    30000,
  );
  const data = found.error ? null : found.data;
  const full = data && !data.limited ? data.protection : null;
  return {
    protection: data?.protection,
    full,
    missingKey: full && !full.keys.ready,
    loading: found.loading,
  };
}

/** Service health and backup coverage are independent. Never imply coverage
 * when the status request failed, even if the last response was healthy. */
export function ProtectionSummary({ projectRef }: { projectRef: string }) {
  const { protection, full, missingKey, loading } = useProtection(projectRef);
  const covered = protection?.status === "protected";
  const Icon = covered ? ShieldCheckIcon : ShieldWarningIcon;
  const last = protection?.last;
  const schedule = protection?.schedule;
  const next = schedule?.enabled ? full?.schedule.nextUtc ?? schedule.next : null;
  const status = protection
    ? PROTECTION[protection.status].label
    : loading ? "Checking…" : "Status unavailable";
  return (
    <Link
      href={projectPath(projectRef) + "&view=backups"}
      aria-label={`Backups & Recovery · ${status}`}
      className={cn(
        "mt-4 flex items-center gap-3 rounded-lg border px-3.5 py-3 text-sm transition-colors hover:bg-muted/60",
        !covered && !loading && "border-hold/30 bg-hold/5",
      )}
    >
      <Icon aria-hidden className={cn("size-5 shrink-0", covered ? "text-ok" : "text-hold")} />
      <span className="min-w-0 flex-1">
        <span className="block font-medium">Backups · {status}</span>
        <span className="block text-xs leading-5 text-muted-foreground [overflow-wrap:anywhere]">
          {missingKey ? "Set up a recovery key to enable backups."
            : !protection ? "Backups & Recovery"
            : !covered && protection.reasons[0] ? protection.reasons[0]
            : last ? "Last backup " + (full?.last ? ago(full.last.ageSeconds) : moment(last.created)) +
              (next ? " · Next " + moment(next) : schedule?.enabled ? "" : " · No schedule")
            : "No backup has been made yet."}
        </span>
      </span>
      <ArrowRightIcon aria-hidden className="size-4 shrink-0" />
    </Link>
  );
}
