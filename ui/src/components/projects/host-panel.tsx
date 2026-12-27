import { ArrowClockwiseIcon } from "@phosphor-icons/react";
import { ActionButton, Notice, Spinner } from "@/components/bits";
import { dockerUnavailable, type Host } from "@/lib/api";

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

function Meter({ ratio, warning = false }: { ratio: number; warning?: boolean }) {
  return (
    <svg aria-hidden width="15" height="15" viewBox="0 0 18 18" fill="none" strokeWidth="2">
      <circle cx="9" cy="9" r="7" stroke="var(--input)" />
      <circle cx="9" cy="9" r="7" pathLength="100" transform="rotate(-90 9 9)"
        stroke={warning ? "var(--hold)" : "var(--ok)"}
        strokeDasharray={Math.max(0, Math.min(1, ratio)) * 100 + " 100"} />
    </svg>
  );
}

function HostResources({ resources }: { resources: NonNullable<Host["resources"]> }) {
  const { cpus, load, availableMiB, totalMiB } = resources;
  const low = availableMiB < totalMiB * 0.1;
  const busy = cpus != null && load > cpus * 1.5;
  return <>
    <div className={busy ? "text-hold" : undefined}>
      <dt><Meter ratio={cpus ? load / cpus : 0} warning={busy} />{busy ? "High CPU load" : "CPU load"}</dt>
      <dd><span>1 min load {load.toFixed(2)}</span>{cpus && <small> / {cpus} CPUs</small>}</dd>
    </div>
    {totalMiB > 0 && <div className={low ? "text-hold" : undefined}>
      <dt><Meter ratio={1 - availableMiB / totalMiB} warning={low} />{low ? "Low memory" : "Memory used"}</dt>
      <dd title={availableMiB.toLocaleString() + " MiB available"}>
        {((totalMiB - availableMiB) / 1024).toFixed(2)}<small> / {(totalMiB / 1024).toFixed(2)} GiB</small>
      </dd>
    </div>}
  </>;
}

export function HostPanel({ host, queued, ready, total, summary, refreshing, onCheck }: {
  host: Host; queued: number; ready: number; total: number; summary: string;
  refreshing: boolean; onCheck: () => void;
}) {
  const checking = host.dockerStatus === "checking";
  const delayed = host.dockerStatus === "delayed";
  const docker = checking ? "Checking…" : delayed ? "Retrying…" :
    host.dockerStatus === "timeout" ? "Timed out" : host.docker ? "Connected" : "Unavailable";
  return (
    <aside aria-label="Workspace health" className="picker-usage">
      <div className="picker-usage-title">
        <div>
          <h2>Workspace usage</h2>
          <p>{summary || "No projects"}</p>
        </div>
        <ActionButton variant="outline" size="sm" busy={refreshing} busyLabel="Checking…"
          icon={<ArrowClockwiseIcon aria-hidden />} onClick={onCheck}>Refresh</ActionButton>
      </div>
      <dl>
        <div>
          <dt><Meter ratio={total ? ready / total : 0} />Ready projects</dt>
          <dd>{checking ? "Checking…" : <>{ready}<small> / {total}</small></>}</dd>
        </div>
        <div className={dockerUnavailable(host) ? "text-hold" : undefined}>
          <dt>{checking || delayed ? <Spinner className="size-3.5" /> :
            <Meter ratio={1} warning={!host.docker} />}Docker engine</dt>
          <dd>{docker}</dd>
        </div>
        <div className={!host.worker ? "text-hold" : undefined}>
          <dt><Meter ratio={1} warning={!host.worker} />Project worker</dt>
          <dd>{host.worker ? "Online" : "Offline"}</dd>
        </div>
        <div>
          <dt><Meter ratio={total ? queued / total : 0} />Work queue</dt>
          <dd>{queued ? queued + " pending" : "Empty"}</dd>
        </div>
        {host.resources && <HostResources resources={host.resources} />}
      </dl>
    </aside>
  );
}

export function HostWarning({ host, queued }: { host: Host; queued: number }) {
  const checking = host.dockerStatus === "checking";
  return (
    <>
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
    </>
  );
}
