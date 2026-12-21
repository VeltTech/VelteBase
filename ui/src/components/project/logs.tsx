"use client";

import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import { useSearchParams } from "next/navigation";
import {
  ArrowClockwiseIcon,
  DownloadSimpleIcon,
  MagnifyingGlassIcon,
  PauseIcon,
  PlayCircleIcon,
  SidebarSimpleIcon,
  XIcon,
} from "@phosphor-icons/react";
import { Notice, Spinner } from "@/components/bits";
import { api, type Project } from "@/lib/api";
import { logClock, type LogLine } from "@/lib/log-entry";
import {
  compareRows,
  jsonFor,
  newest,
  reconcileEvents,
  valueFor,
  type Column,
  type Filter,
  type LogEvent,
  type Order,
} from "@/lib/log-explorer";
import {
  LogFilters,
  LogChart,
  spanLabel,
  ranges,
  type Service,
  type Span,
} from "./log-filters";
import { LogDetails, type Dock } from "./log-details";
import { LogTable, OrderMenus, standardColumns } from "./log-table";

type Answer = {
  services: Service[];
  lines: LogLine[];
  cut: boolean;
  searched: number;
  unread: string[];
  /** The pooler's health checks Velte left out of these lines. */
  checksHidden?: number;
};
type Result = {
  key: string;
  turn: number;
  answer?: Answer;
  events?: LogEvent[];
  end: number;
  error?: string;
};
const emptyEvents: LogEvent[] = [];
const pollInterval = 5000;

async function loadLogs(
  ref: string,
  minutes: string,
  search: string,
  types: string[],
  showChecks: boolean,
  signal: AbortSignal,
) {
  const params = new URLSearchParams({ minutes, level: "all" });
  if (search) params.set("q", search);
  // The pooler's health checks are left out by Velte unless asked for, so
  // they never push other lines out of the newest 300.
  if (showChecks) params.set("checks", "1");
  const read = (service: string) =>
    api<Answer>(
      "projects/" +
        ref +
        "/logs?" +
        params.toString() +
        (service ? "&service=" + encodeURIComponent(service) : ""),
      { signal },
    );
  if (types.length <= 1) return read(types[0] ?? "");
  // Selected services are queried individually so a busy pooler can't mask a quieter service.
  const parts: Answer[] = [];
  for (let offset = 0; offset < types.length; offset += 3) {
    parts.push(
      ...(await Promise.all(types.slice(offset, offset + 3).map(read))),
    );
  }
  return {
    services: parts[0].services,
    lines: parts.flatMap((p) => p.lines),
    cut: parts.some((p) => p.cut),
    searched: Math.max(...parts.map((p) => p.searched)),
    unread: parts.flatMap((p) => p.unread),
    checksHidden: parts.reduce((sum, p) => sum + (p.checksHidden ?? 0), 0),
  };
}

