/** All views use only the sanitized entry returned by the project logs API. */
export type LogLine = {
  at: string;
  service: string;
  level: "error" | "warning" | "info";
  text: string;
  /** The gateway's ID for the request this line belongs to. */
  request?: string;
  /** Who the request's sign-in token named, as the gateway read it. */
  who?: { id?: string; role?: string; email?: string; anonymous?: string };
};

/** Add who made the request, unless the line itself already says. The
 * sign-in service names the person an account event is about, and that is
 * more exact than the token the request arrived with. */
export function nameWhoAsked(line: LogLine, fields: Map<string, string>) {
  if (line.request && !fields.has("Request ID"))
    fields.set("Request ID", line.request);
  const who = line.who;
  if (
    !who ||
    ["User ID", "Email", "Phone", "Done by"].some((name) => fields.has(name))
  )
    return;
  const refused = /^40[13]$/.test(fields.get("Status") ?? "");
  if (who.id) {
    fields.set("User ID", who.id);
    if (who.email) fields.set("Email", who.email);
    if (who.role) fields.set("Role", who.role);
    if (who.anonymous) fields.set("Sign-in method", "Anonymous");
    fields.set(
      "Named by",
      refused
        ? "The sign-in token sent with the request, which was refused"
        : "The sign-in token sent with the request",
    );
  } else if (who.role === "service_role")
    fields.set("Done by", "The server key");
  else if (who.role === "anon")
    fields.set("Done by", "The publishable key, with nobody signed in");
}

export function logDate(at: string) {
  return new Date(at.replace(/(\.\d{3})\d*Z$/, "$1Z"));
}

export const logClock = new Intl.DateTimeFormat(undefined, {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

export const logTime = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "medium",
});

export const preciseClock = new Intl.DateTimeFormat(undefined, {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  fractionalSecondDigits: 3,
});

