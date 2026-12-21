"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
import {
  ArrowCounterClockwiseIcon,
  ArrowDownIcon,
  ArrowRightIcon,
  CheckCircleIcon,
  DownloadSimpleIcon,
  EyeIcon,
  WarningCircleIcon,
} from "@phosphor-icons/react";
import { ActionButton, Notice, Pill, Section } from "@/components/bits";
import { KitPicker } from "@/components/project/recovery-key";
import { useToast } from "@/components/toast";
import { buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError, type Project } from "@/lib/api";
import { formatDay, formatTime, parse } from "@/lib/format";
import {
  contents,
  DISTANCE,
  setTime,
  size,
  took,
  type Backups,
  type Job,
  type RestoreAttempt,
  type RestorePreview,
  type RestoreReport,
} from "@/lib/recovery";
import { cn } from "@/lib/utils";
import type { Tone } from "@/lib/vocabulary";

const FIELD =
  "h-10 w-full rounded-lg border border-input bg-card px-3 text-base outline-none transition-[border-color,box-shadow] duration-150 ease-out focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:h-9 md:text-sm";

function when(value: string) {
  const date = parse(value);
  return date ? formatDay(date) + ", " + formatTime(date) : value;
}

function Side({
  title,
  name,
  children,
  note,
}: {
  title: string;
  name: string;
  children: ReactNode;
  note: string;
}) {
  return (
    <div className="min-w-0 rounded-xl border bg-card p-4 sm:p-5">
      <p className="text-xs font-medium text-muted-foreground">{title}</p>
      <p className="mt-1 text-base font-semibold [overflow-wrap:anywhere]">
        {name}
      </p>
      <dl className="mt-3 space-y-2 text-sm">{children}</dl>
      <p className="mt-3 text-xs leading-5 text-muted-foreground">{note}</p>
    </div>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[7.5rem_minmax(0,1fr)] gap-x-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="[overflow-wrap:anywhere]">{children}</dd>
    </div>
  );
}

/**
 * Restoring always makes a new project beside the others. It is asked for in
 * two steps: a preview that changes nothing, then the restore itself, which
 * Velte accepts only for the set exactly as it was previewed.
 */
