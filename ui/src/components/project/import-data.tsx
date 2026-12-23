"use client";

import {
  useEffect,
  useRef,
  useState,
  type ClipboardEvent,
  type FormEvent,
} from "react";
import Link from "next/link";
import {
  ArrowRightIcon,
  ArrowSquareOutIcon,
  CheckCircleIcon,
  CloudIcon,
  DatabaseIcon,
  FolderIcon,
  PlusIcon,
  TerminalWindowIcon,
} from "@phosphor-icons/react";
import { CodeBlock, Notice, Section } from "@/components/bits";
import {
  DatabaseImport,
  FileImport,
  running,
  useImportRun,
} from "@/components/project/import-run";
import { FileLinks, useFileLinks } from "@/components/project/import-links";
import { ImportChecklist, ImportResults, reviewItems } from "@/components/project/import-review";
import { ImportTracker, Mark } from "@/components/project/import-tracker";
import { useProject } from "@/components/project/project-data";
import { CreateProject } from "@/components/projects/create-project";
import { useSession } from "@/components/session";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, projectPath, type Project } from "@/lib/api";

import { importActivity, type ImportJob } from "@/lib/import-progress";
import type { StepStatus } from "@/lib/progress";
import { cn } from "@/lib/utils";
import {
  parseImportAddress,
  safeAddress,
  regionPattern,
  type ImportAddress,
} from "@/lib/import-address";

/** Where Velte's command line is on this computer. Absent when the console
 *  names nothing on its disk, and then only the browser import is offered. */
type Launcher = { python?: string; script?: string };

const quoted = (text: string) => "'" + text.replaceAll("'", "''") + "'";

/** One of the five parts of an import, as the guide beside the page shows it. */
type Stage = {
  id: string;
  name: string;
  note: string;
  /** How far the step in hand has counted, on a line of its own. */
  count?: string | null;
  /** "next" is the part waiting on the reader. */
  status: StepStatus | "next";
  /** Whether its section is on the page to jump to. */
  here: boolean;
};

/** One short line for where a job stands. While it works, the line is what
    it is doing this moment, and the next thing takes its place. */
const said = (job: ImportJob) =>
  job.state === "review"
    ? "Needs your answer"
    : job.state === "failed"
      ? "Stopped"
      : job.state === "cancelled"
        ? "Cancelled"
        : job.state === "done"
          ? "Copied"
          : importActivity(job).doing;

const counted = (job: ImportJob) =>
  job.state === "checking" || job.state === "copying"
    ? importActivity(job).count
    : null;

const live = (job: ImportJob): Stage["status"] =>
  job.state === "failed"
    ? "failed"
    : job.state === "review"
      ? "waiting"
      : running(job)
        ? "active"
        : "next";

/** Where the import stands, down the side of the page. Each part jumps to
    its section. */
