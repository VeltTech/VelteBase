// Backups and recovery: what the console is told, and how it reads it.

import type { Progress, Step, StepStatus } from "@/lib/progress";
import type { Tone } from "@/lib/vocabulary";

export type JobState =
  | "queued"
  | "running"
  | "waiting_for_dependency"
  | "cancelling"
  | "cancelled"
  | "failed"
  | "succeeded";

export type Operation = "backup" | "restore" | "verify" | "branch";

export interface Job {
  id: number;
  operation: Operation;
  state: JobState;
  step: string | null;
  steps: { key: string; name: string }[];
  attempt: number;
  attempts: number;
  progress: Record<string, number>;
  set: string | null;
  project: string;
  request: string;
  scheduled: boolean;
  created: string;
  started: string | null;
  finished: string | null;
  cancelRequested: boolean;
  /** Seconds since the worker doing it last said it was alive. */
  quietFor: number | null;
  stale: boolean;
  /** Seconds until it is tried again by itself. */
  retryIn: number | null;
  error: { code: string | null; message: string; advice: string } | null;
}

export interface JobEvent {
  id: number;
  time: string;
  attempt: number;
  step: string | null;
  kind: string;
  message: string;
}

export interface JobReport {
  job: Job;
  events: JobEvent[];
  cursor: number;
  workerOnline: boolean;
  time: string;
}

export interface RecoverySet {
  id: string;
  created: string;
  snapshot: string;
  size: number;
  origin: string;
  repository: string;
  key: string;
  stored: string | null;
  verified: string | null;
  verifyFailed: string | null;
  drilled: string | null;
  hold: boolean;
  removed: string | null;
  tables: number | null;
  rows: number | null;
  accounts: number | null;
  files: number | null;
  fileBytes: number | null;
  functions: string[];
}

export type ProtectionStatus =
  "protected" | "attention" | "overdue" | "unprotected";

export interface Repository {
  name: string;
  kind: string;
  distance: string;
  removal: string;
  reachable?: boolean;
  problem?: string;
}

export interface Schedule {
  enabled: boolean;
  hour: number;
  minute: number;
  timezone: string;
  keepDaily: number;
  keepWeekly: number;
  repository: string | null;
  /** False while no schedule has ever been saved for the project. */
  saved?: boolean;
  next: string | null;
  nextUtc: string | null;
  schedulerOnline: boolean;
}

export interface PointInTime {
  state: "off" | "on" | "behind" | "attention";
  base?: string | null;
  coversUntil?: string | null;
  lastStored?: string | null;
  problem?: string | null;
  covers?: string;
  expectedLagSeconds?: number;
  storedAgoSeconds?: number;
}

export interface Protection {
  status: ProtectionStatus;
  reasons: string[];
  switchedOn: boolean;
  recoveryMode: boolean;
  keys: {
    ready: boolean;
    key: string | null;
    identityHere: boolean;
    /** The reading key is here only for one restore, then taken off again. */
    lent: { job: number | null; until: number } | null;
    signers: number;
  };
  repository: Repository;
  schedule: Schedule;
  last: {
    set: string;
    created: string;
    snapshot: string;
    size: number;
    verified: string | null;
    drilled: string | null;
    ageSeconds: number;
  } | null;
  trouble: {
    job: number;
    state: "failed" | "waiting";
    message: string | null;
    code: string | null;
  } | null;
  pointInTime?: PointInTime;
  counts: { sets: number; failed: number; drilled: number };
  objectives: {
    rpoTargetMinutes: number;
    rtoTargetHours: number;
    rpoBySnapshots: string;
    pointInTime: string;
    rto: "measured" | "untested";
  };
}

/** What a viewer is told: enough to know whether to worry. */
export interface LimitedProtection {
  status: ProtectionStatus;
  reasons: string[];
  last: { created: string } | null;
  schedule: { enabled: boolean; next: string | null };
}

export interface RestoreAttempt {
  id: number;
  job: number | null;
  set: string;
  state: string;
  target: { ref: string; name: string } | null;
  created: string;
  finished: string | null;
  report: boolean;
  /** How long the whole restore took, as its report measured it. */
  seconds?: number | null;
}

export interface Check {
  id: number;
  set: string;
  time: string;
  kind: string;
  ok: boolean;
  detail: unknown;
}