function objectOf(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function parseObject(text: string) {
  if (!text.trimStart().startsWith("{")) return null;
  try {
    return objectOf(JSON.parse(text));
  } catch {
    // Logs can be plain text, multi-line fragments or truncated JSON.
    return null;
  }
}

function record(value: unknown) {
  return objectOf(Array.isArray(value) ? value[0] : value);
}

/** What the sign-in service calls each thing an account can do, in plain words. */
const ACCOUNT_EVENTS: Record<string, string> = {
  login: "Signed in",
  logout: "Signed out",
  token_refreshed: "Session renewed",
  token_revoked: "Session ended",
  user_signedup: "Signed up",
  user_repeated_signup: "Tried to sign up again",
  user_confirmation_requested: "Asked for a confirmation email",
  user_recovery_requested: "Asked for a password reset",
  user_reauthenticate_requested: "Asked to confirm it is them",
  user_updated_password: "Changed the password",
  user_modified: "Changed the account",
  user_deleted: "Account deleted",
  user_invited: "Invited",
  invite_accepted: "Accepted an invitation",
  identity_unlinked: "Removed a sign-in method",
  factor_in_progress: "Started adding a second step",
  factor_unenrolled: "Removed a second step",
  challenge_created: "Asked for a second-step code",
  verification_attempted: "Entered a second-step code",
  mfa_code_login: "Signed in with a second step",
};

/** Extract only explicit fields. Durations keep the units reported by the service. */
export function logInfo(text: string, database = false) {
  const json = parseObject(text);
  const meta = record(json?.metadata);
  const parsed = record(meta?.parsed) ?? record(json?.parsed);
  const req =
    record(json?.req) ?? record(json?.request) ?? record(meta?.request);
  const res =
    record(json?.res) ?? record(json?.response) ?? record(meta?.response);
  const sources = [
    json,
    parsed,
    meta,
    req,
    res,
    record(json?.context),
    record(json?.fields),
  ];
  function pick(...keys: string[]) {
    for (const source of sources) {
      if (!source) continue;
      for (const key of keys) {
        const field = source[key];
        if (
          (typeof field === "string" && field.trim()) ||
          typeof field === "number"
        )
          return String(field);
      }
    }
    return null;
  }
  const pg =
    database && !json
      ? text.match(
          /^(?:(.*?)\s+)?(DEBUG[1-5]?|LOG|NOTICE|INFO|WARNING|ERROR|FATAL|PANIC|STATEMENT|DETAIL|HINT):\s+(?:([0-9A-Z]{5}):\s+)?(.*)$/,
        )
      : null;
  const prefix = pg?.[1] ?? "";
  const login = prefix.match(/(?:^|\s)([\w.-]+)@([\w.-]+)\b/);
  const message =
    pick("event_message", "msg", "message", "msg_text", "error") ??
    (pg && pg[4]
      ? (/^(STATEMENT|DETAIL|HINT)$/.test(pg[2])
          ? pg[2].toLowerCase() + ": "
          : "") + pg[4]
      : null) ??
    text.replace(
      /^\d{2}:\d{2}:\d{2}(?:\.\d+)?\s+request_id=\S+\s+region=\S+\s+\[\w+\]\s+(?=.)/,
      "",
    );
  const request = database
    ? null
    : message.match(
        /\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|CONNECT|TRACE)\s+(\/[^\s"]*)(?:\s+HTTP\/[\d.]+"\s+(\d{3})\b)?/,
      );
  const id =
    pick("request_id", "requestId", "req_id", "reqId", "x-request-id") ??
    (database
      ? undefined
      : text.match(
          /(?:^|[\s,])(?:request[_-]?id|req[_-]?id|x-request-id)\s*[:=]\s*["']?([a-z\d_-][a-z\d_.:-]*)/i,
        )?.[1]);
  const requestId = id && /^[a-z\d_-][a-z\d_.:-]{0,99}$/i.test(id) ? id : null;
  const method = pick("method", "http_method") ?? request?.[1];
  const path = pick("path", "url", "request_uri") ?? request?.[2];
  const status = database
    ? null
    : (pick("status_code", "statusCode", "http_status", "status") ??
      request?.[3] ??
      message
        .match(/\bSent (\d{3})\b|^(\d{3}) (?=[A-Z]+ \/)/)
        ?.slice(1)
        .find(Boolean));
  const ms = pick("duration_ms", "latency_ms", "response_time_ms");
  const duration = ms
    ? ms + " ms"
    : (pick("duration", "latency", "responseTime") ??
      message.match(
        /\b(?:in|duration[:=])\s*([\d.]+\s*(?:µs|μs|us|ms|ns|s))\b/i,
      )?.[1]);
  const region =
    pick("region") ??
    (!database ? text.match(/\bregion=([a-zA-Z0-9_.-]+)/)?.[1] : null);
  const fields = new Map<string, string>();
  if (requestId) fields.set("Request ID", requestId);
  if (method) fields.set("Method", method);
  if (path) fields.set("Path", path);
  if (status) fields.set("Status", status);
  if (duration) fields.set("Duration", duration);
  if (region) fields.set("Region", region);
  const put = (name: string, value?: string | null) => {
    if (value) fields.set(name, value);
  };
  put("Component", pick("component", "module"));
  put("Host", pick("host", "hostname"));
  put("Pipeline ID", pick("pipeline_id"));
  put(
    "Trace ID",
    pick("trace_id", "traceId", "traceID") ??
      (!database ? text.match(/\btrace[_-]?id=([\w.:-]+)/i)?.[1] : null),
  );
  put(
    "Execution ID",
    pick("execution_id", "executionId", "function_execution_id") ??
      (!database ? text.match(/\bexecution[_-]?id=([\w.:-]+)/i)?.[1] : null),
  );
  put(
    "Severity",
    pick("error_severity", "severity", "level") ??
      (pg && !/^(STATEMENT|HINT|DETAIL)$/.test(pg[2]) ? pg[2] : null),
  );
  put("Code", pick("error_code", "code"));
  const user = record(json?.user) ?? record(meta?.user) ?? record(req?.user);
  function identity(key: string) {
    const v = user?.[key];
    return typeof v === "string" || typeof v === "number" ? String(v) : null;
  }
  // The sign-in service names who did something inside "auth_event". When
  // the server key did it, the actor is the key itself and the person it
  // acted on is under "traits".
  // The same account event is also written on its own, as "auth_audit_event".
  const event = record(json?.auth_event) ?? record(json?.auth_audit_event);
  const traits = record(event?.traits);
  const said = (source: typeof event, key: string) => {
    const v = source?.[key];
    return (typeof v === "string" && v.trim()) || typeof v === "number"
      ? String(v)
      : null;
  };
  const byKey = said(event, "actor_username") === "service_role";
  const known = byKey
    ? said(traits, "user_email")
    : said(event, "actor_username");
  put(
    "User ID",
    (byKey ? null : said(event, "actor_id")) ??
      said(traits, "user_id") ??
      pick("user_id", "userId", "auth_user_id", "actor_id") ??
      identity("id"),
  );
  put(
    "Email",
    pick("user_email") ??
      (known?.includes("@") ? known : null) ??
      identity("email") ??
      (database ? null : pick("email")),
  );
  put(
    "Phone",
    (known && /^\+?\d{6,15}$/.test(known) ? known : null) ??
      said(traits, "user_phone"),
  );
  put("Role", identity("role") ?? pick("user_role"));
  const action = said(event, "action");
  put(
    "Account event",
    action && (ACCOUNT_EVENTS[action] ?? action.replace(/_/g, " ")),
  );
  put("Sign-in method", said(traits, "provider") ?? pick("provider"));
  put("Done by", byKey ? "The server key" : null);
  put("Single sign-on", event?.actor_via_sso === true ? "Yes" : null);
  if (event) {
    put("Client address", pick("remote_addr") ?? said(event, "ip_address"));
    const within = said(event, "request_id");
    if (!requestId && within && /^[a-z\d_-][a-z\d_.:-]{0,99}$/i.test(within))
      fields.set("Request ID", within);
  }
  if (database) {
    const sqlState =
      pick("sqlstate", "sql_state_code", "sql_state", "state_code") ??
      pg?.[3] ??
      message.match(/\bSQLSTATE[ :=]+([A-Z0-9]{5})\b/i)?.[1];
    // A missing SQLSTATE is unknown. Never manufacture a successful statement code.
    put("SQLSTATE", sqlState);
    put("Command", pick("command_tag", "command"));
    put(
      "Query",
      pick("query", "statement") ??
        message.match(/^statement:\s*([\s\S]+)$/i)?.[1],
    );
    put(
      "Detail",
      pick("detail", "error_detail") ??
        message.match(/^detail:\s*([\s\S]+)$/i)?.[1],
    );
    put(
      "Hint",
      pick("hint", "error_hint") ?? message.match(/^hint:\s*([\s\S]+)$/i)?.[1],
    );
    put(
      "Database user",
      pick("user_name", "username", "db_user", "user") ?? login?.[1],
    );
    put(
      "Database",
      pick("database_name", "dbname", "database", "db") ?? login?.[2],
    );
    put(
      "Connection from",
      pick("connection_from", "remote_host", "client_addr", "remote_addr"),
    );
    put("Backend type", pick("backend_type"));
    put("Session ID", pick("session_id"));
    put("Session started", pick("session_start_time", "session_start"));
    put(
      "Process ID",
      pick("process_id", "pid") ?? prefix.match(/\[(\d+)\]/)?.[1],
    );
    put("Transaction ID", pick("transaction_id", "txid"));
    put("Virtual transaction ID", pick("virtual_transaction_id", "vxid"));
    put("Query ID", pick("query_id"));
    put("Application", pick("application_name"));
    put("Context", pick("context"));
  }
  return { message, fields, requestId, json };
}

/** Suppress only complete, successful pooler probes within this result.
 * A lone 204, a failed check, or a line from a different service stays visible. */
export function successfulChecks(lines: LogLine[]) {
  const byId = new Map<string, { start?: LogLine; finish?: LogLine }>();
  for (const line of lines) {
    if (line.service !== "supavisor" || line.level !== "info") continue;
    const { requestId, message } = logInfo(line.text);
    if (!requestId) continue;
    const pair = byId.get(requestId) ?? {};
    if (message === "HEAD /api/health") pair.start = line;
    else if (/^Sent 204\b/.test(message)) pair.finish = line;
    else continue;
    byId.set(requestId, pair);
  }
  const checked = new Set<LogLine>();
  for (const { start, finish } of byId.values()) {
    if (start && finish) {
      checked.add(start);
      checked.add(finish);
    }
  }
  return checked;
}
