"use client";

import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  CaretDownIcon,
  CheckCircleIcon,
  CheckIcon,
  MagnifyingGlassIcon,
  PauseIcon,
  XIcon,
} from "@phosphor-icons/react";
import { Spinner } from "@/components/bits";
import { Timer } from "@/components/project/status-panel";
import { elapsed } from "@/lib/format";
import { readLine } from "@/lib/import-log";
import {
  importProgress,
  stepShare,
  type ImportJob,
} from "@/lib/import-progress";
import type { Progress, StepStatus } from "@/lib/progress";
import { cn } from "@/lib/utils";

type Tone = "busy" | "ok" | "bad" | "hold";

/** One bar for the whole copy. A step that counts its work fills its own
    share of the bar as it goes, so the bar never moves on a guess. */
export function Bar({
  subject,
  progress,
  share,
  tone,
}: {
  subject: string;
  progress: Progress;
  share: number;
  tone: Tone;
}) {
  const fill = useRef<HTMLSpanElement>(null);
  const reached = Math.min(1, (progress.completed + share) / progress.total);
  useLayoutEffect(() => {
    // Set on the element itself: the page's policy refuses style attributes.
    if (fill.current)
      fill.current.style.translate = (reached - 1) * 100 + "% 0";
  }, [reached]);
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
      className="mt-4 h-1.5 overflow-hidden rounded-full bg-muted"
    >
      <span
        ref={fill}
        className={cn(
          "block h-full -translate-x-full rounded-full transition-[translate,background-color] duration-500 ease-out motion-reduce:transition-none",
          tone === "busy" && "bg-busy",
          tone === "ok" && "bg-ok",
          tone === "bad" && "bg-bad",
          tone === "hold" && "bg-hold",
        )}
      />
    </div>
  );
}

const SAID: Record<StepStatus, string> = {
  done: "Complete",
  active: "In progress",
  failed: "Stopped here",
  skipped: "Not needed",
  pending: "Not started",
  waiting: "Waiting",
};

export function Mark({
  status,
  number,
}: {
  status: StepStatus;
  number: number;
}) {
  if (status === "active")
    return (
      <span className="grid size-5 shrink-0 place-items-center text-busy">
        <Spinner className="size-[18px] motion-reduce:animate-none" />
      </span>
    );
  return (
    <span
      aria-hidden
      className={cn(
        "grid size-5 shrink-0 place-items-center rounded-full text-[0.6875rem] font-medium tabular-nums",
        status === "done" && "bg-ok/15 text-ok",
        status === "failed" && "bg-bad text-white dark:text-black",
        status === "waiting" && "bg-hold/15 text-hold",
        (status === "pending" || status === "skipped") &&
          "text-muted-foreground ring-1 ring-border ring-inset",
      )}
    >
      {status === "done" ? (
        <CheckIcon weight="bold" size={12} />
      ) : status === "failed" ? (
        <XIcon weight="bold" size={11} />
      ) : status === "waiting" ? (
        <PauseIcon weight="fill" size={10} />
      ) : (
        number
      )}
    </span>
  );
}

/** Every step on one line. Only the step in hand opens up, to say what it is
    doing and to hold whatever needs an answer. */
export function StepList({
  progress,
  label,
  waitingLabel,
  children,
}: {
  progress: Progress;
  label: string;
  waitingLabel?: string;
  children?: ReactNode;
}) {
  return (
    <ol aria-label={label} className="mt-4 rounded-xl bg-muted/60 p-1.5">
      {progress.steps.map(({ name, about, status }, index) => {
        const current =
          status === "active" || status === "waiting" || status === "failed";
        const said =
          status === "waiting" && waitingLabel ? waitingLabel : SAID[status];
        return (
          <li
            key={name}
            data-step={index + 1}
            data-status={status}
            aria-current={current ? "step" : undefined}
            className={cn(
              "rounded-lg px-2.5",
              current
                ? "my-1 bg-card py-3 shadow-[0_1px_2px_#0000000a,0_4px_14px_-6px_#00000014] ring-1 ring-foreground/[0.06] first:mt-0 last:mb-0"
                : "py-1.5",
            )}
          >
            <div className="flex items-center gap-3">
              <Mark status={status} number={index + 1} />
              <h3
                className={cn(
                  "min-w-0 flex-1 text-sm leading-5",
                  current && "font-semibold",
                  status === "pending" && "text-muted-foreground",
                )}
              >
                {name}
              </h3>
              <span
                className={cn(
                  "shrink-0 text-xs font-medium",
                  status === "failed" && "text-bad",
                  status === "waiting" && "text-hold",
                  (!current || status === "active") && "sr-only",
                )}
              >
                {said}
              </span>
            </div>
            {current && (
              <div className="mt-1 min-w-0 animate-rise motion-reduce:animate-none sm:pl-8">
                <p className="text-[0.8125rem] leading-5 text-muted-foreground">
                  {about}
                </p>
                {children && <div className="mt-3 min-w-0">{children}</div>}
              </div>
            )}
          </li>
        );
      })}
    </ol>
  );
}

