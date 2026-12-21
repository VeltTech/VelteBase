"use client";

import { useEffect, useState } from "react";
import type { Service, ServiceStatus } from "@/lib/api";
import { cn } from "@/lib/utils";
import { SERVICE_WORDS } from "@/lib/vocabulary";

const colors: Record<ServiceStatus, string> = {
  healthy: "bg-[#16ad77] dark:bg-[#3bd99e]",
  starting: "bg-busy",
  waiting: "bg-idle/40",
  stopped: "bg-hold",
  unhealthy: "bg-bad",
};

/** The order of a row that is read as a count: done, under way, not yet. */
const RANK: Record<ServiceStatus, number> = {
  healthy: 0,
  starting: 1,
  unhealthy: 2,
  stopped: 3,
  waiting: 4,
};

/** A dot whose turn has not come yet: small and faint, where it will be. */
const UNLIT = "scale-[0.6] bg-idle/30";
const DOT =
  "rounded-full transition-[background-color,scale] duration-300 ease-out";
/** One beat of the wave that runs along a row of dots that are not ready. */
const WAVE = "animate-dot-wait [animation-delay:var(--dot-delay,0ms)]";

/** How long each dot waits for the one before it, in milliseconds. */
const STEP = 70;
/** A project's services, when the list has not said how many there are. */
const USUAL = 11;

function description(service: Service) {
  return service.label + " · " + SERVICE_WORDS[service.status].label;
}

/**
 * How many dots of a row are lit so far. A row that has just arrived fills
 * from the first dot to the last, one at a time, so the eye sees every
 * service being counted. With reduced motion the whole row is lit at once.
 */
export function useFill(count: number): number {
  const [lit, setLit] = useState(0);
  useEffect(() => {
    if (lit >= count) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const timer = window.setTimeout(
      () => setLit(still ? count : lit + 1),
      still ? 0 : lit ? STEP : 160,
    );
    return () => window.clearTimeout(timer);
  }, [count, lit]);
  return Math.min(lit, count);
}

/**
 * One dot per service, healthy ones first, so the row fills from the left as
 * services come up and reads as a count. Each dot still names its own service
 * when pointed at. The adjacent text supplies the accessible count in project
 * and overview links.
 */
export function ServiceDots({
  services,
  total = 0,
  healthy = 0,
  compact = false,
  lit,
}: {
  services?: Service[];
  total?: number;
  healthy?: number;
  compact?: boolean;
  /** How many dots to light, when the caller counts along with them. */
  lit?: number;
}) {
  const count = services?.length || total;
  const own = useFill(count);
  const reached = lit ?? own;
  if (!count) return null;
  const ordered = services?.length
    ? [...services].sort((a, b) => RANK[a.status] - RANK[b.status])
    : undefined;
  return (
    <span
      aria-hidden="true"
      data-service-meter
      data-dots
      className={cn(
        "flex max-w-full flex-wrap items-center",
        compact ? "gap-[3px]" : "gap-1.5",
      )}
    >
      {Array.from({ length: count }, (_, i) => {
        const service = ordered?.[i];
        // Older servers provide counts only. Never assign a service name to
        // an anonymous dot in that version.
        const status = service?.status ?? (i < healthy ? "healthy" : "waiting");
        const on = i < reached;
        return (
          <span
            key={i}
            data-state={status}
            data-lit={on ? "" : undefined}
            title={service ? description(service) : undefined}
            className={cn(
              DOT,
              "shrink-0",
              compact ? "size-1.5" : "size-2",
              on ? colors[status] : UNLIT,
              on && status === "starting" && WAVE,
            )}
          />
        );
      })}
    </span>
  );
}

/**
 * The row shown before anything is known about the services: a wave running
 * along the dots, first to last, for as long as the answer is on its way.
 */
export function WaitingDots({
  count = USUAL,
  large = false,
  className,
}: {
  count?: number;
  large?: boolean;
  className?: string;
}) {
  return (
    <span
      aria-hidden="true"
      data-dots
      data-waiting-dots
      className={cn(
        "flex max-w-full flex-wrap items-center",
        large ? "gap-3 sm:gap-4" : "gap-1.5",
        className,
      )}
    >
      {Array.from({ length: count }, (_, i) => (
        <span
          key={i}
          className={cn(
            "shrink-0 rounded-full bg-busy",
            large ? "size-3" : "size-2",
            WAVE,
          )}
        />
      ))}
    </span>
  );
}

/** The same dots, larger: each one is a link to its service's card. */
export function ServiceIndex({ services }: { services: Service[] }) {
  const reached = useFill(services.length);
  if (!services.length) return null;
  return (
    <div
      role="group"
      aria-label="Service health"
      data-dots
      className="flex max-w-full items-center"
    >
      {services.map((service, i) => {
        const on = i < reached;
        return (
          <a
            key={service.name}
            href={"#service-" + service.name}
            className="group/dot relative grid h-9 w-6 shrink-0 place-items-center rounded outline-none focus-visible:ring-2 focus-visible:ring-ring sm:w-7"
            aria-label={description(service)}
            data-state={service.status}
            data-lit={on ? "" : undefined}
          >
            <span
              className={cn(
                DOT,
                "size-3",
                on
                  ? cn(
                      colors[service.status],
                      "group-hover/dot:scale-[1.35] group-focus-visible/dot:scale-[1.35]",
                    )
                  : UNLIT,
                on && service.status === "starting" && WAVE,
              )}
            />
            <span
              aria-hidden
              className={cn(
                "pointer-events-none absolute bottom-full z-10 hidden whitespace-nowrap rounded-md border bg-popover px-2.5 py-1.5 text-xs font-medium text-popover-foreground shadow-md group-hover/dot:block group-focus-visible/dot:block",
                i < services.length / 3
                  ? "left-0"
                  : i >= (services.length * 2) / 3
                    ? "right-0"
                    : "left-1/2 -translate-x-1/2",
              )}
            >
              {description(service)}
            </span>
          </a>
        );
      })}
    </div>
  );
}
