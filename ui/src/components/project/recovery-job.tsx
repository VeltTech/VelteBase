"use client";

import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import {
  ArrowClockwiseIcon,
  CaretDownIcon,
  CheckCircleIcon,
  XIcon,
} from "@phosphor-icons/react";
import { ActionButton } from "@/components/bits";
import { Bar, StepList } from "@/components/project/import-tracker";
import { Timer } from "@/components/project/status-panel";
import { Button } from "@/components/ui/button";
import { elapsed, parse } from "@/lib/format";
import {
  counted,
  isOpen,
  jobProgress,
  jobTitle,
  share,
  SUBJECT,
  took,
  type Job,
  type JobEvent,
} from "@/lib/recovery";
import { cn } from "@/lib/utils";

/** To the second: steps of a backup often finish within the same minute. */
const clock = (at: Date) =>
  at.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });

const KIND: Record<string, string> = {
  warning: "text-hold",
  error: "text-bad",
  step: "font-medium",
};

/** What the job said as it went, oldest first. Every line was written by
    Velte for this list: counts, names of steps and outcomes, never data or a
    secret. It keeps to the newest line while it grows, unless the reader has
    scrolled back. */
export function JobLog({
  events,
  open: opened = false,
  beside = false,
}: {
  events: JobEvent[];
  open?: boolean;
  /** Standing next to the steps where there is room, not under them. */
  beside?: boolean;
}) {
  const [open, setOpen] = useState(opened);
  const list = useRef<HTMLOListElement>(null);
  const following = useRef(true);
  useLayoutEffect(() => {
    const node = list.current;
    if (node && following.current) node.scrollTop = node.scrollHeight;
  }, [events.length, open]);
  if (!events.length) return null;
  const last = events[events.length - 1];
  return (
    <details
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
      className={cn(
        "group/log mt-4 min-w-0",
        beside && "border-t pt-1 @3xl:border-t-0 @3xl:pt-0",
      )}
    >
      <summary className="flex cursor-pointer list-none items-center gap-2 rounded-md py-2 text-sm [&::-webkit-details-marker]:hidden">
        <CaretDownIcon
          aria-hidden
          className="size-3.5 shrink-0 -rotate-90 text-muted-foreground transition-transform duration-150 ease-out group-open/log:rotate-0 motion-reduce:transition-none"
        />
        <span className="shrink-0 font-medium">Job log</span>
        <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
          {events.length} {events.length === 1 ? "line" : "lines"}
        </span>
        <span className="min-w-0 truncate text-xs text-muted-foreground group-open/log:hidden">
          {last.message}
        </span>
      </summary>
      <ol
        ref={list}
        aria-label="Job log"
        tabIndex={0}
        className={cn(
          "max-h-64 overflow-y-auto overscroll-contain rounded-lg bg-muted/40 p-1 text-[0.8125rem] leading-5 outline-none focus-visible:ring-3 focus-visible:ring-ring/30",
          beside && "@3xl:max-h-[23rem]",
        )}
        onScroll={(event) => {
          const node = event.currentTarget;
          following.current =
            node.scrollHeight - node.scrollTop - node.clientHeight < 28;
        }}
      >
        {events.map((event) => {
          const at = parse(event.time);
          return (
            <li
              key={event.id}
              className="grid grid-cols-[auto_minmax(0,1fr)] items-baseline gap-x-3 rounded-md px-2.5 py-1"
            >
              <time
                dateTime={event.time}
                className="font-mono text-[0.6875rem] text-muted-foreground tabular-nums"
              >
                {at ? clock(at) : ""}
              </time>
              <span
                className={cn("[overflow-wrap:anywhere]", KIND[event.kind])}
              >
                {event.kind === "warning" && (
                  <span className="sr-only">Warning: </span>
                )}
                {event.kind === "error" && (
                  <span className="sr-only">Error: </span>
                )}
                {event.message}
                {event.attempt > 1 && event.kind === "step" ? (
                  <span className="font-normal text-muted-foreground">
                    {" "}
                    (attempt {event.attempt})
                  </span>
                ) : null}
              </span>
            </li>
          );
        })}
      </ol>
    </details>
  );
}

