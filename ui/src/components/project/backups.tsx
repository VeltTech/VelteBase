"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowRightIcon,
  CloudArrowUpIcon,
  PauseIcon,
  PlayIcon,
} from "@phosphor-icons/react";
import { ActionButton, Notice, Pill, Section } from "@/components/bits";
import { BackupSets } from "@/components/project/backup-sets";
import { Drills, RestorePanel } from "@/components/project/backup-restore";
import { RecoveryKeyPanel } from "@/components/project/recovery-key";
import { SchedulePanel } from "@/components/project/backup-schedule";
import { JobPanel } from "@/components/project/recovery-job";
import { useSession } from "@/components/session";
import { useToast } from "@/components/toast";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { usePoll } from "@/hooks/use-poll";
import {
  api,
  ApiError,
  needsRestart,
  projectPath,
  type Project,
} from "@/lib/api";
import { moment } from "@/lib/format";
import {
  ago,
  DISTANCE,
  isOpen,
  PROTECTION,
  requestKey,
  size,
  took,
  type Backups,
  type Job,
  type JobEvent,
  type JobReport,
  type LimitedBackups,
  type Protection,
  type RestoreAttempt,
} from "@/lib/recovery";
import { cn } from "@/lib/utils";

const TAB =
  "-mb-px rounded-t-md border-b-2 border-transparent px-3 py-2 text-sm whitespace-nowrap text-muted-foreground outline-none transition-colors duration-150 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 aria-[current=page]:border-foreground aria-[current=page]:font-medium aria-[current=page]:text-foreground";

type Tab = "overview" | "sets" | "restore" | "schedule" | "drills";

const TABS: [Tab, string][] = [
  ["overview", "Overview"],
  ["sets", "Backups"],
  ["restore", "Restore"],
  ["schedule", "Schedules"],
  ["drills", "Recovery drills"],
];

export const backupsPath = (ref: string, tab: Tab = "overview", set?: string) =>
  projectPath(ref) +
  "&view=backups" +
  (tab === "overview" ? "" : "&tab=" + tab) +
  (set ? "&set=" + encodeURIComponent(set) : "");

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-sm [overflow-wrap:anywhere]">{children}</dd>
    </div>
  );
}

/** How the last finished restore went, for the time-to-recover objective. */
function lastDrill(restores: RestoreAttempt[]) {
  const done = restores.find(
    (attempt) =>
      attempt.state === "reconciled" &&
      attempt.finished &&
      typeof attempt.seconds === "number",
  );
  if (!done || !done.finished) return null;
  return { seconds: done.seconds ?? 0, when: done.finished };
}

function Objectives({
  protection,
  restores,
}: {
  protection: Protection;
  restores: RestoreAttempt[];
}) {
  const { objectives, last, pointInTime } = protection;
  const drill = lastDrill(restores);
  const rows: {
    name: string;
    target: string;
    result: ReactNode;
    standing: { label: string; tone: "ok" | "hold" | "bad" | "idle" };
  }[] = [
    {
      name: "Work that could be lost",
      target: `At most ${objectives.rpoTargetMinutes} minutes`,
      result:
        pointInTime && pointInTime.state !== "off" ? (
          <>
            Point-in-time recovery is on for the database only
            {pointInTime.coversUntil
              ? ", stored up to " + moment(pointInTime.coversUntil)
              : ""}
            . Stored files and settings come from the last recovery set
            {last ? ", made " + ago(last.ageSeconds) : ""}.
          </>
        ) : last ? (
          <>
            Recovery sets only. Work done since the last one, made{" "}
            {ago(last.ageSeconds)}, is not in it. Minutes-level recovery needs
            point-in-time recovery, which is not switched on.
          </>
        ) : (
          "No recovery set has been made yet."
        ),
      standing:
        pointInTime?.state === "on"
          ? { label: "Database only", tone: "hold" }
          : pointInTime && pointInTime.state !== "off"
            ? { label: "Needs attention", tone: "bad" }
            : { label: "Not met", tone: last ? "hold" : "bad" },
    },
    {
      name: "Time to be working again",
      target: `Within ${objectives.rtoTargetHours} hours`,
      result: drill ? (
        <>
          A restore to a new project on this computer took {took(drill.seconds)}
          , {moment(drill.when)}. Recovering onto another computer has not been
          measured here.
        </>
      ) : (
        "No restore has been run from this project's sets yet. Run a recovery drill to measure it."
      ),
      standing: drill
        ? { label: "Measured on this computer", tone: "ok" }
        : { label: "Untested", tone: "hold" },
    },
  ];
  return (
    <Section
      id="objectives"
      title="Recovery objectives"
      about="What was asked for, beside what has actually been shown to work."
    >
      <ul className="divide-y">
        {rows.map((row) => (
          <li
            key={row.name}
            className="grid gap-x-6 gap-y-1.5 py-3.5 first:pt-0 last:pb-0 sm:grid-cols-[12rem_minmax(0,1fr)_auto] sm:items-start"
          >
            <div>
              <p className="text-sm font-medium">{row.name}</p>
              <p className="text-xs text-muted-foreground">
                Target: {row.target}
              </p>
            </div>
            <p className="text-sm text-muted-foreground">{row.result}</p>
            <Pill tone={row.standing.tone} className="justify-self-start">
              {row.standing.label}
            </Pill>
          </li>
        ))}
      </ul>
    </Section>
  );
}