function exportJSON(rows: LogEvent[]) {
  const file = new Blob([JSON.stringify(rows.map(jsonFor), null, 2)], {
    type: "application/json",
  });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download =
    "velte-logs-" + new Date().toISOString().slice(0, 10) + ".json";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function toggle<T>(values: T[], item: T) {
  return values.includes(item)
    ? values.filter((v) => v !== item)
    : [...values, item];
}

function Splitter() {
  const divider = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState(42);
  const [vertical, setVertical] = useState(false);
  // Measure the actual split, including responsive docking and minimum sizes.
  useEffect(() => {
    const container = divider.current?.parentElement;
    const panel = divider.current?.nextElementSibling;
    if (!container || !panel) return;
    const observer = new ResizeObserver(() => {
      const side = getComputedStyle(container).flexDirection === "row";
      const length = side ? "clientWidth" : "clientHeight";
      if (container[length]) {
        setVertical(side);
        setSize(Math.round((100 * panel[length]) / container[length]));
      }
    });
    observer.observe(container);
    observer.observe(panel);
    return () => {
      observer.disconnect();
      container.style.removeProperty("--inspect-size");
    };
  }, []);
  function resize(node: HTMLElement, value: number) {
    const next = Math.max(26, Math.min(72, Math.round(value)));
    node.parentElement?.style.setProperty("--inspect-size", next + "%");
  }
  return (
    <div
      ref={divider}
      role="separator"
      aria-label="Resize log details"
      aria-orientation={vertical ? "vertical" : "horizontal"}
      className="log-divider"
      tabIndex={0}
      aria-valuemin={Math.min(26, size)}
      aria-valuemax={Math.max(72, size)}
      aria-valuenow={size}
      onPointerDown={(e) => {
        e.preventDefault();
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerMove={(e) => {
        if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
        const bounds = e.currentTarget.parentElement!.getBoundingClientRect();
        resize(
          e.currentTarget,
          100 *
            (vertical
              ? (bounds.right - e.clientX) / bounds.width
              : (bounds.bottom - e.clientY) / bounds.height),
        );
      }}
      onDoubleClick={(e) =>
        e.currentTarget.parentElement?.style.removeProperty("--inspect-size")
      }
      onKeyDown={(e) => {
        if (
          !["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(e.key)
        )
          return;
        e.preventDefault();
        e.stopPropagation();
        resize(e.currentTarget, size + (/Up|Left/.test(e.key) ? 5 : -5));
      }}
    />
  );
}

export function Logs({ project }: { project: Project }) {
  const query = useSearchParams();
  const [minutes, setMinutes] = useState(
    () => ranges.find(([n]) => query.get("minutes") === n)?.[0] ?? "60",
  );
  const [types, setTypes] = useState<string[]>(() =>
    query.get("service") ? [query.get("service")!] : [],
  );
  const [filters, setFilters] = useState<Filter[]>(() =>
    query.get("level") === "problems"
      ? [{ name: "Level", value: "info", exclude: true }]
      : [],
  );
  const [typed, setTyped] = useState("");
  const [search, setSearch] = useState("");
  const [showChecks, setShowChecks] = useState(false);
  const [showFilters, setShowFilters] = useState<boolean | null>(null);
  const [span, setSpan] = useState<Span | null>(null);
  const [order, setOrder] = useState<Order>(newest);
  const [columns, setColumns] = useState<Column[]>(standardColumns);
  const [following, setFollowing] = useState(false);
  const [turn, setTurn] = useState(0);
  const [selected, setSelected] = useState<LogEvent[]>([]);
  const [dock, setDock] = useState<Dock>("bottom");
  const [got, setGot] = useState<Result | null>(null);
  const [services, setServices] = useState<Service[]>([]);
  const [anchor, setAnchor] = useState<LogEvent | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const key = JSON.stringify([project.ref, minutes, types, search, showChecks]);
  const fresh = got?.key === key;
  const answer = fresh ? got.answer : undefined;
  const failed = fresh ? got.error : undefined;
  const waiting = !fresh || got.turn !== turn;
  const active = selected.at(-1);
  const events = (fresh && got.events) || emptyEvents;

  useEffect(() => {
    if (typed.trim() === search) return;
    const timer = window.setTimeout(() => {
      setSelected([]);
      setSpan(null);
      setSearch(typed.trim());
    }, 350);
    return () => window.clearTimeout(timer);
  }, [typed, search]);

  useEffect(() => {
    if (!waiting) return;
    const request = new AbortController();
    const { signal } = request;
    loadLogs(project.ref, minutes, search, types, showChecks, signal)
      .then((answer) => {
        if (signal.aborted) return;
        const names = new Map(answer.services.map((s) => [s.name, s.label]));
        const end = Date.now() + 1;
        setGot((previous) => ({
          key,
          turn,
          answer,
          end,
          events: reconcileEvents(
            answer.lines,
            names,
            previous?.key === key ? previous.events : undefined,
          ),
        }));
        setServices(answer.services);
      })
      .catch((caught: unknown) => {
        if (signal.aborted) return;
        const end = Date.now();
        // A transient failure should leave the last successful view readable.
        setGot((previous) => ({
          ...(previous?.key === key ? previous : { key, end }),
          turn,
          error:
            caught instanceof Error
              ? caught.message
              : "Could not read project logs.",
        }));
      });
    return () => request.abort();
  }, [waiting, key, turn, project.ref, minutes, types, search, showChecks]);

  useEffect(() => {
    if (!following || waiting) return;
    // Schedule only after the last read settles. Catch up on tab return.
    const refresh = () => {
      if (document.hidden) return;
      window.clearTimeout(timer);
      setTurn((n) => n + 1);
    };
    const timer = window.setTimeout(refresh, pollInterval);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [following, waiting]);

  function pauseLive() {
    // Cancel an in-flight poll as well as the next scheduled one.
    if (fresh && waiting && answer) setTurn(got.turn);
    setFollowing(false);
  }
  function toggleLive() {
    if (following) return pauseLive();
    setSpan(null);
    setFollowing(true);
    if (!waiting) setTurn((n) => n + 1);
  }

  const labels = useMemo(
    () => new Map(services.map((s) => [s.name, s.label])),
    [services],
  );
  const matched = useMemo(() => {
    const groups = new Map<string, string[]>();
    for (const f of filters)
      if (!f.exclude)
        groups.set(f.name, [...(groups.get(f.name) ?? []), f.value]);
    const exclusions = filters.filter((f) => f.exclude);
    return events.filter((row) => {
      for (const [name, values] of groups)
        if (!values.includes(valueFor(row, name))) return false;
      return !exclusions.some((f) => valueFor(row, f.name) === f.value);
    });
  }, [events, filters]);
  const rows = useMemo(
    () =>
      matched
        .filter(
          (r) =>
            !span ||
            (r.instant.getTime() >= span.start &&
              r.instant.getTime() < span.end),
        )
        .sort((a, b) => compareRows(a, b, order)),
    [matched, span, order],
  );

  function clearSelection() {
    setSelected([]);
    setAnchor(null);
  }
  function close() {
    const index = active ? rows.indexOf(active) : -1;
    clearSelection();
    requestAnimationFrame(() =>
      root.current
        ?.querySelector<HTMLButtonElement>('[data-row="' + index + '"]')
        ?.focus({ preventScroll: true }),
    );
  }
  function choose(row: LogEvent, extend = false, check = false) {
    if (!row) return;
    if (extend && anchor && rows.includes(anchor)) {
      const a = rows.indexOf(anchor),
        b = rows.indexOf(row);
      const next = rows.slice(Math.min(a, b), Math.max(a, b) + 1);
      setSelected(a > b ? next.reverse() : next);
    } else {
      const next = check ? toggle(selected, row) : [row];
      setAnchor(next.at(-1) ?? null);
      setSelected(next);
    }
  }
  function keys(e: KeyboardEvent) {
    if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
    if ((e.target as HTMLElement).closest("input,select,textarea,[role=menu]"))
      return;
    if (e.key === "Escape") {
      if (active) close();
      else setShowFilters(null);
    } else if (active && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
      e.preventDefault();
      choose(
        rows[rows.indexOf(active) + (e.key === "ArrowUp" ? -1 : 1)],
        e.shiftKey,
      );
    }
  }
  function apply(f: Filter) {
    clearSelection();
    setSpan(null);
    const same = (v: Filter) => v.name === f.name && v.value === f.value;
    setFilters((prev) => {
      const without = prev.filter((v) => !same(v));
      return prev.some((v) => same(v) && f.exclude === v.exclude)
        ? without
        : [...without, f];
    });
  }
  function changeType(name: string) {
    clearSelection();
    setSpan(null);
    setTypes(toggle(types, name));
  }
  function clear() {
    clearSelection();
    setTypes([]);
    setFilters([]);
    setTyped("");
    setSearch("");
    setSpan(null);
  }
  function reset() {
    clear();
    // Showing the pooler's checks is a view, not a filter: only a full reset
    // goes back to leaving them out.
    setShowChecks(false);
    setMinutes("60");
    setOrder(newest);
    setColumns(standardColumns);
  }
  const filtered = Boolean(types.length || filters.length || span || search);
  const problems = rows.filter((row) => row.level !== "info").length;
  function chip(text: string, remove: () => void) {
    return (
      <button
        type="button"
        className="filter-chip"
        key={text}
        title={text}
        aria-label={"Remove " + text}
        onClick={remove}
      >
        <span>{text}</span>
        <XIcon aria-hidden />
      </button>
    );
  }

  return (
    <div
      className="logs-page"
      data-filters={
        showFilters === null ? "auto" : showFilters ? "open" : "closed"
      }
      data-inspecting={Boolean(active)}
      onKeyDown={keys}
      ref={root}
    >
      <LogFilters
        {...{ minutes, services, types, events, filters, reset }}
        close={() => setShowFilters(false)}
        toggleType={changeType}
        toggleFilter={apply}
        setMinutes={(v) => {
          clearSelection();
          setSpan(null);
          setMinutes(v);
        }}
      />
      <button
        className="filter-scrim"
        aria-label="Dismiss filters"
        onClick={() => setShowFilters(false)}
      />
      <div className="logs-main">
        <div className="logs-toolbar">
          <button
            className="log-tool"
            title="Toggle filters"
            aria-label="Toggle filters"
            onClick={() =>
              setShowFilters(
                (v) => !(v ?? window.matchMedia("(min-width: 1024px)").matches),
              )
            }
          >
            <SidebarSimpleIcon aria-hidden />
          </button>
          <h1>Logs</h1>
          <label className="log-search">
            <MagnifyingGlassIcon aria-hidden />
            <input
              type="search"
              aria-label="Search the lines"
              placeholder="Search logs…"
              maxLength={100}
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
            />
          </label>
          <div className="logs-tools">
            <button
              className="log-tool"
              aria-label="Refresh logs"
              title="Refresh logs"
              disabled={waiting}
              onClick={() => {
                clearSelection();
                setSpan(null);
                setTurn((n) => n + 1);
              }}
            >
              {waiting ? (
                <Spinner className="size-4" />
              ) : (
                <ArrowClockwiseIcon aria-hidden />
              )}
            </button>
            <OrderMenus
              order={order}
              orderBy={setOrder}
              visible={columns}
              setVisible={setColumns}
            />
            <button
              className="log-tool"
              title="Download filtered logs as JSON"
              aria-label="Download logs"
              disabled={!rows.length}
              onClick={() => exportJSON(rows)}
            >
              <DownloadSimpleIcon aria-hidden />
            </button>
            <button
              className="log-tool live-switch"
              aria-label={following ? "Pause live logs" : "Start live logs"}
              aria-pressed={following}
              title={
                following
                  ? "Pause live updates"
                  : "Read new logs now and every five seconds"
              }
              onClick={toggleLive}
            >
              {following ? (
                <PauseIcon aria-hidden />
              ) : (
                <PlayCircleIcon aria-hidden />
              )}
              {following ? "Pause" : "Live"}
            </button>
          </div>
        </div>
        <div className="active-log-filters">
          <label className="period-chip">
            <span>Time range</span>
            <select
              aria-label="Log time range"
              value={minutes}
              onChange={(e) => {
                clearSelection();
                setSpan(null);
                setMinutes(e.target.value);
              }}
            >
              {ranges.map(([n, label]) => (
                <option key={n} value={n}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          {types.map((t) =>
            chip("Log type = " + (labels.get(t) ?? t), () => changeType(t)),
          )}
          {filters.map((f) =>
            chip(f.name + (f.exclude ? " ≠ " : " = ") + f.value, () =>
              apply(f),
            ),
          )}
          {span &&
            chip(spanLabel(span), () => {
              clearSelection();
              setSpan(null);
            })}
          {filtered && (
            <button className="log-reset" onClick={clear}>
              Clear filters
            </button>
          )}
        </div>
        {failed && (
          <Notice
            title={
              following
                ? "Could not update logs. Retrying automatically."
                : "The logs could not be read"
            }
            action={
              <button disabled={waiting} onClick={() => setTurn((n) => n + 1)}>
                Try again
              </button>
            }
          >
            {failed}
          </Notice>
        )}
        {answer && answer.unread.length > 0 && (
          <Notice tone="hold" title="Some services were unavailable">
            {answer.unread.map((s) => labels.get(s) ?? s).join(", ")}
          </Notice>
        )}
        {answer && got && (
          <LogChart
            rows={matched}
            end={got.end}
            minutes={minutes}
            span={span}
            select={(v) => {
              clearSelection();
              if (v && following) pauseLive();
              setSpan(v);
            }}
          />
        )}
        <div className="log-result-summary">
          <p role="status">
            {answer ? (
              <>
                {rows.length !== events.length && <>{rows.length} of </>}
                {events.length} {events.length === 1 ? "line" : "lines"}
                {problems > 0 && (
                  <>
                    {" "}
                    · {problems}{" "}
                    {problems === 1 ? "warning or error" : "warnings or errors"}
                  </>
                )}
                {answer.cut && (
                  <>
                    {" "}
                    · Latest {types.length > 1 ? "300 per service" : "300"} only
                  </>
                )}
                {answer.searched > 0 && (
                  <>
                    {" "}
                    · Searched up to {answer.searched.toLocaleString()} lines
                    per service
                  </>
                )}
                {following && got && (
                  <span
                    className="log-live-clock"
                    data-retrying={Boolean(failed)}
                  >
                    {failed ? "Retrying" : "Live"} · {logClock.format(got.end)}{" "}
                    · 5s
                  </span>
                )}
              </>
            ) : waiting ? (
              "Reading service logs…"
            ) : (
              ""
            )}
          </p>
          {(Boolean(answer?.checksHidden) || showChecks) && (
            <label title="The connection pooler is asked whether it is alive every ten seconds. Each answer is two lines.">
              <input
                type="checkbox"
                checked={showChecks}
                onChange={(e) => {
                  clearSelection();
                  setSpan(null);
                  setShowChecks(e.target.checked);
                }}
              />
              Show pooler health checks
              {!showChecks &&
                answer?.checksHidden &&
                " (" +
                  answer.checksHidden.toLocaleString() +
                  (answer.checksHidden === 1 ? " line" : " lines") +
                  " left out)"}
            </label>
          )}
        </div>
        <div className="logs-split" data-dock={dock}>
          {rows.length > 0 ? (
            <LogTable
              {...{ rows, active, selected, choose, order, waiting, following }}
              visible={columns}
              onOrder={setOrder}
            />
          ) : answer ? (
            <div className="inspect-empty">
              <MagnifyingGlassIcon size={22} aria-hidden />
              <h3>
                {services.length === 0
                  ? "No services are running"
                  : filtered
                    ? "No matching logs"
                    : "No events in this time range"}
              </h3>
              <p>
                {!filtered && answer.checksHidden
                  ? "Only the connection pooler's health checks were written in this time range."
                  : services.length
                    ? "Try another time range, service or search."
                    : "Start the project to see its service logs."}
              </p>
              {filtered && (
                <button onClick={clear} className="log-reset">
                  Reset filters
                </button>
              )}
            </div>
          ) : null}
          {active && (
            <>
              <Splitter />
              <LogDetails
                row={active}
                {...{ rows, selected, following, dock, apply }}
                onDock={setDock}
                onSelect={choose}
                onClose={close}
                onRequest={(id) => {
                  clear();
                  setTyped(id);
                  setSearch(id);
                }}
              />
            </>
          )}
        </div>
      </div>
    </div>
  );
}
