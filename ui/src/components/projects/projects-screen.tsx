"use client";

import { useState } from "react";
import Link from "next/link";
import {
  MagnifyingGlassIcon,
  PlusIcon,
  StackPlusIcon,
} from "@phosphor-icons/react";
import { Notice } from "@/components/bits";
import { WaitingDots } from "@/components/project/service-dots";
import { HostPanel, HostWarning } from "@/components/projects/host-panel";
import { CreateProject } from "@/components/projects/create-project";
import { useSession } from "@/components/session";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { usePoll } from "@/hooks/use-poll";
import {
  api,
  type LiveState,
  type Overview,
  type ProjectSummary,
} from "@/lib/api";
import {
  ProjectBrowser, SortMenu, StatusFilter, ViewSwitch, type Layout, type Sort,
} from "./project-browser";
import { BUILDING, LIVE } from "@/lib/vocabulary";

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

const names = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
const layoutKey = "velte-project-layout";

function savedLayout(): Layout {
  try {
    return window.localStorage.getItem(layoutKey) === "list" ? "list" : "grid";
  } catch {
    return "grid";
  }
}

function LoadingProjects() {
  return (
    <div role="status">
      <span className="sr-only">Loading your projects</span>
      <Skeleton className="mb-4 h-7 w-full" />
      <div aria-hidden className="picker-grid">
        {[0, 1, 2].map(card => (
          <div key={card} className="picker-card flex flex-col gap-2 p-5">
            <Skeleton className="h-4 w-3/5" />
            <Skeleton className="h-3 w-2/5" />
            <WaitingDots className="mt-auto" />
          </div>
        ))}
      </div>
    </div>
  );
}

export function ProjectsScreen() {
  const { member } = useSession();
  const canCreate = member.role !== "viewer";
  const { data, error, loading, refresh } = usePoll(
    "projects",
    () => api<Overview>("overview"),
    (data) => (data?.host.dockerStatus === "checking" ? 1500 : 5000),
  );
  const [query, setQuery] = useState("");
  const [filters, setFilters] = useState<LiveState[]>([]);
  const [layout, setLayout] = useState<Layout>(savedLayout);
  const [sort, setSort] = useState<Sort>({ key: "name", ascending: true });
  const [creating, setCreating] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const projects = data?.projects ?? [];
  const pending = projects.filter(p => BUILDING.includes(p.state)).length;
  const checking = !error && data?.host.dockerStatus === "checking";
  const statuses: [LiveState, number][] = ORDER.map((state): [LiveState, number] =>
    [state, projects.filter(p => p.live === state).length],
  ).filter(([state, count]) => count > 0 || filters.includes(state));
  const needle = query.trim().toLowerCase();
  // Keep the last matching list on a transient fetch error. Suppress its
  // stale service counts and badges until a successful refresh.
  const shown = projects.filter(p =>
    (!filters.length || filters.includes(p.live)) &&
    (!needle || p.name.toLowerCase().includes(needle) || p.ref.toLowerCase().includes(needle)),
  ).sort((left, right) => {
    const compared = sort.key === "name" ? names.compare(left.name, right.name)
      : Date.parse(left.created) - Date.parse(right.created);
    return (sort.ascending ? 1 : -1) * (compared || left.ref.localeCompare(right.ref));
  });

  const visible = error ? shown.map(p => ({ ...p, live: "unknown" as const })) : shown;

  function onSort(key: Sort["key"]) {
    setSort(previous => ({ key, ascending: previous.key === key ? !previous.ascending : key === "name" }));
  }

  function changeLayout(value: Layout) {
    setLayout(value);
    try {
      window.localStorage.setItem(layoutKey, value);
    } catch {
      // Keep the view usable when browser storage is disabled.
    }
  }

  async function check() {
    setRefreshing(true);
    try {
      await refresh();
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <>
      <h1>Projects</h1>
      <div className="picker-layout">
        <div className="picker-content">
          {error && data && (
            <Notice tone="hold" title="Showing the last list Velte sent"
              action={<Button variant="outline" size="sm" onClick={check}>Try again</Button>}>
              {error.message}
            </Notice>
          )}
          {data && !error && <HostWarning host={data.host} queued={pending} />}
          {projects.length > 0 && (
            <div className="picker-toolbar">
              <div className="picker-search">
                <MagnifyingGlassIcon aria-hidden />
                <Input type="search" aria-label="Search projects" placeholder="Search for a project"
                  autoComplete="off" spellCheck={false} value={query}
                  onChange={event => setQuery(event.target.value)} />
              </div>
              <StatusFilter statuses={statuses} selected={filters} change={setFilters} />
              <SortMenu sort={sort} onSort={onSort} />
              <ViewSwitch layout={layout} change={changeLayout} />
              {canCreate && <Button className="picker-new" size="sm" onClick={() => setCreating(true)}>
                <PlusIcon aria-hidden />New project
              </Button>}
              <span role="status" className="sr-only">{shown.length} of {projects.length} projects shown</span>
            </div>
          )}
          {loading ? (
            <LoadingProjects />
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
                Try a different name, project ID or status.
              </p>
              <Button
                variant="outline"
                className="mt-5"
                onClick={() => {
                  setQuery("");
                  setFilters([]);
                }}
              >
                Clear search and filter
              </Button>
            </div>
          ) : (
            <ProjectBrowser layout={layout} items={visible} checking={checking} sort={sort} onSort={onSort}
              running={Boolean(!error && data?.host.worker && data?.host.docker)} />
          )}
        </div>
        {data && !error && <HostPanel host={data.host} queued={pending}
          ready={projects.filter(p => p.live === "ready").length} total={projects.length}
          summary={checking && projects.length ? "Checking project health…" : summary(projects)} refreshing={refreshing} onCheck={check} />}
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
