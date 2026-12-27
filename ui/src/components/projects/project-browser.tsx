"use client";

import Link from "next/link";
import { Menu } from "@base-ui/react/menu";
import {
  ArrowDownIcon, ArrowUpIcon, ArrowsDownUpIcon, CaretDownIcon, CheckIcon, CopyIcon,
  DotsThreeVerticalIcon, GearSixIcon, GitBranchIcon, ListIcon, PauseCircleIcon,
  SortAscendingIcon, SortDescendingIcon, SquaresFourIcon,
} from "@phosphor-icons/react";
import { Pill, StatusBadge } from "@/components/bits";
import { PendingIcon } from "@/components/navigation-feedback";
import { ServiceDots, WaitingDots } from "@/components/project/service-dots";
import { useToast } from "@/components/toast";
import { projectPath, type LiveState, type ProjectSummary } from "@/lib/api";
import { parse } from "@/lib/format";
import { BUILDING, LIVE, plain } from "@/lib/vocabulary";

export type Layout = "grid" | "list";
export type Sort = { key: "name" | "created"; ascending: boolean };
type SortProps = { sort: Sort; onSort: (key: Sort["key"]) => void };
type Project = { project: ProjectSummary };

export function StatusFilter({ statuses, selected, change }: {
  statuses: [LiveState, number][]; selected: LiveState[]; change: (next: LiveState[]) => void;
}) {
  return (
    <Menu.Root>
      <Menu.Trigger className="picker-control picker-status" aria-label="Filter by status"
        data-filtered={selected.length > 0}>
        Status {selected.length > 0 && <span>{selected.length}</span>}<CaretDownIcon aria-hidden />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner align="start" sideOffset={5} className="z-50">
          <Menu.Popup className="picker-menu" aria-label="Project status">
            {statuses.map(([state, count]) => (
              <Menu.CheckboxItem key={state} checked={selected.includes(state)} closeOnClick={false}
                onCheckedChange={on => change(on ? [...selected, state] : selected.filter(v => v !== state))}>
                <span className="picker-tick"><Menu.CheckboxItemIndicator><CheckIcon aria-hidden /></Menu.CheckboxItemIndicator></span>
                {LIVE[state].label}<span className="ml-auto text-muted-foreground tabular-nums">{count}</span>
              </Menu.CheckboxItem>
            ))}
            <Menu.Separator />
            <Menu.Item onClick={() => change([])}>All statuses</Menu.Item>
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}

export function SortMenu({ sort, onSort }: SortProps) {
  const Icon = sort.ascending ? SortAscendingIcon : SortDescendingIcon;
  const direction = sort.ascending ? "ascending" : "descending";
  return (
    <Menu.Root>
      <Menu.Trigger className="picker-control picker-sort" title={"Sorted " + direction}>
        <Icon aria-hidden /> <span><span className="picker-sort-prefix">Sorted by </span>{sort.key === "name" ? "name" : "creation date"}</span>
        <span className="sr-only">, {direction}</span>
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner align="start" sideOffset={5} className="z-50">
          <Menu.Popup className="picker-menu" aria-label="Sort projects">
            {(["name", "created"] as const).map(field => (
              <Menu.Item key={field} onClick={() => onSort(field)}>
                Sort by {field === "name" ? "name" : "creation date"}
                {field === sort.key && <span className="ml-auto"><Icon aria-label={direction} /></span>}
              </Menu.Item>
            ))}
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}

export function ViewSwitch({ layout, change }: { layout: Layout; change: (next: Layout) => void }) {
  return (
    <div role="group" aria-label="Project layout" className="picker-views">
      <button type="button" aria-pressed={layout === "grid"} title="Grid view" aria-label="Grid view"
        onClick={() => change("grid")}><SquaresFourIcon aria-hidden /></button>
      <button type="button" aria-pressed={layout === "list"} title="List view" aria-label="List view"
        onClick={() => change("list")}><ListIcon aria-hidden /></button>
    </div>
  );
}

function ProjectActions({ project }: Project) {
  const notify = useToast();
  async function copy() {
    try {
      await navigator.clipboard.writeText(project.ref);
      notify("Project ID copied");
    } catch {
      notify("Copying was blocked. Select the ID in list view or in project settings.", "bad");
    }
  }
  return (
    <Menu.Root>
      <Menu.Trigger className="picker-more" aria-label={"Project " + project.name + " actions"}>
        <DotsThreeVerticalIcon weight="bold" aria-hidden />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner align="end" sideOffset={4} className="z-50">
          <Menu.Popup className="picker-menu" aria-label="Project actions">
            <Menu.Item onClick={copy}><CopyIcon aria-hidden />Copy project ID</Menu.Item>
            <Menu.LinkItem render={<Link href={projectPath(project.ref) + "&view=settings"} />}>
              <GearSixIcon aria-hidden />Settings
            </Menu.LinkItem>
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}

function line(project: ProjectSummary): string {
  if (project.live === "unknown")
    return project.reason?.includes("configuration") ? "Restore project settings" : "Service health unavailable";
  if (project.live === "stopped") return "Open to start services";
  if (project.state === "queued")
    return project.position ? "Queue position " + project.position : "Waiting to start";
  if (project.total && project.state === "ready")
    return project.healthy + " of " + project.total + " services healthy";
  return plain(project.step);
}

function waiting(project: ProjectSummary, checking: boolean) {
  return checking && project.state === "ready" && !project.reason?.includes("configuration");
}

function ProjectStatus({ project, checking }: Project & { checking: boolean }) {
  if (waiting(project, checking))
    return <Pill className="picker-badge" tone="busy" live>Checking</Pill>;
  return <StatusBadge className="picker-badge" state={project.live} />;
}

function Health({ project, compact, checking }: Project & { compact?: boolean; checking: boolean }) {
  if (waiting(project, checking))
    return <span className="picker-health">
      <WaitingDots className="gap-1 [&>span]:size-1.5" />
      <span className={compact ? "sr-only" : undefined}>Checking service health…</span>
    </span>;
  const count = project.checks?.length || project.total;
  const dots = count > 0 && project.live !== "unknown" &&
    (project.state === "ready" || project.state === "provisioning");
  if (project.live === "paused")
    return <span className="picker-paused"><PauseCircleIcon aria-hidden />Project is paused</span>;
  return (
    <span className="picker-health">
      {dots && <ServiceDots services={project.checks} total={project.total} healthy={project.healthy} compact />}
      {compact && dots ? (
        <span className="tabular-nums">{project.healthy} / {count}<span className="sr-only"> services healthy</span></span>
      ) : (
        <span className="line-clamp-2" title={line(project)}>{line(project)}</span>
      )}
    </span>
  );
}

function Place({ project }: Project) {
  return (
    <span className="picker-region" title={project.branch || project.region}>
      {project.branch ? <><GitBranchIcon aria-hidden />{project.branch}</> : project.region}
    </span>
  );
}

const dateFormat = new Intl.DateTimeFormat(undefined, {
  day: "2-digit", month: "short", year: "2-digit", hour: "2-digit", minute: "2-digit",
});

export function ProjectBrowser({ layout, items, running, checking, sort, onSort }: SortProps & {
  layout: Layout; items: ProjectSummary[]; running: boolean; checking: boolean;
}) {
  if (layout === "grid") return (
    <ul className="picker-grid" aria-label="Projects">
      {items.map(project => (
        <li key={project.ref} className="picker-card">
          <Link className="picker-link" href={projectPath(project.ref)} title={project.name}>
            <span className="picker-name">{project.name}<PendingIcon /></span>
            <Place project={project} />
            {project.live !== "paused" && <ProjectStatus project={project} checking={checking} />}
            <Health project={project} checking={checking} />
            {running && BUILDING.includes(project.state) && (
              <span aria-hidden className="pointer-events-none absolute inset-x-0 bottom-0 h-0.5 bg-busy/10">
                <span className="block h-full w-2/5 animate-sweep bg-busy" />
              </span>
            )}
          </Link>
          <ProjectActions project={project} />
        </li>
      ))}
    </ul>
  );
  function column(field: Sort["key"], name: string) {
    const Icon = field !== sort.key ? ArrowsDownUpIcon : sort.ascending ? ArrowUpIcon : ArrowDownIcon;
    return (
      <th scope="col" aria-sort={field !== sort.key ? "none" : sort.ascending ? "ascending" : "descending"}>
        <button type="button" onClick={() => onSort(field)}>{name}<Icon aria-hidden /></button>
      </th>
    );
  }
  return (
    <div className="picker-list">
      <table aria-label="Projects">
        <thead><tr>
          {column("name", "Project")}
          <th scope="col">Status</th><th scope="col">Services</th><th scope="col">Region</th>
          {column("created", "Created")}<th scope="col"><span className="sr-only">Actions</span></th>
        </tr></thead>
        <tbody>
          {items.map(project => {
            const date = parse(project.created);
            return (
              <tr key={project.ref}>
                <td>
                  <Link className="picker-name" href={projectPath(project.ref)} title={project.name}>
                    {project.name}<PendingIcon />
                  </Link>
                  <code translate="no">{project.ref}</code>
                </td>
                <td><ProjectStatus project={project} checking={checking} /></td>
                <td>{project.live === "paused" ? "—" : <Health project={project} checking={checking} compact />}</td>
                <td><Place project={project} /></td>
                <td>{date ? <time dateTime={date.toISOString()}>{dateFormat.format(date)}</time> : "—"}</td>
                <td><ProjectActions project={project} /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
