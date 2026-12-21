"use client";

import {
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Menu } from "@base-ui/react/menu";
import {
  CaretDownIcon,
  CaretUpIcon,
  ClockIcon,
  ColumnsIcon,
  CopyIcon,
  DatabaseIcon,
  DotsThreeIcon,
  EqualsIcon,
  FingerprintIcon,
  GlobeIcon,
  IdentificationCardIcon,
  ListBulletsIcon,
  RowsIcon,
  StackIcon,
  UserIcon,
  XIcon,
} from "@phosphor-icons/react";
import { CopyButton } from "@/components/bits";
import { useToast } from "@/components/toast";
import { preciseClock } from "@/lib/log-entry";
import {
  type Filter,
  type LogEvent,
  timeline,
  jsonText,
  relations,
} from "@/lib/log-explorer";
import { LogMenu, LogSource, StatusCode } from "./log-parts";

export type Dock = "bottom" | "right";
const tabs = ["Overview", "Raw JSON", "Timeline", "User"] as const;
const logged = new Intl.DateTimeFormat("en-GB", {
  day: "2-digit",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});
const sqlFields = [
  "Message",
  "Severity",
  "SQLSTATE",
  "Command",
  "Query",
  "Detail",
  "Hint",
];
const sessionFields = [
  "Database user",
  "Database",
  "Connection from",
  "Backend type",
  "Session ID",
  "Session started",
  "Process ID",
];
const transactionFields = [
  "Transaction ID",
  "Virtual transaction ID",
  "Query ID",
];
const webFields = [
  "Message",
  "Severity",
  "Method",
  "Path",
  "Status",
  "Duration",
  ...relations,
];
const userFields = [
  "User ID",
  "Email",
  "Phone",
  "Role",
  "Account event",
  "Sign-in method",
  "Single sign-on",
  "Done by",
  "Named by",
  "Client address",
];
/** Without one of these a line does not say whose request it was. */
const identityFields = ["User ID", "Email", "Phone", "Done by"];
type Apply = (filter: Filter) => void;

function Field({
  name,
  value,
  apply,
}: {
  name: string;
  value?: string;
  apply: Apply;
}) {
  const notify = useToast();
  async function copy() {
    try {
      await navigator.clipboard.writeText(value!);
      notify("Copied " + name.toLowerCase());
    } catch {
      notify("Select the field value to copy it manually.", "bad");
    }
  }
  return (
    <div className="inspect-field">
      <dt>{name}</dt>
      <dd>
        <code>{value || "—"}</code>
        {value && (
          <LogMenu
            name={"Actions for " + name}
            className="field-actions"
            icon={<DotsThreeIcon weight="bold" size={18} aria-hidden />}
          >
            <Menu.Item onClick={() => apply({ name, value, exclude: false })}>
              <EqualsIcon aria-hidden />
              Filter equals
            </Menu.Item>
            <Menu.Item onClick={() => apply({ name, value, exclude: true })}>
              <span aria-hidden>≠</span>Filter not equals
            </Menu.Item>
            <Menu.Separator />
            <Menu.Item onClick={copy}>
              <CopyIcon aria-hidden />
              Copy {name}
            </Menu.Item>
          </LogMenu>
        )}
      </dd>
    </div>
  );
}

function Section({
  row,
  title,
  names,
  icon,
  expanded,
  apply,
}: {
  row: LogEvent;
  title: string;
  names: readonly string[];
  icon: ReactNode;
  expanded?: boolean;
  apply: Apply;
}) {
  const [open, setOpen] = useState(Boolean(expanded));
  return (
    <section className="inspect-group">
      <button
        type="button"
        className="inspect-title"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {icon}
        {title}
        <CaretDownIcon className="ml-auto" aria-hidden />
      </button>
      {open && (
        <dl>
          {names.map((name) => (
            <Field
              key={name}
              name={name}
              value={row.fields.get(name)}
              apply={apply}
            />
          ))}
        </dl>
      )}
    </section>
  );
}

