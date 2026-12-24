"use client";

import { useState } from "react";
import Link from "next/link";
import { PendingIcon } from "@/components/navigation-feedback";
import { HealthDelay } from "@/components/projects/host-panel";
import { useRouter, useSearchParams } from "next/navigation";
import { PauseIcon, PlayIcon, TrashIcon } from "@phosphor-icons/react";
import { ActionButton, CopyButton, Notice, Section } from "@/components/bits";
import { Activity } from "@/components/project/activity";
import { BackupsView } from "@/components/project/backups";
import { BranchesView } from "@/components/project/branches";
import { Logs } from "@/components/project/logs";
import { ImportData } from "@/components/project/import-data";
import { StudioSignIn } from "@/components/project/connect";
import { ApiKeys, SigningKeys } from "@/components/project/keys";
import { AuthSettings } from "@/components/project/auth-settings";
import { StorageSettings } from "@/components/project/storage-settings";
import { ConnectionPooling } from "@/components/project/pooling";
import { STUDIO, useProject } from "@/components/project/project-data";
import { ProjectOverview } from "@/components/project/overview";
import { Services, type ServiceAction } from "@/components/project/services";
import { StatusPanel, type Action } from "@/components/project/status-panel";
import { Steps } from "@/components/project/steps";
import { ProjectSetup, SetupComplete } from "@/components/project/setup-panel";
import { useSession } from "@/components/session";
import { useToast } from "@/components/toast";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  api,
  ApiError,
  projectPath,
  type Project,
  type ProjectState,
  type ServiceReport,
  needsRestart,
} from "@/lib/api";
import { moment } from "@/lib/format";
import { readProgress } from "@/lib/progress";
import { ROLES, STATES, type Tone } from "@/lib/vocabulary";

const REQUESTED: Record<Action, string> = {
  retry: "Retry requested",
  pause: "Pause requested",
  resume: "Start requested",
};

const DELETABLE: ProjectState[] = ["ready", "paused", "failed"];

const capital = (text: string) => text.replace(/^./, (c) => c.toUpperCase());

function Missing({ title, children }: { title: string; children: string }) {
  return (
    <div className="rounded-lg border border-dashed px-6 py-14 text-center">
      <h1 className="text-xl">{title}</h1>
      <p className="mx-auto mt-2 max-w-md text-sm text-muted-foreground">
        {children}
      </p>
      <Link href="/" className={buttonVariants({ className: "mt-6" })}>
        Go to projects
      </Link>
    </div>
  );
}

const TAB =
  "-mb-px rounded-t-md border-b-2 border-transparent px-3 py-2 text-sm text-muted-foreground outline-none transition-colors duration-150 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 aria-[current=page]:border-foreground aria-[current=page]:font-medium aria-[current=page]:text-foreground aria-disabled:cursor-not-allowed aria-disabled:opacity-45";

type SettingsPage = "settings" | "keys" | "signing" | "activity";

const SETTINGS_PAGES: [SettingsPage, string][] = [
  ["settings", "General"],
  ["keys", "API Keys"],
  ["signing", "JWT Keys"],
  ["activity", "Activity"],
];

/** The pages of a project's settings. All of them are pages of this console. */
function SettingsTabs({ current }: { current: SettingsPage }) {
  const { ref } = useProject();
  const base = projectPath(ref);
  return (
    <nav
      aria-label="Project settings"
      className="settings-tabs mt-6 flex flex-wrap gap-x-1 border-b"
    >
      {SETTINGS_PAGES.map(([page, label]) => (
        <Link
          key={page}
          href={base + "&view=" + page}
          aria-current={current === page ? "page" : undefined}
          className={TAB}
        >
          <span className="relative">
            {label}
            <PendingIcon className="absolute top-1/2 -right-3 size-3 -translate-y-1/2" />
          </span>
        </Link>
      ))}
    </nav>
  );
}

