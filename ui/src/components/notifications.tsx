"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Popover } from "@base-ui/react/popover";
import {
  BellIcon,
  CubeIcon,
  DatabaseIcon,
  DownloadSimpleIcon,
  HeartbeatIcon,
  KeyIcon,
  LockKeyIcon,
  WarningCircleIcon,
  type Icon,
} from "@phosphor-icons/react";
import { api } from "@/lib/api";
import { dayName, formatTime, parse } from "@/lib/format";
import { cn } from "@/lib/utils";

interface Named {
  ref: string;
  name: string;
}

interface Notice {
  id: number;
  time: string;
  message: string;
  kind: "problem" | "done" | "info";
  /** The part of the project it is about: "API Keys", "Authentication"… */
  area: string;
  project: Named;
  path: string;
  unread: boolean;
}

/** Something wrong at this moment. It leaves the list when it is put right. */
interface Alert {
  key: string;
  message: string;
  path: string;
  project?: Named;
}

interface Told {
  items: Notice[];
  alerts: Alert[];
  unread: number;
  more: boolean;
  newest: number;
}

const AREAS: Record<string, Icon> = {
  "API Keys": KeyIcon,
  Authentication: LockKeyIcon,
  Database: DatabaseIcon,
  Import: DownloadSimpleIcon,
  Services: HeartbeatIcon,
  Project: CubeIcon,
};

const TINT = {
  problem: "bg-destructive/10 text-destructive",
  done: "bg-ok/10 text-ok",
  info: "bg-muted text-muted-foreground",
};

