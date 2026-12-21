"use client";

import {
  useEffect,
  useRef,
  useState,
  type ComponentProps,
  type ReactNode,
} from "react";
import { CheckIcon, CopyIcon, WarningIcon } from "@phosphor-icons/react";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { useToast } from "@/components/toast";
import type { LiveState } from "@/lib/api";
import { cn } from "@/lib/utils";
import { LIVE, type Tone } from "@/lib/vocabulary";

/** Each tone is always shown with a word next to it, never colour alone. */
export const TONES: Record<Tone, { text: string; soft: string; dot: string }> =
  {
    ok: { text: "text-ok", soft: "bg-ok/10", dot: "bg-ok" },
    busy: { text: "text-busy", soft: "bg-busy/10", dot: "bg-busy" },
    bad: { text: "text-bad", soft: "bg-bad/10", dot: "bg-bad" },
    hold: { text: "text-hold", soft: "bg-hold/12", dot: "bg-hold" },
    idle: { text: "text-idle", soft: "bg-idle/12", dot: "bg-idle" },
  };

export function Pill({
  tone,
  live = false,
  children,
  className,
}: {
  tone: Tone;
  /** Show the activity indicator while something is in progress. */
  live?: boolean;
  children: ReactNode;
  className?: string;
}) {
  const colors = TONES[tone];
  return (
    <span
      className={cn(
        "inline-flex h-6 shrink-0 items-center gap-1.5 rounded-full px-2.5 text-xs font-semibold whitespace-nowrap",
        colors.soft,
        colors.text,
        className,
      )}
    >
      {live ? (
        <Spinner className="-ml-0.5 size-3" />
      ) : (
        <span aria-hidden className={cn("size-1.5 rounded-full", colors.dot)} />
      )}
      {children}
    </span>
  );
}

export function StatusBadge({
  state,
  className,
  animate = true,
}: {
  state: LiveState;
  className?: string;
  animate?: boolean;
}) {
  const word = LIVE[state];
  return (
    <Pill
      tone={word.tone}
      live={
        animate &&
        (state === "queued" ||
          state === "provisioning" ||
          state === "pausing" ||
          state === "deleting")
      }
      className={className}
    >
      {word.label}
    </Pill>
  );
}

// Eight spokes, the brightest leading and the rest fading behind it.
const SPOKES = [1, 0.16, 0.28, 0.4, 0.52, 0.64, 0.76, 0.88];

/** The activity indicator: work is under way and its length is not known.
    It takes the colour of the text around it. */
export function Spinner({ className }: { className?: string }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.7"
      strokeLinecap="round"
      className={cn("activity size-4 shrink-0 animate-activity", className)}
    >
      {SPOKES.map((opacity, spoke) => (
        <line
          key={spoke}
          x1="12"
          y1="2.9"
          x2="12"
          y2="7.4"
          opacity={opacity}
          transform={`rotate(${spoke * 45} 12 12)`}
        />
      ))}
    </svg>
  );
}

const SWAP =
  "col-start-1 row-start-1 transition-[opacity,filter,scale] duration-200 ease-out";

/** A button for work that takes time. While `busy`, the activity indicator
    takes the icon's place and the label says what is happening. The button
    keeps its size and its colour, and cannot be pressed a second time. */
export function ActionButton({
  busy = false,
  busyLabel,
  icon,
  children,
  disabled,
  onClick,
  type,
  className,
  ...props
}: ComponentProps<typeof Button> & {
  busy?: boolean;
  /** What is happening, for example "Pausing…". */
  busyLabel: string;
  icon: ReactNode;
}) {
  return (
    <Button
      {...props}
      type={busy ? "button" : type}
      disabled={disabled && !busy}
      aria-busy={busy || undefined}
      aria-disabled={busy || undefined}
      data-busy={busy ? "" : undefined}
      onClick={busy ? undefined : onClick}
      className={cn("data-busy:pointer-events-none", className)}
    >
      {/* The indicator sits exactly where the icon was, at the icon's size. */}
      <span className="relative grid shrink-0 place-items-center">
        <span
          className={cn(
            SWAP,
            "grid place-items-center",
            busy && "scale-75 opacity-0 blur-[2px]",
          )}
        >
          {icon}
        </span>
        {busy ? (
          <span
            className={cn(
              SWAP,
              "absolute inset-0 grid place-items-center starting:scale-75 starting:opacity-0",
            )}
          >
            <Spinner className="size-full" />
          </span>
        ) : null}
      </span>
      <span className="grid justify-items-start">
        <span
          aria-hidden={busy || undefined}
          className={cn(SWAP, busy && "opacity-0 blur-[2px]")}
        >
          {children}
        </span>
        <span
          aria-hidden={!busy || undefined}
          className={cn(SWAP, !busy && "invisible opacity-0 blur-[2px]")}
        >
          {busyLabel}
        </span>
      </span>
    </Button>
  );
}

