import { readLine } from "@/lib/import-log";
import type { Progress, Step } from "@/lib/progress";

type Plan = {
  source: string;
  version: number;
  schemas: string[];
  tables: number;
  sequences: number;
  users: number;
  buckets: number;
  files: number;
  /** Turned on in the destination before the tables are made. */
  extensions?: string[];
  /** Kinds of bucket this import leaves where they are, counted by kind. */
  otherBuckets?: Record<string, number>;
  /** Bucket settings in use that this Velte's Storage cannot keep, in sentences. */
  leftOut?: string[];
};

export type ImportJob = {
  kind: "database" | "files";
  state: "checking" | "review" | "copying" | "done" | "failed" | "cancelled";
  /** Older running consoles supply only the state and log. Times are Unix seconds. */
  progress?: {
    phase: string;
    completed?: number;
    total?: number;
    /** The table or bucket in hand. Older consoles leave it out. */
    item?: string;
  };
  startedAt?: number;
  finishedAt?: number | null;
  lines: string[];
  /** When each line was written, in Unix seconds. Older consoles leave it out. */
  stamps?: number[];
  plan: Plan | null;
  error: string | null;
  needs: "certificate" | null;
  source: string;
};

const database = [
  [
    "connect",
    "Connect to both databases",
    "Check that the destination is empty and open a secure connection to the source.",
  ],
  [
    "inspect",
    "Inspect the source",
    "Check compatibility and count tables, accounts and storage buckets.",
  ],
  [
    "review",
    "Review the import",
    "Confirm the source and destination before any data is written.",
  ],
  [
    "schema",
    "Prepare the database structure",
    "Read definitions from the same snapshot as the data and create the tables.",
  ],
  [
    "rows",
    "Copy accounts and records",
    "Copy sign-in records, bucket definitions and application data.",
  ],
  [
    "rules",
    "Restore database rules",
    "Set sequences, indexes, triggers, permissions and access policies.",
  ],
  [
    "verify",
    "Verify the copy",
    "Compare row counts for each table and check the number of accounts.",
  ],
  [
    "commit",
    "Commit the database",
    "Save the verified copy in Velte and record the result in project activity.",
  ],
] as const;
const storage = [
  [
    "buckets",
    "Check storage buckets",
    "Find the buckets created by the database import.",
  ],
  [
    "files",
    "Copy and verify files",
    "Read back each file and compare its contents. Existing files are preserved.",
  ],
  [
    "record",
    "Record the result",
    "Save the verified transfer in project activity.",
  ],
] as const;

// A console already running during an upgrade only reports broad states and
// log lines. Group the work it cannot distinguish. Never estimate by time.
const legacyDatabase = [
  [
    "connect",
    "Check both databases",
    "Check that the destination is empty and inspect the source.",
  ],
  database[2],
  database[3],
  [
    "rows",
    "Copy, verify and commit",
    "Copy the data, restore access rules, verify counts and save the result.",
  ],
] as const;

function legacyPhase(job: ImportJob) {
  if (job.kind === "files") {
    if (job.lines.some((line) => line.includes("MB read back and compared.")))
      return "record";
    return job.lines.some((line) => line.startsWith("Copying and checking "))
      ? "files"
      : "buckets";
  }
  if (
    job.lines.some(
      (line) =>
        line.startsWith("Copied ") ||
        line.startsWith("Database copy committed."),
    )
  )
    return "rows";
  if (
    job.state === "copying" ||
    job.lines.some((line) => line.startsWith("Reading application definitions"))
  )
    return "schema";
  return job.plan ? "review" : "connect";
}

const DOING: Record<string, string> = {
  connect: "Connecting to both databases",
  inspect: "Inspecting the source",
  review: "Waiting for your approval",
  schema: "Preparing the database structure",
  rows: "Copying accounts and records",
  rules: "Restoring database rules",
  verify: "Verifying the copy",
  commit: "Saving the verified copy",
  buckets: "Checking storage buckets",
  files: "Copying and verifying files",
  record: "Recording the result",
};

/** What a running import is doing this moment, in one short line, and how
    far the step has counted where it counts. Never a guess: the step is the
    importer's own, and so is the table or bucket it names. */
export function importActivity(job: ImportJob): {
  doing: string;
  count: string | null;
} {
  const phase = job.progress?.phase ?? legacyPhase(job);
  let doing = DOING[phase] ?? "Working";
  if (phase === "rows" || phase === "files") {
    const last = job.lines.length ? readLine(job.lines.at(-1)!) : null;
    if (job.progress?.item) doing = "Copying " + job.progress.item;
    else if (last?.name && last.verb?.startsWith("Cop"))
      // An older console names a table only once it is copied.
      doing = last.verb.split(" ")[0] + " " + last.name;
  }
  const { completed = 0, total = 0 } = job.progress ?? {};
  const count =
    total > 0
      ? completed.toLocaleString("en") +
        " of " +
        total.toLocaleString("en") +
        (phase === "files"
          ? " buckets"
          : phase === "verify"
            ? " tables checked"
            : " tables")
      : null;
  return { doing, count };
}

/** How much of the step in hand is done, from the importer's own count. */
export function stepShare(job: ImportJob): number {
  const { completed = 0, total = 0 } = job.progress ?? {};
  return total > 0 ? Math.min(1, completed / total) : 0;
}

export function importProgress(job: ImportJob, stale: boolean): Progress {
  const stages =
    job.kind === "files" ? storage : job.progress ? database : legacyDatabase;
  const phase = job.progress?.phase ?? legacyPhase(job);
  const complete = job.state === "done";
  const stopped = job.state === "failed";
  const waiting = stale || job.state === "review" || job.state === "cancelled";
  const current = stages.findIndex(([key]) => key === phase);
  const steps = stages.map(([key, name, description], i): Step => {
    let about: string = description;
    if (key === phase && job.progress?.total && !complete) {
      const noun =
        key === "files"
          ? "buckets checked"
          : key === "rows"
            ? "application tables copied"
            : "tables verified";
      about =
        (job.progress.completed ?? 0).toLocaleString("en") +
        " of " +
        job.progress.total.toLocaleString("en") +
        " " +
        noun +
        ".";
    }
    return {
      name,
      about,
      status:
        complete || i < current
          ? "done"
          : i !== current
            ? "pending"
            : stopped
              ? "failed"
              : waiting
                ? "waiting"
                : "active",
    };
  });
  return {
    steps,
    total: steps.length,
    completed: complete ? steps.length : Math.max(0, current),
    active: complete || stopped ? -1 : current,
    failed: stopped ? current : -1,
    since: job.startedAt ? new Date(job.startedAt * 1000).toISOString() : null,
  };
}