/** What choosing each service's card opens in the project's Studio. */
const SERVICE_TOOLS: Record<string, { label: string; path: string }> = {
  db: { label: "Open tables", path: STUDIO.database },
  auth: { label: "Open users", path: STUDIO.auth },
  rest: { label: "Open API settings", path: STUDIO.api },
  realtime: { label: "Open inspector", path: STUDIO.realtime },
  storage: { label: "Open files", path: STUDIO.storage },
  functions: { label: "Open functions", path: STUDIO.functions },
  studio: { label: "Open Table Editor", path: STUDIO.tables },
  meta: { label: "Open Table Editor", path: STUDIO.tables },
  imgproxy: { label: "Open files", path: STUDIO.storage },
};

/** The one-line answer to "is it working?". */
function health(
  project: Project,
  services: ServiceReport | null,
): { text: string; tone: Tone } {
  if (project.state !== "ready")
    return {
      text: STATES[project.state].label,
      tone: STATES[project.state].tone,
    };
  if (!services?.available || !services.built || !services.services.length)
    return { text: "Unverified", tone: "hold" };
  if (project.live === "stopped") return { text: "Stopped", tone: "hold" };
  if (services.available && services.built) {
    const down = services.services.filter((s) => s.status !== "healthy").length;
    if (down)
      return {
        text: down === 1 ? "1 service down" : `${down} services down`,
        tone: "hold",
      };
  }
  return { text: "Healthy", tone: "ok" };
}

