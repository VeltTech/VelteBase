import {
  ArrowClockwiseIcon,
  CpuIcon,
  HardDrivesIcon,
  QueueIcon,
} from "@phosphor-icons/react";
import { ActionButton, Notice } from "@/components/bits";
import type { Host } from "@/lib/api";
import { cn } from "@/lib/utils";

export function HostPanel({
  host,
  queued,
  refreshing,
  onCheck,
}: {
  host: Host;
  queued: number;
  refreshing: boolean;
  onCheck: () => void;
}) {
  const items = [
    {
      label: "Docker engine",
      icon: HardDrivesIcon,
      value: host.docker ? "Connected" : "Unavailable",
      ok: host.docker,
    },
    {
      label: "Project worker",
      icon: CpuIcon,
      value: host.worker ? "Online" : "Offline",
      ok: host.worker,
    },
    {
      label: "Work queue",
      icon: QueueIcon,
      value: queued === 0 ? "Empty" : queued + " pending",
      ok: null,
    },
  ];
  return (
    <section aria-label="Local system" className="mt-6 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card px-4 py-4 shadow-xs sm:px-5">
        <div className="grid w-full flex-1 grid-cols-1 gap-y-3 sm:grid-cols-3 sm:divide-x">
          {items.map(({ label, value, icon: Icon, ok }) => (
            <div
              key={label}
              className="flex min-w-36 items-center gap-3 sm:min-w-0 sm:px-4 first:sm:pl-0 xl:px-6"
            >
              <span
                className={cn(
                  "grid size-9 shrink-0 place-items-center rounded-lg",
                  ok === null
                    ? "bg-muted text-muted-foreground"
                    : ok
                      ? "bg-ok/10 text-ok"
                      : "bg-hold/10 text-hold",
                )}
              >
                <Icon className="size-5" aria-hidden />
              </span>
              <div>
                <div className="text-xs text-muted-foreground">{label}</div>
                <div
                  className={cn(
                    "text-sm font-semibold",
                    ok === false && "text-hold",
                  )}
                >
                  {value}
                </div>
              </div>
            </div>
          ))}
        </div>
        <ActionButton
          size="sm"
          variant="outline"
          className="self-start sm:self-center"
          busy={refreshing}
          busyLabel="Checking…"
          icon={<ArrowClockwiseIcon aria-hidden />}
          onClick={onCheck}
        >
          Refresh
        </ActionButton>
      </div>
      {!host.worker || !host.docker ? (
        <Notice
          title={
            queued
              ? "Project setup is waiting"
              : "Project operations are unavailable"
          }
          tone="hold"
        >
          <div className="space-y-1">
            {host.reason ? <p>{host.reason}</p> : null}
            {!host.worker ? (
              <p>
                Start the worker in the Velte folder with{" "}
                <code>python manage.py worker</code>, or reopen Start-Velte.cmd.
              </p>
            ) : null}
            <p>
              Saved requests continue automatically when both services are
              online.
            </p>
          </div>
        </Notice>
      ) : null}
    </section>
  );
}
