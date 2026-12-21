"use client";

import { useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  ArrowRightIcon,
  GitBranchIcon,
  GearSixIcon,
  PlusIcon,
} from "@phosphor-icons/react";
import { ActionButton, Notice, Pill, Section } from "@/components/bits";
import { JobPanel } from "@/components/project/recovery-job";
import { useSession } from "@/components/session";
import { useToast } from "@/components/toast";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { usePoll } from "@/hooks/use-poll";
import { api, ApiError, projectPath, type Project } from "@/lib/api";
import {
  COPY,
  nameProblem,
  type Branch,
  type BranchJob,
  type Branches,
} from "@/lib/branches";
import { moment } from "@/lib/format";
import {
  isOpen,
  requestKey,
  type Job,
  type JobEvent,
  type JobReport,
} from "@/lib/recovery";
import { STATES } from "@/lib/vocabulary";
import { cn } from "@/lib/utils";

type Copy = "schema" | "data";

function CreateBranch({
  data,
  onMade,
  onClose,
}: {
  data: Branches;
  onMade: (job: Job) => Promise<void>;
  onClose: () => void;
}) {
  const notify = useToast();
  const id = useId();
  const field = useRef<HTMLInputElement>(null);
  const [name, setName] = useState("");
  const [copy, setCopy] = useState<Copy>("schema");
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState<string | null>(null);
  const making = data.jobs.find(isOpen);
  const taken = [
    ...data.branches.map((b) => b.name),
    ...data.jobs.filter(isOpen).map((j) => j.branch ?? ""),
  ];
  const problem = nameProblem(name, taken);
  const ready = name.trim() !== "" && !problem && !making;
  useEffect(() => field.current?.focus(), []);

  async function create() {
    if (!ready) return;
    setBusy(true);
    setRefused(null);
    try {
      const made = await api<{ job: Job; created: boolean }>(
        `projects/${data.production.ref}/branches`,
        {
          post: { name: name.trim(), copy },
          headers: { "Idempotency-Key": requestKey() },
        },
      );
      notify(`Making branch ${name.trim()}`);
      await onMade(made.job);
    } catch (caught) {
      setRefused(
        caught instanceof ApiError
          ? caught.message
          : "The branch was not started. Try again.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section
      id="create-branch"
      title="Create a branch"
      about={
        <>
          A copy of {data.production.project} at this moment, as a project of
          its own. Production is only read and keeps running.
        </>
      }
      className="mb-6"
    >
      <form
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault();
          void create();
        }}
      >
        <div className="max-w-sm space-y-1.5">
          <Label htmlFor={id + "-name"}>Branch name</Label>
          <Input
            ref={field}
            id={id + "-name"}
            autoComplete="off"
            spellCheck={false}
            placeholder="staging"
            maxLength={40}
            value={name}
            aria-invalid={problem ? true : undefined}
            aria-describedby={id + "-name-note"}
            onChange={(event) => setName(event.target.value)}
          />
          <p
            id={id + "-name-note"}
            className={cn(
              "text-[0.8125rem] leading-5",
              problem ? "text-bad" : "text-muted-foreground",
            )}
          >
            {problem ??
              `The project will be called ${data.production.project} (${name.trim() || "name"}).`}
          </p>
        </div>
        <fieldset className="space-y-2.5">
          <legend className="text-sm font-medium">What the branch gets</legend>
          <div className="grid gap-2 sm:grid-cols-2">
            {(["schema", "data"] as const).map((kind) => {
              const allowed = kind === "schema" || data.canCopyData;
              return (
                <label
                  key={kind}
                  className={cn(!allowed && "cursor-not-allowed opacity-55")}
                >
                  <input
                    type="radio"
                    name={id + "-copy"}
                    className="peer sr-only"
                    checked={copy === kind}
                    disabled={!allowed}
                    onChange={() => setCopy(kind)}
                  />
                  <span className="flex h-full cursor-pointer flex-col gap-1 rounded-lg border bg-background px-3.5 py-3 transition-[border-color,background-color,transform] duration-150 ease-out select-none peer-checked:border-primary peer-checked:bg-primary/[0.06] peer-focus-visible:ring-2 peer-focus-visible:ring-ring/60 peer-disabled:cursor-not-allowed active:scale-[0.99] motion-reduce:transition-none">
                    <span className="text-sm font-medium">
                      {COPY[kind].label}
                      {kind === "schema" ? (
                        <span className="font-normal text-muted-foreground">
                          {" "}
                          (recommended)
                        </span>
                      ) : null}
                    </span>
                    <span className="text-[0.8125rem] leading-5 text-muted-foreground">
                      {COPY[kind].about}
                      {!allowed
                        ? " Only a workspace owner can copy production's data."
                        : kind === "data"
                          ? " Real accounts and files end up in the branch: use it only on this computer."
                          : ""}
                    </span>
                  </span>
                </label>
              );
            })}
          </div>
        </fieldset>
        <div className="text-[0.8125rem] leading-5 text-muted-foreground">
          <p className="font-medium text-foreground">
            Not copied into the branch
          </p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">
            {data.notCopied[copy].map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
        {refused ? <Notice title="The branch was not started">{refused}</Notice> : null}
        {making ? (
          <p role="status" className="text-sm text-muted-foreground">
            Branch {making.branch} is being made. The next one can start once it
            has finished.
          </p>
        ) : null}
        <div className="flex flex-wrap gap-2">
          <ActionButton
            type="submit"
            busy={busy}
            busyLabel="Starting…"
            disabled={!ready}
            icon={<GitBranchIcon aria-hidden />}
          >
            Create branch
          </ActionButton>
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Section>
  );
}

function Row({ branch, current }: { branch: Branch; current: boolean }) {
  const state = STATES[branch.state];
  return (
    <li className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3.5 first:pt-0 last:pb-0">
      <div className="flex min-w-0 flex-1 basis-60 items-center gap-3">
        <GitBranchIcon
          aria-hidden
          className="size-5 shrink-0 text-muted-foreground"
        />
        <div className="min-w-0">
          <p className="flex flex-wrap items-center gap-2 text-sm font-medium">
            <span className="truncate">{branch.name}</span>
            {branch.production ? (
              <span className="env-tag">Production</span>
            ) : (
              <span className="branch-tag">
                {branch.copy === "data" ? "With data" : "Structure"}
              </span>
            )}
            {current ? (
              <span className="text-xs font-normal text-muted-foreground">
                Open now
              </span>
            ) : null}
          </p>
          <p className="truncate text-[0.8125rem] text-muted-foreground">
            {branch.project} · made {moment(branch.created)}
          </p>
        </div>
      </div>
      <Pill tone={state.tone} live={state.tone === "busy"}>
        {state.label}
      </Pill>
      <div className="flex shrink-0 gap-1.5">
        {!current ? (
          <Link
            href={projectPath(branch.ref)}
            className={buttonVariants({ size: "sm", variant: "outline" })}
          >
            Open
            <ArrowRightIcon aria-hidden />
          </Link>
        ) : null}
        {!branch.production ? (
          <Link
            href={projectPath(branch.ref) + "&view=settings"}
            aria-label={`Settings of branch ${branch.name}, where it can be paused or deleted`}
            title="Pause or delete this branch"
            className={buttonVariants({ size: "sm", variant: "ghost" })}
          >
            <GearSixIcon aria-hidden />
          </Link>
        ) : null}
      </div>
    </li>
  );
}

/** Production and its branches: make one, follow it being made, open one. */
export function BranchesView({ project }: { project: Project }) {
  const { member } = useSession();
  const query = useSearchParams();
  const notify = useToast();
  const [creating, setCreating] = useState(query.get("create") === "1");
  const [followed, setFollowed] = useState<number | null>(null);
  const [hidden, setHidden] = useState<number[]>([]);
  const [pending, setPending] = useState<"retry" | "cancel" | null>(null);
  const log = useRef({ job: 0, events: [] as JobEvent[], cursor: 0 });

  const listed = usePoll<Branches>(
    `branches:${project.ref}`,
    () => api<Branches>(`projects/${project.ref}/branches`),
    (data) => (data?.jobs.some(isOpen) ? 3000 : 15000),
  );
  const data = listed.data;
  const production = data?.production.ref ?? project.parent ?? project.ref;
  const open = data?.jobs.find(isOpen) ?? null;
  if (open && followed !== open.id && !hidden.includes(open.id))
    setFollowed(open.id);
  const jobId = followed !== null && !hidden.includes(followed) ? followed : null;
  const followedJob: BranchJob | null =
    data?.jobs.find((j) => j.id === jobId) ?? null;

  const report = usePoll<JobReport & { events: JobEvent[] }>(
    jobId !== null && member.role !== "viewer" ? `branch-job:${jobId}` : null,
    async () => {
      if (log.current.job !== jobId)
        log.current = { job: jobId ?? 0, events: [], cursor: 0 };
      const held = log.current;
      const found = await api<JobReport>(
        `projects/${production}/jobs/${jobId}?after=${held.cursor}`,
      );
      if (log.current === held && found.events.length) {
        held.events = [...held.events, ...found.events];
        held.cursor = found.cursor;
      }
      return { ...found, events: held.events };
    },
    (answer) => (!answer || isOpen(answer.job) ? 1500 : 30000),
  );
  const job = report.data?.job ?? null;
  const finished = job && !isOpen(job) ? followedJob?.report : null;

  async function made(next: Job) {
    setCreating(false);
    setHidden((before) => before.filter((id) => id !== next.id));
    setFollowed(next.id);
    await Promise.all([listed.refresh(), report.refresh()]);
  }

  async function change(action: "retry" | "cancel") {
    if (!job) return;
    setPending(action);
    try {
      await api(`projects/${production}/jobs/${job.id}/${action}`, {
        post: {},
      });
      await Promise.all([listed.refresh(), report.refresh()]);
    } catch (caught) {
      notify(
        caught instanceof ApiError
          ? caught.message
          : "The request did not go through. Try again.",
        "bad",
      );
    } finally {
      setPending(null);
    }
  }

  const header = (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-x-6 gap-y-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight">Branches</h1>
        <p className="mt-1.5 max-w-[62ch] text-sm text-muted-foreground">
          Try changes on a copy of production before they reach it. Each branch
          is a project of its own, with its own services, keys and address.
          Nothing done on a branch changes production.
        </p>
      </div>
      {data?.canCreate && !creating ? (
        <Button onClick={() => setCreating(true)}>
          <PlusIcon aria-hidden />
          Create branch
        </Button>
      ) : null}
    </div>
  );

  if (!data)
    return (
      <div className="mx-auto w-full max-w-5xl">
        {header}
        {listed.error ? (
          <Notice title="Branches could not be loaded">
            {listed.error.message}
          </Notice>
        ) : (
          <Skeleton className="h-48 rounded-lg" />
        )}
      </div>
    );

  return (
    <div className="mx-auto w-full max-w-5xl">
      {header}
      {project.parent && !data.production.production ? (
        <Notice tone="hold" title="Production no longer exists" className="mb-6">
          This branch&apos;s production project was deleted. The branch keeps
          working on its own; no new branch can be made from it.
        </Notice>
      ) : null}
      {creating && data.canCreate ? (
        <CreateBranch
          data={data}
          onMade={made}
          onClose={() => setCreating(false)}
        />
      ) : null}
      {job && report.data ? (
        <JobPanel
          job={job}
          events={report.data.events}
          stale={Boolean(report.error)}
          workerOnline={report.data.workerOnline}
          canChange={
            member.role === "owner" ||
            (member.role === "developer" && followedJob?.copy !== "data")
          }
          pending={pending}
          onRetry={() => void change("retry")}
          onCancel={() => void change("cancel")}
          onDismiss={() => {
            setHidden((before) => [...before, job.id]);
            setFollowed(null);
          }}
          after={
            finished?.ok ? (
              <Link
                href={projectPath(finished.target.ref)}
                className={cn(
                  buttonVariants({ size: "sm", variant: "outline" }),
                  "ml-auto",
                )}
              >
                Open {finished.branch}
                <ArrowRightIcon aria-hidden />
              </Link>
            ) : null
          }
        />
      ) : null}
      <Section
        title="Branches"
        about={
          data.branches.length
            ? `Production and ${data.branches.length} ${data.branches.length === 1 ? "branch" : "branches"}.`
            : "No branches yet. A branch is the place to try a migration, a new policy or a function before production gets it."
        }
      >
        <ul className="divide-y">
          {[data.production, ...data.branches].map((b) => (
            <Row key={b.ref} branch={b} current={b.ref === data.current} />
          ))}
        </ul>
      </Section>
      <p className="mt-4 max-w-[70ch] text-[0.8125rem] leading-5 text-muted-foreground">
        A branch is a copy made once. It does not follow production afterwards,
        and nothing is merged back: when a change works on the branch, make the
        same change on production. Delete a branch from its Settings page when
        you are done with it; production can only be deleted once it has no
        branches.
      </p>
    </div>
  );
}