/**
 * One backup, restore or verification as it happens, drawn the way an import
 * is: what it is doing and for how long, one bar for the whole job, every
 * step with only the one in hand opened, and the log beside the steps. It is
 * drawn from what Velte recorded, so reloading the page shows the same
 * picture.
 */
export function JobPanel({
  job,
  events,
  stale,
  workerOnline,
  canChange,
  pending,
  onRetry,
  onCancel,
  onDismiss,
  after,
}: {
  job: Job;
  events: JobEvent[];
  /** The page could not reach Velte, so this may be an old picture. */
  stale: boolean;
  workerOnline: boolean;
  canChange: boolean;
  pending: "retry" | "cancel" | null;
  onRetry: () => void;
  onCancel: () => void;
  onDismiss: () => void;
  /** Shown beside a finished job: what to do with its result. */
  after?: ReactNode;
}) {
  const progress = jobProgress(job, events, stale);
  const subject = SUBJECT[job.operation];
  const open = isOpen(job);
  const failed = job.state === "failed";
  const cancelled = job.state === "cancelled";
  const index = progress.steps.findIndex(
    ({ status }) =>
      status === "active" || status === "waiting" || status === "failed",
  );
  const current = progress.steps[index];
  const paused = current?.status === "waiting";
  const warned = [...events]
    .reverse()
    .find(
      (event) => event.kind === "warning" && event.attempt >= job.attempt - 1,
    );
  const lasted =
    job.finished && job.started
      ? (new Date(job.finished).getTime() - new Date(job.started).getTime()) /
        1000
      : null;
  const duration = lasted !== null ? took(lasted) : null;
  const numbers = counted(job);

  let detail: ReactNode = null;
  if (failed && job.error)
    detail = (
      <div
        role="alert"
        className="rounded-lg bg-bad/[0.07] px-3 py-2.5 text-sm leading-6"
      >
        <p className="font-semibold text-bad">Why it stopped</p>
        <p className="[overflow-wrap:anywhere]">{job.error.message}</p>
        {job.error.advice ? (
          <p className="mt-1 text-[0.8125rem] leading-5 text-muted-foreground [overflow-wrap:anywhere]">
            {job.error.advice}
          </p>
        ) : null}
        {canChange && (
          <ActionButton
            size="sm"
            variant="outline"
            className="mt-2.5"
            busy={pending === "retry"}
            busyLabel="Retrying…"
            icon={<ArrowClockwiseIcon aria-hidden />}
            onClick={onRetry}
          >
            Retry
          </ActionButton>
        )}
      </div>
    );
  else if (cancelled)
    detail = (
      <p role="status" className="text-sm">
        Cancelled. Nothing was published.
      </p>
    );
  else if (stale)
    detail = (
      <p className="text-sm">
        Showing the last confirmed step. Velte will check again automatically.
      </p>
    );
  else if (job.state === "cancelling")
    detail = (
      <p role="status" className="text-sm">
        Stopping at the next safe point…
      </p>
    );
  else if (job.state === "queued" || job.state === "waiting_for_dependency")
    detail = (
      <div role="status" className="text-sm leading-6">
        {warned ? (
          <p className="[overflow-wrap:anywhere]">{warned.message}</p>
        ) : null}
        <p className="text-muted-foreground">
          {!workerOnline
            ? "No Velte worker is running, so nothing will start. Start Velte's worker on this computer."
            : job.retryIn
              ? `It will be tried again by itself in ${took(job.retryIn)}.`
              : "Waiting for a worker to pick it up."}
        </p>
      </div>
    );
  else if (job.stale)
    detail = (
      <p role="status" className="text-sm leading-6">
        Nothing has been heard from the worker doing this for{" "}
        {took(job.quietFor ?? 0)}. If it has stopped, another worker takes over
        by itself and carries on from the last finished step.
      </p>
    );
  else if (open && numbers)
    detail = (
      // The count the step itself reports. The bar above moves with it.
      <p className="text-sm font-medium tabular-nums">{numbers}</p>
    );

  // Once the job is writing lines, the log stands beside the steps wherever
  // the panel is wide enough.
  const beside = events.length > 4;
  const contents = (
    <div className="@container">
      <div
        className={cn(
          beside &&
            "@3xl:grid @3xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] @3xl:items-start @3xl:gap-x-5",
        )}
      >
        <StepList
          progress={progress}
          label={subject + " steps"}
          waitingLabel={
            cancelled
              ? "Cancelled"
              : stale
                ? "Reconnecting"
                : job.state === "queued"
                  ? "Queued"
                  : job.stale
                    ? "No word"
                    : undefined
          }
        >
          {detail}
        </StepList>
        <JobLog events={events} open beside={beside} />
      </div>
    </div>
  );

  const actions = (
    <div className="mt-4 flex flex-wrap gap-2 empty:hidden">
      {open && canChange && job.state !== "cancelling" && (
        <ActionButton
          size="sm"
          variant="outline"
          busy={pending === "cancel"}
          busyLabel="Cancelling…"
          icon={<XIcon aria-hidden />}
          onClick={onCancel}
        >
          Cancel
        </ActionButton>
      )}
      {cancelled && canChange && (
        <ActionButton
          size="sm"
          variant="outline"
          busy={pending === "retry"}
          busyLabel="Starting…"
          icon={<ArrowClockwiseIcon aria-hidden />}
          onClick={onRetry}
        >
          Start it again
        </ActionButton>
      )}
      {!open && (
        <Button size="sm" variant="ghost" onClick={onDismiss}>
          Hide
        </Button>
      )}
    </div>
  );

  const frame = "mb-8 min-w-0 rounded-lg border bg-card px-5 py-5 sm:px-6";

  if (job.state === "succeeded")
    return (
      <section
        data-job={job.id}
        data-state={job.state}
        aria-label={subject + " progress"}
        className={frame}
      >
        <div
          role="status"
          className="flex flex-wrap items-center gap-x-2.5 gap-y-1 rounded-xl bg-ok/[0.08] px-3.5 py-3 text-sm"
        >
          <CheckCircleIcon
            aria-hidden
            weight="fill"
            className="size-5 text-ok"
          />
          <span className="font-semibold">{subject} complete</span>
          <span className="text-[0.8125rem] text-muted-foreground tabular-nums">
            {progress.total} of {progress.total} steps complete
            {duration ? " in " + duration : ""}
          </span>
          {after}
        </div>
        <details className="group/result mt-1">
          <summary className="flex w-fit cursor-pointer list-none items-center gap-1.5 rounded-md py-2 text-sm text-muted-foreground hover:text-foreground [&::-webkit-details-marker]:hidden">
            <CaretDownIcon
              aria-hidden
              className="size-3.5 -rotate-90 transition-transform duration-150 ease-out group-open/result:rotate-0 motion-reduce:transition-none"
            />
            Steps and log
          </summary>
          {contents}
        </details>
        {actions}
      </section>
    );

  return (
    <section
      data-job={job.id}
      data-state={job.state}
      aria-label={subject + " progress"}
      className={frame}
    >
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0" role="status" aria-atomic="true">
          <h2 className="text-base font-semibold tracking-[-0.01em]">
            {jobTitle(job, stale)}
          </h2>
          <p className="mt-0.5 text-sm text-muted-foreground">
            {current ? (
              <>
                <span
                  className={cn(
                    "font-medium tabular-nums",
                    failed ? "text-bad" : paused ? "text-hold" : "text-busy",
                  )}
                >
                  {failed ? "Stopped at step " : "Step "}
                  {index + 1} of {progress.total}
                </span>
                <span aria-hidden className="mx-1.5">
                  ·
                </span>
                {current.name}
                {job.attempt > 1
                  ? ` · attempt ${job.attempt} of ${job.attempts}`
                  : ""}
              </>
            ) : (
              "Waiting for the next update"
            )}
          </p>
        </div>
        {open && !stale ? (
          <Timer since={progress.since} />
        ) : lasted !== null ? (
          <p className="shrink-0 text-sm text-muted-foreground">
            <span className="max-sm:sr-only">After </span>
            <span className="font-mono font-medium text-foreground tabular-nums">
              {elapsed(lasted)}
            </span>
          </p>
        ) : null}
      </div>
      <Bar
        subject={subject}
        progress={progress}
        share={job.state === "running" && !stale ? (share(job) ?? 0) : 0}
        tone={failed ? "bad" : paused ? "hold" : "busy"}
      />
      {contents}
      {actions}
    </section>
  );
}