export function RestorePanel({
  project,
  data,
  chosen,
  owner,
  busy,
  onJob,
}: {
  project: Project;
  data: Backups;
  chosen: string | null;
  owner: boolean;
  busy: boolean;
  onJob: (job: Job) => Promise<void>;
}) {
  const usable = data.sets.filter((set) => !set.removed && !set.verifyFailed);
  const [setId, setSetId] = useState(
    usable.some((set) => set.id === chosen) ? chosen! : (usable[0]?.id ?? ""),
  );
  const [preview, setPreview] = useState<RestorePreview | null>(null);
  const [looking, setLooking] = useState(false);
  const [refusal, setRefusal] = useState("");
  const [typed, setTyped] = useState("");
  const [starting, setStarting] = useState(false);
  // The recovery kit, as the text of a file the owner picked. It stays in
  // this panel only until the restore is asked for.
  const [kit, setKit] = useState<{ text: string; name: string } | null>(null);
  const [kitRefusal, setKitRefusal] = useState("");
  const notify = useToast();

  if (!owner)
    return (
      <Notice title="Owner access required" tone="hold">
        Only a workspace owner can restore a project. Developers can make and
        verify recovery sets.
      </Notice>
    );
  if (!usable.length)
    return (
      <div className="rounded-lg border border-dashed px-6 py-12 text-center">
        <h2 className="text-base font-medium">Nothing to restore from yet</h2>
        <p className="mx-auto mt-1.5 max-w-md text-sm text-muted-foreground">
          Make a recovery set with Back up now first.
        </p>
      </div>
    );

  async function look(offered: { text: string; name: string } | null = kit) {
    setLooking(true);
    setRefusal("");
    setKitRefusal("");
    if (!offered) {
      setPreview(null);
      setTyped("");
    }
    try {
      setPreview(
        await api<RestorePreview>(`projects/${project.ref}/restores/preview`, {
          post: offered ? { set: setId, kit: offered.text } : { set: setId },
          wait: 60000,
        }),
      );
      setKit(offered);
    } catch (caught) {
      if (offered && preview) {
        // The file chosen was not a kit: the preview stays, and says so.
        setKit(null);
        setKitRefusal(
          caught instanceof ApiError
            ? caught.message
            : "The kit could not be checked. Choose it again.",
        );
        return;
      }
      setRefusal(
        caught instanceof ApiError
          ? caught.message
          : "The preview did not load. Try again.",
      );
    } finally {
      setLooking(false);
    }
  }

  async function start() {
    if (!preview) return;
    setStarting(true);
    setRefusal("");
    try {
      const made = await api<{ job: Job }>(`projects/${project.ref}/restores`, {
        post: kit
          ? { preview: preview.token, confirm: typed, kit: kit.text }
          : { preview: preview.token, confirm: typed },
        wait: 60000,
      });
      notify("Restore started");
      setPreview(null);
      setTyped("");
      setKit(null);
      await onJob(made.job);
    } catch (caught) {
      setRefusal(
        caught instanceof ApiError
          ? caught.message
          : "The restore did not start. Try again.",
      );
    } finally {
      setStarting(false);
    }
  }

  const blocked = Boolean(preview?.problems.length);
  const keyMissing = Boolean(preview && !preview.keyOpens);
  const room =
    preview && preview.space.free !== null
      ? preview.space.free >= preview.space.needed
      : null;

  return (
    <div className="space-y-6">
      <Section
        id="restore-choose"
        title="Restore to a new project"
        about="A restore never writes over a project. It builds a separate copy with its own services, ports and keys, checks it, and leaves the original as it is. Nothing is routed to the copy."
      >
        {!data.protection.keys.identityHere && (
          <p className="mb-4 max-w-[70ch] text-sm text-muted-foreground">
            The key that reads recovery sets is kept away from this computer,
            in the recovery kit. Have the kit file at hand: the preview asks
            for it.
          </p>
        )}
        <div className="flex flex-wrap items-end gap-3">
          <div className="grid min-w-0 flex-1 basis-64 gap-1.5">
            <Label htmlFor="restore-set">Recovery set</Label>
            <select
              id="restore-set"
              value={setId}
              className={FIELD}
              onChange={(event) => {
                setSetId(event.target.value);
                setPreview(null);
                setRefusal("");
              }}
            >
              {usable.map((set) => (
                <option key={set.id} value={set.id}>
                  {when(set.created)} · {size(set.size)}
                  {set.drilled
                    ? " · restore tested"
                    : set.verified
                      ? " · verified"
                      : ""}
                </option>
              ))}
            </select>
          </div>
          <ActionButton
            variant="outline"
            busy={looking}
            busyLabel="Checking the set…"
            icon={<EyeIcon aria-hidden />}
            onClick={() => look()}
          >
            Preview restore
          </ActionButton>
        </div>
        {refusal && !preview ? (
          <Notice className="mt-4" title="This cannot go ahead yet">
            {refusal}
          </Notice>
        ) : null}
      </Section>

      {preview && (
        <section aria-label="Restore preview" className="space-y-5">
          <div className="grid items-stretch gap-3 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
            <Side
              title="From this recovery set"
              name={preview.source.name}
              note="The project it was taken from is not changed by a restore."
            >
              <Row label="As it was">{when(preview.snapshot)}</Row>
              <Row label="Holds">
                {contents(preview.summary) || "Not recorded"}
              </Row>
              <Row label="Stored files">
                {(preview.summary.files ?? 0).toLocaleString("en")} (
                {size(preview.summary.fileBytes ?? 0)})
              </Row>
              <Row label="Functions">
                {preview.summary.functions?.filter((f) => f !== "main").join(", ") ||
                  "None"}
              </Row>
              <Row label="PostgreSQL">{preview.postgres}</Row>
              <Row label="Kept in">
                {preview.repository.name} ·{" "}
                {(
                  DISTANCE[preview.repository.distance] ??
                  preview.repository.distance
                ).toLowerCase()}
              </Row>
            </Side>
            <div
              aria-hidden
              className="grid place-items-center text-muted-foreground"
            >
              <ArrowRightIcon className="hidden size-5 lg:block" />
              <ArrowDownIcon className="size-5 lg:hidden" />
            </div>
            <Side
              title="Into a new project"
              name={preview.target.name}
              note="You can open the copy, compare it and delete it. Mail, outside sign-in providers and public addresses are not carried over, so a rehearsal cannot reach real people."
            >
              <Row label="Destination">
                A new, separate project on this computer
              </Row>
              <Row label="Space needed">
                About {size(preview.space.needed)}
                {preview.space.free !== null ? (
                  <span
                    className={cn(
                      "block text-xs",
                      room ? "text-muted-foreground" : "font-medium text-bad",
                    )}
                  >
                    {size(preview.space.free)} free
                    {room ? "" : ". That is not enough."}
                  </span>
                ) : null}
              </Row>
              <Row label="Keys">New ones, made for the copy</Row>
              <Row label="Existing projects">Untouched</Row>
            </Side>
          </div>

          {preview.problems.length ? (
            <Notice title="This set cannot be restored yet">
              <ul className="space-y-1">
                {preview.problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
            </Notice>
          ) : null}

          {keyMissing ? (
            <div
              role="group"
              aria-labelledby="restore-kit-title"
              className="rounded-xl border border-hold/35 bg-card p-4 sm:p-5"
            >
              <p id="restore-kit-title" className="text-sm font-semibold">
                {kit ? "That kit does not open this set" : "Recovery kit needed"}
              </p>
              <p
                role={kit ? "alert" : undefined}
                className={cn(
                  "mt-1 max-w-[70ch] text-sm",
                  kit ? "text-bad" : "text-muted-foreground",
                )}
              >
                {preview.keyNote}
              </p>
              <div className="mt-3 flex flex-wrap items-center gap-3">
                <KitPicker
                  variant="default"
                  busy={looking}
                  busyLabel="Checking the kit…"
                  onKit={(text, name) => look({ text, name })}
                  onRefused={setKitRefusal}
                >
                  {kit ? "Choose another kit file" : "Choose recovery kit file"}
                </KitPicker>
                <span className="text-xs text-muted-foreground">
                  Set sealed for key {preview.key}
                </span>
              </div>
              {kitRefusal ? (
                <p role="alert" className="mt-3 text-sm text-bad">
                  {kitRefusal}
                </p>
              ) : null}
            </div>
          ) : kit && preview.kitGiven ? (
            <p
              role="status"
              className="flex max-w-[75ch] items-start gap-2 rounded-xl border bg-card px-4 py-3 text-sm sm:px-5"
            >
              <CheckCircleIcon
                aria-hidden
                weight="fill"
                className="mt-0.5 size-4 shrink-0 text-ok"
              />
              <span>
                <span className="font-medium [overflow-wrap:anywhere]">
                  {kit.name}
                </span>{" "}
                opens this set. Its key is used for this restore only and is
                taken off this computer when the restore ends.
              </span>
            </p>
          ) : null}

          {preview.notRestored.length ? (
            <details className="rounded-xl border bg-card px-4 py-3 sm:px-5">
              <summary className="cursor-pointer text-sm font-medium">
                What a restore does not bring back ({preview.notRestored.length}
                )
              </summary>
              <ul className="mt-3 space-y-1.5 text-sm text-muted-foreground">
                {preview.notRestored.map((item) => (
                  <li key={item} className="flex gap-2.5">
                    <span
                      aria-hidden
                      className="mt-2 size-1.5 shrink-0 rounded-full bg-muted-foreground/60"
                    />
                    {item}
                  </li>
                ))}
              </ul>
            </details>
          ) : null}

          <form
            className="rounded-xl border bg-card p-4 sm:p-5"
            onSubmit={(event) => {
              event.preventDefault();
              if (typed === preview.confirm && !blocked && !keyMissing && !busy)
                start();
            }}
          >
            <Label htmlFor="restore-confirm" className="leading-5">
              To confirm which project this is, type its name:{" "}
              <span className="font-semibold">{preview.confirm}</span>
            </Label>
            <div className="mt-2 flex flex-wrap gap-3">
              <Input
                id="restore-confirm"
                value={typed}
                autoComplete="off"
                spellCheck={false}
                disabled={blocked}
                className="max-w-sm min-w-0 flex-1 basis-56"
                onChange={(event) => setTyped(event.target.value)}
              />
              <ActionButton
                type="submit"
                busy={starting}
                busyLabel="Starting…"
                disabled={
                  typed !== preview.confirm || blocked || keyMissing || busy
                }
                title={
                  busy
                    ? "Wait for the job that is running to finish"
                    : keyMissing
                      ? "Choose the recovery kit file first"
                      : undefined
                }
                icon={<ArrowCounterClockwiseIcon aria-hidden />}
              >
                Restore to a new project
              </ActionButton>
            </div>
            {keyMissing ? (
              <p className="mt-2 text-sm text-muted-foreground">
                Choose the recovery kit file above, then restore.
              </p>
            ) : null}
            <p className="mt-2 text-xs text-muted-foreground">
              This preview is good for {Math.round(preview.expiresIn / 60)}{" "}
              minutes and for one restore. If the set changes in the meantime,
              Velte asks for a new preview.
            </p>
            {refusal ? (
              <p role="alert" className="mt-3 text-sm text-bad">
                {refusal}
              </p>
            ) : null}
          </form>
        </section>
      )}
    </div>
  );
}

const ATTEMPT: Record<string, { label: string; tone: Tone }> = {
  reserved: { label: "Starting", tone: "busy" },
  restoring: { label: "Restoring", tone: "busy" },
  reconciled: { label: "Reconciled", tone: "ok" },
  differs: { label: "Differences found", tone: "bad" },
  failed: { label: "Did not finish", tone: "bad" },
  cancelled: { label: "Cancelled", tone: "idle" },
};

function Mark({ ok }: { ok: boolean }) {
  return ok ? (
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
  );
}

/** What a restore brought back and how the copy compared. Counts, names and
    outcomes only. */
function Report({ report }: { report: RestoreReport }) {
  const differences = report.differences as {
    component?: string;
    what?: string;
    detail?: string;
  }[];
  const total = report.seconds.finished;
  return (
    <div className="mt-4 space-y-5 border-t pt-4">
      <dl className="grid grid-cols-1 gap-x-8 gap-y-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <dt className="text-xs text-muted-foreground">Result</dt>
          <dd className="mt-0.5 font-medium">
            {report.ok
              ? "The copy matches the set"
              : "The copy does not match the set"}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Brought back</dt>
          <dd className="mt-0.5">{contents(report.restored)}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Took</dt>
          <dd className="mt-0.5 tabular-nums">
            {total !== undefined ? took(total) : "Not recorded"}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Where</dt>
          <dd className="mt-0.5">
            This computer, from {report.repository.name} (
            {(
              DISTANCE[report.repository.distance] ?? report.repository.distance
            ).toLowerCase()}
            )
          </dd>
        </div>
      </dl>
      <div>
        <h4 className="text-sm font-medium">
          Checks run against the copy ({report.checks.filter((c) => c.ok).length}{" "}
          of {report.checks.length} passed)
        </h4>
        <ul className="mt-2 grid gap-x-8 sm:grid-cols-2">
          {report.checks.map((check) => (
            <li key={check.name} className="flex items-start gap-2.5 py-1 text-sm">
              <Mark ok={check.ok} />
              <span className="min-w-0 [overflow-wrap:anywhere]">
                <span className="sr-only">
                  {check.ok ? "Passed: " : "Failed: "}
                </span>
                {check.name}
                {check.detail ? (
                  <span className="block text-muted-foreground">
                    {check.detail}
                  </span>
                ) : null}
              </span>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <h4 className="text-sm font-medium">
          Compared with what the set says the project held
        </h4>
        {differences.length ? (
          <ul className="mt-2">
            {differences.map((difference, index) => (
              <li key={index} className="flex items-start gap-2.5 py-1 text-sm">
                <Mark ok={false} />
                <span className="min-w-0 [overflow-wrap:anywhere]">
                  {difference.what ?? "Difference"}
                  <span className="block text-muted-foreground">
                    {difference.detail}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-1 flex items-start gap-2.5 text-sm">
            <Mark ok />
            Tables, rows, accounts, access rules, stored files and functions
            are the same.
          </p>
        )}
      </div>
      {report.notRestored.length ? (
        <details>
          <summary className="cursor-pointer text-sm font-medium">
            Not brought back by any restore ({report.notRestored.length})
          </summary>
          <ul className="mt-2 space-y-1 text-sm text-muted-foreground">
            {report.notRestored.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  );
}

function Drill({
  projectRef,
  attempt,
  state,
  setPath,
}: {
  projectRef: string;
  attempt: RestoreAttempt;
  state: string;
  setPath: string;
}) {
  const [report, setReport] = useState<RestoreReport | null>(null);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const notify = useToast();
  const word = ATTEMPT[state] ?? { label: state, tone: "idle" as Tone };
  const seconds = attempt.seconds ?? null;

  async function toggle() {
    if (open) return setOpen(false);
    if (!report) {
      setLoading(true);
      try {
        setReport(
          await api<RestoreReport>(
            `projects/${projectRef}/restores/${attempt.id}/report`,
          ),
        );
      } catch (caught) {
        notify(
          caught instanceof ApiError
            ? caught.message
            : "The report did not load. Try again.",
          "bad",
        );
        return;
      } finally {
        setLoading(false);
      }
    }
    setOpen(true);
  }

  return (
    <li data-drill={attempt.id} className="px-4 py-4 sm:px-5">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0">
          <p className="text-sm font-medium">
            {attempt.target?.name ?? "Restore"}
          </p>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {attempt.finished
              ? "Finished " + when(attempt.finished)
              : "Started " + when(attempt.created)}
            {seconds !== null ? " · took " + took(seconds) : ""} · from the{" "}
            <Link
              href={setPath}
              className="underline underline-offset-4 hover:no-underline"
            >
              set of {when(setTime(attempt.set))}
            </Link>
          </p>
        </div>
        <Pill tone={word.tone} live={word.tone === "busy"}>
          {word.label}
        </Pill>
      </div>
      {attempt.report ? (
        <div className="mt-3 flex flex-wrap gap-2">
          <ActionButton
            size="sm"
            variant="outline"
            aria-expanded={open}
            busy={loading}
            busyLabel="Loading…"
            icon={<EyeIcon aria-hidden />}
            onClick={toggle}
          >
            {open ? "Hide verification report" : "Verification report"}
          </ActionButton>
          <a
            href={`/api/projects/${projectRef}/restores/${attempt.id}/report?download=1`}
            download
            className={buttonVariants({ variant: "ghost", size: "sm" })}
          >
            <DownloadSimpleIcon aria-hidden />
            Download report
          </a>
        </div>
      ) : null}
      {open && report ? <Report report={report} /> : null}
    </li>
  );
}

/** Every restore run from this project's sets, each with its report. */
export function Drills({
  projectRef,
  data,
  setPath,
}: {
  projectRef: string;
  data: Backups;
  setPath: (set: string) => string;
}) {
  if (!data.restores.length)
    return (
      <div className="rounded-lg border border-dashed px-6 py-12 text-center">
        <h2 className="text-base font-medium">No recovery drill yet</h2>
        <p className="mx-auto mt-1.5 max-w-md text-sm text-muted-foreground">
          A backup is only proven by restoring it. A drill restores a set into
          a new, separate project, checks that sign-in, data, files and
          functions work, compares it with the set, and records how long it
          took. Start one from the Restore tab.
        </p>
      </div>
    );
  return (
    <>
      <p className="mb-3 max-w-[70ch] text-sm text-muted-foreground">
        Each drill restored a recovery set into a new project on this computer.
        The copies stay until someone deletes them from the Projects page.
        Reports hold counts, names and outcomes, never data or keys.
      </p>
      <ul
        aria-label="Recovery drills"
        className="divide-y overflow-hidden rounded-xl border bg-card"
      >
        {data.restores.map((attempt) => {
          const job = data.jobs.find((found) => found.id === attempt.job);
          const state =
            job && (job.state === "failed" || job.state === "cancelled")
              ? job.state
              : attempt.state;
          return (
            <Drill
              key={attempt.id}
              projectRef={projectRef}
              attempt={attempt}
              state={state}
              setPath={setPath(attempt.set)}
            />
          );
        })}
      </ul>
      <p className="mt-3 text-xs text-muted-foreground">
        <Link href="/" className="text-link underline underline-offset-4 hover:no-underline">
          Open the Projects page
        </Link>{" "}
        to look at a restored copy or delete it.
      </p>
    </>
  );
}