const clock = (seconds: number) =>
  new Date(seconds * 1000).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });

/** What the copy has done so far, oldest first, the way it happened. It keeps
    to the newest line while it grows, unless the reader has scrolled back. */
function TransferLog({
  find,
  lines,
  stamps,
  beside,
}: {
  /** What the search field offers to find. */
  find: string;
  /** Standing next to the steps where there is room, not under them. */
  beside: boolean;
  lines: string[];
  stamps?: number[];
}) {
  const [open, setOpen] = useState(true);
  const [sought, setSought] = useState("");
  const list = useRef<HTMLOListElement>(null);
  const following = useRef(true);
  const timed = stamps?.length === lines.length;
  const entries = useMemo(
    () => lines.map((line, at) => ({ ...readLine(line), at })),
    [lines],
  );
  const wanted = sought.trim().toLowerCase();
  const shown = wanted
    ? entries.filter((entry) => entry.text.toLowerCase().includes(wanted))
    : entries;
  useLayoutEffect(() => {
    const node = list.current;
    if (node && following.current) node.scrollTop = node.scrollHeight;
  }, [shown.length, open]);
  if (!lines.length) return null;
  return (
    <details
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
      className={cn(
        "group/log mt-4 min-w-0 border-t pt-1",
        beside && "@3xl:border-t-0 @3xl:pt-0",
      )}
    >
      <summary className="flex cursor-pointer list-none items-center gap-2 rounded-md py-2 text-sm [&::-webkit-details-marker]:hidden">
        <CaretDownIcon
          aria-hidden
          className="size-3.5 shrink-0 -rotate-90 text-muted-foreground transition-transform duration-150 ease-out group-open/log:rotate-0 motion-reduce:transition-none"
        />
        <span className="shrink-0 font-medium">Transfer log</span>
        <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
          {lines.length.toLocaleString("en")}{" "}
          {lines.length === 1 ? "line" : "lines"}
        </span>
        <span className="min-w-0 truncate text-xs text-muted-foreground group-open/log:hidden">
          {entries.at(-1)?.text}
        </span>
      </summary>
      {entries.length > 8 && (
        <label className="relative mt-1 mb-2 block max-w-xs">
          <span className="sr-only">Find in the transfer log</span>
          <MagnifyingGlassIcon
            aria-hidden
            className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground"
          />
          <input
            type="search"
            value={sought}
            placeholder={find}
            autoComplete="off"
            spellCheck={false}
            className="h-8 w-full rounded-lg border border-input bg-background pr-2.5 pl-8 text-[0.8125rem] outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/30"
            onChange={(event) => {
              following.current = true;
              setSought(event.target.value);
            }}
          />
        </label>
      )}
      <ol
        ref={list}
        aria-label="Transfer log"
        tabIndex={0}
        className={cn(
          "max-h-60 overflow-y-auto overscroll-contain rounded-lg bg-muted/40 p-1 text-[0.8125rem] leading-5 outline-none focus-visible:ring-3 focus-visible:ring-ring/30",
          beside && "@3xl:max-h-[23rem]",
        )}
        onScroll={(event) => {
          const node = event.currentTarget;
          following.current =
            node.scrollHeight - node.scrollTop - node.clientHeight < 28;
        }}
      >
        {shown.map((entry) => (
          <li
            key={entry.at}
            className={cn(
              "grid items-baseline gap-x-3 rounded-md px-2.5 py-1",
              "grid-cols-[minmax(0,1fr)_auto]",
              timed && "sm:grid-cols-[auto_minmax(0,1fr)_auto]",
            )}
          >
            {timed && (
              <time
                dateTime={new Date(stamps![entry.at] * 1000).toISOString()}
                className="font-mono text-[0.6875rem] text-muted-foreground tabular-nums max-sm:hidden"
              >
                {clock(stamps![entry.at])}
              </time>
            )}
            <span
              className={cn(
                "min-w-0 [overflow-wrap:anywhere]",
                entry.kind === "good" && "font-medium text-ok",
              )}
            >
              {entry.name ? (
                <>
                  <span className="text-muted-foreground">{entry.verb} </span>
                  <span className="font-mono text-xs">{entry.name}</span>
                </>
              ) : (
                entry.text
              )}
            </span>
            <span className="text-right whitespace-nowrap text-muted-foreground tabular-nums">
              {entry.amount}
            </span>
          </li>
        ))}
        {!shown.length && (
          <li className="px-2.5 py-3 text-muted-foreground">
            No line mentions “{sought.trim()}”.
          </li>
        )}
      </ol>
    </details>
  );
}