/** "just now", "12 min ago", "3 h ago", then the time of day. */
function ago(value: string, now: number) {
  const date = parse(value);
  if (!date) return value;
  const minutes = Math.floor((now - date.getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return minutes + " min ago";
  if (minutes < 60 * 12) return Math.floor(minutes / 60) + " h ago";
  return formatTime(date);
}

function byDay(items: Notice[]) {
  const days: { name: string; items: Notice[] }[] = [];
  for (const item of items) {
    const date = parse(item.time);
    const name = date ? dayName(date) : "Earlier";
    if (days.at(-1)?.name !== name) days.push({ name, items: [] });
    days.at(-1)!.items.push(item);
  }
  return days;
}

const ROW =
  "group flex w-full gap-3 px-4 py-2.5 text-left outline-none transition-colors duration-150 hover:bg-muted/70 focus-visible:bg-muted/70";

export function NotificationBell({ className }: { className?: string }) {
  const [told, setTold] = useState<Told | null>(null);
  const [older, setOlder] = useState<Notice[]>([]);
  /* Whether there is more before the pages "Show earlier" has fetched. */
  const [rest, setRest] = useState(false);
  const [failed, setFailed] = useState(false);
  const [fetching, setFetching] = useState(false);
  const [open, setOpen] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const shown = useRef(0);
  const router = useRouter();
  const pathname = usePathname();
  const query = useSearchParams();

  const load = useCallback(async () => {
    try {
      const found = await api<Told>("notifications");
      setTold(found);
      setNow(Date.now());
      setFailed(false);
      // Pages asked for by "Show earlier" stay, below whatever is newest now.
      const last = found.items.at(-1)?.id ?? 0;
      setOlder((rows) => rows.filter((row) => row.id < last));
    } catch {
      setFailed(true);
    }
  }, []);

  useEffect(() => {
    // Restoring a hidden tab can emit both focus and visibilitychange.
    let lastCheck = -Infinity;
    const again = () => {
      const now = performance.now();
      if (document.visibilityState !== "visible" || now - lastCheck < 1000) return;
      lastCheck = now;
      void load();
    };
    const first = window.setTimeout(again, 0);
    const timer = window.setInterval(again, 30000);
    document.addEventListener("visibilitychange", again);
    window.addEventListener("focus", again);
    return () => {
      window.clearTimeout(first);
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", again);
      window.removeEventListener("focus", again);
    };
  }, [load]);

  /* The database tools' own bell leads here with the list already open. */
  const asked = query.get("notifications") === "open";
  useEffect(() => {
    if (!asked) return;
    const opening = window.setTimeout(() => {
      shown.current = 0;
      setOpen(true);
      void load();
    }, 0);
    const rest = new URLSearchParams(query.toString());
    rest.delete("notifications");
    router.replace(pathname + (rest.size ? "?" + rest : ""), {
      scroll: false,
    });
    return () => window.clearTimeout(opening);
  }, [asked, query, pathname, router, load]);

  /* What was new stays marked while the list is open, and is read once it
     closes or the button says so. */
  const read = useCallback(async () => {
    const upTo = shown.current;
    if (!upTo) return;
    shown.current = 0;
    setTold((value) =>
      value
        ? {
            ...value,
            unread: 0,
            items: value.items.map((item) => ({ ...item, unread: false })),
          }
        : value,
    );
    setOlder((rows) => rows.map((row) => ({ ...row, unread: false })));
    try {
      await api("notifications/seen", { post: { upTo } });
    } catch {
      void load();
    }
  }, [load]);

  useEffect(() => {
    if (open && told?.unread) shown.current = told.newest;
  }, [open, told]);

  function change(value: boolean) {
    setOpen(value);
    if (value) void load();
    else void read();
  }

  async function earlier() {
    const last = (older.at(-1) ?? told?.items.at(-1))?.id;
    if (!last || fetching) return;
    setFetching(true);
    try {
      const found = await api<Told>("notifications?before=" + last);
      setOlder((rows) => [...rows, ...found.items]);
      setRest(found.more);
    } catch {
      setFailed(true);
    } finally {
      setFetching(false);
    }
  }

  const unread = told?.unread ?? 0;
  const alerts = told?.alerts ?? [];
  const items = [...(told?.items ?? []), ...older];
  const more = older.length ? rest : (told?.more ?? false);
  const label =
    "Notifications" +
    (unread ? ", " + unread + " new" : "") +
    (alerts.length ? ", " + alerts.length + " needing attention" : "");

  return (
    <Popover.Root open={open} onOpenChange={change}>
      <Popover.Trigger
        aria-label={label}
        title="Notifications"
        className={cn(
          "relative cursor-pointer outline-none transition-transform duration-100 ease-out focus-visible:ring-2 focus-visible:ring-ring/60 active:scale-[0.96] motion-reduce:transition-none",
          className,
        )}
      >
        <BellIcon aria-hidden size={17} weight={open ? "fill" : "regular"} />
        {unread > 0 ? (
          <span
            aria-hidden
            className={cn(
              "absolute -top-1 -right-1 flex h-4 min-w-4 items-center justify-center rounded-full px-1 text-[0.625rem] leading-none font-semibold tabular-nums ring-2 ring-card",
              alerts.length
                ? "bg-destructive text-white"
                : "bg-[#3ecf8e] text-[#0b1f16]",
            )}
          >
            {unread > 9 ? "9+" : unread}
          </span>
        ) : alerts.length ? (
          <span
            aria-hidden
            className="absolute -top-0.5 -right-0.5 size-2.5 rounded-full bg-destructive ring-2 ring-card"
          />
        ) : null}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner
          side="bottom"
          align="end"
          sideOffset={8}
          collisionPadding={8}
          className="isolate z-50"
        >
          <Popover.Popup className="flex max-h-[min(34rem,calc(100dvh-4.5rem))] w-[min(24rem,calc(100vw-1rem))] origin-(--transform-origin) flex-col overflow-hidden rounded-xl border bg-popover text-popover-foreground shadow-[0_18px_50px_-12px_rgb(6_16_15/0.35)] outline-none transition-[transform,opacity] duration-150 ease-out data-[ending-style]:scale-[0.97] data-[ending-style]:opacity-0 data-[starting-style]:scale-[0.97] data-[starting-style]:opacity-0 motion-reduce:transition-none">
            <div className="flex h-12 shrink-0 items-center justify-between gap-3 border-b pr-2 pl-4">
              <Popover.Title className="text-sm font-semibold tracking-tight">
                Notifications
              </Popover.Title>
              <button
                type="button"
                disabled={!unread}
                onClick={() => void read()}
                className="rounded-md px-2 py-1 text-xs font-medium text-ok outline-none transition-colors duration-150 hover:bg-ok/10 focus-visible:ring-2 focus-visible:ring-ring/60 disabled:pointer-events-none disabled:text-muted-foreground/60"
              >
                Mark all as read
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
              {alerts.length > 0 && (
                <section aria-label="Needs attention now" className="border-b">
                  <h3 className="px-4 pt-3 pb-1 text-xs font-medium text-destructive">
                    Needs attention now
                  </h3>
                  <ul>
                    {alerts.map((alert) => (
                      <li key={alert.key}>
                        <Link
                          href={alert.path}
                          onClick={() => change(false)}
                          className={ROW}
                        >
                          <span
                            className={cn(
                              "mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full",
                              TINT.problem,
                            )}
                          >
                            <WarningCircleIcon
                              aria-hidden
                              size={16}
                              weight="fill"
                            />
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block text-sm font-medium">
                              {alert.project?.name ?? "This computer"}
                            </span>
                            <span className="line-clamp-3 text-[0.8125rem] text-muted-foreground">
                              {alert.message}
                            </span>
                          </span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              {byDay(items).map((day) => (
                <section key={day.name} aria-label={day.name}>
                  <h3 className="sticky top-0 z-10 bg-popover/95 px-4 pt-3 pb-1 text-xs font-medium text-muted-foreground backdrop-blur-sm">
                    {day.name}
                  </h3>
                  <ul>
                    {day.items.map((item) => {
                      const Area = AREAS[item.area] ?? CubeIcon;
                      return (
                        <li key={item.id}>
                          <Link
                            href={item.path}
                            onClick={() => change(false)}
                            className={cn(ROW, item.unread && "bg-ok/[0.06]")}
                          >
                            <span
                              className={cn(
                                "mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full",
                                TINT[item.kind] ?? TINT.info,
                              )}
                            >
                              <Area aria-hidden size={15} />
                            </span>
                            <span className="min-w-0 flex-1">
                              <span
                                className={cn(
                                  "line-clamp-3 text-[0.8125rem] leading-snug break-words",
                                  item.unread && "font-medium",
                                )}
                              >
                                {item.kind === "problem" && (
                                  <span className="sr-only">Problem: </span>
                                )}
                                {item.message}
                              </span>
                              <span className="mt-0.5 block truncate text-xs text-muted-foreground">
                                {item.project.name} · {item.area} ·{" "}
                                {ago(item.time, now)}
                              </span>
                            </span>
                            {item.unread && (
                              <span className="mt-2 size-2 shrink-0 rounded-full bg-ok">
                                <span className="sr-only">New</span>
                              </span>
                            )}
                          </Link>
                        </li>
                      );
                    })}
                  </ul>
                </section>
              ))}
              {told && !items.length && !alerts.length && (
                <div className="flex flex-col items-center px-8 py-12 text-center">
                  <span className="flex size-10 items-center justify-center rounded-full bg-muted text-muted-foreground">
                    <BellIcon aria-hidden size={19} />
                  </span>
                  <p className="mt-3 text-sm font-medium">Nothing yet</p>
                  <p className="mt-1 max-w-[30ch] text-[0.8125rem] text-muted-foreground">
                    New users, services that stop answering, imports and changes
                    to keys or sign-in settings show up here, for every project
                    you can open.
                  </p>
                </div>
              )}
              {!told && !failed && (
                <div aria-busy className="space-y-3 px-4 py-4">
                  {[0, 1, 2].map((n) => (
                    <div key={n} className="flex gap-3">
                      <span className="size-7 shrink-0 animate-pulse rounded-full bg-muted" />
                      <span className="flex-1 space-y-1.5 pt-0.5">
                        <span className="block h-3 w-4/5 animate-pulse rounded bg-muted" />
                        <span className="block h-2.5 w-2/5 animate-pulse rounded bg-muted" />
                      </span>
                    </div>
                  ))}
                </div>
              )}
              {failed && (
                <p role="status" className="px-4 py-3 text-xs text-destructive">
                  The list could not be loaded just now. It tries again by
                  itself.
                </p>
              )}
              {more && items.length > 0 && (
                <div className="border-t p-2">
                  <button
                    type="button"
                    onClick={() => void earlier()}
                    disabled={fetching}
                    className="h-8 w-full rounded-md text-xs font-medium text-muted-foreground outline-none transition-colors duration-150 hover:bg-muted hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 disabled:opacity-60"
                  >
                    {fetching ? "Loading…" : "Show earlier"}
                  </button>
                </div>
              )}
            </div>
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
