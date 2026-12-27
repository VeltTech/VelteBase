"use client";

import { type ReactNode, useEffect, useState, useSyncExternalStore } from "react";
import { Popover } from "@base-ui/react/popover";
import { railMode, setRailMode, watchRail, type RailMode } from "@/lib/sidebar";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  BinocularsIcon,
  ListIcon,
  SidebarSimpleIcon,
  CheckIcon,
  XIcon,
  BookOpenTextIcon,
  BroadcastIcon,
  DatabaseIcon,
  DownloadSimpleIcon,
  FolderSimpleIcon,
  GearSixIcon,
  HouseIcon,
  KeyIcon,
  LightbulbIcon,
  ListDashesIcon,
  LightningIcon,
  LockKeyIcon,
  PuzzlePieceIcon,
  ShieldCheckIcon,
  SignOutIcon,
  CubeIcon,
  UsersIcon,
  UsersThreeIcon,
  MagnifyingGlassIcon,
  QuestionIcon,
  TableIcon,
  TerminalWindowIcon,
  type Icon,
} from "@phosphor-icons/react";
import { Finder, ProjectHeader } from "@/components/project/project-header";
import { Spinner, StatusBadge } from "@/components/bits";
import { PendingIcon } from "@/components/navigation-feedback";
import { Mark } from "@/components/mark";
import { InstallApp } from "@/components/install-app";
import { NotificationBell } from "@/components/notifications";
import { ConnectDetails, type ConnectTab } from "@/components/project/connect";
import { STUDIO, STUDIO_TOOLS, useProject } from "@/components/project/project-data";
import { useSession } from "@/components/session";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { projectPath } from "@/lib/api";
import { cn } from "@/lib/utils";
import { ROLES } from "@/lib/vocabulary";

const ITEM =
  "flex h-9 shrink-0 items-center gap-2.5 rounded-md px-2.5 text-left md:w-full text-sm whitespace-nowrap text-muted-foreground outline-none transition-colors duration-150 hover:bg-muted hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 md:h-8";
const CURRENT = "bg-ok/10 font-semibold text-ok hover:bg-ok/15 hover:text-ok";

const SIDEBAR_OPTIONS: [RailMode, string][] = [
  ["wide", "Expanded"],
  ["compact", "Collapsed"],
  ["hover", "Expand on hover"],
];

function SidebarOptions({ mode }: { mode: RailMode }) {
  const [open, setOpen] = useState(false);
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger
        className="rail-size"
        aria-label="Sidebar options"
        title="Sidebar options"
      >
        <SidebarSimpleIcon size={16} aria-hidden />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner side="top" align="start" sideOffset={6} className="z-50">
          <Popover.Popup className="w-52 rounded-xl border bg-popover p-1.5 text-popover-foreground shadow-lg outline-none">
            <Popover.Title className="px-2.5 py-1.5 text-xs font-medium text-muted-foreground">
              Sidebar
            </Popover.Title>
            <div role="group" aria-label="Sidebar behaviour">
              {SIDEBAR_OPTIONS.map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={mode === value}
                  className="flex w-full items-center justify-between gap-2 rounded-md px-2.5 py-2 text-sm hover:bg-muted focus-visible:bg-muted focus-visible:outline-none"
                  onClick={() => {
                    setRailMode(value);
                    setOpen(false);
                  }}
                >
                  {label}
                  {mode === value && <CheckIcon size={16} weight="bold" aria-hidden />}
                </button>
              ))}
            </div>
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}

function clean(pathname: string) {
  return pathname.replace(/\.html$/, "").replace(/\/+$/, "") || "/";
}

function NavText({ children }: { children: ReactNode }) {
  const name = typeof children === "string" ? children : "";
  const shortcut = (
    {
      "Project Overview": "H",
      "Table Editor": "T",
      "SQL Editor": "S",
      Database: "D",
      Storage: "B",
      "API Keys": "K",
    } as Record<string, string>
  )[name];
  return (
    <>
      <span className="nav-label">{children}</span>
      <span className="rail-tip" aria-hidden>
        Go to {children}
        {shortcut && (
          <span>
            <kbd>G</kbd> then <kbd>{shortcut}</kbd>
          </span>
        )}
      </span>
    </>
  );
}