function Overview({
  row,
  related,
  apply,
  onRequest,
}: {
  row: LogEvent;
  related: LogEvent[];
  apply: Apply;
  onRequest: (id: string) => void;
}) {
  const primary = row.database
    ? sqlFields
    : webFields.filter((key) => row.fields.has(key));
  const grouped = new Set([
    ...primary,
    ...userFields,
    ...sessionFields,
    ...transactionFields,
  ]);
  const attrs = Array.from(row.fields.keys()).filter(
    (name) => !grouped.has(name),
  );
  const isCheck =
    row.raw.service === "supavisor" &&
    related.some(
      (r) =>
        r.raw.service === "supavisor" && r.fields.get("Path") === "/api/health",
    );
  return (
    <>
      <div className="inspect-logged">
        <ClockIcon aria-hidden />
        Logged
        <time
          dateTime={row.raw.at}
          title={
            row.raw.at +
            " · " +
            Intl.DateTimeFormat().resolvedOptions().timeZone
          }
        >
          {logged.format(row.instant).replace(",", "")}
        </time>
      </div>
      {isCheck && (
        <div className="inspect-note">
          <strong>Pooler health check.</strong> These service events are
          excluded from the overview’s API count.
        </div>
      )}
      <Section
        key={row.database ? "pg" : "event"}
        row={row}
        apply={apply}
        expanded
        title={
          row.database
            ? "Statement"
            : row.fields.has("Method") || row.fields.has("Status")
              ? "Request"
              : "Event"
        }
        names={primary}
        icon={
          row.database ? (
            <DatabaseIcon aria-hidden />
          ) : (
            <GlobeIcon aria-hidden />
          )
        }
      />
      {row.database && (
        <>
          <Section
            row={row}
            apply={apply}
            title="Session"
            names={sessionFields}
            icon={<IdentificationCardIcon aria-hidden />}
          />
          <Section
            row={row}
            apply={apply}
            title="Transaction"
            names={transactionFields}
            icon={<StackIcon aria-hidden />}
          />
        </>
      )}
      <Section
        title="Attributes"
        names={attrs}
        row={row}
        apply={apply}
        icon={<ListBulletsIcon aria-hidden />}
      />
      {row.requestId && (
        <div className="inspect-link-row">
          <button onClick={() => onRequest(row.requestId!)}>
            Filter by request
          </button>
          <CopyButton value={row.requestId} what="request ID" />
        </div>
      )}
    </>
  );
}

