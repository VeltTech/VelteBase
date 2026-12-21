"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Popover } from "@base-ui/react/popover";
import {
  CaretUpDownIcon,
  CheckIcon,
  GitBranchIcon,
  GearSixIcon,
  PlusIcon,
} from "@phosphor-icons/react";
import { usePoll } from "@/hooks/use-poll";
import { api, projectPath } from "@/lib/api";
import { branchesPath, type Branch, type Branches } from "@/lib/branches";
import { cn } from "@/lib/utils";

function Tag({ branch }: { branch: Branch }) {
  return branch.production ? (
    <span className="env-tag">Production</span>
  ) : (
    <span className="branch-tag">Branch</span>
  );
}

/**
 * Production and its branches, beside the project's name in the top bar.
 * Each branch is a project of its own: choosing one opens it, with its own
 * keys and its own Connect details.
 */
export function BranchMenu({
  projectRef,
  name,
  branch,
}: {
  projectRef: string;
  /** What the project says of itself, shown before the list has arrived. */
  name: string | null | undefined;
  branch: string | null | undefined;
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const listed = usePoll<Branches>(
    `branches:${projectRef}`,
    () => api<Branches>(`projects/${projectRef}/branches`),
    (data) => (data?.jobs.some((j) => j.state === "running") ? 4000 : 30000),
  );
  const data = listed.data;
  const all = data ? [data.production, ...data.branches] : [];
  const here = all.find((b) => b.ref === projectRef);
  const shown = here?.name ?? branch ?? "main";
  const needle = query.trim().toLowerCase();
  const found = all.filter((b) => b.name.toLowerCase().includes(needle));
  const making = data?.jobs.find(
    (j) => j.state !== "succeeded" && j.state !== "failed" && j.state !== "cancelled",
  );
  const production = data?.production.ref ?? projectRef;

  function choose(to: Branch) {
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
          void listed.refresh();
        }
      }}
    >
      <Popover.Trigger
        className="crumb branch-choice"
        aria-label={`Branch: ${shown}. Switch branch`}
        title="Switch branch"
      >
        <GitBranchIcon aria-hidden size={15} />
        <span>{shown}</span>
        {here ? (
          <Tag branch={here} />
        ) : branch ? (
          <span className="branch-tag">Branch</span>
        ) : (
          <span className="env-tag">Production</span>
        )}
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
            <Popover.Title className="sr-only">Branches of {name}</Popover.Title>
            <input
              aria-label="Find a branch"
              autoFocus
              placeholder="Find a branch…"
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
              aria-label="Branches"
              className="max-h-[min(18rem,50dvh)] overflow-y-auto p-1.5"
            >
              {listed.error && !data ? (
                <li className="px-2.5 py-2 text-sm text-bad">
                  {listed.error.message}
                </li>
              ) : !data ? (
                <li className="px-2.5 py-2 text-sm text-muted-foreground">
                  Loading branches…
                </li>
              ) : !found.length ? (
                <li className="px-2.5 py-2 text-sm text-muted-foreground">
                  No branch is called that.
                </li>
              ) : null}
              {found.map((b) => {
                const current = b.ref === projectRef;
                return (
                  <li key={b.ref}>
                    <button
                      type="button"
                      aria-current={current ? "page" : undefined}
                      onClick={() => choose(b)}
                      className={cn(
                        "flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-sm outline-none transition-colors duration-100 hover:bg-muted focus-visible:bg-muted active:scale-[0.99]",
                        current && "font-medium",
                      )}
                    >
                      <GitBranchIcon
                        aria-hidden
                        className="size-4 shrink-0 text-muted-foreground"
                      />
                      <span className="min-w-0 flex-1 truncate">{b.name}</span>
                      {b.production ? (
                        <span className="rounded-full border border-hold/35 bg-hold/10 px-1.5 font-mono text-[10px] leading-[1.65] tracking-[0.065em] text-hold uppercase">
                          Production
                        </span>
                      ) : b.state !== "ready" ? (
                        <span className="text-xs text-muted-foreground">
                          {b.state === "paused" ? "Paused" : "Not running"}
                        </span>
                      ) : null}
                      <CheckIcon
                        aria-hidden
                        className={cn(
                          "size-4 shrink-0",
                          current ? "text-foreground" : "invisible",
                        )}
                      />
                    </button>
                  </li>
                );
              })}
              {making ? (
                <li className="flex items-center gap-2.5 px-2.5 py-2 text-sm text-muted-foreground">
                  <GitBranchIcon aria-hidden className="size-4 shrink-0" />
                  <span className="min-w-0 flex-1 truncate">
                    {making.branch}
                  </span>
                  <span className="text-xs">Being made…</span>
                </li>
              ) : null}
            </ul>
            <div className="border-t p-1.5">
              {data?.canCreate ? (
                <Link
                  href={branchesPath(production) + "&create=1"}
                  onClick={() => setOpen(false)}
                  className="flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm outline-none hover:bg-muted focus-visible:bg-muted"
                >
                  <PlusIcon aria-hidden className="size-4" />
                  Create branch
                </Link>
              ) : null}
              <Link
                href={branchesPath(production)}
                onClick={() => setOpen(false)}
                className="flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm outline-none hover:bg-muted focus-visible:bg-muted"
              >
                <GearSixIcon aria-hidden className="size-4" />
                Manage branches
              </Link>
            </div>
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}
