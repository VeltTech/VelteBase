"use client";

import { useState } from "react";
import Link from "next/link";
import {
  CaretRightIcon,
  DatabaseIcon,
  MagnifyingGlassIcon,
  PlusIcon,
  StackPlusIcon,
} from "@phosphor-icons/react";
import { Notice, StatusBadge } from "@/components/bits";
import {
  ServiceDots,
  WaitingDots,
  useFill,
} from "@/components/project/service-dots";
import { HostPanel } from "@/components/projects/host-panel";
import { CreateProject } from "@/components/projects/create-project";
import { useSession } from "@/components/session";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { usePoll } from "@/hooks/use-poll";
import {
  api,
  projectPath,
  type LiveState,
  type Overview,
  type ProjectSummary,
} from "@/lib/api";
import { formatDay, parse } from "@/lib/format";
import { cn } from "@/lib/utils";
import { BUILDING, LIVE, plain } from "@/lib/vocabulary";

const ORDER: LiveState[] = [
  "ready",
  "unknown",
  "degraded",
  "stopped",
  "provisioning",
  "queued",
  "failed",
  "pausing",
  "paused",
  "deleting",
];

function summary(projects: ProjectSummary[]): string {
  if (!projects.length) return "";
  const parts = ORDER.map((state) => {
    const count = projects.filter((p) => p.live === state).length;
    return count ? `${count} ${LIVE[state].plural}` : "";
  }).filter(Boolean);
  const total =
    projects.length === 1 ? "1 project" : `${projects.length} projects`;
  return `${total}: ${parts.join(", ")}.`;
}

/**
 * A card's health: the sentence, and under it one dot per service. When the
 * card arrives the dots light one at a time and the count climbs with them,
 * ending on what the project really reports. While a project is starting,
 * the dots follow its services as each one comes up.
 */
function Health({ project }: { project: ProjectSummary }) {
  const checks = project.checks ?? [];
  const count = checks.length || project.total;
  const starting = project.state === "provisioning";
  const dots = count > 0 && (project.state === "ready" || starting);
  const lit = useFill(dots ? count : 0);
  // The dots are drawn healthy ones first, so the count is the lit dots
  // that are healthy.
  const good = checks.length
    ? checks.filter((s) => s.status === "healthy").length
    : project.healthy;
  const counted = Math.min(lit, good);
  const counting =
    dots && project.live !== "unknown" && project.live !== "stopped";
  const text = line(project);
  return (
    <span className="min-w-0 text-[0.8125rem] text-muted-foreground">
      {counting && !starting ? (
        <>
          <span className="sr-only">{text}</span>
          <span aria-hidden className="block tabular-nums">
            {counted} of {count} services healthy
          </span>
        </>
      ) : (
        <span className="line-clamp-2 break-words">{text}</span>
      )}
      {dots ? (
        <span className="mt-2 flex items-center gap-2.5">
          <ServiceDots
            services={project.checks}
            total={project.total}
            healthy={project.healthy}
            lit={lit}
          />
          {starting ? (
            <span className="shrink-0 text-xs tabular-nums">
              {counted} of {count}
            </span>
          ) : null}
        </span>
      ) : null}
    </span>
  );
}

/** What a row says under the status, in plain words. */
function line(project: ProjectSummary): string {
  if (project.live === "unknown")
    return project.reason?.includes("configuration")
      ? "Restore project settings"
      : "Service health unavailable";
  if (project.live === "stopped") return "Open to start services";
  if (project.total && project.state === "ready")
    return `${project.healthy} of ${project.total} services healthy`;
  if (project.state === "paused") return "Data and keys retained";
  if (project.state === "queued")
    return project.position
      ? "Queue position " + project.position
      : "Waiting to start";
  return plain(project.step);
}

