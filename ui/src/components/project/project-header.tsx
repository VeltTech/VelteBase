"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  LightbulbIcon,
  MagnifyingGlassIcon,
  PlugsConnectedIcon,
  QuestionIcon,
  TerminalWindowIcon,
  UsersThreeIcon,
} from "@phosphor-icons/react";
import { Mark } from "@/components/mark";
import { InstallApp } from "@/components/install-app";
import { NotificationBell } from "@/components/notifications";
import { useSession } from "@/components/session";
import { useProject, STUDIO } from "@/components/project/project-data";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { AUTH_PAGES } from "@/components/project/auth-settings";
import { BranchMenu } from "@/components/project/branch-menu";
import { ProjectMenu } from "@/components/project/project-menu";
import { usePoll } from "@/hooks/use-poll";
import { api, projectPath, type ProjectSummary } from "@/lib/api";

const tools = [
  ["Table Editor", STUDIO.tables],
  ["SQL Editor", STUDIO.sql],
  ["Database", STUDIO.database],
  ["Authentication", STUDIO.auth],
  ["Storage", STUDIO.storage],
  ["Edge Functions", STUDIO.functions],
  ["Realtime", STUDIO.realtime],
  ["Advisors", STUDIO.advisors],
  ["Observability", STUDIO.observability],
  ["Integrations", STUDIO.integrations],
];

function Finder({
  projectsOnly,
  close,
}: {
  projectsOnly: boolean;
  close: () => void;
}) {
  const { ref, project, toolsBlocked, openStudio } = useProject();
  const { member } = useSession();
  const router = useRouter();
  const [query, setQuery] = useState("");
  const projects = usePoll(
    "search-projects",
    () => api<ProjectSummary[]>("projects"),
    30000,
  );
  const needle = query.toLowerCase().trim();
  const pages = [
    ["Project Overview", projectPath(ref)],
    ["Services", projectPath(ref) + "#services"],
    ...(member.role !== "viewer"
      ? [["Logs", projectPath(ref) + "&view=logs"]]
      : []),
    ["Project Settings", projectPath(ref) + "&view=settings"],
    ...AUTH_PAGES.map(([page, title]) => [
      "Authentication · " + title,
      projectPath(ref) + "&view=auth&page=" + page,
    ]),
    ...(member.role === "owner"
      ? [["Import data from Supabase", projectPath(ref) + "&view=import"]]
      : []),
    ...(project?.connection
      ? [
          ["API Keys", projectPath(ref) + "&view=keys"],
          ["JWT Keys", projectPath(ref) + "&view=signing"],
          [
            "Database connection · Session pooler",
            projectPath(ref) + "&connect=database&pool=session",
          ],
          [
            "Database connection · Transaction pooler",
            projectPath(ref) + "&connect=database&pool=transaction",
          ],
          ["Sample app", "/demo?ref=" + encodeURIComponent(ref)],
        ]
      : []),
    ["Branches", projectPath(project?.parent ?? ref) + "&view=branches"],
    ["Activity", projectPath(ref) + "&view=activity"],
    ["All projects", "/"],
    ["Guide", "/guide"],
    ["Workspace settings", "/settings"],
  ];
  const sections = [
    {
      name: "Projects",
      rows: (projects.data ?? [])
        .filter((p) => (p.name + " " + p.ref).toLowerCase().includes(needle))
        .map((p) => ({
          label: p.name,
          hint: p.ref.slice(0, 8),
          run: () => router.push(projectPath(p.ref)),
        })),
    },
    {
      name: "Pages",
      rows: projectsOnly
        ? []
        : pages
            .filter(([name]) => name.toLowerCase().includes(needle))
            .map(([label, path]) => ({
              label,
              hint: "",
              run: () => router.push(path),
            })),
    },
    {
      name: "Tools",
      rows:
        projectsOnly || toolsBlocked
          ? []
          : tools
              .filter(([name]) => name.toLowerCase().includes(needle))
              .map(([label, path]) => ({
                label,
                hint: "",
                run: () => void openStudio(path),
              })),
    },
  ];
  const first = sections.flatMap((s) => s.rows)[0];
  function select(run: () => void) {
    close();
    run();
  }
  return (
    <>
      <DialogHeader>
        <DialogTitle>
          {projectsOnly ? "Switch project" : "Search workspace"}
        </DialogTitle>
        <DialogDescription className="sr-only">
          Find a project or open a tool by name.
        </DialogDescription>
      </DialogHeader>
      <Input
        aria-label="Search workspace"
        autoFocus
        placeholder={
          projectsOnly ? "Find a project" : "Search projects and tools"
        }
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && first) {
            e.preventDefault();
            select(first.run);
          }
        }}
      />
      <div className="max-h-[52vh] overflow-y-auto">
        {projects.error && (
          <p className="text-sm text-bad">{projects.error.message}</p>
        )}
        {!first && (
          <p className="p-3 text-sm text-muted-foreground">
            {projects.loading ? "Loading projects…" : "No matches"}
          </p>
        )}
        {sections.map((s) =>
          s.rows.length ? (
            <section key={s.name} className="mb-3">
              <h3 className="px-2 py-1 text-xs font-medium text-muted-foreground">
                {s.name}
              </h3>
              {s.rows.map((row) => (
                <button
                  className="flex w-full items-center justify-between gap-4 rounded-md p-2 text-left text-sm hover:bg-muted focus:bg-muted"
                  key={row.label + row.hint}
                  onClick={() => select(row.run)}
                >
                  <span className="min-w-0 truncate">{row.label}</span>
                  <span className="font-mono text-xs text-muted-foreground">
                    {row.hint}
                  </span>
                </button>
              ))}
            </section>
          ) : null,
        )}
      </div>
    </>
  );
}

