"use client";
import { useMemo, useState } from "react";
import {
  ArrowCounterClockwiseIcon,
  CaretDownIcon,
  ClockIcon,
  MagnifyingGlassIcon,
  XIcon,
} from "@phosphor-icons/react";
import {
  levels,
  valueFor,
  type LogEvent,
  type Filter,
} from "@/lib/log-explorer";

const clock = new Intl.DateTimeFormat(undefined, {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});
export type Span = { start: number; end: number };
export function spanLabel({ start, end }: Span) {
  return clock.format(start) + " – " + clock.format(end);
}
export const ranges = [
  ["15", "Last 15 minutes"],
  ["60", "Last hour"],
  ["360", "Last 6 hours"],
  ["1440", "Last 24 hours"],
];
const levelNames = { info: "Info", warning: "Warning", error: "Error" };
export type Service = { name: string; label: string };
export function LogFilters({
  minutes,
  setMinutes,
  services,
  types,
  toggleType,
  events,
  filters,
  toggleFilter,
  reset,
  close,
}: {
  minutes: string;
  setMinutes: (v: string) => void;
  services: Service[];
  types: string[];
  toggleType: (name: string) => void;
  events: LogEvent[];
  filters: Filter[];
  toggleFilter: (f: Filter) => void;
  reset: () => void;
  close: () => void;
}) {
  const [query, setQuery] = useState("");
  const counts = useMemo(() => {
    const result = new Map<string, Map<string, number>>();
    for (const name of [
      "Service",
      "Level",
      "User",
      "Status",
      "Method",
      "Pathname",
    ]) {
      const values = new Map<string, number>();
      for (const row of events) {
        const value = valueFor(row, name);
        if (value) values.set(value, (values.get(value) ?? 0) + 1);
      }
      result.set(name, values);
    }
    return result;
  }, [events]);
  const list = services.filter((s) =>
    (s.label + " " + s.name).toLowerCase().includes(query.trim().toLowerCase()),
  );
  function option(name: string, value: string, label = value) {
    const service = name === "Service";
    const checked = service
      ? types.includes(value)
      : filters.some((f) => !f.exclude && f.name === name && f.value === value);
    return (
      <label key={value} className="log-option" title={label}>
        <input
          type="checkbox"
          checked={checked}
          onChange={() =>
            service
              ? toggleType(value)
              : toggleFilter({ name, value, exclude: false })
          }
        />
        <span>{label}</span>
        <span className="filter-count">
          {service && types.length > 0 && !checked
            ? "–"
            : (counts.get(name)?.get(value) ?? 0)}
        </span>
      </label>
    );
  }
  return (
    <aside className="log-filters" aria-label="Log filters">
      <div className="filter-heading">
        <h1>Logs</h1>
        <button
          className="log-tool ml-auto"
          onClick={reset}
          aria-label="Reset filters and order"
          title="Reset filters and order"
        >
          <ArrowCounterClockwiseIcon aria-hidden />
        </button>
        <button
          className="log-tool filter-close"
          onClick={close}
          aria-label="Close filters"
        >
          <XIcon aria-hidden />
        </button>
      </div>
      <details open>
        <summary>
          Time range
          <CaretDownIcon aria-hidden />
        </summary>
        <label className="log-control">
          <ClockIcon aria-hidden />
          <select
            aria-label="Time"
            value={minutes}
            onChange={(e) => setMinutes(e.target.value)}
          >
            {ranges.map(([n, label]) => (
              <option key={n} value={n}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </details>
      <details open>
        <summary>
          Log type
          <CaretDownIcon aria-hidden />
        </summary>
        <label className="log-control">
          <MagnifyingGlassIcon aria-hidden />
          <input
            type="search"
            aria-label="Find log type"
            placeholder="Search log types"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <div className="log-option-list">
          {list.map((s) => option("Service", s.name, s.label))}
          {!list.length && (
            <p>{query ? "No matching services" : "No services listed"}</p>
          )}
        </div>
      </details>
      <details open>
        <summary>
          Level
          <CaretDownIcon aria-hidden />
        </summary>
        <div className="log-option-list">
          {levels.map((l) => option("Level", l, levelNames[l]))}
        </div>
      </details>
      {["User", "Status", "Method", "Pathname"].map((name) => (
        <details key={name}>
          <summary>
            {name}
            <CaretDownIcon aria-hidden />
          </summary>
          <div className="log-option-list">
            {Array.from(counts.get(name)!.keys())
              .sort()
              .map((v) => option(name, v))}
            {counts.get(name)!.size === 0 && (
              <p>No values in the loaded logs</p>
            )}
          </div>
        </details>
      ))}
    </aside>
  );
}

/** Chart the actual loaded sample. Bin edges are based on the same clock as the list. */
export function LogChart({
  rows,
  minutes,
  end,
  select,
  span,
}: {
  rows: LogEvent[];
  minutes: string;
  end: number;
  select: (value: Span | null) => void;
  span: Span | null;
}) {
  const buckets = useMemo(() => {
    const n = 48,
      period = Number(minutes) * 60000,
      start = end - period,
      step = period / n;
    const bins = Array.from({ length: n }, (_, i) => ({
      start: start + i * step,
      end: start + (i + 1) * step,
      info: 0,
      warning: 0,
      error: 0,
    }));
    for (const row of rows) {
      const i = Math.floor((row.instant.getTime() - start) / step);
      if (i >= 0) bins[Math.min(n - 1, i)][row.level]++;
    }
    return bins;
  }, [rows, end, minutes]);
  const max = Math.max(1, ...buckets.map((b) => b.info + b.warning + b.error));
  return (
    <div className="log-chart" role="group" aria-label="Loaded events by time">
      <div className="log-bars">
        {buckets.map((b) => {
          const total = b.info + b.warning + b.error;
          const selected = span?.start === b.start;
          const caption =
            spanLabel(b) +
            " · " +
            total +
            " events · " +
            b.warning +
            " warnings · " +
            b.error +
            " errors";
          return (
            <button
              key={b.start}
              title={caption}
              aria-label={caption}
              disabled={!total}
              aria-pressed={selected}
              onClick={() =>
                select(selected ? null : { start: b.start, end: b.end })
              }
            >
              <svg viewBox="0 0 10 40" preserveAspectRatio="none" aria-hidden>
                {levels.map((l, i) => {
                  const h = (b[l] * 39) / max;
                  const below = (i > 0 ? b.info : 0) + (i > 1 ? b.warning : 0);
                  return b[l] > 0 ? (
                    <rect
                      key={l}
                      data-level={l}
                      x="0"
                      y={Math.max(0, 40 - (below * 39) / max - Math.max(h, 2))}
                      width="10"
                      height={Math.max(2, h)}
                    />
                  ) : null;
                })}
              </svg>
            </button>
          );
        })}
      </div>
      <div className="log-axis">
        {[0, 1, 2, 3, 4].map((i) => (
          <span key={i}>
            {clock.format(buckets[0].start + i * Number(minutes) * 15000)}
          </span>
        ))}
      </div>
    </div>
  );
}
