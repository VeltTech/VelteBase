"use client";

import { useState } from "react";
import Link from "next/link";
import { useSession } from "@/components/session";
import {
  CaretDownIcon,
  DatabaseIcon,
  DotsSixVerticalIcon,
  InfoIcon,
  ListDashesIcon,
} from "@phosphor-icons/react";
import { usePoll } from "@/hooks/use-poll";
import { api, projectPath, type Project } from "@/lib/api";

const categories = {
  rest: "Postgres API",
  functions: "Edge Functions",
  auth: "Auth",
  storage: "Storage",
} as const;
type Category = keyof typeof categories;

interface Series {
  count: number;
  warnings: number;
  errors: number;
  bars: number[];
}

export interface Resources {
  cpu?: number;
  ram?: number;
  bytes?: number;
  connections?: number;
  capacity?: number;
  pool?: { connected: number; active: number; lastQuery: number | null };
}

interface Reading {
  end: number;
  limited: boolean;
  resources: Resources;
  traffic: {
    total: number;
    successes: number;
    series: Record<Category, Series>;
  } | null;
}

export function useMetrics(project: Project) {
  const [minutes, setMinutes] = useState(60);
  const enabled = project.live === "ready" && project.metricsAvailable;
  const poll = usePoll(
    enabled ? "metrics-" + project.ref + "-" + minutes : null,
    () =>
      api<{ reading: Reading | null }>(
        "projects/" + project.ref + "/metrics?minutes=" + minutes,
      ),
    (data) => (data?.reading ? 32000 : 12000),
  );
  return {
    projectRef: project.ref,
    minutes,
    setMinutes,
    reading: poll.error ? null : poll.data?.reading,
    loading: poll.loading,
    reason:
      project.live !== "ready"
        ? "Readings resume when the project is ready."
        : !project.metricsAvailable
          ? "Restart the Velte console to enable live request and database metrics."
          : poll.error
            ? "Metrics could not be refreshed."
            : null,
  };
}

function clock(seconds: number) {
  return new Date(seconds * 1000).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
}

function Chart({
  name,
  series,
  end,
  minutes,
  loading,
}: {
  name: string;
  series?: Series;
  end?: number;
  minutes: number;
  loading: boolean;
}) {
  const bars = series?.bars ?? [];
  const max = Math.max(1, ...bars);
  const [hover, setHover] = useState<number | null>(null);
  const selected = hover !== null && hover < bars.length ? hover : null;
  const start = (end ?? 0) - minutes * 60;
  const duration = (minutes * 60) / bars.length;
  const read = (value?: number) =>
    value == null ? "—" : value.toLocaleString();
  return (
    <article className="traffic-card">
      <div className="traffic-counts">
        <div>
          <h3 className="v-label">{name}</h3>
          <strong>{read(series?.count)}</strong>
        </div>
        <div title="HTTP 4xx responses">
          <p className="v-label">
            <i className="warn-dot" />
            Warnings
          </p>
          <span>{read(series?.warnings)}</span>
        </div>
        <div title="HTTP 5xx responses">
          <p className="v-label">
            <i className="error-dot" />
            Errors
          </p>
          <span>{read(series?.errors)}</span>
        </div>
      </div>
      <div className="traffic-plot">
        {series?.count ? (
          <>
            <svg
              viewBox="0 0 360 126"
              preserveAspectRatio="none"
              role="img"
              aria-label={
                name + " requests per interval, " + series.count + " total"
              }
              onMouseLeave={() => setHover(null)}
            >
              {bars.map((value, ix) => {
                const width = 360 / bars.length;
                const height = value ? Math.max(2, (value / max) * 120) : 0;
                return (
                  <g key={ix} onMouseEnter={() => setHover(ix)}>
                    <rect
                      x={ix * width}
                      y="0"
                      width={width}
                      height="126"
                      fill="transparent"
                    />
                    <rect
                      x={ix * width + 0.8}
                      y={126 - height}
                      width={width - 1.6}
                      height={height}
                      fill={
                        selected === ix ? "var(--ok)" : "var(--chart-green)"
                      }
                      rx="0.7"
                    />
                  </g>
                );
              })}
            </svg>
            {selected !== null && (
              <span className="chart-hint">
                {clock(start + selected * duration)} –{" "}
                {clock(start + (selected + 1) * duration)} · {bars[selected]}
              </span>
            )}
          </>
        ) : (
          <span className="plot-empty">
            {loading ? "Loading…" : series ? "No API requests" : "No reading"}
          </span>
        )}
      </div>
      {end && series ? (
        <div className="traffic-time">
          <span>{clock(start)}</span>
          <span>{clock(end)}</span>
        </div>
      ) : null}
    </article>
  );
}

