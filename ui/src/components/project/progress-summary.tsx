"use client";
import { useState, type ReactNode } from "react";
import { PushPinIcon } from "@phosphor-icons/react";
import { Timer } from "@/components/project/status-panel";
import { Button } from "@/components/ui/button";
import type { Progress } from "@/lib/progress";
import { cn } from "@/lib/utils";

function Meter({ progress, subject }: { progress: Progress; subject: string }) {
  return (
    <div
      role="progressbar"
      aria-label={subject + " progress"}
      aria-valuemin={0}
      aria-valuemax={progress.total}
      aria-valuenow={progress.completed}
      aria-valuetext={
        progress.completed + " of " + progress.total + " steps finished"
      }
      className="mt-3 flex gap-1.5"
    >
      {progress.steps.slice(0, progress.total).map(({ name, status }) => (
        <span
          key={name}
          title={name}
          className={cn(
            "h-1.5 flex-1 rounded-full bg-muted transition-colors",
            (status === "done" || status === "skipped") && "bg-ok",
            status === "active" && "bg-busy",
            status === "failed" && "bg-bad",
            status === "waiting" && "bg-hold",
          )}
        />
      ))}
    </div>
  );
}

export function ProgressSummary({
  subject,
  progress,
  title,
  clock,
  children,
}: {
  subject: string;
  progress: Progress;
  title: string;
  clock: boolean;
  children: ReactNode;
}) {
  const [pinned, setPinned] = useState(true);
  const pinLabel = "Pin " + subject.toLowerCase() + " progress";
  return (
    <section
      aria-label={subject + " summary"}
      data-pinned={pinned}
      className={cn(
        "mb-5 rounded-xl border bg-card px-4 py-3 sm:px-5 sm:py-4",
        pinned && "sticky top-12 z-20 shadow-[0_2px_6px_#00000006]",
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0" role="status" aria-atomic="true">
          <h2 className="text-sm font-semibold sm:text-base">{title}</h2>
          <p className="mt-1 text-xs leading-5 text-muted-foreground sm:text-sm">
            {children}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2 sm:gap-4">
          {clock && progress.since && <Timer since={progress.since} />}
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-label={pinLabel}
            aria-pressed={pinned}
            title={
              pinned
                ? "Unpin " + subject.toLowerCase() + " progress"
                : pinLabel + " while scrolling"
            }
            className="max-sm:size-8 max-sm:p-0 aria-pressed:bg-muted"
            onClick={() => setPinned(!pinned)}
          >
            <PushPinIcon aria-hidden weight={pinned ? "fill" : "regular"} />
            <span className="hidden sm:inline">
              {pinned ? "Pinned" : "Pin"}
            </span>
          </Button>
        </div>
      </div>
      <Meter subject={subject} progress={progress} />
    </section>
  );
}