function PageLink({
  href,
  icon: Glyph,
  current,
  rail = false,
  children,
}: {
  href: string;
  icon: Icon;
  current: boolean;
  /** One of a project's menu items, which match the database tools' menu. */
  rail?: boolean;
  children: ReactNode;
}) {
  const { cancelOpening } = useProject();
  return (
    <Link
      href={href}
      onNavigate={cancelOpening}
      aria-current={current ? "page" : undefined}
      className={rail ? "rail-item" : cn(ITEM, "rail-item", current && CURRENT)}
    >
      <PendingIcon>
        <Glyph aria-hidden className={rail ? undefined : "size-4 shrink-0"} />
      </PendingIcon>
      <NavText>{children}</NavText>
    </Link>
  );
}

/** A database tool. It opens in the project's Studio, already signed in. */
function ToolLink({
  icon: Glyph,
  why,
  current = false,
  path,
  children,
}: {
  icon: Icon;
  /** Why the tool cannot be opened right now, if it cannot. */
  why: string;
  /** One of Velte's own pages that belongs to this tool is open. */
  current?: boolean;
  path: string;
  children: ReactNode;
}) {
  const { opening, openStudio } = useProject();
  const busy = opening === path;
  return (
    <button
      type="button"
      aria-busy={busy || undefined}
      aria-current={current ? "page" : undefined}
      aria-disabled={why ? true : undefined}
      title={why || undefined}
      onClick={() => openStudio(path)}
      className="rail-item"
    >
      {busy ? <Spinner /> : <Glyph aria-hidden />}
      <NavText>{children}</NavText>
    </button>
  );
}

function Group({ children }: { children: ReactNode }) {
  return (
    <div className="flex gap-1 md:flex-col md:gap-0.5 md:border-b md:py-2.5 md:last:border-b-0">
      {children}
    </div>
  );
}

const TOOL_NAMES = new Map(STUDIO_TOOLS.map(([label, path]) => [path, label]));
TOOL_NAMES.set(STUDIO.api, "Data API");

