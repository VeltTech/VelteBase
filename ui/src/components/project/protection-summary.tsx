"use client";

import Link from "next/link";
import { ArrowRightIcon, ShieldCheckIcon } from "@phosphor-icons/react";
import { Pill } from "@/components/bits";
import { usePoll } from "@/hooks/use-poll";
import { api, projectPath } from "@/lib/api";
import { moment } from "@/lib/format";
import {
  ago,
  PROTECTION,
  type Backups,
  type LimitedBackups,
} from "@/lib/recovery";

/**
 * One line on the project's Overview: is this project backed up, when last,
 * when next. It stays out of the way until Velte answers, and says nothing
 * on a Velte that does not have backups yet.
 */
export function ProtectionSummary({ projectRef }: { projectRef: string }) {
  const found = usePoll<Backups | LimitedBackups>(
    "protection:" + projectRef,
    () => api<Backups | LimitedBackups>(`projects/${projectRef}/backups`),
    30000,
  );
  if (!found.data) return null;
  const { protection } = found.data;
  const word = PROTECTION[protection.status];
  const last = protection.last;
  const next = protection.schedule.enabled
    ? "nextUtc" in protection.schedule
      ? protection.schedule.nextUtc
      : protection.schedule.next
    : null;
  return (
    <section
      aria-labelledby="protection-summary-title"
      className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-3 rounded-lg border bg-card px-5 py-4 sm:px-6"
    >
      <div className="flex items-center gap-3">
        <ShieldCheckIcon aria-hidden className="size-5 text-muted-foreground" />
        <h2 id="protection-summary-title" className="text-base font-medium">
          Protection
        </h2>
        <Pill tone={word.tone}>{word.label}</Pill>
      </div>
      <p className="min-w-0 flex-1 basis-64 text-sm text-muted-foreground">
        {last
          ? "Last good backup " +
            ("ageSeconds" in last ? ago(last.ageSeconds) : moment(last.created)) +
            "."
          : "No backup has been made yet."}{" "}
        {next ? "Next " + moment(next) + "." : "No schedule is on."}
        {protection.reasons[0] && protection.status !== "protected" ? (
          <span className="block text-foreground [overflow-wrap:anywhere]">
            {protection.reasons[0]}
          </span>
        ) : null}
      </p>
      <Link
        href={projectPath(projectRef) + "&view=backups"}
        className="inline-flex shrink-0 items-center gap-1 text-sm text-link underline underline-offset-4 hover:no-underline"
      >
        Backups &amp; Recovery
        <ArrowRightIcon aria-hidden className="size-3.5" />
      </Link>
    </section>
  );
}