function Guide({ stages }: { stages: Stage[] }) {
  return (
    <nav aria-label="Import steps" className="p-1 max-lg:hidden">
      <ol>
        {stages.map((stage, index) => {
          const current = !["done", "pending", "skipped"].includes(stage.status);
          const row = (
            <>
              {stage.status === "next" ? (
                <span
                  aria-hidden
                  className="grid size-5 shrink-0 place-items-center rounded-full bg-foreground text-[0.6875rem] font-medium text-background tabular-nums"
                >
                  {index + 1}
                </span>
              ) : stage.status === "active" ? (
                // The working step below has the one moving mark on the page.
                <span
                  aria-hidden
                  className="grid size-5 shrink-0 place-items-center rounded-full bg-busy/15"
                >
                  <span className="size-2 rounded-full bg-busy" />
                </span>
              ) : (
                <Mark status={stage.status} number={index + 1} />
              )}
              <span className="min-w-0">
                <span
                  className={cn(
                    "block text-sm leading-5",
                    current && "font-semibold",
                    stage.status === "pending" && "text-muted-foreground",
                  )}
                >
                  {stage.name}
                </span>
                <span
                  // A new line takes the old one's place, so it rises in.
                  key={stage.note}
                  title={stage.note}
                  className={cn(
                    "block truncate text-xs leading-5 text-muted-foreground",
                    stage.status === "failed" && "text-bad",
                    stage.status === "waiting" && "text-hold",
                    stage.status === "active" &&
                      "animate-rise text-foreground/80 motion-reduce:animate-none",
                  )}
                >
                  {stage.note}
                </span>
                {stage.count && (
                  <span className="block text-xs leading-5 text-muted-foreground tabular-nums">
                    {stage.count}
                  </span>
                )}
              </span>
            </>
          );
          return (
            <li
              key={stage.id}
              data-stage={stage.id}
              data-status={stage.status}
              className="relative pb-5 last:pb-0"
            >
              {index < stages.length - 1 && (
                <span
                  aria-hidden
                  className="absolute top-[26px] bottom-1 left-[9.5px] w-px bg-border"
                />
              )}
              {stage.here ? (
                <a
                  href={"#" + stage.id}
                  className="-m-1 flex gap-3 rounded-lg p-1 outline-none transition-colors duration-150 hover:bg-muted/60 focus-visible:ring-3 focus-visible:ring-ring/30"
                >
                  {row}
                </a>
              ) : (
                <div className="flex gap-3">{row}</div>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

export function ImportData({ project }: { project: Project }) {
  const { refresh } = useProject();
  const [creating, setCreating] = useState(false);
  const [launcher, setLauncher] = useState<Launcher | null>(null);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [source, setSource] = useState<ImportAddress | null>(null);
  const [pasted, setPasted] = useState<ImportAddress | null>(null);
  const [error, setError] = useState("");
  const [region, setRegion] = useState("");
  const [preview, setPreview] = useState(true);
  const [terminal, setTerminal] = useState(false);
  const address = useRef<HTMLInputElement>(null);
  const ready = project.live === "ready" && Boolean(project.connection);
  const history = project.imports ?? project.events;
  const imported = history.find((event) =>
    event.message.startsWith("Database imported from "),
  );
  const savedRef = imported?.message.match(
    /^Database imported from ([a-z0-9]{20})\./,
  )?.[1];
  const stored = history.find((event) =>
    event.message.startsWith("Storage copied and verified"),
  );
  const base = projectPath(project.ref);
  const [again, setAgain] = useState(false);
  const run = useImportRun(project.ref, ready, () => {
    setAgain(false);
    void refresh();
  });
  // A job belongs to the project, even after a reload clears the source form.
  const databaseJob = run.job?.kind === "database" ? run.job : null;
  const following = running(databaseJob) || databaseJob?.state === "done";
  // A finished file copy shows its result. The form comes back to copy files
  // added in the cloud since, and stays while such a copy runs or has failed.
  const copyingAgain =
    again || (run.job?.kind === "files" && run.job.state !== "done");
  const restart = run.unavailable === "restart";
  const filesJob = run.job?.kind === "files" ? run.job : null;
  const noFiles = run.buckets === 0;
  const owner = useSession().member.role === "owner";
  const filesReady = (Boolean(stored) || noFiles) && !copyingAgain;
  const receipt = project.importReview;
  // Counted again after each file copy, which is when links matter.
  const links = useFileLinks(
    project.ref,
    savedRef && ready && owner && !running(run.job)
      ? savedRef + ":" + (receipt?.revision ?? stored?.time ?? "none")
      : null,
  );
  const linksLeft = !links.error && links.data?.source === savedRef
    ? links.data?.rows : undefined;
  const verified = savedRef && filesReady && linksLeft === 0 && !run.stale &&
    !run.unavailable && !running(run.job) ? receipt : undefined;
  const review = verified && reviewItems(verified, Boolean(stored));
  const stages: Stage[] = [
    {
      id: "step-source",
      name: "Choose the source",
      note:
        savedRef ??
        source?.ref ??
        databaseJob?.source ??
        "Paste the project address",
      status: savedRef || source || databaseJob ? "done" : "next",
      here: !savedRef && !following,
    },
    {
      id: "step-database",
      name: "Copy the database",
      note: savedRef
        ? "Imported"
        : databaseJob
          ? said(databaseJob)
          : source
            ? "Ready to check"
            : "After the source",
      count: !savedRef && databaseJob ? counted(databaseJob) : null,
      status: savedRef
        ? "done"
        : databaseJob
          ? databaseJob.state === "done"
            ? "done"
            : live(databaseJob)
          : source
            ? "next"
            : "pending",
      here: true,
    },
    {
      id: "step-files",
      name: "Copy storage files",
      note:
        stored && !copyingAgain
          ? "Copied and verified"
          : filesJob && filesJob.state !== "done"
            ? said(filesJob)
            : !savedRef
              ? "After the database"
              : noFiles
                ? "No files to copy"
                : "Ready to copy",
      count: filesJob && !(stored && !copyingAgain) ? counted(filesJob) : null,
      status:
        stored && !copyingAgain
          ? "done"
          : filesJob && filesJob.state !== "done"
            ? live(filesJob)
            : !savedRef
              ? "pending"
              : noFiles
                ? "skipped"
                : "next",
      here: true,
    },
    {
      id: "step-links",
      name: "Update file links",
      note: !savedRef
        ? "After the database"
        : linksLeft === undefined
          ? links.error
            ? "Check unavailable"
            : owner ? "Waiting for link check" : "Owners only"
          : linksLeft === 0
            ? "Nothing points at the cloud"
            : linksLeft.toLocaleString() + " to update",
      status: !savedRef
        ? "pending"
        : linksLeft === 0
          ? "done"
          : linksLeft && filesReady
            ? "next"
            : "pending",
      here: true,
    },
    {
      id: "step-after",
      name: "Verify your apps",
      note: review ? review.done + " of " + review.items.length + " checked" : "After file verification",
      status: review ? review.complete ? "done" : "next" : "pending",
      here: true,
    },
  ];

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [project.ref]);

  const steps = useRef<HTMLDivElement>(null);
  const verifiedRevision = verified?.revision;
  useEffect(() => {
    if (!verifiedRevision || window.location.hash) return;
    window.scrollTo(0, 0);
    steps.current?.scrollTo(0, 0);
  }, [verifiedRevision]);

  useEffect(() => {
    if (!ready) return;
    let active = true;
    api<{ agent: Launcher }>("projects/" + project.ref + "/connect")
      .then(({ agent }) => {
        if (active) setLauncher(agent);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [ready, project.ref, retry]);

  function readAddress(value: string) {
    try {
      const clean = parseImportAddress(value);
      setError("");
      return clean;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Check the connection string.");
      return null;
    }
  }

  function pasteAddress(event: ClipboardEvent<HTMLInputElement>) {
    // Discard credentials before the browser inserts the original paste.
    event.preventDefault();
    const clean = readAddress(event.clipboardData.getData("text/plain"));
    event.currentTarget.value = clean ? safeAddress(clean) : "";
    setPasted(clean);
  }

  function reviewSource(event: FormEvent) {
    event.preventDefault();
    const field = address.current;
    if (!field) return;
    const clean =
      pasted && field.value === safeAddress(pasted)
        ? pasted
        : readAddress(field.value);
    field.value = "";
    setPasted(null);
    if (!clean) return;
    setSource(clean);
    setRegion(clean.region);
    setPreview(true);
  }

  const command =
    launcher?.python && launcher.script && ready
      ? "& " + quoted(launcher.python) + " " + quoted(launcher.script) + " "
      : "";
  const database =
    command && source
      ? command +
        "import-database " +
        quoted(project.ref) +
        " --source " +
        quoted(source.ref) +
        " --host " +
        quoted(source.host) +
        (preview ? " --preview" : "")
      : "";
  const storage =
    command && savedRef && regionPattern.test(region)
      ? command +
        "import-storage " +
        quoted(project.ref) +
        " --source " +
        quoted(savedRef) +
        " --region " +
        quoted(region)
      : "";

  return (
    <div className="flex max-w-[100rem] flex-col pb-6 lg:h-[calc(100dvh-5rem)] lg:pb-0">
      {verified && review ? (
        <ImportResults
          project={project}
          review={verified}
          copiedStorage={Boolean(stored)}
          progress={review}
        />
      ) : (
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <h1 className="text-2xl font-semibold tracking-tight">
              {savedRef ? "Database imported" : "Import data"}
            </h1>
            <p className="mt-1.5 max-w-xl text-sm text-muted-foreground">
              {savedRef ? (filesReady
                ? "Review file links before switching your apps."
                : "Finish copying and verifying your storage files.")
                : "Copy a cloud database to a new Velte project. The source stays online."}{" "}
              <Link className="underline underline-offset-4" href="/guide#import">
                Read the import guide
              </Link>
            </p>
          </div>
          {!savedRef && !following && (
            <Button variant="outline" size="sm" onClick={() => setCreating(true)}>
              <PlusIcon aria-hidden />
              New project
            </Button>
          )}
        </div>
      )}
      <CreateProject
        open={creating}
        onOpenChange={setCreating}
        host={project.host}
        forImport
      />
      <div className="mt-6 grid gap-6 lg:min-h-0 lg:flex-1 lg:grid-cols-[16.5rem_minmax(0,1fr)] lg:grid-rows-[minmax(0,1fr)] lg:gap-8 xl:gap-10">
        <aside className={cn("relative min-w-0 space-y-6 lg:overflow-y-auto lg:pb-8", verified && "max-lg:hidden")}>
          <div className="grid grid-cols-1 items-center gap-3 rounded-xl border bg-muted/30 p-4 sm:max-lg:grid-cols-[1fr_auto_1fr] sm:max-lg:gap-6 sm:max-lg:p-5">
            <div className="flex min-w-0 items-center gap-3">
              <CloudIcon
                aria-hidden
                className="size-5 shrink-0 text-muted-foreground"
              />
              <div className="min-w-0">
                <p className="text-xs text-muted-foreground">Cloud source</p>
                <p className="mt-0.5 truncate text-sm font-medium">
                  {savedRef ??
                    source?.ref ??
                    databaseJob?.source ??
                    "Choose a project"}
                </p>
              </div>
            </div>
            <ArrowRightIcon
              aria-hidden
              className="ml-0.5 size-4 rotate-90 text-muted-foreground sm:max-lg:rotate-0"
            />
            <div className="flex min-w-0 items-center gap-3">
              <DatabaseIcon aria-hidden className="size-5 shrink-0 text-ok" />
              <div className="min-w-0">
                <p className="text-xs text-muted-foreground">
                  Velte destination
                </p>
                <p className="mt-0.5 truncate text-sm font-medium">
                  {project.name}
                </p>
                <p className="truncate font-mono text-xs text-muted-foreground">
                  {project.ref}
                </p>
              </div>
            </div>
          </div>
          <Guide stages={stages} />
        </aside>
        <div
          // On a wide screen only this column scrolls: the title and the
          // guide stay where they are.
          ref={steps}
          data-scroll="steps"
          className="relative min-w-0 space-y-5 lg:overflow-y-auto lg:overscroll-contain lg:pr-3 lg:pb-12"
        >
          {!ready && (
            <Notice
              tone="hold"
              title="Wait for a ready destination"
              action={
                <Link className="underline" href={base}>
                  View status
                </Link>
              }
            >
              Use a new, running Velte project. Import commands are available
              once its services are ready.
            </Notice>
          )}
          {ready && failed && (
            <Notice
              title="Could not find the local tools"
              action={
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setFailed(false);
                    setRetry(retry + 1);
                  }}
                >
                  Retry
                </Button>
              }
            >
              Check that Velte is running on this computer.
            </Notice>
          )}

          {!savedRef ? (
            <>
              {!following && (
                <Section
                  id="step-source"
                  className="scroll-mt-20 lg:scroll-mt-0"
                  title="1. Choose the source"
                  about="Paste the project URL your app uses or the PostgreSQL URI from Connect → Session pooler."
                  action={
                    <a
                      href="https://supabase.com/dashboard/projects"
                      target="_blank"
                      rel="noreferrer"
                      className={buttonVariants({
                        variant: "outline",
                        size: "sm",
                      })}
                    >
                      Open Supabase <ArrowSquareOutIcon aria-hidden />
                    </a>
                  }
                >
                  {source ? (
                    <div
                      className="flex flex-wrap items-start justify-between gap-3 rounded-lg border px-4 py-3"
                      role="status"
                    >
                      <div className="min-w-0 flex-1 basis-72 space-y-1.5 text-sm">
                        <div className="flex items-center gap-2 font-medium">
                          <CheckCircleIcon className="text-ok" aria-hidden />
                          {source.region
                            ? "Session pooler"
                            : "Direct connection"}
                        </div>
                        <p className="mt-1 break-all font-mono text-xs text-muted-foreground">
                          {source.host}:5432/postgres
                        </p>
                        {source.removedPassword && (
                          <p className="text-xs leading-5 text-ok">
                            Password removed in this browser. Type it in the
                            next step, when you are ready to check the source.
                          </p>
                        )}
                        {source.changedPort && (
                          <p className="text-xs leading-5 text-muted-foreground">
                            Your app uses port 6543. This import uses port 5432
                            on the same host.
                          </p>
                        )}
                        {source.fromProjectUrl && (
                          <p className="text-xs leading-5 text-muted-foreground">
                            Velte found this database address from your project
                            URL. If the direct connection fails, choose Change
                            source and use the Session pooler URI from Connect.
                          </p>
                        )}
                        {databaseJob?.source !== source.ref && (
                          <p className="text-xs leading-5 text-muted-foreground">
                            Velte will read from this address. Nothing has been
                            contacted yet.
                          </p>
                        )}
                      </div>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => {
                          setSource(null);
                          setRegion("");
                        }}
                      >
                        Change source
                      </Button>
                    </div>
                  ) : (
                    <form
                      onSubmit={reviewSource}
                      autoComplete="off"
                      className="space-y-2.5"
                    >
                      <Label htmlFor="source-uri">Connection string</Label>
                      <div className="flex flex-wrap items-center gap-2">
                        <Input
                          id="source-uri"
                          type={pasted ? "text" : "password"}
                          autoComplete="off"
                          autoCapitalize="none"
                          onPaste={pasteAddress}
                          onChange={() => {
                            setPasted(null);
                            setError("");
                          }}
                          spellCheck={false}
                          maxLength={4096}
                          ref={address}
                          required
                          placeholder="https://…supabase.co or postgresql://…"
                          className="min-w-0 flex-auto font-mono sm:flex-1"
                          aria-invalid={Boolean(error)}
                          aria-describedby={
                            error ? "uri-error uri-note" : "uri-note"
                          }
                        />
                        <Button type="submit">
                          Use this address <ArrowRightIcon aria-hidden />
                        </Button>
                      </div>
                      {error && (
                        <p
                          id="uri-error"
                          className="text-sm text-destructive"
                          role="alert"
                        >
                          {error}
                        </p>
                      )}
                      <p
                        id="uri-note"
                        className="text-xs leading-5 text-muted-foreground"
                      >
                        {pasted?.removedPassword
                          ? "Password removed locally. Choose Use this address to continue."
                          : "Velte keeps only the project address. Any embedded password is removed in your browser. Leave API keys out."}
                      </p>
                    </form>
                  )}
                </Section>
              )}
              <Section
                id="step-database"
                className="scroll-mt-20 lg:scroll-mt-0"
                title="2. Check and copy the database"
                about={
                  databaseJob?.state === "copying"
                    ? "Keep Velte running. You can leave this page and return to follow the same copy."
                    : databaseJob?.state === "done"
                      ? undefined
                      : "Velte checks the source and waits for your approval before writing to an empty project."
                }
              >
                {(!source && !databaseJob) || (!ready && !following) ? (
                  <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
                    {!source
                      ? "Choose the source first."
                      : "Wait for the destination to be ready."}
                  </p>
                ) : (
                  <div className="space-y-5">
                    {restart ? (
                      <Notice
                        tone="hold"
                        title="Restart Velte once to import from this page"
                      >
                        The running console is older than this page. Restart it and try again.
                      </Notice>
                    ) : run.unavailable === "owner" ? (
                      <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
                        Imports are run by workspace owners.
                      </p>
                    ) : (
                      <DatabaseImport
                        run={run}
                        source={source}
                        destination={project.name}
                      />
                    )}
                    {database && !following && run.unavailable !== "owner" && (
                      <details
                        className="border-t pt-4"
                        open={terminal || restart}
                        onToggle={(e) => setTerminal(e.currentTarget.open)}
                      >
                        <summary className="cursor-pointer text-sm text-muted-foreground">
                          Run it from PowerShell instead
                        </summary>
                        <div className="mt-3 space-y-3">
                          <div className="flex flex-wrap items-center justify-between gap-3">
                            <div
                              className="inline-flex rounded-lg border bg-muted/40 p-1"
                              role="group"
                              aria-label="Import mode"
                            >
                              {[true, false].map((value) => (
                                <button
                                  key={String(value)}
                                  type="button"
                                  aria-pressed={preview === value}
                                  className="cursor-pointer rounded-md px-3 py-1.5 text-sm aria-pressed:bg-card aria-pressed:font-medium aria-pressed:shadow-sm"
                                  onClick={() => setPreview(value)}
                                >
                                  {value ? "Preview only" : "Copy database"}
                                </button>
                              ))}
                            </div>
                            <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                              <TerminalWindowIcon aria-hidden />
                              Windows PowerShell
                            </span>
                          </div>
                          <CodeBlock
                            code={database}
                            what="database command"
                            className="[&_pre]:whitespace-pre-wrap [&_pre]:break-all"
                          />
                          <p className="text-sm leading-6">
                            The same import, for when you would rather not type
                            the password into a browser. Run the command in
                            PowerShell on the computer running Velte and enter
                            the cloud <strong>database password</strong> at the
                            hidden prompt.{" "}
                            {preview
                              ? "Preview reads the source and checks the destination. If the checks pass, choose Copy database and run the new command."
                              : "Review the plan, then type the destination reference shown above to confirm. Press Enter without typing to cancel."}
                          </p>
                          <p className="text-xs leading-5 text-muted-foreground">
                            If PowerShell asks for a certificate, download the
                            database CA from the source project’s Database
                            Settings and enter its file path.
                          </p>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => void refresh()}
                          >
                            Check import status
                          </Button>
                        </div>
                      </details>
                    )}
                  </div>
                )}
              </Section>
            </>
          ) : (
            <Section
              id="step-database"
              className="scroll-mt-20 lg:scroll-mt-0"
              title="2. Database verified"
              action={
                <CheckCircleIcon className="size-5 text-ok" aria-hidden />
              }
            >
              <p className="text-sm [overflow-wrap:anywhere]">
                {imported?.message.replace("Supabase Auth", "Auth")}
              </p>
              {databaseJob?.state === "done" &&
                databaseJob.source === savedRef && (
                  <ImportTracker job={databaseJob} />
                )}
              <Link
                href={base + "&view=activity"}
                className="mt-2 inline-flex text-sm underline underline-offset-4"
              >
                Project activity
              </Link>
            </Section>
          )}

          <Section
            id="step-files"
            className="scroll-mt-20 lg:scroll-mt-0"
            title={stored && !copyingAgain ? "3. Storage verified" : noFiles ? "3. No storage buckets" : "3. Copy storage files"}
            action={stored && !copyingAgain ? (
              <CheckCircleIcon className="size-5 text-ok" aria-hidden />
            ) : (
              <FolderIcon
                className="size-5 text-muted-foreground"
                aria-hidden
              />
            )}
          >
            {stored && !copyingAgain ? (
              <div className="space-y-2">
                <p className="text-sm [overflow-wrap:anywhere]">{stored.message}</p>
                {run.job?.kind === "files" && run.job.state === "done" && (
                  <ImportTracker job={run.job} />
                )}
                {savedRef && run.unavailable === null && (
                  <p className="text-sm text-muted-foreground">
                    Files added in the cloud since then?{" "}
                    <button
                      type="button"
                      className="text-link underline underline-offset-4 hover:no-underline"
                      onClick={() => setAgain(true)}
                    >
                      Copy the new files
                    </button>
                  </p>
                )}
              </div>
            ) : (
              <>
                {run.buckets !== 0 && (
                  <p className="text-sm leading-6 text-muted-foreground">
                    The database copy creates the buckets. Their files are
                    copied here, with temporary S3 keys from the cloud project.
                    Velte checks each bucket, including empty ones.
                  </p>
                )}
                {!savedRef ? (
                  <p className="mt-2 text-xs text-muted-foreground">
                    This opens once the database has been imported.
                  </p>
                ) : run.unavailable === "owner" ? (
                  <p className="mt-2 text-xs text-muted-foreground">
                    Files are copied by workspace owners.
                  </p>
                ) : (
                  <>
                    {restart ? (
                      <div className="mt-4 space-y-3">
                        <Notice
                          tone="hold"
                          title="Restart Velte once to copy files from this page"
                        >
                          The running console is older than this page. Restart it and try again.
                        </Notice>
                        <Label htmlFor="storage-region">Cloud S3 region</Label>
                        <Input
                          id="storage-region"
                          value={region}
                          className="max-w-sm"
                          placeholder="e.g. eu-west-3"
                          onChange={(e) => setRegion(e.target.value.trim())}
                        />
                        {region && !regionPattern.test(region) && (
                          <p role="alert" className="text-sm text-destructive">
                            Use the region listed in the cloud S3 settings.
                          </p>
                        )}
                      </div>
                    ) : (
                      <FileImport
                        run={run}
                        source={savedRef}
                        region={region}
                        setRegion={setRegion}
                      />
                    )}
                    {stored && again && !running(run.job) && filesJob?.state !== "failed" && (
                      <Button className="mt-3" variant="outline" size="sm" onClick={() => setAgain(false)}>
                        Return to verified copy
                      </Button>
                    )}
                    {storage && !running(run.job) && (
                      <details
                        className="mt-5 border-t pt-4"
                        open={terminal || restart}
                        onToggle={(e) => setTerminal(e.currentTarget.open)}
                      >
                        <summary className="cursor-pointer text-sm text-muted-foreground">
                          Run it from PowerShell instead
                        </summary>
                        <div className="mt-3 space-y-3">
                          <CodeBlock
                            code={storage}
                            what="storage command"
                            className="[&_pre]:whitespace-pre-wrap [&_pre]:break-all"
                          />
                          <p className="text-sm leading-6">
                            The same copy, with the S3 keys entered in
                            PowerShell instead of this page.
                          </p>
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => void refresh()}
                          >
                            Check storage status
                          </Button>
                        </div>
                      </details>
                    )}
                  </>
                )}
              </>
            )}
          </Section>
          <FileLinks
            projectRef={project.ref}
            links={links}
            imported={Boolean(savedRef)}
            filesReady={filesReady}
            owner={owner}
          />
          {verified ? (
            <ImportChecklist
              key={verified.revision}
              projectRef={project.ref}
              review={verified}
              copiedStorage={Boolean(stored)}
            />
          ) : (
            <Section
              id="step-after"
              className="scroll-mt-24 lg:scroll-mt-0"
              title="5. Verify before switching apps"
              about="The checklist opens after the database, storage and file links are verified."
            >
              <Link className="text-sm underline underline-offset-4" href="/guide#import-after">
                What to check after an import
              </Link>
            </Section>
          )}
        </div>
      </div>
    </div>
  );
}