/** A thin bar for work of unknown length, in the colour of its surroundings. */
export function Working({
  label,
  className,
}: {
  label: string;
  className?: string;
}) {
  return (
    <div
      role="progressbar"
      aria-label={label}
      className={cn(
        "relative h-1 overflow-hidden rounded-full bg-current/15",
        className,
      )}
    >
      <span className="absolute inset-y-0 left-0 w-2/5 animate-sweep rounded-full bg-current" />
    </div>
  );
}

export function CopyButton({
  value,
  what,
  className,
}: {
  value: string;
  /** Names the thing being copied, for example "project URL". */
  what: string;
  className?: string;
}) {
  const notify = useToast();
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      notify("Copied the " + what);
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setCopied(false), 1600);
    } catch {
      notify(
        "Copying was blocked. Select the text and copy it by hand.",
        "bad",
      );
    }
  }

  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={"Copy the " + what}
            onClick={copy}
            className={cn("text-muted-foreground", className)}
          />
        }
      >
        {copied ? (
          <CheckIcon aria-hidden weight="bold" className="text-ok" />
        ) : (
          <CopyIcon aria-hidden />
        )}
      </TooltipTrigger>
      <TooltipContent>{copied ? "Copied" : "Copy"}</TooltipContent>
    </Tooltip>
  );
}

/** A command or snippet the reader is meant to copy. */
export function CodeBlock({
  code,
  what,
  display,
  className,
}: {
  code: string;
  what: string;
  /** Shown instead of `code` when the real value is long or sensitive. */
  display?: string;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex items-start gap-1 rounded-lg border bg-muted/60 py-1 pr-1 pl-3.5",
        className,
      )}
    >
      <pre
        tabIndex={0}
        className="min-w-0 flex-1 overflow-x-auto rounded py-2 text-[0.8125rem] leading-relaxed outline-none focus-visible:ring-2 focus-visible:ring-ring/60"
      >
        <code translate="no">{display ?? code}</code>
      </pre>
      <CopyButton value={code} what={what} />
    </div>
  );
}

/** A titled surface. Every section of a page is one of these. */
export function Section({
  title,
  about,
  action,
  children,
  id,
  className,
}: {
  title: string;
  about?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  id?: string;
  className?: string;
}) {
  return (
    <section
      id={id}
      aria-labelledby={id ? id + "-title" : undefined}
      className={cn("rounded-lg border bg-card", className)}
    >
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-5 pt-5 sm:px-6">
        <div className="min-w-0">
          <h2
            id={id ? id + "-title" : undefined}
            className="text-base font-medium"
          >
            {title}
          </h2>
          {about ? (
            <p className="mt-1 max-w-[65ch] text-sm text-muted-foreground">
              {about}
            </p>
          ) : null}
        </div>
        {action}
      </div>
      <div className="px-5 pt-4 pb-5 sm:px-6 sm:pb-6">{children}</div>
    </section>
  );
}

/** An inline warning or error with an optional way out. */
export function Notice({
  tone = "bad",
  title,
  children,
  action,
  className,
}: {
  tone?: "bad" | "hold";
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  const colors = TONES[tone];
  return (
    <div
      role={tone === "bad" ? "alert" : "status"}
      className={cn(
        "flex flex-wrap items-start gap-x-4 gap-y-3 rounded-lg border px-4 py-3.5",
        tone === "bad" ? "border-bad/30" : "border-hold/35",
        colors.soft,
        className,
      )}
    >
      <WarningIcon
        aria-hidden
        weight="fill"
        className={cn("mt-0.5 size-5 shrink-0", colors.text)}
      />
      <div className="min-w-0 flex-1 basis-56 text-sm">
        <p className="font-semibold">{title}</p>
        {children ? (
          <div className="mt-0.5 text-muted-foreground">{children}</div>
        ) : null}
      </div>
      {action}
    </div>
  );
}