export interface Backups {
  protection: Protection;
  sets: RecoverySet[];
  jobs: Job[];
  restores: RestoreAttempt[];
  checks: Check[];
  limited?: false;
}

export interface LimitedBackups {
  protection: LimitedProtection;
  limited: true;
}

export interface Policy {
  schedule: Schedule;
  repository: Repository;
  keys: Protection["keys"];
  repositories: Repository[];
  retention: {
    keep: { set: string; created: string; why: string[] }[];
    expire: { set: string; created: string; size: number }[];
  };
  objectives: Protection["objectives"];
  switchedOn: boolean;
}

export interface RestorePreview {
  set: string;
  source: { ref: string; name: string };
  snapshot: string;
  created: string;
  summary: {
    tables?: number;
    rows?: number;
    accounts?: number;
    files?: number;
    fileBytes?: number;
    functions?: string[];
  };
  postgres: number;
  /** The name of the key the set was sealed for. */
  key: string;
  /** Whether a key at hand (on this computer, or in the kit chosen) is that one. */
  keyOpens: boolean;
  keyNote: string | null;
  kitGiven: boolean;
  target: { name: string; fresh: boolean };
  space: { needed: number; free: number | null };
  notRestored: string[];
  problems: string[];
  token: string;
  expiresIn: number;
  confirm: string;
  repository: Repository;
}

/** New recovery keys that are not in use until their kit is handed back. */
export interface KeyDraft {
  token: string;
  /** The recovery kit. Held by the page only until it is confirmed or dropped. */
  kit: string;
  filename: string;
  key: string;
  replaces: string | null;
  notCarried: string[];
  expiresIn: number;
}

export interface RestoreReport {
  made: string;
  set: string;
  source: { ref: string; name: string };
  snapshot: string;
  target: { ref: string; name: string };
  repository: { name: string; distance: string };
  restored: {
    tables?: number;
    rows?: number;
    accounts?: number;
    files?: number;
    fileBytes?: number;
    functions?: string[];
  };
  checks: { name: string; ok: boolean; detail: string }[];
  differences: unknown[];
  reconciled: boolean;
  ok: boolean;
  notRestored: string[];
  seconds: Record<string, number>;
  settings?: { applied: string[]; keptApart: string[] };
  grantsRemoved?: number;
}

export const OPEN: JobState[] = [
  "queued",
  "running",
  "waiting_for_dependency",
  "cancelling",
];

export const isOpen = (job: Job) => OPEN.includes(job.state);

export const PROTECTION: Record<
  ProtectionStatus,
  { label: string; tone: Tone }
> = {
  protected: { label: "Protected", tone: "ok" },
  attention: { label: "Needs attention", tone: "hold" },
  overdue: { label: "Backup overdue", tone: "bad" },
  unprotected: { label: "Not protected", tone: "bad" },
};

export const SUBJECT: Record<Operation, string> = {
  backup: "Backup",
  restore: "Restore",
  verify: "Verification",
  branch: "Branch",
};

/** What each step does, in a sentence. */
const ABOUT: Record<string, string> = {
  "backup:preflight":
    "Checks the project, the recovery keys, free space and the repository.",
  "backup:snapshot":
    "Fixes one moment in the database that everything in the set agrees with.",
  "backup:database": "Writes the database as it was at that moment.",
  "backup:files":
    "Copies stored files and checks each against the database's record.",
  "backup:config":
    "Saves the project's settings and functions. Secrets are sealed with the rest.",
  "backup:transfer":
    "Seals every part with the recovery key and puts it in the repository.",
  "backup:verify":
    "Reads every stored part back and compares it with what was sealed.",
  "backup:publish":
    "Signs the list of parts and makes the set available to restore.",
  "restore:validate":
    "Checks the set's signature and parts, and that its key is here.",
  "restore:reserve":
    "Makes a new project with its own services, ports and keys. Nothing existing is touched.",
  "restore:database": "Loads the database into the new project.",
  "restore:files": "Puts stored files back and checks each one.",
  "restore:configure":
    "Applies the settings that are safe to carry over and restores functions.",
  "restore:checks":
    "Signs in, reads data, downloads a file and calls a function on the copy.",
  "restore:reconcile":
    "Compares the copy with what the set says the project held.",
  "restore:report": "Writes the report of what was restored and checked.",
  "verify:verify":
    "Reads every stored part back and compares it with the signed list.",
  "branch:preflight": "Checks that production is running and has room to copy.",
  "branch:snapshot":
    "Fixes one moment in production that the whole copy agrees with. Production keeps running.",
  "branch:database": "Reads production's database as it was at that moment.",
  "branch:files": "Copies stored files, when the branch takes the data too.",
  "branch:config": "Takes production's functions and the settings that are safe to share.",
  "branch:reserve":
    "Makes the branch's own project, with its own services, ports and keys.",
  "branch:load": "Loads the copy into the branch's database.",
  "branch:load_files": "Puts the stored files in the branch, when it takes the data.",
  "branch:configure": "Starts the functions and applies the shared settings.",
  "branch:checks": "Signs in, reads data and checks that strangers are refused.",
  "branch:reconcile": "Compares the branch with what was copied from production.",
  "branch:report": "Writes down what the branch was given.",
};