export function ImportTracker({
  job,
  stale = false,
  children,
}: {
  job: ImportJob;
  stale?: boolean;
  children?: ReactNode;
}) {
  const progress = importProgress(job, stale);
  const panel = useRef<HTMLElement>(null);
  useEffect(() => {
    // The password form and the approval panel disappear after submission.
    // Bring the tracker back into view once, never on each table or log line.
    if (job.state !== "checking" && job.state !== "copying") return;
    const node = panel.current;
    if (!node) return;
    const box = node.getBoundingClientRect();
    if (box.top < 48 || box.bottom > window.innerHeight) {
      node.scrollIntoView({ block: "start" });
    }
  }, [job.state]);
  const index = Math.max(progress.active, progress.failed);
  const current = progress.steps[index];
  const files = job.kind === "files";
  const subject = files ? "Storage copy" : "Database copy";
  const cancelled = job.state === "cancelled";
  const failed = job.state === "failed";
  const paused = current?.status === "waiting";
  const took =
    job.finishedAt && job.startedAt
      ? elapsed(job.finishedAt - job.startedAt)
      : null;
  const title = failed
    ? subject + " stopped"
    : cancelled
      ? "Import cancelled"
      : stale
        ? "Reconnecting to Velte…"
        : job.state === "review"
          ? "Waiting for your approval"
          : job.state === "checking"
            ? "Checking the source…"
            : files
              ? "Copying storage files…"
              : "Copying the database…";
  // Once the copy is writing lines, the log stands beside the steps wherever
  // the panel is wide enough. A review keeps the whole width for its answers.
  const beside = job.state !== "review" && job.lines.length > 4;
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
                : job.state === "review"
                  ? "Needs your answer"
                  : undefined
          }
        >
          {failed ? (
            <div
              role="alert"
              className="rounded-lg bg-bad/[0.07] px-3 py-2.5 text-sm leading-6"
            >
              <p className="font-semibold text-bad">Why it stopped</p>
              <p className="[overflow-wrap:anywhere]">{job.error}</p>
              <p className="mt-1 text-[0.8125rem] leading-5 text-muted-foreground">
                {files
                  ? "Files copied so far stay here. Copying again carries on from them."
                  : "Nothing was kept. The copy is all or nothing, so this project is as it was before."}
              </p>
            </div>
          ) : cancelled ? (
            <p role="status" className="text-sm">
              No data was written.
            </p>
          ) : stale ? (
            <p className="text-sm">
              Showing the last confirmed step. Velte will check again
              automatically.
            </p>
          ) : (
            children
          )}
        </StepList>
        <TransferLog
          find={files ? "Find a bucket" : "Find a table"}
          lines={job.lines}
          stamps={job.stamps}
          beside={beside}
        />
      </div>
    </div>
  );

  if (job.state === "done")
    return (
      <details className="group/result mt-4">
        <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-2.5 gap-y-1 rounded-xl bg-ok/[0.08] px-3.5 py-3 text-sm [&::-webkit-details-marker]:hidden">
          <CheckCircleIcon
            aria-hidden
            weight="fill"
            className="size-5 text-ok"
          />
          <span role="status" className="font-semibold">
            {subject} complete
          </span>
          <span className="text-[0.8125rem] text-muted-foreground tabular-nums">
            {progress.total} of {progress.total} steps complete
            {took ? " in " + took : ""}
          </span>
          <CaretDownIcon
            aria-hidden
            className="ml-auto size-4 text-muted-foreground transition-transform duration-150 ease-out group-open/result:rotate-180 motion-reduce:transition-none"
          />
        </summary>
        {contents}
      </details>
    );

  return (
    <section
      ref={panel}
      aria-label={subject + " progress"}
      className="min-w-0 scroll-mt-16 lg:scroll-mt-4"
    >
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0" role="status" aria-atomic="true">
          <h2 className="text-base font-semibold tracking-[-0.01em]">
            {title}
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
              </>
            ) : (
              "Waiting for the next update"
            )}
          </p>
        </div>
        {!failed && !cancelled && progress.since ? (
          <Timer since={progress.since} />
        ) : took ? (
          <p className="shrink-0 text-sm text-muted-foreground">
            <span className="max-sm:sr-only">After </span>
            <span className="font-mono font-medium text-foreground tabular-nums">
              {took}
            </span>
          </p>
        ) : null}
      </div>
      <Bar
        subject={subject}
        progress={progress}
        share={failed || cancelled ? 0 : stepShare(job)}
        tone={failed ? "bad" : paused ? "hold" : "busy"}
      />
      {contents}
    </section>
  );
}
