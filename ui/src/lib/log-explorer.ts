import { logDate, logInfo, nameWhoAsked, type LogLine } from "./log-entry";

export const columns = [
  "Date",
  "Log type",
  "Status",
  "Method",
  "Pathname",
  "User",
  "Pipeline ID",
  "Event message",
] as const;
export type Column = (typeof columns)[number];
export type Order = { by: Column | "Level"; descending: boolean };
export type Filter = { name: string; value: string; exclude: boolean };
export const newest: Order = { by: "Date", descending: true };
export const levels = ["info", "warning", "error"] as const;
export const relations = ["Request ID", "Trace ID", "Execution ID"] as const;

// Basic Auth first challenges an anonymous Studio navigation. Only a matching
// successful redirect in this window can explain a 401. Pair one-to-one,
// including the full target, referrer and user agent. Keep both raw events.
function completedChallenges(lines: LogLine[]) {
  const matched = new Set<LogLine>();
  const pending = new Map<string, LogLine>();
  const entries = lines
    .filter(
      (line) =>
        (line.service === "kong" || line.service === "api-gw") &&
        line.level === "info" &&
        line.text.includes('"GET /velte-open'),
    )
    .sort((a, b) => a.at.localeCompare(b.at));
  for (const line of entries) {
    const request = line.text.match(
      /^(\S+) - (\S+) \[[^\]]+\] "GET (\/velte-open(?:\?[^ "]+)?) HTTP\/[\d.]+" (\d{3}) \d+ ("[^"]*" "[^"]*")/,
    );
    if (!request) continue;
    const [, client, user, target, status, browser] = request;
    const key = JSON.stringify([line.service, client, target, browser]);
    const earlier = pending.get(key);
    pending.delete(key);
    if (status === "401" && user === "-") pending.set(key, line);
    if (status === "302" && earlier) {
      const delay = logDate(line.at).getTime() - logDate(earlier.at).getTime();
      if (delay >= 0 && delay <= 2000) matched.add(earlier);
    }
  }
  return matched;
}

function toEvent(raw: LogLine, label: string, id: string, challenge: boolean) {
  const database = ["db", "postgres", "postgresql"].includes(raw.service);
  const info = logInfo(raw.text, database);
  const fields = info.fields;
  nameWhoAsked(raw, fields);
  const status = fields.get("Status");
  const reported = fields.get("Severity")?.toUpperCase() ?? "";
  const level =
    /^5\d\d$/.test(status ?? "") ||
    /^(ERROR|PANIC|FATAL|CRITICAL)$/.test(reported) ||
    raw.level === "error"
      ? "error"
      : (!challenge && /^4\d\d$/.test(status ?? "")) ||
          /^WARN(ING)?$/.test(reported) ||
          raw.level === "warning"
        ? "warning"
        : "info";
  const instant = logDate(raw.at);
  if (challenge) {
    fields.set(
      "Studio sign-in",
      "Challenge followed by a successful redirect (302)",
    );
    info.message = "Studio sign-in completed after challenge · " + info.message;
  }
  fields.set("Message", info.message);
  fields.set("Severity", reported || level.toUpperCase());
  fields.set("Timestamp (UTC)", raw.at);
  fields.set("Service", raw.service);
  return {
    id,
    raw,
    label,
    challenge,
    database,
    ...info,
    instant,
    level: level as LogLine["level"],
    // Docker preserves nanoseconds. Date alone loses the order inside a millisecond.
    fraction: (raw.at.match(/\.(\d+)Z$/)?.[1] ?? "").padEnd(9, "0"),
  };
}
export type LogEvent = ReturnType<typeof toEvent>;

// The API returns a rolling window, not an append-only stream. Keep the same
// object for unchanged entries so a new arrival cannot move a user's selection.
export function reconcileEvents(
  lines: LogLine[],
  labels: Map<string, string>,
  previous: LogEvent[] = [],
) {
  const byId = new Map(previous.map((entry) => [entry.id, entry]));
  const completed = completedChallenges(lines);
  const occurrences = new Map<string, number>();
  const next = lines.map((line) => {
    const key = line.service + "/" + line.at;
    const n = occurrences.get(key) ?? 0;
    occurrences.set(key, n + 1);
    const id = key + "/" + n;
    const old = byId.get(id);
    const challenge = completed.has(line);
    const label = labels.get(line.service) ?? line.service;
    if (
      old &&
      old.raw.text === line.text &&
      old.raw.level === line.level &&
      old.challenge === challenge &&
      old.label === label
    )
      return old;
    return toEvent(line, label, id, challenge);
  });
  return next.length === previous.length &&
    next.every((v, i) => v === previous[i])
    ? previous
    : next;
}

export function valueFor(entry: LogEvent, field: string) {
  const f = entry.fields;
  switch (field) {
    case "Date":
      return entry.raw.at;
    case "Log type":
      return entry.label;
    case "Status":
      return f.get("SQLSTATE") ?? f.get("Status") ?? "";
    case "User":
      return f.get("User ID") ?? f.get("Email") ?? f.get("Database user") ?? "";
    case "Pathname":
      return f.get("Path")?.split(/[?#]/, 1)[0] ?? "";
    case "Event message":
      return entry.message;
    case "Level":
      return entry.level;
    default:
      return f.get(field) ?? "";
  }
}
export function compareTime(a: LogEvent, b: LogEvent) {
  return (
    a.instant.getTime() - b.instant.getTime() ||
    a.fraction.localeCompare(b.fraction)
  );
}
const collator = new Intl.Collator(undefined, {
  numeric: true,
  sensitivity: "base",
});
export function compareRows(a: LogEvent, b: LogEvent, order: Order) {
  const { by, descending } = order;
  const dir = descending ? -1 : 1;
  if (by === "Date") return dir * compareTime(a, b);
  if (by === "Level")
    return (
      dir * (levels.indexOf(a.level) - levels.indexOf(b.level)) ||
      compareTime(b, a)
    );
  const left = valueFor(a, by),
    right = valueFor(b, by);
  // Empty values stay at the end in both directions.
  if (!left || !right)
    return Number(!!right) - Number(!!left) || compareTime(b, a);
  return dir * collator.compare(left, right) || compareTime(b, a);
}

export function timeline(active: LogEvent, rows: LogEvent[]) {
  const ids = relations.filter((k) => {
    const id = active.fields.get(k);
    return id && !/^\[|^(?:null|none|undefined|unknown|0+|-)$/i.test(id);
  });
  const scope = rows.includes(active) ? rows : [...rows, active];
  return scope
    .filter(
      (row) =>
        row === active ||
        ids.some((k) => row.fields.get(k) === active.fields.get(k)),
    )
    .sort(compareTime);
}

/** Export and copy only the server-sanitized log payload. */
export function jsonFor(entry: LogEvent) {
  return entry.json ? { ...entry.raw, text: entry.json } : entry.raw;
}
export function jsonText(entries: LogEvent[]) {
  return JSON.stringify(
    entries.length === 1 ? jsonFor(entries[0]) : entries.map(jsonFor),
    null,
    2,
  );
}