const units = ["bytes", "KB", "MB", "GB", "TB"];

/** 612015 -> "598 KB" */
export function size(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return "";
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return (
    (unit === 0 || value >= 100 ? Math.round(value) : value.toFixed(1)) +
    " " +
    units[unit]
  );
}

const count = (n: number, one: string, many = one + "s") =>
  n.toLocaleString("en") + " " + (n === 1 ? one : many);

/** 95 -> "1 min 35 s", 4 -> "4 s", 7300 -> "2 h 1 min" */
export function took(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 1) return "under a second";
  if (s < 60) return s + " s";
  if (s < 3600) return Math.floor(s / 60) + " min " + (s % 60) + " s";
  return Math.floor(s / 3600) + " h " + Math.floor((s % 3600) / 60) + " min";
}

/** 5400 -> "1 hour ago" */
export function ago(seconds: number): string {
  if (seconds < 90) return "just now";
  if (seconds < 3600) return Math.round(seconds / 60) + " minutes ago";
  if (seconds < 2 * 86400) {
    const h = Math.round(seconds / 3600);
    return h === 1 ? "1 hour ago" : h + " hours ago";
  }
  return Math.round(seconds / 86400) + " days ago";
}

/** What has been counted so far in the step in hand, in words. */
export function counted(job: Job): string {
  const p = job.progress ?? {};
  const said: string[] = [];
  if (job.step === "files" && p.filesTotal !== undefined)
    said.push(
      (p.files ?? 0).toLocaleString("en") +
        " of " +
        count(p.filesTotal, "file") +
        (p.fileBytes ? ", " + size(p.fileBytes) : ""),
    );
  else if (job.step === "database" && p.databaseBytes)
    said.push(size(p.databaseBytes) + " written");
  else if (job.step === "transfer" && p.totalBytes)
    said.push(size(p.sentBytes ?? 0) + " of " + size(p.totalBytes) + " stored");
  else if (job.step === "verify" && p.totalBytes)
    said.push(
      size(p.fetchedBytes ?? 0) + " of " + size(p.totalBytes) + " read back",
    );
  return said.join(" · ");
}

/** How far through the step in hand, 0 to 1, or null when nothing says. */
export function share(job: Job): number | null {
  const p = job.progress ?? {};
  if (job.step === "files" && p.filesTotal)
    return Math.min(1, (p.files ?? 0) / p.filesTotal);
  if (job.step === "transfer" && p.totalBytes)
    return Math.min(1, (p.sentBytes ?? 0) / p.totalBytes);
  if (job.step === "verify" && p.totalBytes)
    return Math.min(1, (p.fetchedBytes ?? 0) / p.totalBytes);
  return null;
}

const seconds = (from: string, to: string) =>
  (new Date(to).getTime() - new Date(from).getTime()) / 1000;

/** How long each step of the latest attempt took, from the job's history. */
export function stepTimes(job: Job, events: JobEvent[]): Record<string, number> {
  const began = events.filter(
    (event) => event.kind === "step" && event.attempt === job.attempt,
  );
  const found: Record<string, number> = {};
  began.forEach((event, index) => {
    const next = began[index + 1]?.time ?? job.finished;
    if (event.step && next) found[event.step] = seconds(event.time, next);
  });
  return found;
}

