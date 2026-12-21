"use client";

import {
  useEffect,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import Link from "next/link";
import {
  ArrowCounterClockwiseIcon,
  CheckCircleIcon,
  LockSimpleIcon,
  LockSimpleOpenIcon,
  MagnifyingGlassIcon,
  SealCheckIcon,
  WarningCircleIcon,
  XIcon,
} from "@phosphor-icons/react";
import { ActionButton, Pill } from "@/components/bits";
import { JobLog } from "@/components/project/recovery-job";
import { Steps } from "@/components/project/steps";
import { useToast } from "@/components/toast";
import { Button, buttonVariants } from "@/components/ui/button";
import { usePoll } from "@/hooks/use-poll";
import { api, ApiError, type Role } from "@/lib/api";
import { formatDay, formatTime, moment, parse } from "@/lib/format";
import {
  contents,
  jobProgress,
  ORIGIN,
  requestKey,
  SET_STATUS,
  setStatus,
  size,
  type Backups,
  type Check,
  type Job,
  type JobReport,
  type RecoverySet,
} from "@/lib/recovery";
import { cn } from "@/lib/utils";

const FIELD =
  "h-10 rounded-lg border border-input bg-card px-3 text-base outline-none transition-[border-color,box-shadow] duration-150 ease-out focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:h-9 md:text-sm";

type Filter = "all" | "verified" | "unverified" | "failed" | "hold" | "scheduled" | "manual";
type Sort = "newest" | "oldest" | "largest";

const FILTERS: [Filter, string][] = [
  ["all", "All sets"],
  ["verified", "Verified or restore tested"],
  ["unverified", "Not verified since stored"],
  ["failed", "Failed verification"],
  ["hold", "On hold"],
  ["scheduled", "Scheduled"],
  ["manual", "Started by a person"],
];

const matches = (set: RecoverySet, filter: Filter) =>
  filter === "all" ||
  (filter === "verified" && Boolean(set.verified) && !set.verifyFailed) ||
  (filter === "unverified" && !set.verified && !set.verifyFailed) ||
  (filter === "failed" && Boolean(set.verifyFailed)) ||
  (filter === "hold" && set.hold) ||
  (filter === "scheduled" && set.origin === "scheduled") ||
  (filter === "manual" && set.origin === "manual");

function when(value: string) {
  const date = parse(value);
  return date ? formatDay(date) + ", " + formatTime(date) : value;
}

function StatusPills({ set }: { set: RecoverySet }) {
  const word = SET_STATUS[setStatus(set)];
  return (
    <span className="flex flex-wrap gap-1.5">
      <Pill tone={word.tone}>{word.label}</Pill>
      {set.hold && <Pill tone="hold">On hold</Pill>}
    </span>
  );
}

const CHECK_KIND: Record<string, string> = {
  archive: "Stored parts read back and compared",
  drill: "Restored to a new project and compared",
};

const PART: Record<string, string> = {
  manifest: "Signed list of parts",
  database: "Database",
  roles: "Database roles",
  files: "Stored files",
  config: "Settings and functions",
  expectations: "What the project held",
};

function Outcome({ ok, children }: { ok: boolean; children: ReactNode }) {
  return (
    <li className="flex items-start gap-2.5 py-1.5 text-sm">
      {ok ? (
        <CheckCircleIcon
          aria-hidden
          weight="fill"
          className="mt-0.5 size-4 shrink-0 text-ok"
        />
      ) : (
        <WarningCircleIcon
          aria-hidden
          weight="fill"
          className="mt-0.5 size-4 shrink-0 text-bad"
        />
      )}
      <span className="min-w-0 [overflow-wrap:anywhere]">
        <span className="sr-only">{ok ? "Passed: " : "Failed: "}</span>
        {children}
      </span>
    </li>
  );
}

/** What one check looked at, part by part. */
function CheckDetail({ check }: { check: Check }) {
  const detail = check.detail;
  const parts: { name: string; ok: boolean; problem?: string; detail?: string }[] =
    Array.isArray(detail)
      ? detail
      : detail && typeof detail === "object" && "checks" in detail
        ? ((detail as { checks: typeof parts }).checks ?? [])
        : [];
  const differences =
    detail && typeof detail === "object" && "differences" in detail
      ? ((detail as { differences: unknown[] }).differences ?? [])
      : [];
  return (
    <li className="py-4 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-medium">
          {CHECK_KIND[check.kind] ?? check.kind}
        </p>
        <span className="flex items-center gap-3">
          <time dateTime={check.time} className="text-xs text-muted-foreground">
            {when(check.time)}
          </time>
          <Pill tone={check.ok ? "ok" : "bad"}>
            {check.ok ? "Passed" : "Failed"}
          </Pill>
        </span>
      </div>
      {parts.length ? (
        <ul className="mt-2">
          {parts.map((part) => (
            <Outcome key={part.name} ok={part.ok}>
              {PART[part.name] ?? part.name}
              {part.problem || part.detail ? (
                <span className="block text-muted-foreground">
                  {part.problem || part.detail}
                </span>
              ) : null}
            </Outcome>
          ))}
        </ul>
      ) : null}
      {differences.length ? (
        <p className="mt-2 text-sm text-bad">
          {differences.length}{" "}
          {differences.length === 1 ? "difference" : "differences"} from what
          the set says the project held. The restore report lists them.
        </p>
      ) : null}
    </li>
  );
}

type Pane = "overview" | "steps" | "verification" | "log";

function SetDetail({
  projectRef,
  set,
  made,
  checks,
  role,
  busy,
  onJob,
  refresh,
  close,
  restorePath,
  anchor,
}: {
  projectRef: string;
  set: RecoverySet;
  /** The job that made the set, while it is still in the recent history. */
  made: Job | null;
  checks: Check[];
  role: Role;
  busy: boolean;
  onJob: (job: Job) => Promise<void>;
  refresh: () => Promise<void>;
  close: () => void;
  restorePath: string;
  /** Where keyboard focus goes when a set is opened from the list. */
  anchor: RefObject<HTMLElement | null>;
}) {
  const [pane, setPane] = useState<Pane>("overview");
  const [verifying, setVerifying] = useState(false);
  const [holding, setHolding] = useState(false);
  const notify = useToast();
  const history = usePoll<JobReport>(
    made && (pane === "steps" || pane === "log")
      ? `set-job:${projectRef}:${made.id}`
      : null,
    () => api<JobReport>(`projects/${projectRef}/jobs/${made?.id}?after=0`),
    60000,
  );
  const failed = (caught: unknown) =>
    notify(
      caught instanceof ApiError
        ? caught.message
        : "The request did not go through. Try again.",
      "bad",
    );

  async function verify() {
    setVerifying(true);
    try {
      const started = await api<{ job: Job }>(
        `projects/${projectRef}/backups/${set.id}/verify`,
        { post: {}, headers: { "Idempotency-Key": requestKey() } },
      );
      notify("Verification started");
      await onJob(started.job);
    } catch (caught) {
      failed(caught);
    } finally {
      setVerifying(false);
    }
  }

  async function hold() {
    setHolding(true);
    try {
      await api(`projects/${projectRef}/backups/${set.id}/hold`, {
        post: { hold: !set.hold },
      });
      notify(
        set.hold
          ? "Released. Retention may remove this set."
          : "On hold. Retention will not remove this set.",
      );
      await refresh();
    } catch (caught) {
      failed(caught);
    } finally {
      setHolding(false);
    }
  }

  const panes: [Pane, string][] = [
    ["overview", "Overview"],
    ["steps", "Steps"],
    ["verification", "Verification"],
    ["log", "Log"],
  ];
  const facts: [string, ReactNode][] = [
    ["Project as it was", when(set.snapshot)],
    ["Stored", set.stored ? when(set.stored) : "Not confirmed"],
    ["Size, sealed", size(set.size)],
    ["Holds", contents(set) || "Not recorded"],
    [
      "Stored files",
      set.files === null
        ? "Not recorded"
        : `${set.files.toLocaleString("en")} (${size(set.fileBytes ?? 0)})`,
    ],
    ["Functions", set.functions.length ? set.functions.join(", ") : "None"],
    ["Made by", ORIGIN[set.origin] ?? set.origin],
    ["Kept in", set.repository],
    ["Sealed for key", set.key || "Not recorded"],
    [
      "Last verified",
      set.verifyFailed
        ? "Failed " + moment(set.verifyFailed)
        : set.verified
          ? moment(set.verified)
          : "Not since it was stored",
    ],
    ["Restore tested", set.drilled ? moment(set.drilled) : "Not yet"],
  ];

  return (
    <section
      ref={anchor}
      tabIndex={-1}
      aria-label={"Recovery set from " + when(set.created)}
      data-set={set.id}
      className="sticky bottom-0 z-10 mt-5 max-h-[70vh] overflow-y-auto overscroll-contain rounded-t-xl border bg-card shadow-[0_-6px_24px_-12px_#0000002e] outline-none focus-visible:ring-2 focus-visible:ring-ring/60 sm:rounded-xl"
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          close();
        }
      }}
    >
      <div className="sticky top-0 z-10 border-b bg-card px-4 pt-4 sm:px-5">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-base font-semibold">
              Recovery set from {when(set.created)}
            </h2>
            <p className="mt-0.5 font-mono text-xs text-muted-foreground [overflow-wrap:anywhere]">
              {set.id}
            </p>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label="Close details"
            onClick={close}
          >
            <XIcon aria-hidden />
          </Button>
        </div>
        <div
          role="tablist"
          aria-label="Recovery set details"
          className="mt-3 flex gap-x-1 overflow-x-auto"
          onKeyDown={(event) => {
            // Left and right move between the panes, as tabs do everywhere else.
            const at = panes.findIndex(([name]) => name === pane);
            const to =
              event.key === "ArrowRight"
                ? (at + 1) % panes.length
                : event.key === "ArrowLeft"
                  ? (at + panes.length - 1) % panes.length
                  : event.key === "Home"
                    ? 0
                    : event.key === "End"
                      ? panes.length - 1
                      : -1;
            if (to < 0) return;
            event.preventDefault();
            setPane(panes[to][0]);
            document.getElementById("set-tab-" + panes[to][0])?.focus();
          }}
        >
          {panes.map(([name, label]) => (
            <button
              key={name}
              type="button"
              role="tab"
              id={"set-tab-" + name}
              aria-selected={pane === name}
              aria-controls="set-pane"
              tabIndex={pane === name ? 0 : -1}
              className="-mb-px rounded-t-md border-b-2 border-transparent px-3 py-2 text-sm whitespace-nowrap text-muted-foreground outline-none transition-colors duration-150 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 aria-selected:border-foreground aria-selected:font-medium aria-selected:text-foreground"
              onClick={() => setPane(name)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      <div
        id="set-pane"
        role="tabpanel"
        aria-labelledby={"set-tab-" + pane}
        tabIndex={0}
        className="px-4 py-4 outline-none focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:ring-inset sm:px-5 sm:py-5"
      >
        {pane === "overview" && (
          <>
            <div className="mb-4">
              <StatusPills set={set} />
            </div>
            <dl className="grid grid-cols-1 gap-x-8 gap-y-4 sm:grid-cols-2 lg:grid-cols-3">
              {facts.map(([label, value]) => (
                <div key={label} className="min-w-0">
                  <dt className="text-xs text-muted-foreground">{label}</dt>
                  <dd className="mt-0.5 text-sm [overflow-wrap:anywhere]">
                    {value}
                  </dd>
                </div>
              ))}
            </dl>
            <div className="mt-5 flex flex-wrap gap-2">
              {role !== "viewer" && (
                <ActionButton
                  variant="outline"
                  busy={verifying}
                  busyLabel="Starting…"
                  disabled={busy}
                  title={
                    busy
                      ? "Wait for the job that is running to finish"
                      : "Read every stored part back and compare it with the signed list"
                  }
                  icon={<SealCheckIcon aria-hidden />}
                  onClick={verify}
                >
                  Verify
                </ActionButton>
              )}
              {role === "owner" && (
                <>
                  <Link
                    href={restorePath}
                    className={buttonVariants({ variant: "outline" })}
                  >
                    <ArrowCounterClockwiseIcon aria-hidden />
                    Restore to a new project…
                  </Link>
                  <ActionButton
                    variant="ghost"
                    busy={holding}
                    busyLabel="Saving…"
                    icon={
                      set.hold ? (
                        <LockSimpleOpenIcon aria-hidden />
                      ) : (
                        <LockSimpleIcon aria-hidden />
                      )
                    }
                    onClick={hold}
                  >
                    {set.hold ? "Release hold" : "Keep until released"}
                  </ActionButton>
                </>
              )}
            </div>
          </>
        )}
        {pane === "verification" &&
          (checks.length ? (
            <ul className="divide-y">
              {checks.map((check) => (
                <CheckDetail key={check.id} check={check} />
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">
              Every part was read back and compared when this set was stored.
              It has not been checked again since. Choose Verify on the
              Overview tab to check it now.
            </p>
          ))}
        {(pane === "steps" || pane === "log") &&
          (!made ? (
            <p className="text-sm text-muted-foreground">
              The job that made this set is no longer in the recent history.
            </p>
          ) : !history.data ? (
            <p role="status" className="text-sm text-muted-foreground">
              {history.error ? history.error.message : "Loading…"}
            </p>
          ) : pane === "steps" ? (
            <Steps
              id={"set-steps-" + made.id}
              progress={jobProgress(history.data.job, history.data.events)}
              title="How this set was made"
              listLabel="Backup steps"
              compact
            />
          ) : (
            <JobLog events={history.data.events} open />
          ))}
      </div>
    </section>
  );
}

export function BackupSets({
  projectRef,
  data,
  chosen,
  role,
  busy,
  select,
  onJob,
  refresh,
  restorePath,
}: {
  projectRef: string;
  data: Backups;
  chosen: string | null;
  role: Role;
  /** A job is under way for this project, so another cannot start. */
  busy: boolean;
  select: (set: string | null) => void;
  onJob: (job: Job) => Promise<void>;
  refresh: () => Promise<void>;
  restorePath: (set: string) => string;
}) {
  const [sought, setSought] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [sort, setSort] = useState<Sort>("newest");
  const kept = data.sets.filter((set) => !set.removed);
  const wanted = sought.trim().toLowerCase();
  const shown = kept
    .filter((set) => matches(set, filter))
    .filter(
      (set) =>
        !wanted ||
        set.id.toLowerCase().includes(wanted) ||
        when(set.created).toLowerCase().includes(wanted) ||
        (ORIGIN[set.origin] ?? set.origin).toLowerCase().includes(wanted) ||
        SET_STATUS[setStatus(set)].label.toLowerCase().includes(wanted),
    )
    .sort((a, b) =>
      sort === "largest"
        ? b.size - a.size
        : sort === "oldest"
          ? a.created.localeCompare(b.created)
          : b.created.localeCompare(a.created),
    );
  const open = kept.find((set) => set.id === chosen) ?? null;
  const openId = open?.id ?? null;
  // Opening a set from the list takes focus to its details, and closing them
  // gives it back to the row, so the keyboard never ends up at the page top.
  const list = useRef<HTMLUListElement>(null);
  const detail = useRef<HTMLElement>(null);
  const opening = useRef(false);
  useEffect(() => {
    if (opening.current && openId) {
      opening.current = false;
      detail.current?.focus();
    }
  }, [openId]);
  const rowOf = (id: string) =>
    [...(list.current?.querySelectorAll<HTMLButtonElement>("button[data-row]") ?? [])].find(
      (row) => row.dataset.row === id,
    );

  if (!kept.length)
    return (
      <div className="rounded-lg border border-dashed px-6 py-12 text-center">
        <h2 className="text-base font-medium">No recovery sets yet</h2>
        <p className="mx-auto mt-1.5 max-w-md text-sm text-muted-foreground">
          {role === "viewer"
            ? "An owner or developer can make the first one."
            : "Choose Back up now to make the first one. It takes a copy of the database, sign-in accounts, stored files, functions and settings."}
        </p>
      </div>
    );

  return (
    <>
      <div className="flex flex-wrap items-end gap-3">
        <label className="relative min-w-0 flex-1 basis-56">
          <span className="sr-only">Search recovery sets</span>
          <MagnifyingGlassIcon
            aria-hidden
            className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
          />
          <input
            type="search"
            value={sought}
            placeholder="Search by date, status or set name"
            autoComplete="off"
            spellCheck={false}
            className={cn(FIELD, "w-full pl-9")}
            onChange={(event) => setSought(event.target.value)}
          />
        </label>
        <label className="grid gap-1 text-xs text-muted-foreground">
          Show
          <select
            value={filter}
            className={cn(FIELD, "text-foreground")}
            onChange={(event) => setFilter(event.target.value as Filter)}
          >
            {FILTERS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="grid gap-1 text-xs text-muted-foreground">
          Sort by
          <select
            value={sort}
            className={cn(FIELD, "text-foreground")}
            onChange={(event) => setSort(event.target.value as Sort)}
          >
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
            <option value="largest">Largest first</option>
          </select>
        </label>
      </div>
      <p role="status" className="mt-3 text-xs text-muted-foreground">
        {shown.length === kept.length
          ? `${kept.length} ${kept.length === 1 ? "set" : "sets"}`
          : `${shown.length} of ${kept.length} sets`}
      </p>
      <ul
        ref={list}
        aria-label="Recovery sets"
        className="mt-2 divide-y overflow-hidden rounded-xl border bg-card"
      >
        {shown.map((set) => (
          <li key={set.id}>
            <button
              type="button"
              aria-pressed={set.id === chosen}
              data-row={set.id}
              className="grid w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 px-4 py-3 text-left outline-none transition-colors duration-150 hover:bg-muted/60 focus-visible:bg-muted/60 focus-visible:ring-2 focus-visible:ring-ring/60 focus-visible:ring-inset aria-pressed:bg-muted sm:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)_5.5rem_auto] sm:px-5"
              onClick={() => {
                opening.current = set.id !== chosen;
                select(set.id === chosen ? null : set.id);
              }}
            >
              <span className="min-w-0">
                <span className="block text-sm font-medium">
                  {when(set.created)}
                </span>
                <span className="block text-xs text-muted-foreground">
                  {ORIGIN[set.origin] ?? set.origin}
                </span>
              </span>
              <span className="text-[0.8125rem] text-muted-foreground max-sm:col-start-1 max-sm:row-start-2">
                {contents(set) || "Contents not recorded"}
              </span>
              <span className="text-sm tabular-nums max-sm:col-start-2 max-sm:row-start-1 max-sm:text-right sm:text-right">
                {size(set.size)}
              </span>
              <span className="max-sm:col-span-2 sm:justify-self-end">
                <StatusPills set={set} />
              </span>
            </button>
          </li>
        ))}
        {!shown.length && (
          <li className="px-5 py-8 text-center text-sm text-muted-foreground">
            No recovery set matches. Clear the search or choose All sets.
          </li>
        )}
      </ul>
      {open && (
        <SetDetail
          key={open.id}
          projectRef={projectRef}
          set={open}
          made={
            data.jobs.find(
              (job) => job.operation === "backup" && job.set === open.id,
            ) ?? null
          }
          checks={data.checks.filter((check) => check.set === open.id)}
          role={role}
          busy={busy}
          onJob={onJob}
          refresh={refresh}
          close={() => {
            rowOf(open.id)?.focus();
            select(null);
          }}
          restorePath={restorePath(open.id)}
          anchor={detail}
        />
      )}
    </>
  );
}