export function Traffic({
  metrics,
}: {
  metrics: ReturnType<typeof useMetrics>;
}) {
  const { projectRef, minutes, setMinutes, reading, reason, loading } = metrics;
  const { member } = useSession();
  // The logs endpoint offers a six-hour window for the three-hour chart.
  const logMinutes = minutes === 180 ? 360 : minutes;
  const traffic = reading?.traffic;
  const pool = reading?.resources.pool;
  const percent = traffic?.total
    ? ((traffic.successes * 100) / traffic.total).toFixed(1) + "%"
    : "—";
  return (
    <section className="request-monitor" aria-label="Request activity">
      <div className="request-toolbar">
        <DotsSixVerticalIcon aria-hidden size={18} className="request-grip" />
        <div className="request-figures" aria-live="polite">
          <span>
            <b>{traffic?.total.toLocaleString() ?? "—"}</b>{" "}
            {traffic?.total === 1 ? "API request" : "API requests"}
          </span>
          <span>
            <b>{percent}</b> Success rate
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {member.role !== "viewer" && (
            <Link
              className="inline-flex items-center gap-1.5 text-[13px] font-medium text-muted-foreground hover:text-foreground hover:underline"
              href={
                projectPath(projectRef) + "&view=logs&minutes=" + logMinutes
              }
            >
              <ListDashesIcon size={16} aria-hidden /> View service logs
              {minutes === 180 ? " (6h)" : ""}
            </Link>
          )}
          <label className="range-select">
            <select
              aria-label="Request time range"
              value={minutes}
              onChange={(e) => setMinutes(Number(e.target.value))}
            >
              <option value={15}>Last 15 minutes</option>
              <option value={60}>Last 60 minutes</option>
              <option value={180}>Last 3 hours</option>
              <option value={1440}>Last 24 hours</option>
            </select>
            <CaretDownIcon size={14} aria-hidden />
          </label>
        </div>
      </div>
      {(pool || traffic?.total === 0) && (
        <div className="mt-3 space-y-1.5 rounded-lg border bg-muted/30 px-4 py-3 text-[13px] leading-5 text-muted-foreground">
          {pool && reading && (
            <div
              role="group"
              aria-label="SQL pooler activity"
              className="flex flex-wrap items-center gap-x-5 gap-y-1 tabular-nums"
            >
              <strong className="inline-flex items-center gap-2 font-medium text-foreground">
                <DatabaseIcon size={16} aria-hidden />
                SQL pooler
              </strong>
              <span>
                {pool.connected} open{" "}
                {pool.connected === 1 ? "connection" : "connections"}
              </span>
              <span>{pool.active} active</span>
              {pool.lastQuery !== null && (
                <span>
                  Last query on an open connection{" "}
                  <time
                    dateTime={new Date(pool.lastQuery * 1000).toISOString()}
                  >
                    {new Date(pool.lastQuery * 1000).toLocaleString([], {
                      month: "short",
                      day: "numeric",
                      hour: "numeric",
                      minute: "2-digit",
                      second: "2-digit",
                    })}
                  </time>
                </span>
              )}
              <span className="sm:ml-auto">As of {clock(reading.end)}</span>
            </div>
          )}
          {traffic?.total === 0 && (
            <p>
              <strong className="font-medium text-foreground">
                No API calls recorded in this period.
              </strong>{" "}
              Apps that connect directly to PostgreSQL or through the pooler run
              SQL without making API requests. Internal health checks are
              excluded.
            </p>
          )}
          {pool && (
            <p>
              {reading?.resources.connections != null
                ? "The database has " +
                  reading.resources.connections +
                  " open " +
                  (reading.resources.connections === 1
                    ? "connection"
                    : "connections") +
                  (pool.connected === 0
                    ? ". None come through the pooler: they are held by this project's own services, such as sign-in, the Data API, Storage and Realtime. "
                    : ". " +
                      pool.connected +
                      " of them come through the pooler; the rest are held by this project's own services, such as sign-in, the Data API, Storage and Realtime. ")
                : ""}
              Session and transaction pooling share the pooler&apos;s
              connections. These counts include idle connections and do not
              depend on the time range above.
            </p>
          )}
        </div>
      )}
      <div className="traffic-grid">
        {(Object.keys(categories) as Category[]).map((key) => (
          <Chart
            key={key}
            name={categories[key]}
            series={traffic?.series[key]}
            minutes={minutes}
            end={reading?.end}
            loading={loading}
          />
        ))}
      </div>
      <p className="traffic-note">
        <InfoIcon aria-hidden size={15} />
        {reason ||
          (loading
            ? "Reading the local gateway…"
            : !traffic
              ? "Gateway access logs are unavailable. Counts appear when the gateway reports requests."
              : (reading?.limited
                  ? "Limited to the last 5,000 gateway log entries. "
                  : "") +
                "Only gateway calls to the Postgres Data API, Edge Functions, Auth and Storage count here. " +
                (traffic.total
                  ? "Direct SQL and internal health checks are excluded. "
                  : "") +
                "Warnings are 4xx responses and errors are 5xx. Counts depend on available gateway logs.")}
      </p>
    </section>
  );
}