/**
 * The whole ordered list of a job's steps, each with where it stands. The
 * list is known from the start, so steps not reached yet are shown too.
 */
export function jobProgress(
  job: Job,
  events: JobEvent[] = [],
  stale = false,
): Progress {
  const at = job.steps.findIndex((step) => step.key === job.step);
  const times = stepTimes(job, events);
  const done = job.state === "succeeded";
  const stopped = job.state === "failed" || job.state === "cancelled";
  const waiting =
    job.state === "queued" ||
    job.state === "waiting_for_dependency" ||
    job.state === "cancelling" ||
    stale ||
    job.stale;
  const steps: Step[] = job.steps.map((step, index) => {
    let status: StepStatus = "pending";
    if (done || index < at) status = "done";
    else if (index === Math.max(at, 0)) {
      if (job.state === "failed") status = "failed";
      else if (job.state === "cancelled") status = "waiting";
      else status = waiting ? "waiting" : "active";
    }
    let about = ABOUT[job.operation + ":" + step.key] ?? "";
    if (status === "done" && times[step.key] !== undefined)
      about = "Took " + took(times[step.key]) + ". " + about;
    return { name: step.name, about, status };
  });
  return {
    steps,
    active: done || stopped ? -1 : Math.max(at, 0),
    failed: job.state === "failed" ? Math.max(at, 0) : -1,
    completed: steps.filter((step) => step.status === "done").length,
    total: steps.length,
    since: job.started ?? job.created,
  };
}

/** One line saying where a job stands, for its heading. */
export function jobTitle(job: Job, stale = false): string {
  const subject = SUBJECT[job.operation];
  if (job.state === "succeeded") return subject + " complete";
  if (job.state === "failed") return subject + " stopped";
  if (job.state === "cancelled") return subject + " cancelled";
  if (stale) return "Reconnecting to Velte…";
  if (job.state === "cancelling") return "Cancelling…";
  if (job.state === "queued")
    return job.retryIn ? subject + " will be tried again" : subject + " queued";
  if (job.state === "waiting_for_dependency")
    return subject + " is waiting";
  if (job.stale) return subject + " has gone quiet";
  return job.operation === "backup"
    ? "Backing up…"
    : job.operation === "restore"
      ? "Restoring to a new project…"
      : "Verifying the stored set…";
}

/** A key that makes asking twice the same as asking once. */
export function requestKey(): string {
  const bytes = new Uint8Array(18);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export type SetStatus =
  "failed" | "hold" | "drilled" | "verified" | "stored" | "removed";

export function setStatus(set: RecoverySet): SetStatus {
  if (set.removed) return "removed";
  if (set.verifyFailed) return "failed";
  if (set.drilled) return "drilled";
  if (set.verified) return "verified";
  return "stored";
}

export const SET_STATUS: Record<SetStatus, { label: string; tone: Tone }> = {
  failed: { label: "Failed verification", tone: "bad" },
  hold: { label: "On hold", tone: "hold" },
  drilled: { label: "Restore tested", tone: "ok" },
  verified: { label: "Verified", tone: "ok" },
  stored: { label: "Stored", tone: "idle" },
  removed: { label: "Removed", tone: "idle" },
};

export const ORIGIN: Record<string, string> = {
  manual: "Started by a person",
  scheduled: "Scheduled",
  operator: "Started on this computer",
  found: "Found in the repository",
};

export function contents(set: {
  tables?: number | null;
  rows?: number | null;
  accounts?: number | null;
  files?: number | null;
}): string {
  const said: string[] = [];
  if (typeof set.tables === "number") said.push(count(set.tables, "table"));
  if (typeof set.rows === "number") said.push(count(set.rows, "row"));
  if (typeof set.accounts === "number")
    said.push(count(set.accounts, "account"));
  if (typeof set.files === "number") said.push(count(set.files, "file"));
  return said.join(", ");
}

export const DISTANCE: Record<string, string> = {
  "same-disk": "On the same disk as the project",
  local: "On this computer",
  "network-share": "On a network share",
  "off-host": "Away from this computer",
};

/** When a set was made, from its name: 20261218T040336Z-cc0784. */
export const setTime = (id: string) =>
  id
    .slice(0, 16)
    .replace(
      /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z$/,
      "$1-$2-$3T$4:$5:$6Z",
    );