export function LogDetails({
  row,
  rows,
  selected,
  following,
  dock,
  onDock,
  onSelect,
  onClose,
  apply,
  onRequest,
}: {
  row: LogEvent;
  rows: LogEvent[];
  selected: LogEvent[];
  following: boolean;
  dock: Dock;
  onDock: (dock: Dock) => void;
  onSelect: (next: LogEvent, extend?: boolean) => void;
  onClose: () => void;
  apply: Apply;
  onRequest: (id: string) => void;
}) {
  const [tab, setTab] = useState<(typeof tabs)[number]>("Overview");
  const panel = useRef<HTMLDivElement>(null);
  const header = useRef<HTMLElement>(null);
  const index = rows.indexOf(row);
  const related = useMemo(() => timeline(row, rows), [row, rows]);
  const ids = relations.filter((key) => row.fields.has(key));
  const user = identityFields.some((name) => row.fields.has(name))
    ? userFields.filter((name) => row.fields.has(name))
    : [];
  useLayoutEffect(() => {
    header.current?.focus({ preventScroll: true });
  }, []);
  useLayoutEffect(() => {
    if (panel.current) panel.current.scrollTop = 0;
  }, [tab, row]);

  return (
    <section
      className="log-inspector"
      role="region"
      aria-label="Log details"
      ref={header}
      tabIndex={-1}
    >
      <div className="inspect-bar">
        <LogSource row={row} />
        <StatusCode row={row} />
        <h2 title={row.message}>
          {selected.length > 1 ? selected.length + " selected · " : ""}
          {row.message}
        </h2>
        <CopyButton value={jsonText(selected)} what="selected logs" />
        <button
          className="log-tool"
          onClick={onClose}
          title="Close log details (Esc)"
          aria-label="Close log details"
        >
          <XIcon aria-hidden />
        </button>
      </div>
      <div className="inspect-tabs" role="tablist" aria-label="Event views">
        {tabs.map((name, i) => (
          <button
            key={name}
            role="tab"
            id={"event-tab-" + i}
            aria-selected={tab === name}
            aria-controls="event-panel"
            tabIndex={tab === name ? 0 : -1}
            onClick={() => setTab(name)}
            onKeyDown={(e) => {
              const j =
                e.key === "Home"
                  ? 0
                  : e.key === "End"
                    ? tabs.length - 1
                    : e.key === "ArrowLeft"
                      ? (i + tabs.length - 1) % tabs.length
                      : e.key === "ArrowRight"
                        ? (i + 1) % tabs.length
                        : null;
              if (j === null) return;
              e.preventDefault();
              setTab(tabs[j]);
              document.getElementById("event-tab-" + j)?.focus();
            }}
          >
            {name}
          </button>
        ))}
      </div>
      <div
        className="inspect-body"
        tabIndex={0}
        role="tabpanel"
        ref={panel}
        id="event-panel"
        aria-labelledby={"event-tab-" + tabs.indexOf(tab)}
      >
        {Array.from(row.raw.text).length >= 4000 && (
          <p className="inspect-note">
            This service message may be truncated at 4,000 characters.
          </p>
        )}
        {tab === "Overview" && (
          <Overview
            row={row}
            related={related}
            apply={apply}
            onRequest={onRequest}
          />
        )}
        {tab === "Raw JSON" && (
          <div className="inspect-json">
            <div>
              <span>Sanitized log entry</span>
              <CopyButton value={row.raw.text} what="raw message" />
              <CopyButton value={jsonText([row])} what="log as JSON" />
            </div>
            <pre>{jsonText([row])}</pre>
          </div>
        )}
        {tab === "Timeline" && (
          <>
            {ids.length > 0 && (
              <dl>
                {ids.map((name) => (
                  <Field
                    key={name}
                    name={name}
                    value={row.fields.get(name)}
                    apply={apply}
                  />
                ))}
              </dl>
            )}
            {row.requestId && (
              <div className="inspect-link-row">
                <button onClick={() => onRequest(row.requestId!)}>
                  Filter by request
                </button>
              </div>
            )}
            {related.length === 1 ? (
              <div className="inspect-empty">
                <FingerprintIcon aria-hidden size={23} />
                <h3>No related logs</h3>
                <p>
                  Events in these results are linked by request, trace or
                  function execution ID.
                </p>
              </div>
            ) : (
              <ol className="event-timeline">
                {related.map((event) => (
                  <li key={event.id}>
                    <button
                      aria-current={event === row ? "true" : undefined}
                      onClick={() => onSelect(event)}
                    >
                      <time dateTime={event.raw.at} title={event.raw.at}>
                        {preciseClock.format(event.instant)}
                      </time>
                      <span className="timeline-service">
                        <LogSource row={event} />
                        {event.label}
                      </span>
                      <span className="timeline-message">{event.message}</span>
                    </button>
                  </li>
                ))}
              </ol>
            )}
          </>
        )}
        {tab === "User" &&
          (user.length > 0 ? (
            <Section
              title="User information"
              row={row}
              apply={apply}
              expanded
              names={user}
              icon={<UserIcon aria-hidden />}
            />
          ) : (
            <div className="inspect-empty">
              <UserIcon size={23} aria-hidden />
              <h3>No signed-in user recorded</h3>
              <p>
                This line does not name a user.
                {row.fields.has("Database user")
                  ? " The database account appears under Session."
                  : " A request names its user when it arrives with a sign-in token. Lines that belong to no request, and lines written before this project's gateway was last updated, name nobody."}
              </p>
            </div>
          ))}
      </div>
      <footer className="inspect-footer">
        <span className="extend-hint">
          <kbd>⇧↑</kbd>
          <kbd>⇧↓</kbd> Extend selection
        </span>
        {following && <span className="follow-note">Live</span>}
        <span aria-live="polite" className="ml-auto tabular-nums">
          {index < 0
            ? "Outside current results"
            : index + 1 + " of " + rows.length}
        </span>
        <button
          className="log-tool"
          aria-label="Previous log"
          title="Previous log (↑)"
          disabled={index <= 0}
          onClick={(e) => onSelect(rows[index - 1], e.shiftKey)}
        >
          <CaretUpIcon aria-hidden />
        </button>
        <button
          className="log-tool"
          aria-label="Next log"
          title="Next log (↓)"
          disabled={index === rows.length - 1}
          onClick={(e) => onSelect(rows[index + 1], e.shiftKey)}
        >
          <CaretDownIcon aria-hidden />
        </button>
        <LogMenu
          name="Dock side"
          className="dock-menu"
          icon={
            dock === "right" ? (
              <ColumnsIcon aria-hidden />
            ) : (
              <RowsIcon aria-hidden />
            )
          }
        >
          <Menu.Item onClick={() => onDock("bottom")}>
            <RowsIcon aria-hidden />
            Dock to bottom
          </Menu.Item>
          <Menu.Item onClick={() => onDock("right")}>
            <ColumnsIcon aria-hidden />
            Dock to right
          </Menu.Item>
        </LogMenu>
      </footer>
    </section>
  );
}
