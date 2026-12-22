"use client";

import { createContext, use, useEffect, useState, type ReactNode } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { useSession } from "@/components/session";
import { useToast } from "@/components/toast";
import { usePoll } from "@/hooks/use-poll";
import {
  api,
  ApiError,
  type Project,
  type ServiceReport,
  type StudioAccess,
} from "@/lib/api";
import { BUILDING } from "@/lib/vocabulary";

interface ProjectData {
  /** The reference in the address, or "" when no project is open. */
  ref: string;
  valid: boolean;
  project: Project | null;
  services: ServiceReport | null;
  error: ApiError | null;
  refresh: () => Promise<void>;
  /** Whether the Connect dialog is open. Any part of the page can open it. */
  connecting: boolean;
  setConnecting: (open: boolean) => void;
  /** Why the database tools cannot be opened right now, or "" when they can. */
  toolsBlocked: string;
  /** Open a Studio page (see STUDIO), already signed in. */
  openStudio: (path: string) => Promise<void>;
}

const ProjectContext = createContext<ProjectData>({
  ref: "",
  valid: false,
  project: null,
  services: null,
  error: null,
  refresh: async () => {},
  connecting: false,
  setConnecting: () => {},
  toolsBlocked: "",
  openStudio: async () => {},
});

export const useProject = () => use(ProjectContext);

/**
 * Loads the open project once, for both the navigation and the page. It
 * checks often while something is in progress and gently otherwise.
 */
export function ProjectDataProvider({ children }: { children: ReactNode }) {
  const onProject = /^\/project(\.html)?\/?$/.test(usePathname());
  const asked = useSearchParams().get("ref");
  const ref = (onProject && asked) || "";
  const valid = /^[0-9a-f]{1,24}$/.test(ref);

  const project = usePoll(
    valid ? "project:" + ref : null,
    () => api<Project>("projects/" + ref),
    (data) => (!data || BUILDING.includes(data.state) ? 2000 : 5000),
  );
  const services = project.error
    ? {
        available: false,
        services: [],
        reason: project.error.message,
      }
    : (project.data?.services ?? null);
  const [connecting, setConnecting] = useState(false);
  const { member } = useSession();
  const notify = useToast();

  const toolsBlocked = !valid
    ? "Open a project first"
    : member.role !== "owner"
      ? "Database tools are open to workspace owners"
      : project.error || project.data?.live !== "ready"
        ? "Check the project overview before opening database tools"
        : "";

  async function openStudio(path: string) {
    if (toolsBlocked) {
      notify(toolsBlocked + ".", "bad");
      return;
    }
    // Request credentials only in response to a user gesture, after the
    // server has rechecked permissions, state and live service availability.
    let granted: StudioAccess;
    try {
      granted = await api<StudioAccess>(`projects/${ref}/studio`, { post: {} });
    } catch (caught) {
      notify(
        caught instanceof ApiError
          ? caught.message
          : "Studio did not open. Try again.",
        "bad",
      );
      return;
    }
    if (granted.open) {
      // Through the domain, Studio is at the project's own address, behind
      // this console's sign-in. The ticket works once, within a minute.
      const entry = new URL(granted.open);
      entry.searchParams.set("to", path);
      window.location.assign(entry.toString());
      return;
    }
    if (granted.entry) {
      // The project's gateway takes the sign-in and passes the browser on to
      // Studio at a clean address, so Studio can open right here. Studio's
      // All projects link and the browser's Back button return to Velte, so
      // the gateway is told where this console is.
      const entry = new URL(granted.entry, granted.url);
      entry.searchParams.set("to", path);
      entry.searchParams.set("home", window.location.origin);
      entry.username = granted.username ?? "";
      entry.password = granted.password ?? "";
      window.location.assign(entry.toString());
      return;
    }
    // A project whose gateway has not been updated yet has no such route.
    // There the sign-in can only be handed over by steering a second tab.
    // An empty address returns this project's Studio tab if it is already
    // open, and opens a blank one otherwise.
    const tab = window.open("", "velte-studio-" + ref);
    if (!tab) {
      notify(
        "The browser blocked the Studio tab. Allow pop-ups for this page and try again.",
        "bad",
      );
      return;
    }
    const target = new URL(path, granted.url).toString();
    tab.focus();
    if (!isBlank(tab)) {
      // Studio is already showing there, so the browser is signed in.
      tab.location.replace(target);
      return;
    }
    // Sign the browser in with one small request that carries the sign-in in
    // its address, then load Studio from a clean address. Studio must never
    // run on an address that holds a sign-in: the browser refuses every
    // request such a page makes, and Studio then reports "no access".
    const key = new URL(STUDIO_SIGN_IN, granted.url);
    key.username = granted.username ?? "";
    key.password = granted.password ?? "";
    tab.location.replace(key.toString());
    const started = Date.now();
    const timer = window.setInterval(() => {
      if (tab.closed) {
        window.clearInterval(timer);
      } else if (!isBlank(tab) || Date.now() - started > 6000) {
        // The first response has arrived, so the sign-in was accepted.
        window.clearInterval(timer);
        tab.location.replace(target);
      }
    }, 40);
  }
  const name = project.data?.name;
  useEffect(() => {
    if (name) document.title = name + " · Velte console";
  }, [name]);

  const refreshProject = project.refresh;
  const value: ProjectData = {
    ref,
    valid,
    project:
      project.data && project.error
        ? {
            ...project.data,
            live: "unknown",
            connection: undefined,
            reason: project.error.message,
          }
        : project.data,
    services,
    error: project.error,
    refresh: refreshProject,
    connecting,
    setConnecting,
    toolsBlocked,
    openStudio,
  };
  return <ProjectContext value={value}>{children}</ProjectContext>;
}

/** A small Studio file, requested once to sign the browser in. */
const STUDIO_SIGN_IN = "/img/supabase-logo.svg";

/**
 * True while a tab this page opened still shows its first, empty document.
 * Once another site's page has loaded there, the browser no longer lets this
 * page read the tab's address, which is how the change is noticed.
 */
function isBlank(tab: Window) {
  try {
    return tab.location.href === "about:blank";
  } catch {
    return false;
  }
}

/** Where each database tool lives inside a project's Studio. */
export const STUDIO = {
  tables: "/project/default/editor",
  sql: "/project/default/sql/new",
  database: "/project/default/database/tables",
  auth: "/project/default/auth/users",
  storage: "/project/default/storage/files",
  functions: "/project/default/functions",
  realtime: "/project/default/realtime/inspector",
  api: "/project/default/integrations/data_api/overview",
  advisors: "/project/default/advisors/security",
  observability: "/project/default/observability/query-performance",
  integrations: "/project/default/integrations",
} as const;

/**
 * Open one of the project's database tools, already signed in. Studio has
 * its own generated sign-in; the console hands it over so nobody is asked
 * for a second password. Studio opens in this tab and links back to Velte.
 */
export function useOpenStudio() {
  return useProject().openStudio;
}
