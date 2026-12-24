import {
  ArrowClockwiseIcon,
  CpuIcon,
  HardDrivesIcon,
  QueueIcon,
} from "@phosphor-icons/react";
import { ActionButton, Notice, Spinner } from "@/components/bits";
import { dockerUnavailable, type Host } from "@/lib/api";
import { cn } from "@/lib/utils";

export function HealthDelay({ host }: { host: Host }) {
  if (host.dockerStatus !== "delayed" || !host.lastConfirmed) return null;
  const checked = new Date(host.lastConfirmed * 1000);
  return (
    <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
      <Spinner />
      <span>
        Rechecking Docker. Showing service health from{" "}
        <time dateTime={checked.toISOString()}>{checked.toLocaleTimeString()}</time>.
      </span>
    </p>
  );
}

function HostResources({ resources }: { resources: NonNullable<Host["resources"]> }) {
  const { cpus, load, availableMiB, totalMiB } = resources;
  const low = availableMiB < totalMiB * 0.1;
  const busy = cpus != null && load > cpus * 1.5;
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-1 text-xs text-muted-foreground tabular-nums">
      <span className="font-medium text-foreground">Host{cpus ? " · " + cpus + " CPUs" : ""}</span>
      <span className={busy ? "text-hold" : undefined}>
        {busy && "High load · "}1 min load {load.toFixed(2)}
      </span>
      <span className={low ? "text-hold" : undefined}>
        {low && "Low memory · "}{availableMiB.toLocaleString()} MiB available of {(totalMiB / 1024).toFixed(2)} GiB
      </span>
    </div>
  );
}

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
  const checking = host.dockerStatus === "checking";
  const delayed = host.dockerStatus === "delayed";
  const items = [
    {
      label: "Docker engine",
      icon: HardDrivesIcon,
      value: checking
        ? "Checking…"
        : delayed
          ? "Retrying…"
          : host.dockerStatus === "timeout"
            ? "Timed out"
            : host.docker ? "Connected" : "Unavailable",
      ok: checking || delayed ? null : host.docker,
      busy: checking || delayed,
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
          {items.map(({ label, value, icon: Icon, ok, busy }) => (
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
                {busy ? <Spinner className="size-5" /> : <Icon className="size-5" aria-hidden />}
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
      {host.resources && <HostResources resources={host.resources} />}
      <HealthDelay host={host} />
      {!host.worker || dockerUnavailable(host) ? (
        <Notice
          title={
            queued
              ? "Project setup is waiting"
              : "Project operations are unavailable"
          }
          tone="hold"
        >
          <div className="space-y-1">
            {host.reason && !checking ? <p>{host.reason}</p> : null}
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