export function ProjectsScreen() {
  const { member } = useSession();
  const canCreate = member.role !== "viewer";
  const { data, error, loading, refresh } = usePoll(
    "projects",
    () => api<Overview>("overview"),
    5000,
  );
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<LiveState | "all">("all");
  const [creating, setCreating] = useState(false);

  const [refreshing, setRefreshing] = useState(false);
  const projects = data?.projects ?? [];
  const pending = projects.filter((p) => BUILDING.includes(p.state)).length;
  const present = ORDER.filter((state) =>
    projects.some((p) => p.live === state),
  );
  const active = filter !== "all" && present.includes(filter) ? filter : "all";
  const needle = query.trim().toLowerCase();
  const shown = projects.filter(
    (p) =>
      (active === "all" || p.live === active) &&
      (!needle ||
        p.name.toLowerCase().includes(needle) ||
        p.ref.toLowerCase().includes(needle)),
  );

  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Projects</h1>
          <p className="mt-1.5 text-[0.9375rem] text-muted-foreground">
            {error
              ? "Live status is unavailable."
              : loading
                ? "Loading your projects"
                : projects.length
                  ? summary(projects)
                  : `Private projects in ${member.organization}.`}
          </p>
        </div>
        {canCreate ? (
          <Button onClick={() => setCreating(true)}>
            <PlusIcon aria-hidden weight="bold" />
            New project
          </Button>
        ) : null}
      </div>

      {data && !error ? (
        <HostPanel
          host={data.host}
          queued={pending}
          refreshing={refreshing}
          onCheck={async () => {
            setRefreshing(true);
            try {
              await refresh();
            } finally {
              setRefreshing(false);
            }
          }}
        />
      ) : null}

      {error && data ? (
        <Notice
          tone="hold"
          title="Showing the last list Velte sent"
          className="mt-6"
          action={
            <Button variant="outline" size="sm" onClick={refresh}>
              Try again
            </Button>
          }
        >
          {error.message}
        </Notice>
      ) : null}

      {projects.length ? (
        <div className="mt-7 flex flex-wrap items-center justify-between gap-x-4 gap-y-3">
          <div className="relative w-full sm:w-72">
            <MagnifyingGlassIcon
              aria-hidden
              className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
            />
            <Input
              type="search"
              aria-label="Search projects"
              placeholder="Find a project by name or ID"
              autoComplete="off"
              spellCheck={false}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              className="pl-9"
            />
          </div>
          {present.length > 1 ? (
            <div
              role="group"
              aria-label="Filter by status"
              className="flex flex-wrap gap-1.5"
            >
              {(["all", ...present] as const).map((state) => {
                const count =
                  state === "all"
                    ? projects.length
                    : projects.filter((p) => p.live === state).length;
                return (
                  <button
                    key={state}
                    type="button"
                    aria-pressed={active === state}
                    onClick={() => setFilter(state)}
                    className={cn(
                      "inline-flex h-9 items-center gap-1.5 rounded-full border px-3.5 text-sm font-medium transition-[background-color,border-color,color,scale] duration-150 ease-out outline-none focus-visible:ring-3 focus-visible:ring-ring/50 active:scale-[0.97] md:h-8",
                      active === state
                        ? "border-foreground bg-foreground text-background"
                        : "bg-card text-muted-foreground hover:bg-muted hover:text-foreground",
                    )}
                  >
                    {state === "all" ? "All" : LIVE[state].label}
                    <span className="tabular-nums opacity-70">{count}</span>
                  </button>
                );
              })}
            </div>
          ) : null}
        </div>
      ) : null}

      <div className="mt-5">
        {loading ? (
          <div
            aria-hidden
            className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3"
          >
            {[0, 1, 2].map((card) => (
              <div
                key={card}
                className="flex min-h-48 flex-col overflow-hidden rounded-xl border bg-card"
              >
                <div className="flex items-center justify-between px-5 pt-5">
                  <Skeleton className="size-9 rounded-lg" />
                  <Skeleton className="h-6 w-20 rounded-full" />
                </div>
                <div className="mt-3 flex-1 px-5 pb-4">
                  <Skeleton className="h-5 w-32" />
                  <Skeleton className="mt-2 h-3 w-40" />
                  <Skeleton className="mt-3 h-3 w-36" />
                </div>
                <div className="border-t bg-muted/35 px-5 py-3">
                  <Skeleton className="h-3.5 w-40" />
                  <WaitingDots className="mt-2.5" />
                </div>
              </div>
            ))}
          </div>
        ) : error && !data ? (
          <Notice
            title="The project list did not load"
            action={
              <Button variant="outline" size="sm" onClick={refresh}>
                Try again
              </Button>
            }
          >
            {error.message}
          </Notice>
        ) : !projects.length ? (
          <div className="flex flex-col items-center rounded-lg border border-dashed bg-card/60 px-6 py-14 text-center">
            <span className="flex size-12 items-center justify-center rounded-lg bg-accent text-accent-foreground">
              <StackPlusIcon aria-hidden className="size-6" />
            </span>
            <h2 className="mt-5 text-lg font-semibold">No projects yet</h2>
            <p className="mt-2 max-w-md text-[0.9375rem] text-muted-foreground">
              {canCreate
                ? "A project is one complete backend. Create the first one and Velte will build it while you watch each step."
                : "You will see a project here once a workspace owner grants you access to it."}
            </p>
            <div className="mt-6 flex flex-wrap justify-center gap-2">
              {canCreate ? (
                <Button onClick={() => setCreating(true)}>
                  <PlusIcon aria-hidden weight="bold" />
                  New project
                </Button>
              ) : null}
              <Link
                href="/guide"
                className={buttonVariants({ variant: "outline" })}
              >
                Read the guide
              </Link>
            </div>
          </div>
        ) : !shown.length ? (
          <div className="rounded-lg border border-dashed bg-card/60 px-6 py-12 text-center">
            <h2 className="text-base font-semibold">
              No projects match that search
            </h2>
            <p className="mt-1.5 text-sm text-muted-foreground">
              Search looks at project names and references.
            </p>
            <Button
              variant="outline"
              className="mt-5"
              onClick={() => {
                setQuery("");
                setFilter("all");
              }}
            >
              Clear search and filter
            </Button>
          </div>
        ) : (
          <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {shown.map((project) => {
              const created = parse(project.created);
              return (
                <li key={project.ref} className="relative">
                  <Link
                    href={projectPath(project.ref)}
                    className="group flex h-full min-h-48 flex-col overflow-hidden rounded-xl border bg-card shadow-xs outline-none transition-all duration-150 hover:border-ok/60 hover:shadow-md focus-visible:ring-2 focus-visible:ring-ring/60"
                  >
                    <span className="flex items-center justify-between gap-2 px-5 pt-5">
                      <span className="grid size-9 place-items-center rounded-lg border bg-muted text-foreground">
                        <DatabaseIcon className="size-5" aria-hidden />
                      </span>
                      <StatusBadge state={error ? "unknown" : project.live} />
                    </span>
                    <span className="mt-3 block min-w-0 flex-1 px-5 pb-4">
                      <span className="block break-words text-base font-semibold tracking-tight">
                        {project.name}
                      </span>
                      <span
                        translate="no"
                        className="mt-0.5 block truncate font-mono text-xs text-muted-foreground"
                      >
                        {project.ref}
                      </span>
                      <span className="mt-2 block text-xs text-muted-foreground">
                        {created ? "Created " + formatDay(created) : ""}
                      </span>
                    </span>
                    <span className="flex items-center justify-between gap-3 border-t bg-muted/35 px-5 py-3">
                      {error ? (
                        <span className="min-w-0 text-[0.8125rem] text-muted-foreground">
                          Refresh to check status
                        </span>
                      ) : (
                        <Health project={project} />
                      )}
                      <CaretRightIcon
                        aria-hidden
                        className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5"
                      />
                    </span>
                  </Link>
                  {BUILDING.includes(project.state) &&
                  data?.host.worker &&
                  data.host.docker ? (
                    <span
                      aria-hidden
                      className="pointer-events-none absolute inset-x-px bottom-px h-0.5 overflow-hidden rounded-b-lg bg-busy/15"
                    >
                      <span className="block h-full w-2/5 animate-sweep rounded-full bg-busy" />
                    </span>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {canCreate ? (
        <CreateProject
          open={creating}
          onOpenChange={setCreating}
          host={data?.host}
        />
      ) : null}
    </>
  );
}