function WorkspaceHeader() {
  const { member, signOut } = useSession();
  const [searching, setSearching] = useState(false);

  useEffect(() => {
    function search(event: KeyboardEvent) {
      if (event.defaultPrevented || !(event.metaKey || event.ctrlKey) ||
          event.key.toLowerCase() !== "k" || document.querySelector('[role="dialog"]')) return;
      event.preventDefault();
      setSearching(true);
    }
    document.addEventListener("keydown", search);
    return () => document.removeEventListener("keydown", search);
  }, []);

  return (
    <header className="project-header workspace-header">
      <Link href="/" aria-label="Velte, all projects" className="top-brand">
        <Mark className="size-[22px] text-xs" />
      </Link>
      <span aria-hidden className="crumb-separator">/</span>
      <Link href="/" className="flex min-w-0 items-center gap-2 rounded-md">
        <UsersThreeIcon size={16} aria-hidden className="text-muted-foreground" />
        <span className="truncate">{member.organization}</span>
        <span className="role-tag">{ROLES[member.role].label}</span>
      </Link>
      <div className="header-actions">
        <button type="button" className="project-find" aria-label="Search workspace"
          title="Search workspace (Ctrl K)" onClick={() => setSearching(true)}>
          <MagnifyingGlassIcon aria-hidden size={16} /><span>Search...</span><kbd>Ctrl K</kbd>
        </button>
        <Link href="/guide" aria-label="Help" title="Guide" className="top-round optional">
          <QuestionIcon aria-hidden size={17} />
        </Link>
        <InstallApp className="top-round" />
        <NotificationBell className="top-round" />
        <button type="button" className="top-round" title="Sign out" aria-label="Sign out" onClick={signOut}>
          <SignOutIcon aria-hidden size={16} />
        </button>
        <Link href="/settings#account" className="top-avatar" aria-label="Your account" title={member.email}>
          {member.email.slice(0, 2).toUpperCase()}
        </Link>
      </div>
      <Dialog open={searching} onOpenChange={setSearching}>
        <DialogContent>{searching && <Finder projectsOnly close={() => setSearching(false)} />}</DialogContent>
      </Dialog>
    </header>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const here = clean(usePathname());
  const query = useSearchParams();
  const view = query.get("view") ?? "overview";
  // The database tools hand their Connect button over to this screen, and
  // say in the address which part to open.
  const asked = query.get("connect");
  const wanted = (
    ["keys", "app", "database", "storage", "agent"] as const
  ).find((name) => name === asked) as ConnectTab | undefined;
  const router = useRouter();
  const { member } = useSession();
  const {
    ref,
    valid,
    project,
    connecting,
    setConnecting,
    toolsBlocked: why,
    opening,
  } = useProject();

  const inProject = here === "/project" && valid;
  const [menu, setMenu] = useState(false);
  const mode = useSyncExternalStore(watchRail, railMode, () => "hover" as const);
  const base = projectPath(ref);
  const settings = ["settings", "activity"].includes(view);
  const pool = query.get("pool") === "transaction" ? "transaction" : "session";

  const nav = inProject ? (
    <>
      <Group>
        <PageLink
          rail
          href={base}
          icon={HouseIcon}
          current={view === "overview"}
        >
          Project Overview
        </PageLink>
        <ToolLink
          icon={TableIcon}
          why={why}
          path={STUDIO.tables}
        >
          Table Editor
        </ToolLink>
        <ToolLink
          icon={TerminalWindowIcon}
          why={why}
          path={STUDIO.sql}
        >
          SQL Editor
        </ToolLink>
      </Group>
      <Group>
        <ToolLink
          icon={DatabaseIcon}
          why={why}
          path={STUDIO.database}
        >
          Database
        </ToolLink>
        {why ? (
          // Its settings are Velte's own pages, and can be read while the
          // database tools cannot be opened.
          <PageLink
            rail
            href={base + "&view=auth"}
            icon={LockKeyIcon}
            current={view === "auth"}
          >
            Authentication
          </PageLink>
        ) : (
          <ToolLink
            icon={LockKeyIcon}
            why={why}
            current={view === "auth"}
            path={STUDIO.auth}
          >
            Authentication
          </ToolLink>
        )}
        <ToolLink
          icon={FolderSimpleIcon}
          why={why}
          current={view === "storage"}
          path={STUDIO.storage}
        >
          Storage
        </ToolLink>
        <ToolLink
          icon={LightningIcon}
          why={why}
          path={STUDIO.functions}
        >
          Edge Functions
        </ToolLink>
        <ToolLink
          icon={BroadcastIcon}
          why={why}
          path={STUDIO.realtime}
        >
          Realtime
        </ToolLink>
      </Group>
      <Group>
        <ToolLink
          icon={LightbulbIcon}
          why={why}
          path={STUDIO.advisors}
        >
          Advisors
        </ToolLink>
        <ToolLink
          icon={BinocularsIcon}
          why={why}
          path={STUDIO.observability}
        >
          Observability
        </ToolLink>
        {member.role !== "viewer" && (
          <PageLink
            rail
            href={base + "&view=logs"}
            icon={ListDashesIcon}
            current={view === "logs"}
          >
            Logs
          </PageLink>
        )}
        <ToolLink
          icon={PuzzlePieceIcon}
          why={why}
          path={STUDIO.integrations}
        >
          Integrations
        </ToolLink>
      </Group>
      <Group>
        <PageLink
          rail
          href={base + "&view=backups"}
          icon={ShieldCheckIcon}
          current={view === "backups"}
        >
          Backups &amp; Recovery
        </PageLink>
        {member.role === "owner" && (
          <PageLink
            rail
            href={base + "&view=import"}
            icon={DownloadSimpleIcon}
            current={view === "import"}
          >
            Import data
          </PageLink>
        )}
        {project?.connection && (
          <PageLink
            rail
            href={base + "&view=keys"}
            icon={KeyIcon}
            current={view === "keys" || view === "signing"}
          >
            API Keys
          </PageLink>
        )}
        <PageLink
          rail
          href={base + "&view=settings"}
          icon={GearSixIcon}
          current={settings}
        >
          Project Settings
        </PageLink>
      </Group>
    </>
  ) : (
    <Group>
      <PageLink
        href="/"
        icon={CubeIcon}
        current={here === "/" || here === "/project"}
      >
        Projects
      </PageLink>
      <PageLink href="/settings#people" icon={UsersIcon} current={false}>
        Team
      </PageLink>
      <PageLink
        href="/guide"
        icon={BookOpenTextIcon}
        current={here === "/guide"}
      >
        Guide
      </PageLink>
      <PageLink
        href="/settings"
        icon={GearSixIcon}
        current={here === "/settings"}
      >
        Settings
      </PageLink>
    </Group>
  );

  return (
    <>
      <a
        href="#main"
        className="sr-only rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[70]"
      >
        Skip to content
      </a>
      {opening && (
        <div
          role="status"
          className="tool-progress pointer-events-none fixed top-16 left-1/2 z-[65] flex max-w-[92vw] -translate-x-1/2 items-center gap-2.5 rounded-full border bg-card/90 px-4 py-2.5 text-sm font-medium text-foreground shadow-lg backdrop-blur-xl"
        >
          <Spinner className="text-muted-foreground" />
          <span className="truncate">Opening {TOOL_NAMES.get(opening) ?? "Studio"}…</span>
        </div>
      )}
      {inProject ? <ProjectHeader /> : <WorkspaceHeader />}

      <div
        className={cn(
          "flex min-h-0 flex-1 flex-col md:flex-row",
          (inProject || here === "/") && "project-frame",
        )}
      >
        <nav
          aria-label={inProject ? "Project" : "Workspace"}
          className={cn(
            "relative flex shrink-0 flex-col gap-1 border-b bg-card px-2 py-1.5 md:sticky md:top-12 md:h-[calc(100dvh-3rem)] md:w-52 md:gap-0 md:overflow-y-auto md:border-r md:border-b-0 md:py-0",
            "project-rail",
            !inProject && "workspace-rail",
            mode === "compact" && "rail-compact",
            mode === "hover" && "rail-hover",
          )}
        >
          {inProject && (
            <div className="flex items-center justify-between gap-2 px-1 md:hidden">
              <Button
                size="sm"
                variant="ghost"
                aria-expanded={menu}
                aria-controls="navigation-links"
                onClick={() => setMenu(!menu)}
              >
                {menu ? <XIcon aria-hidden /> : <ListIcon aria-hidden />}{" "}
                Project menu
              </Button>
              {project && <StatusBadge state={project.live} animate={false} />}
            </div>
          )}
          <div
            id="navigation-links"
            onClick={(event) => {
              if ((event.target as HTMLElement).closest("a,button"))
                setMenu(false);
            }}
            className={cn(
              "flex gap-1 md:flex md:flex-col md:gap-0",
              inProject
                ? "flex-col max-md:[&>div]:grid max-md:[&>div]:grid-cols-2 max-md:[&>div]:border-t max-md:[&>div]:py-1 max-md:[&_button]:whitespace-normal max-md:[&_a]:whitespace-normal"
                : "overflow-x-auto",
              inProject && !menu && "hidden",
            )}
          >
            {nav}
          </div>
          <SidebarOptions mode={mode} />
        </nav>
        <main id="main" tabIndex={-1} className="min-w-0 flex-1 outline-none">
          <div
            className={
              here === "/"
                ? "workspace-home"
                : inProject && view === "overview"
                ? "overview-wrap"
                : inProject && view === "logs" && member.role !== "viewer"
                  ? "logs-wrap"
                  : inProject && (view === "auth" || view === "storage")
                    ? "w-full"
                    : inProject && view === "import"
                      ? "w-full px-4 pt-8 pb-20 sm:px-6 lg:px-8 lg:pb-0"
                      : inProject && view === "backups"
                        ? "w-full max-w-[100rem] px-4 pt-8 pb-20 sm:px-6 lg:px-8"
                        : "mx-auto w-full max-w-6xl px-4 pt-8 pb-20 sm:px-6 lg:px-10"
            }
          >
            {children}
          </div>
        </main>
      </div>

      {project?.connection ? (
        <Dialog
          open={connecting || Boolean(wanted)}
          onOpenChange={(open) => {
            setConnecting(open);
            if (!open && wanted) {
              const rest = new URLSearchParams(query.toString());
              rest.delete("connect");
              rest.delete("pool");
              router.replace("/project?" + rest.toString(), { scroll: false });
            }
          }}
        >
          <DialogContent className="connect-modal sm:max-w-3xl">
            <DialogHeader>
              <DialogTitle className="break-words pr-7">
                Connect to {project.name}
              </DialogTitle>
              <DialogDescription className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
                {project.connection?.url.startsWith("https://") ? (
                  <>
                    <span className="local-chip">Public</span>
                    Applications reach the project address from anywhere. The
                    database ports work on the server only.
                  </>
                ) : (
                  <>
                    <span className="local-chip">Local only</span>
                    These addresses work on the computer running Velte.
                  </>
                )}
              </DialogDescription>
            </DialogHeader>
            <ConnectDetails
              key={[ref, wanted ?? "keys", pool].join("-")}
              initialPool={pool}
              connection={project.connection}
              start={wanted}
            />
          </DialogContent>
        </Dialog>
      ) : null}
    </>
  );
}