function OverviewTab({
  data,
  path,
  owner,
  refresh,
}: {
  data: Backups;
  path: (tab: Tab, set?: string) => string;
  owner: boolean;
  refresh: () => void;
}) {
  const { protection } = data;
  const word = PROTECTION[protection.status];
  const { last, schedule, repository, keys } = protection;
  return (
    <div className="flex flex-col gap-6">
      <div className={keys.ready ? "order-1" : ""}>
        <RecoveryKeyPanel keys={keys} owner={owner} onChanged={refresh} />
      </div>
      <Section
        id="protection"
        title="Protection"
        action={<Pill tone={word.tone}>{word.label}</Pill>}
      >
        {protection.reasons.length ? (
          <ul className="mb-5 space-y-1.5 text-sm">
            {protection.reasons.map((reason) => (
              <li key={reason} className="flex gap-2.5">
                <span
                  aria-hidden
                  className="mt-2 size-1.5 shrink-0 rounded-full bg-muted-foreground/60"
                />
                <span className="[overflow-wrap:anywhere]">{reason}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mb-5 text-sm text-muted-foreground">
            The latest recovery set is in place and nothing needs attention.
          </p>
        )}
        <dl className="grid grid-cols-1 gap-x-8 gap-y-5 sm:grid-cols-2 xl:grid-cols-4">
          <Fact label="Last good backup">
            {last ? (
              <>
                <Link
                  href={path("sets", last.set)}
                  className="font-medium underline-offset-4 hover:underline"
                >
                  {ago(last.ageSeconds)}
                </Link>
                <span className="block text-xs text-muted-foreground">
                  {size(last.size)}
                  {last.drilled
                    ? " · restore tested"
                    : last.verified
                      ? " · verified"
                      : ""}
                </span>
              </>
            ) : (
              "None yet"
            )}
          </Fact>
          <Fact label="Next scheduled backup">
            {schedule.enabled && schedule.nextUtc ? (
              <>
                {moment(schedule.nextUtc)}
                <span className="block text-xs text-muted-foreground">
                  Daily at {String(schedule.hour).padStart(2, "0")}:
                  {String(schedule.minute).padStart(2, "0")},{" "}
                  {schedule.timezone}
                </span>
              </>
            ) : (
              <>
                No schedule
                <Link
                  href={path("schedule")}
                  className="block text-xs text-link underline underline-offset-4 hover:no-underline"
                >
                  Set one up
                </Link>
              </>
            )}
          </Fact>
          <Fact label="Kept in">
            {repository.name}
            <span className="block text-xs text-muted-foreground">
              {DISTANCE[repository.distance] ?? repository.distance}
              {repository.reachable === false ? " · cannot be reached" : ""}
            </span>
          </Fact>
          <Fact label="Recovery key">
            {!keys.ready
              ? "Not set up"
              : keys.identityHere
                ? "Kept on this computer"
                : "Kept away from this computer"}
            <span className="block text-xs text-muted-foreground">
              {!keys.ready
                ? owner ? "Set it up above" : "Ask a workspace owner"
                : keys.lent
                  ? "Here for the restore that is running"
                  : keys.identityHere
                    ? "A restore can start from here"
                    : "A restore asks for the kit file"}
            </span>
          </Fact>
        </dl>
      </Section>
      <Objectives protection={protection} restores={data.restores} />
      <p className="text-sm text-muted-foreground">
        {protection.counts.sets}{" "}
        {protection.counts.sets === 1 ? "recovery set" : "recovery sets"} kept
        {protection.counts.drilled
          ? `, ${protection.counts.drilled} of them restore tested`
          : ""}
        .{" "}
        <Link
          href={path("sets")}
          className="inline-flex items-center gap-1 text-link underline underline-offset-4 hover:no-underline"
        >
          See them all <ArrowRightIcon aria-hidden className="size-3.5" />
        </Link>
      </p>
    </div>
  );
}

/** A viewer is told whether to worry, and nothing about what is kept. */
function Limited({ data }: { data: LimitedBackups }) {
  const word = PROTECTION[data.protection.status];
  return (
    <Section
      id="protection"
      title="Protection"
      action={<Pill tone={word.tone}>{word.label}</Pill>}
      className="mt-7"
    >
      {data.protection.reasons.length ? (
        <ul className="mb-4 space-y-1.5 text-sm">
          {data.protection.reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      ) : null}
      <dl className="grid grid-cols-1 gap-x-8 gap-y-5 sm:grid-cols-2">
        <Fact label="Last good backup">
          {data.protection.last
            ? moment(data.protection.last.created)
            : "None yet"}
        </Fact>
        <Fact label="Next scheduled backup">
          {data.protection.schedule.enabled && data.protection.schedule.next
            ? moment(data.protection.schedule.next)
            : "No schedule"}
        </Fact>
      </dl>
      <p className="mt-5 text-sm text-muted-foreground">
        Workspace owners and developers can see recovery sets and start
        backups. Only an owner can restore.
      </p>
    </Section>
  );
}

export function BackupsView({
  project,
  announced = false,
}: {
  project: Project;
  /** The page above already says that Velte is not answering. */
  announced?: boolean;
}) {
  const ref = project.ref;
  const query = useSearchParams();
  const router = useRouter();
  const asked = query.get("tab") as Tab | null;
  const tab: Tab = TABS.some(([name]) => name === asked) ? asked! : "overview";
  const chosen = query.get("set");
  const { member } = useSession();
  const notify = useToast();
  const owner = member.role === "owner";
  const [live, setLive] = useState(true);
  const [starting, setStarting] = useState(false);
  const [pending, setPending] = useState<"retry" | "cancel" | null>(null);
  const [followed, setFollowed] = useState<number | null>(null);
  const [hidden, setHidden] = useState<number[]>([]);
  const kept = useRef<Backups | LimitedBackups | null>(null);
  const log = useRef<{ job: number; events: JobEvent[]; cursor: number }>({
    job: 0,
    events: [],
    cursor: 0,
  });

  const backups = usePoll<Backups | LimitedBackups>(
    "backups:" + ref,
    async () => {
      // Paused: answer with what is already shown, so nothing moves.
      if (!live && kept.current) return kept.current;
      const found = await api<Backups | LimitedBackups>(
        `projects/${ref}/backups`,
      );
      kept.current = found;
      return found;
    },
    (data) => (data && !data.limited && data.jobs.some(isOpen) ? 2000 : 6000),
  );
  const data = backups.data;
  const full = data && !data.limited ? data : null;

  const open = full?.jobs.find(isOpen) ?? null;
  // Whatever is under way is what the page follows, and it stays in view
  // once it has finished, until it is hidden.
  if (open && followed !== open.id) setFollowed(open.id);
  const trouble = full?.protection.trouble?.job ?? null;
  const wanted =
    followed ??
    open?.id ??
    (trouble !== null && !hidden.includes(trouble) ? trouble : null);
  const jobId = wanted !== null && !hidden.includes(wanted) ? wanted : null;

  const report = usePoll<JobReport & { events: JobEvent[] }>(
    jobId !== null ? `job:${ref}:${jobId}` : null,
    async () => {
      if (log.current.job !== jobId)
        log.current = { job: jobId ?? 0, events: [], cursor: 0 };
      const held = log.current;
      const found = await api<JobReport>(
        `projects/${ref}/jobs/${jobId}?after=${held.cursor}`,
      );
      if (log.current === held && found.events.length) {
        held.events = [...held.events, ...found.events];
        held.cursor = found.cursor;
      }
      return { ...found, events: held.events };
    },
    (answer) => (!answer || isOpen(answer.job) ? 1500 : 30000),
  );
  const job: Job | null = report.data?.job ?? null;

  // Starting a job disables the control that started it, and a disabled
  // control cannot hold keyboard focus: it would fall back to the top of the
  // page. Hand it to the job's progress instead, once that is on the page.
  const panel = useRef<HTMLDivElement>(null);
  const claim = useRef(0);
  useEffect(() => {
    if (!claim.current || !panel.current || !job) return;
    if (Date.now() - claim.current > 8000) {
      claim.current = 0;
      return;
    }
    const at = document.activeElement;
    if (!at || at === document.body) {
      claim.current = 0;
      panel.current.focus();
    }
  });

  const path = (to: Tab, set?: string) => backupsPath(ref, to, set);
  const said = (caught: unknown, fallback: string) =>
    notify(
      caught instanceof ApiError
        ? needsRestart(caught)
          ? "Restart Velte once to turn backups on, then try again."
          : caught.message
        : fallback,
      "bad",
    );

  async function follow(next: Job) {
    claim.current = Date.now();
    setHidden((before) => before.filter((id) => id !== next.id));
    setFollowed(next.id);
    await Promise.all([backups.refresh(), report.refresh()]);
  }

  const backupBlocked = !full?.protection.keys.ready
    ? "A workspace owner must set up the recovery key first"
    : !full.protection.switchedOn || full.protection.recoveryMode
      ? "Backups are unavailable in the current recovery settings"
      : open?.operation === "backup"
        ? "A backup of this project is already under way"
        : project.state !== "ready"
          ? "Only a Ready project can be backed up"
          : backups.error
            ? "Waiting for backup status"
            : undefined;

  async function backUp() {
    if (starting || backupBlocked || member.role === "viewer") return;
    setStarting(true);
    try {
      const made = await api<{ job: Job; created: boolean }>(
        `projects/${ref}/backups`,
        { post: {}, headers: { "Idempotency-Key": requestKey() } },
      );
      notify("Backup started");
      await follow(made.job);
    } catch (caught) {
      said(caught, "The backup did not start. Try again.");
      await backups.refresh();
    } finally {
      setStarting(false);
    }
  }

  async function change(action: "retry" | "cancel") {
    if (!job) return;
    setPending(action);
    try {
      await api(`projects/${ref}/jobs/${job.id}/${action}`, { post: {} });
      await Promise.all([backups.refresh(), report.refresh()]);
    } catch (caught) {
      said(caught, "The request did not go through. Try again.");
    } finally {
      setPending(null);
    }
  }

  const header = (
    <>
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight">
            Backups &amp; Recovery
          </h1>
          <p className="mt-1.5 max-w-[62ch] text-sm text-muted-foreground">
            Recovery sets of {project.name}: its database, sign-in accounts,
            stored files, functions and settings, sealed and checked.
          </p>
        </div>
        {full && (
          <div className="flex max-w-full flex-wrap items-center gap-2">
            <Pill
              tone={backups.error ? "hold" : live ? "ok" : "idle"}
              live={Boolean(backups.error)}
            >
              {backups.error ? "Reconnecting" : live ? "Live" : "Paused"}
            </Pill>
            <Button
              type="button"
              variant="outline"
              size="sm"
              aria-pressed={live}
              title={
                live
                  ? "Stop this page from updating by itself"
                  : "Keep this page up to date by itself"
              }
              onClick={() => {
                setLive(!live);
                if (!live) backups.refresh();
              }}
            >
              {live ? <PauseIcon aria-hidden /> : <PlayIcon aria-hidden />}
              {live ? "Pause updates" : "Resume updates"}
            </Button>
            {!full.protection.keys.ready ? (
              tab !== "overview" && owner ? (
                <Link
                  className="text-sm font-medium text-link underline underline-offset-4"
                  href={path("overview")}
                >
                  Set up recovery key
                </Link>
              ) : null
            ) : member.role !== "viewer" ? (
              <ActionButton
                busy={starting}
                busyLabel="Starting…"
                icon={<CloudArrowUpIcon aria-hidden />}
                disabled={Boolean(backupBlocked)}
                title={backupBlocked}
                onClick={backUp}
              >
                Back up now
              </ActionButton>
            ) : null}
          </div>
        )}
      </div>
      {full && (
        <nav
          aria-label="Backups and recovery"
          className="mt-6 flex gap-x-1 overflow-x-auto border-b"
        >
          {TABS.map(([name, label]) => (
            <Link
              key={name}
              href={path(name)}
              scroll={false}
              aria-current={tab === name ? "page" : undefined}
              className={TAB}
            >
              {label}
            </Link>
          ))}
        </nav>
      )}
    </>
  );

  if (backups.error && !data)
    return (
      <>
        {header}
        <Notice
          className="mt-7"
          title={
            needsRestart(backups.error)
              ? "Restart Velte once to turn backups on"
              : "Backups did not load"
          }
          action={
            <Button variant="outline" size="sm" onClick={backups.refresh}>
              Try again
            </Button>
          }
        >
          {needsRestart(backups.error)
            ? "This page is newer than the Velte that is running. Close Velte's window and start it again."
            : backups.error.message}
        </Notice>
      </>
    );

  if (!data)
    return (
      <>
        {header}
        <div aria-hidden className="mt-7 space-y-4">
          <Skeleton className="h-40 rounded-lg" />
          <Skeleton className="h-28 rounded-lg" />
        </div>
        <p role="status" className="sr-only">
          Loading backups…
        </p>
      </>
    );

  if (data.limited)
    return (
      <>
        {header}
        <Limited data={data} />
      </>
    );

  const protection = data.protection;
  return (
    <>
      {header}
      <div className="mt-7 space-y-4 empty:hidden">
        {protection.recoveryMode && (
          <Notice tone="hold" title="This installation is in recovery mode">
            Its catalog was rebuilt from a repository. New backups and restores
            from this page wait until someone finishes reconciling it on the
            Velte computer: python manage.py recovery reconcile, then recovery
            finish.
          </Notice>
        )}
        {!protection.switchedOn && (
          <Notice tone="hold" title="Backups are switched off">
            This installation was started with VELTE_BACKUPS=off. Recovery sets
            already made are listed, and can be checked and restored on the
            Velte computer with python manage.py recovery.
          </Notice>
        )}
        {backups.error && !announced && (
          <Notice
            tone="hold"
            title="Showing what was last confirmed. Live status is unavailable."
          >
            {backups.error.message}
          </Notice>
        )}
      </div>
      <div
        ref={panel}
        tabIndex={-1}
        role="group"
        aria-label="Job progress"
        className={cn(
          "mt-7 rounded-xl outline-none focus-visible:ring-2 focus-visible:ring-ring/60",
          job && "min-h-24",
        )}
      >
        {job && report.data && (
          <JobPanel
            key={job.id}
            job={job}
            events={report.data.events}
            stale={Boolean(report.error || backups.error)}
            workerOnline={report.data.workerOnline}
            canChange={
              job.operation === "restore" ? owner : member.role !== "viewer"
            }
            pending={pending}
            onRetry={() => change("retry")}
            onCancel={() => change("cancel")}
            onDismiss={() => {
              setHidden((before) => [...before, job.id]);
              setFollowed(null);
            }}
            after={
              job.operation === "restore" ? (
                <Link
                  href={path("drills")}
                  className="text-link underline underline-offset-4 hover:no-underline"
                >
                  Read the verification report
                </Link>
              ) : job.set ? (
                <Link
                  href={path("sets", job.set)}
                  className="text-link underline underline-offset-4 hover:no-underline"
                >
                  Open the recovery set
                </Link>
              ) : null
            }
          />
        )}
        {tab === "overview" && (
          <OverviewTab
            data={data}
            path={path}
            owner={owner}
            refresh={backups.refresh}
          />
        )}
        {tab === "sets" && (
          <BackupSets
            projectRef={ref}
            data={data}
            chosen={chosen}
            role={member.role}
            busy={Boolean(open)}
            select={(set) =>
              router.replace(path("sets", set ?? undefined), { scroll: false })
            }
            onJob={follow}
            refresh={backups.refresh}
            restorePath={(set) => path("restore", set)}
          />
        )}
        {tab === "restore" && (
          <RestorePanel
            key={chosen ?? "latest"}
            project={project}
            data={data}
            chosen={chosen}
            owner={owner}
            busy={Boolean(open)}
            onJob={follow}
          />
        )}
        {tab === "schedule" && (
          <SchedulePanel
            projectRef={ref}
            owner={owner}
            live={live}
            changed={backups.refresh}
          />
        )}
        {tab === "drills" && (
          <Drills projectRef={ref} data={data} setPath={(set) => path("sets", set)} />
        )}
      </div>
    </>
  );
}