export function ProjectHeader() {
  const { member } = useSession();
  const { project, ref, toolsBlocked, setConnecting, openStudio } =
    useProject();
  const [picker, setPicker] = useState<"search" | null>(null);
  const router = useRouter();
  useEffect(() => {
    let lastG = 0;
    function keys(e: KeyboardEvent) {
      if (e.defaultPrevented || document.querySelector('[role="dialog"]'))
        return;
      const key = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && key === "k") {
        e.preventDefault();
        setPicker("search");
        return;
      }
      if (
        e.ctrlKey ||
        e.metaKey ||
        e.altKey ||
        (e.target as HTMLElement)?.closest?.(
          "input,textarea,select,[contenteditable=true]",
        )
      )
        return;
      if (key === "g") {
        lastG = Date.now();
        return;
      }
      if (Date.now() - lastG > 1400) return;
      lastG = 0;
      if (key === "h") router.push(projectPath(ref));
      if (key === "p") router.push("/");
      if (key === "k" && project?.connection)
        router.push(projectPath(ref) + "&view=keys");
      if (!toolsBlocked) {
        const path = (
          {
            b: STUDIO.storage,
            t: STUDIO.tables,
            s: STUDIO.sql,
            d: STUDIO.database,
          } as Record<string, string>
        )[key];
        if (path) void openStudio(path);
      }
    }
    document.addEventListener("keydown", keys);
    return () => document.removeEventListener("keydown", keys);
  }, [ref, router, toolsBlocked, openStudio, project?.connection]);

  return (
    <header className="project-header">
      <Link
        href="/"
        className="top-brand"
        title="All projects"
        aria-label="All projects"
      >
        <Mark className="size-[22px] text-xs" />
        <span className="brand-label">
          <UsersThreeIcon aria-hidden size={16} />
          {member.organization}
        </span>
      </Link>
      <span aria-hidden className="crumb-separator">
        /
      </span>
      <ProjectMenu
        projectRef={ref}
        name={project?.name}
        parent={project?.parent}
      />
      <span aria-hidden className="crumb-separator">
        /
      </span>
      <BranchMenu
        projectRef={ref}
        name={project?.name}
        branch={project?.branch}
      />
      <span className="environment-path">
        <span className="crumb-separator" aria-hidden>
          /
        </span>
        {project?.connection?.url.startsWith("https://") ? (
          <span
            className="env-tag"
            title="Applications reach this project at its public address"
          >
            Public
          </span>
        ) : (
          <span className="env-tag" title="This project runs on this computer">
            Local
          </span>
        )}
      </span>
      {project?.connection && (
        <button className="header-connect" onClick={() => setConnecting(true)}>
          <PlugsConnectedIcon aria-hidden size={14} />
          Connect
        </button>
      )}
      <div className="header-actions">
        <button
          className="project-find"
          aria-label="Search projects and tools"
          title="Search projects and tools (Ctrl K)"
          onClick={() => setPicker("search")}
        >
          <MagnifyingGlassIcon aria-hidden size={16} />
          <span>Search...</span>
          <kbd>Ctrl K</kbd>
        </button>
        <Link
          href="/guide"
          aria-label="Guide"
          title="Guide"
          className="top-round optional"
        >
          <QuestionIcon aria-hidden size={17} />
        </Link>
        {!toolsBlocked && (
          <>
            <button
              aria-label="Open advisors"
              title="Advisors"
              className="top-round optional"
              onClick={() => openStudio(STUDIO.advisors)}
            >
              <LightbulbIcon aria-hidden size={17} />
            </button>
            <button
              aria-label="Open SQL Editor"
              title="SQL Editor"
              className="top-round optional"
              onClick={() => openStudio(STUDIO.sql)}
            >
              <TerminalWindowIcon aria-hidden size={17} />
            </button>
          </>
        )}
        <InstallApp className="top-round" />
        <NotificationBell className="top-round" />
        <Link
          className="top-avatar"
          aria-label="Your account and sign out"
          title={member.email + ". Account and sign out."}
          href="/settings"
        >
          <span aria-hidden>{member.email.slice(0, 2).toUpperCase()}</span>
        </Link>
      </div>
      <Dialog
        open={picker !== null}
        onOpenChange={(value) => {
          if (!value) setPicker(null);
        }}
      >
        <DialogContent>
          {picker && (
            <Finder projectsOnly={false} close={() => setPicker(null)} />
          )}
        </DialogContent>
      </Dialog>
    </header>
  );
}