export function ProjectView() {
  const query = useSearchParams();
  const view = query.get("view") ?? "overview";
  const page = query.get("page") ?? "";
  const {
    ref,
    valid,
    project,
    services,
    error,
    refresh,
    setConnecting,
    toolsBlocked,
    openStudio,
  } = useProject();
  const { member } = useSession();
  const notify = useToast();
  const [pending, setPending] = useState<Action | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [typed, setTyped] = useState("");
  const [removing, setRemoving] = useState(false);
  const [watchedSetup, setWatchedSetup] = useState<string | null>(null);
  const router = useRouter();

  if (!valid)
    return (
      <Missing title="That project link is incomplete">
        Open a project from the Projects page to see its status, services and
        connection details.
      </Missing>
    );

  if (error && !project)
    return error.status === 404 ? (
      <Missing title="Project not found">
        This project does not exist, or your account has not been granted access
        to it.
      </Missing>
    ) : (
      <Notice
        title="This project did not load"
        action={
          <Button variant="outline" size="sm" onClick={refresh}>
            Try again
          </Button>
        }
      >
        {error.message}
      </Notice>
    );

  if (
    !project ||
    (project.host.dockerStatus === "checking" &&
      project.state === "ready" &&
      view === "overview" &&
      !error)
  )
    return (
      <>
        <div aria-hidden className="space-y-8">
          <div className="space-y-3">
            <Skeleton className="h-9 w-64" />
            <Skeleton className="h-4 w-56" />
          </div>
          <div className="grid grid-cols-1 gap-8 lg:grid-cols-2">
            <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
              {[0, 1, 2, 3, 4, 5].map((tile) => (
                <Skeleton key={tile} className="h-14 rounded-lg" />
              ))}
            </div>
            <Skeleton className="hidden h-64 rounded-lg lg:block" />
          </div>
        </div>
        <p role="status" className="sr-only">
          Loading the project…
        </p>
      </>
    );

  const canAct = member.role !== "viewer" && !error;
  const owner = member.role === "owner";
  const progress = readProgress(project, Boolean(error));
  const connection = error ? undefined : project.connection;
  const tools = !toolsBlocked;
  // Being set up for the first time, or started again after a pause.
  const starting =
    project.state === "queued" || project.state === "provisioning";

  async function act(action: Action) {
    setPending(action);
    try {
      await api(`projects/${ref}/${action}`, { post: {} });
      notify(REQUESTED[action]);
      await refresh();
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

  async function remove() {
    if (!project) return;
    setRemoving(true);
    try {
      await api(`projects/${ref}/delete`, { post: { name: typed } });
      notify(`Deleting ${project.name}`);
      router.push("/");
    } catch (caught) {
      notify(
        caught instanceof ApiError && !needsRestart(caught)
          ? caught.message
          : "The project was not deleted. Restart Velte once to turn this on, then try again.",
        "bad",
      );
      setRemoving(false);
    }
  }

  const stale = error ? (
    <Notice
      tone="hold"
      className="mb-6"
      title="Showing saved activity. Live status is unavailable."
    >
      {error.message}
    </Notice>
  ) : project.host.dockerStatus === "delayed" ? (
    <div className="mb-4">
      <HealthDelay host={project.host} />
    </div>
  ) : null;

  const panel = (
    <StatusPanel
      project={project}
      progress={progress}
      services={services}
      canAct={canAct}
      pending={pending}
      onAct={act}
    />
  );
  const setupView = view === "overview" || (owner && view === "import");
  if (starting && setupView && watchedSetup !== ref) setWatchedSetup(ref);
  else if (watchedSetup && watchedSetup !== ref) setWatchedSetup(null);

  if (setupView && (starting || project.state === "failed")) {
    return (
      <>
        {stale}
        <ProjectSetup
          key={ref}
          project={project}
          progress={progress}
          status={panel}
        >
          <Services
            report={services}
            state={project.state}
            actionFor={() => null}
          />
        </ProjectSetup>
      </>
    );
  }

  const completion =
    watchedSetup === ref && project.state === "ready" && !error ? (
      <SetupComplete
        progress={progress}
        dismiss={() => setWatchedSetup(null)}
      />
    ) : null;

  if (view === "import")
    return owner ? (
      <>
        {stale}
        {completion}
        <ImportData key={ref} project={project} />
      </>
    ) : (
      <Notice title="Owner access required" tone="hold">
        Ask a workspace owner to prepare the import on the Velte computer.
      </Notice>
    );

  if (view === "branches")
    return (
      <>
        {stale}
        <BranchesView key={ref} project={project} />
      </>
    );

  if (view === "backups")
    return (
      <>
        {stale}
        <BackupsView
          key={ref}
          project={project}
          announced={Boolean(error)}
        />
      </>
    );

  if (view === "logs")
    return (
      <>
        {stale}
        {member.role === "viewer" ? (
          <Notice title="Logs require project access" tone="hold">
            Workspace owners and developers can inspect service logs.
          </Notice>
        ) : (
          <Logs key={ref} project={project} />
        )}
      </>
    );

  if (view === "activity")
    return (
      <>
        {stale}
        <h1 className="text-2xl font-semibold tracking-tight">Activity</h1>
        <p className="mt-1.5 text-sm text-muted-foreground">
          Everything Velte has done with {project.name}, and how it was set up.
        </p>
        <SettingsTabs current="activity" />
        <div className="mt-7 grid grid-cols-1 items-start gap-6 xl:grid-cols-2">
          <Activity project={project} />
          <Steps progress={progress} state={project.state} />
        </div>
      </>
    );

  if (view === "keys" || view === "signing")
    return (
      <>
        {stale}
        <h1 className="text-2xl font-semibold tracking-tight">
          {view === "keys" ? "API Keys" : "JWT Keys"}
        </h1>
        <p className="mt-1.5 text-sm text-muted-foreground">
          {view === "keys"
            ? `Manage how apps and servers access ${project.name}.`
            : `Verify session tokens issued by ${project.name}.`}
        </p>
        <SettingsTabs current={view} />
        <div className="project-credentials mt-6">
          {view === "keys" ? (
            <ApiKeys key={ref} connection={connection} owner={owner} />
          ) : (
            <SigningKeys key={ref} connection={connection} owner={owner} />
          )}
        </div>
      </>
    );

  if (view === "auth")
    return (
      <>
        {stale}
        <AuthSettings
          key={ref}
          projectRef={project.ref}
          name={project.name}
          ready={project.state === "ready"}
          canChange={canAct}
          owner={owner}
          page={page}
        />
      </>
    );

  if (view === "storage")
    return (
      <>
        {stale}
        <StorageSettings key={ref} connection={connection} owner={owner} />
      </>
    );

  if (view === "settings")
    return (
      <>
        {stale}
        <h1 className="text-2xl font-semibold tracking-tight">
          Project Settings
        </h1>
        <p className="mt-1.5 text-sm text-muted-foreground">
          Details of {project.name}, and the controls that change how it runs.
        </p>
        <SettingsTabs current="settings" />
        <div className="mt-7 flex max-w-3xl flex-col gap-6">
          <Section id="general" title="General">
            <dl className="-my-3 divide-y text-sm">
              {[
                ["Name", project.name],
                ["Region", project.region],
                ["Created", capital(moment(project.created))],
                ["Your role", ROLES[member.role].label],
              ].map(([label, value]) => (
                <div
                  key={label}
                  className="flex flex-wrap items-baseline justify-between gap-x-6 py-3"
                >
                  <dt className="text-muted-foreground">{label}</dt>
                  <dd className="min-w-0 break-words">{value}</dd>
                </div>
              ))}
              <div className="flex items-center justify-between gap-4 py-2">
                <dt className="text-muted-foreground">Reference</dt>
                <dd className="flex min-w-0 items-center gap-1">
                  <span
                    translate="no"
                    className="truncate font-mono text-[0.8125rem]"
                  >
                    {project.ref}
                  </span>
                  <CopyButton value={project.ref} what="project reference" />
                </dd>
              </div>
            </dl>
            <p className="mt-5 text-[0.8125rem] text-muted-foreground">
              The reference names this project in commands and on disk, under{" "}
              <code translate="no">.velte/projects/</code>.
            </p>
          </Section>

          {!error && (
            <ConnectionPooling
              projectRef={project.ref}
              name={project.name}
              ready={project.state === "ready"}
              canChange={canAct}
            />
          )}

          {canAct ? (
            <Section
              id="pause"
              title={
                project.state === "paused" ? "Resume project" : "Pause project"
              }
              about={
                project.state === "paused"
                  ? "Starts the services again and repeats every check, which usually takes a minute or two."
                  : "Stops this project's services to free memory on this computer. Data, keys and settings are kept, and applications cannot reach it until you resume."
              }
            >
              {project.state === "paused" || starting ? (
                <ActionButton
                  busy={pending === "resume" || starting}
                  busyLabel="Starting…"
                  icon={<PlayIcon aria-hidden weight="fill" />}
                  disabled={pending !== null}
                  onClick={() => act("resume")}
                >
                  Resume project
                </ActionButton>
              ) : (
                <ActionButton
                  variant="outline"
                  busy={pending === "pause" || project.state === "pausing"}
                  busyLabel="Pausing…"
                  icon={<PauseIcon aria-hidden weight="fill" />}
                  disabled={project.state !== "ready" || pending !== null}
                  onClick={() => setConfirming(true)}
                >
                  Pause project
                </ActionButton>
              )}
              {starting || project.state === "pausing" ? (
                <p
                  role="status"
                  className="mt-3 text-[0.8125rem] text-muted-foreground"
                >
                  {starting
                    ? "Its services are starting and every check is repeated. This usually takes a minute or two."
                    : "Its services are stopping. This takes a few seconds."}
                </p>
              ) : project.state !== "ready" && project.state !== "paused" ? (
                <p className="mt-3 text-[0.8125rem] text-muted-foreground">
                  Only a Ready project can be paused.
                </p>
              ) : null}
            </Section>
          ) : null}

          {owner && project.live === "ready" && !error ? (
            <Section
              id="studio"
              title="Studio sign-in"
              about="Table Editor, SQL Editor and the other database tools have their own generated sign-in, which the menu uses for you. You only need it if a browser asks for it by hand."
            >
              <StudioSignIn key={ref} projectRef={project.ref} />
            </Section>
          ) : null}

          {owner && !error ? (
            <Section
              id="delete"
              title="Delete project"
              about="Removes this project for good: its database, its files, its users, its keys and its settings. Nothing can bring it back, so export anything you need first."
            >
              <ActionButton
                variant="destructive"
                busy={removing || project.state === "deleting"}
                busyLabel="Deleting…"
                icon={<TrashIcon aria-hidden />}
                disabled={!DELETABLE.includes(project.state)}
                onClick={() => {
                  setTyped("");
                  setDeleting(true);
                }}
              >
                Delete project
              </ActionButton>
              {DELETABLE.includes(project.state) ||
              project.state === "deleting" ? null : (
                <p className="mt-3 text-[0.8125rem] text-muted-foreground">
                  A project can be deleted once it is Ready, Paused or Failed.
                </p>
              )}
            </Section>
          ) : null}
        </div>

        <Dialog
          open={deleting}
          onOpenChange={(open) => {
            if (!removing) setDeleting(open);
          }}
        >
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Delete {project.name}?</DialogTitle>
              <DialogDescription>
                Its database, files, users, keys and settings are removed from
                this computer, and applications connected to it stop working.
                This cannot be undone.
              </DialogDescription>
            </DialogHeader>
            <form
              className="flex flex-col gap-4"
              onSubmit={(event) => {
                event.preventDefault();
                if (typed === project.name && !removing) void remove();
              }}
            >
              <div className="flex flex-col gap-2">
                <Label htmlFor="delete-name">
                  Type the project&apos;s name to confirm
                </Label>
                <Input
                  id="delete-name"
                  value={typed}
                  onChange={(event) => setTyped(event.target.value)}
                  autoComplete="off"
                  spellCheck={false}
                  placeholder={project.name}
                />
              </div>
              <DialogFooter>
                <DialogClose
                  render={<Button type="button" variant="outline" />}
                  disabled={removing}
                >
                  Keep the project
                </DialogClose>
                <ActionButton
                  type="submit"
                  variant="destructive"
                  busy={removing}
                  busyLabel="Deleting…"
                  icon={<TrashIcon aria-hidden />}
                  disabled={typed !== project.name}
                >
                  Delete this project
                </ActionButton>
              </DialogFooter>
            </form>
          </DialogContent>
        </Dialog>

        <Dialog open={confirming} onOpenChange={setConfirming}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Pause {project.name}?</DialogTitle>
              <DialogDescription>
                Its services stop, which frees memory on this computer.
                Applications connected to this project stop working until you
                resume it. Data, keys and settings are kept.
              </DialogDescription>
            </DialogHeader>
            <DialogFooter>
              <DialogClose render={<Button variant="outline" />}>
                Keep it running
              </DialogClose>
              <Button
                onClick={() => {
                  setConfirming(false);
                  act("pause");
                }}
              >
                Pause project
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      </>
    );

  // Overview.
  const status = error
    ? { text: "Unverified", tone: "hold" as const }
    : health(project, services);

  function serviceAction(name: string): ServiceAction | null {
    const tool = SERVICE_TOOLS[name];
    if (tool && tools)
      return {
        label: tool.label,
        external: true,
        run: () => openStudio(tool.path),
      };
    if (connection && name === "supavisor")
      return {
        label: "Database connections",
        external: false,
        run: () =>
          router.replace(projectPath(ref) + "&connect=database", {
            scroll: false,
          }),
      };
    if (connection && ["kong", "api-gw"].includes(name))
      return {
        label: "Connection details",
        external: false,
        run: () => setConnecting(true),
      };
    return null;
  }

  return (
    <>
      {stale}
      {completion}
      <ProjectOverview
        key={project.ref}
        project={project}
        status={status}
        panel={panel}
      />
      <div className="mt-8">
        <Services
          report={services}
          state={project.state}
          actionFor={serviceAction}
        />
      </div>

      {project.state === "ready" ? null : (
        <div className="mt-10 grid grid-cols-1 items-start gap-6 xl:grid-cols-2">
          <Steps progress={progress} state={project.state} />
          <Activity project={project} />
        </div>
      )}
    </>
  );
}
