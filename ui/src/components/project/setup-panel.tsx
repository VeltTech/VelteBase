"use client";

import { useState, type ReactNode } from "react";
import {
  ArrowClockwiseIcon,
  CaretDownIcon,
  CheckCircleIcon,
  XIcon,
} from "@phosphor-icons/react";
import { Activity } from "@/components/project/activity";
import { useProject } from "@/components/project/project-data";
import { ProgressSummary } from "@/components/project/progress-summary";
import { Steps } from "@/components/project/steps";
import { Button } from "@/components/ui/button";
import { dockerUnavailable, type Project } from "@/lib/api";
import type { Progress } from "@/lib/progress";
import { cn } from "@/lib/utils";
import { REQUESTS } from "@/lib/vocabulary";

export function ProjectSetup({
  project,
  progress,
  status,
  children,
}: {
  project: Project;
  progress: Progress;
  status: ReactNode;
  children: ReactNode;
}) {
  const { refresh, error } = useProject();
  const [refreshing, setRefreshing] = useState(false);
  const failed = project.state === "failed";
  const waiting =
    !project.host.worker || dockerUnavailable(project.host) || Boolean(error);
  const starting =
    project.events.find((e) => REQUESTS.includes(e.message))?.message ===
    "Start requested";
  const index = failed ? progress.failed : progress.active;
  const current = index < progress.total ? progress.steps[index] : null;
  const title = failed
    ? "Setup needs attention"
    : waiting
      ? "Setup on hold"
      : project.state === "queued"
        ? "Waiting for the worker…"
        : starting
          ? "Starting your project…"
          : "Setting up your project…";
  return (
    <div className="mx-auto max-w-[86rem]">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h1 className="min-w-0 text-3xl font-semibold tracking-tight break-words">
          {project.name}
        </h1>
        <Button
          variant="outline"
          size="sm"
          disabled={refreshing}
          aria-label="Refresh status"
          className="max-sm:size-8 max-sm:p-0"
          onClick={async () => {
            setRefreshing(true);
            try {
              await refresh();
            } finally {
              setRefreshing(false);
            }
          }}
        >
          <ArrowClockwiseIcon aria-hidden />
          <span className="hidden sm:inline">
            {refreshing ? "Refreshing…" : "Refresh status"}
          </span>
        </Button>
      </div>
      <ProgressSummary
        subject="Setup"
        progress={progress}
        title={title}
        clock={!failed}
      >
        {current ? (
          <>
            <span
              className={cn(
                "font-medium",
                failed ? "text-bad" : waiting ? "text-hold" : "text-busy",
              )}
            >
              Step {index + 1} of {progress.total}
            </span>
            <span className="mx-1.5" aria-hidden>
              ·
            </span>
            {current.name}
          </>
        ) : failed ? (
          "Review the setup details below."
        ) : project.position ? (
          "Queue position " + project.position
        ) : (
          "Your request is saved."
        )}
      </ProgressSummary>
      <div className="grid min-w-0 grid-cols-1 items-start gap-5 lg:grid-cols-[minmax(0,1.45fr)_minmax(20rem,1fr)]">
        <Steps progress={progress} state={project.state} />
        <div className="min-w-0 space-y-5">
          {status}
          <Activity project={project} />
          {!failed && !waiting && (
            <p className="text-xs leading-5 text-muted-foreground">
              This page updates automatically. You can leave it while setup
              runs.
            </p>
          )}
        </div>
      </div>
      <div className="mt-7 scroll-mt-36">{children}</div>
    </div>
  );
}

/** Keep the last step available when the overview becomes ready. */
export function SetupComplete({
  progress,
  dismiss,
}: {
  progress: Progress;
  dismiss: () => void;
}) {
  return (
    <div className="relative mb-5 rounded-lg border border-ok/25 bg-ok/5">
      <details className="group">
        <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 px-4 py-3 pr-14 text-sm">
          <CheckCircleIcon
            className="size-5 text-ok"
            weight="fill"
            aria-hidden
          />
          <span role="status" className="font-medium">
            Setup complete
          </span>
          <span className="text-muted-foreground">
            {progress.completed} of {progress.total} steps complete
          </span>
          <CaretDownIcon className="size-4 group-open:rotate-180" aria-hidden />
        </summary>
        <div className="px-3 pb-3">
          <Steps progress={progress} state="ready" />
        </div>
      </details>
      <Button
        className="absolute top-1.5 right-2"
        variant="ghost"
        size="icon-sm"
        aria-label="Dismiss setup summary"
        onClick={dismiss}
      >
        <XIcon aria-hidden />
      </Button>
    </div>
  );
}
