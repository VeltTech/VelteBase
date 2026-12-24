"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Popover } from "@base-ui/react/popover";
import {
  CaretUpDownIcon,
  CheckIcon,
  CubeIcon,
  SquaresFourIcon,
} from "@phosphor-icons/react";
import { usePoll } from "@/hooks/use-poll";
import { api, projectPath, type ProjectSummary } from "@/lib/api";
import { STATES } from "@/lib/vocabulary";
import { cn } from "@/lib/utils";

/**
 * The workspace's projects, under the project's name in the top bar: a
 * small menu anchored to the name, like the branch chooser beside it.
 * Branches are left to that chooser, so each project is listed once.
 */
export function ProjectMenu({
  projectRef,
  name,
  parent,
}: {
  projectRef: string;
  name: string | null | undefined;
  /** Set when this project is a branch: production is the one shown. */
  parent: string | null | undefined;
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  // A branch needs its production name even when the menu is shut.
  const listed = usePoll(
    open || parent ? "search-projects" : null,
    () => api<ProjectSummary[]>("projects"),
    30000,
  );
  const all = listed.data ?? [];
  const refs = new Set(all.map((p) => p.ref));
  // A branch whose production is gone stands alone, so it is listed.
  const projects = all.filter((p) => !p.parent || !refs.has(p.parent));
  const current = parent && refs.has(parent) ? parent : projectRef;
  const shown = all.find((p) => p.ref === current)?.name ?? name ?? "Project";
  const needle = query.trim().toLowerCase();
  const found = projects.filter((p) =>
    (p.name + " " + p.ref).toLowerCase().includes(needle),
  );

  function choose(to: ProjectSummary) {
    setOpen(false);
    if (to.ref !== projectRef) router.push(projectPath(to.ref));
  }

  return (
    <Popover.Root
      open={open}
      onOpenChange={(value) => {
        setOpen(value);
        if (value) {
          setQuery("");
          if (parent) void listed.refresh();
        }
      }}
    >
      <Popover.Trigger
        className="crumb project-choice"
        aria-label={`Project: ${shown}. Switch project`}
        title="Switch project"
      >
        <CubeIcon size={16} className="project-cube" aria-hidden />
        <span>{shown}</span>
        <CaretUpDownIcon aria-hidden size={13} />
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner
          side="bottom"
          align="start"
          sideOffset={6}
          collisionPadding={8}
          className="isolate z-50"
        >
          <Popover.Popup className="flex w-[min(20rem,calc(100vw-1rem))] origin-(--transform-origin) flex-col overflow-hidden rounded-xl border bg-popover text-popover-foreground shadow-[0_18px_50px_-12px_rgb(6_16_15/0.35)] outline-none transition-[transform,opacity] duration-150 ease-out data-[ending-style]:scale-[0.97] data-[ending-style]:opacity-0 data-[starting-style]:scale-[0.97] data-[starting-style]:opacity-0 motion-reduce:transition-none">
            <Popover.Title className="sr-only">Projects</Popover.Title>
            <input
              aria-label="Find a project"
              autoFocus
              placeholder="Find a project…"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && found[0]) {
                  event.preventDefault();
                  choose(found[0]);
                }
              }}
              className="h-10 border-b bg-transparent px-3.5 text-sm outline-none placeholder:text-muted-foreground"
            />
            <ul
              aria-label="Projects"
              className="max-h-[min(18rem,50dvh)] overflow-y-auto p-1.5"
            >
              {listed.error && !listed.data ? (
                <li className="px-2.5 py-2 text-sm text-bad">
                  {listed.error.message}
                </li>
              ) : !listed.data ? (
                <li className="px-2.5 py-2 text-sm text-muted-foreground">
                  Loading projects…
                </li>
              ) : !found.length ? (
                <li className="px-2.5 py-2 text-sm text-muted-foreground">
                  No project is called that.
                </li>
              ) : null}
              {found.map((p) => {
                const here = p.ref === current;
                return (
                  <li key={p.ref}>
                    <button
                      type="button"
                      aria-current={here ? "page" : undefined}
                      onClick={() => choose(p)}
                      className={cn(
                        "flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm outline-none transition-colors duration-100 hover:bg-muted focus-visible:bg-muted active:scale-[0.99]",
                        here && "font-medium",
                      )}
                    >
                      <CubeIcon
                        aria-hidden
                        className="size-4 shrink-0 text-muted-foreground"
                      />
                      <span className="min-w-0 flex-1 truncate">{p.name}</span>
                      {p.state !== "ready" ? (
                        <span className="text-xs text-muted-foreground">
                          {STATES[p.state]?.label ?? p.state}
                        </span>
                      ) : null}
                      <CheckIcon
                        aria-hidden
                        className={cn(
                          "size-4 shrink-0",
                          here ? "text-foreground" : "invisible",
                        )}
                      />
                    </button>
                  </li>
                );
              })}
            </ul>
            <div className="border-t p-1.5">
              <Link
                href="/"
                onClick={() => setOpen(false)}
                className="flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm outline-none hover:bg-muted focus-visible:bg-muted"
              >
                <SquaresFourIcon aria-hidden className="size-4" />
                All projects
              </Link>
            </div>
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
