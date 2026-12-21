import type { ReactNode } from "react";
import { CheckIcon, MinusIcon, PauseIcon, XIcon } from "@phosphor-icons/react";
import { Spinner, TONES } from "@/components/bits";
import type { ProjectState } from "@/lib/api";
import type { Progress, StepStatus } from "@/lib/progress";
import { cn } from "@/lib/utils";
import type { Tone } from "@/lib/vocabulary";

const STATES: Record<StepStatus, { label: string; tone: Tone }> = {
  done: { label: "Complete", tone: "ok" },
  active: { label: "In progress", tone: "busy" },
  failed: { label: "Stopped here", tone: "bad" },
  skipped: { label: "Cached", tone: "idle" },
  pending: { label: "Pending", tone: "idle" },
  waiting: { label: "Waiting", tone: "hold" },
};

function Marker({ status, number }: { status: StepStatus; number: number }) {
  return (
    <span
      aria-hidden
      className={cn(
        "relative grid size-7 place-items-center rounded-full border bg-card text-xs font-medium tabular-nums",
        status === "done" && "border-ok bg-ok text-white dark:text-black",
        status === "skipped" && "bg-muted text-muted-foreground",
        status === "active" &&
          "border-busy bg-busy text-white ring-4 ring-busy/10 dark:text-black",
        status === "waiting" && "border-hold/40 text-hold",
        status === "failed" && "border-bad bg-bad text-white dark:text-black",
        status === "pending" && "text-muted-foreground",
      )}
    >
      {status === "done" ? (
        <CheckIcon weight="bold" size={16} />
      ) : status === "skipped" ? (
        <MinusIcon size={14} />
      ) : status === "failed" ? (
        <XIcon weight="bold" size={14} />
      ) : status === "waiting" ? (
        <PauseIcon weight="fill" size={12} />
      ) : (
        number
      )}
    </span>
  );
}

/** A single current row carries the spinner or any decision the user needs to make. */
export function Steps({
  progress,
  state,
  id = "steps",
  title = state === "ready" ? "How this project was set up" : "Setup steps",
  listLabel = "Project setup steps",
  compact = false,
  waitingLabel,
  children,
}: {
  progress: Progress;
  state?: ProjectState;
  id?: string;
  title?: string;
  listLabel?: string;
  compact?: boolean;
  waitingLabel?: string;
  children?: ReactNode;
}) {
  return (
    <section
      id={id}
      aria-labelledby={id + "-heading"}
      className="min-w-0 scroll-mt-36 overflow-hidden rounded-xl border bg-card"
    >
      <div className="flex items-center justify-between gap-3 border-b px-4 py-4 sm:px-5">
        <h2 id={id + "-heading"} className="text-base font-semibold">
          {title}
        </h2>
        <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
          {progress.completed} of {progress.total} complete
        </span>
      </div>
      <ol aria-label={listLabel}>
        {progress.steps.map(({ name, about, status }, index) => {
          const { label, tone } = STATES[status];
          const current =
            status === "active" || status === "waiting" || status === "failed";
          return (
            <li
              key={name}
              data-step={index + 1}
              data-status={status}
              aria-current={current ? "step" : undefined}
              className={cn(
                "relative grid grid-cols-[1.75rem_minmax(0,1fr)_auto] items-center gap-x-2.5 gap-y-1 px-4 py-2.5 sm:gap-x-4 sm:px-5",
                !compact && "sm:py-4",
                current && "border-l-2 pl-[14px] sm:pl-[18px]",
                status === "active" && "border-busy bg-busy/[0.055]",
                status === "waiting" && "border-hold bg-hold/[0.055]",
                status === "failed" && "border-bad bg-bad/[0.055]",
              )}
            >
              <span
                className={cn(
                  "relative row-span-2 self-stretch",
                  !current && "max-sm:row-span-1",
                )}
              >
                {index > 0 && (
                  <span
                    aria-hidden
                    className={cn(
                      "absolute -top-2.5 left-1/2 h-2.5 w-px bg-border",
                      !compact && "sm:-top-4 sm:h-4",
                    )}
                  />
                )}
                {index < progress.steps.length - 1 && (
                  <span
                    aria-hidden
                    className={cn(
                      "absolute top-7 -bottom-2.5 left-1/2 w-px bg-border",
                      !compact && "sm:-bottom-4",
                    )}
                  />
                )}
                <Marker status={status} number={index + 1} />
              </span>
              <h3
                className={cn(
                  "text-sm leading-5 font-medium sm:text-[0.9375rem]",
                  status === "pending" && "text-muted-foreground",
                )}
              >
                {name}
              </h3>
              <span
                className={cn(
                  "inline-flex shrink-0 items-center gap-1.5 text-xs font-medium",
                  TONES[tone].text,
                  current && "font-semibold",
                )}
              >
                {status === "active" && (
                  <Spinner className="size-4 motion-reduce:animate-none" />
                )}
                {status === "waiting" && waitingLabel ? waitingLabel : label}
              </span>
              <p
                className={cn(
                  "col-span-2 col-start-2 text-[0.8125rem] leading-5 text-muted-foreground",
                  !current && "max-sm:sr-only",
                )}
              >
                {status === "skipped"
                  ? "Not needed this time. The template is already on this computer."
                  : about}
              </p>
              {current && children && (
                <div className="col-span-full mt-2 min-w-0 sm:col-start-2">
                  {children}
                </div>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
