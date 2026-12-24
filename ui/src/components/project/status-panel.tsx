"use client";

import type { ReactNode } from "react";
import {
  ArrowClockwiseIcon,
  PauseCircleIcon,
  PlayIcon,
  WarningOctagonIcon,
} from "@phosphor-icons/react";
import {
  ActionButton,
  Notice,
  Spinner,
  TONES,
  Working,
} from "@/components/bits";
import { Rich } from "@/components/rich";
import { useNow } from "@/hooks/use-poll";
import { dockerUnavailable, type Project, type ServiceReport } from "@/lib/api";
import { advice } from "@/lib/advice";
import { elapsed, parse } from "@/lib/format";
import type { Progress } from "@/lib/progress";
import { cn } from "@/lib/utils";
import { plain, type Tone } from "@/lib/vocabulary";

export type Action = "retry" | "pause" | "resume";

interface Props {
  project: Project;
  progress: Progress;
  services: ServiceReport | null;
  canAct: boolean;
  pending: Action | null;
  onAct: (action: Action) => void;
}

function Frame({
  tone,
  icon,
  title,
  aside,
  children,
}: {
  tone: Tone;
  icon: ReactNode;
  title: string;
  aside?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section
      aria-label="Project status"
      className="overflow-hidden rounded-lg border bg-card"
    >
      <div className={cn("h-1", TONES[tone].dot)} aria-hidden />
      <div className="px-5 py-5 sm:px-6 sm:py-6">
        <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
          <h2 className="flex min-w-0 items-center gap-2.5 text-lg font-semibold">
            <span className={cn("shrink-0", TONES[tone].text)}>{icon}</span>
            <span aria-live="polite">{title}</span>
          </h2>
          {aside}
        </div>
        <div className="mt-3">{children}</div>
      </div>
    </section>
  );
}

export function Timer({ since }: { since: string | null }) {
  const now = useNow(true);
  const started = since ? parse(since) : null;
  if (!started) return null;
  return (
    <p className="text-sm text-muted-foreground">
      <span className="max-sm:sr-only">Elapsed </span>
      <span className="font-mono font-medium text-foreground tabular-nums">
        {elapsed((now - started.getTime()) / 1000)}
      </span>
    </p>
  );
}

export function StatusPanel({
  project,
  progress,
  services,
  canAct,
  pending,
  onAct,
}: Props) {
  const busy = pending !== null;
  const waiting =
    project.state === "queued" ||
    project.state === "provisioning" ||
    project.state === "pausing" ||
    project.state === "deleting";
  if (waiting && (!project.host.worker || dockerUnavailable(project.host))) {
    return (
      <Frame
        tone="hold"
        icon={<PauseCircleIcon className="size-6" aria-hidden />}
        title={
          !project.host.worker ? "Project worker offline" : "Waiting for Docker"
        }
        aside={
          project.state === "pausing" || project.state === "deleting" ? (
            <Timer since={progress.since} />
          ) : null
        }
      >
        <div className="max-w-[70ch] space-y-2 text-sm text-muted-foreground">
          <p>
            Your request is saved.
            {project.position
              ? " Position " + project.position + " in your queue."
              : ""}
          </p>
          {project.host.reason && <p>{project.host.reason}</p>}
          {!project.host.worker && (
            <p>
              Reopen Start-Velte.cmd or run <code>python manage.py worker</code>{" "}
              in the Velte folder.
            </p>
          )}
          <p>This page updates automatically when the worker can continue.</p>
        </div>
      </Frame>
    );
  }

  if (project.state === "queued" || project.state === "provisioning")
    return null;

  if (project.state === "deleting")
    return (
      <Frame tone="bad" icon={<Spinner className="size-5" />} title="Deleting…">
        <Working label="Deleting the project" className="mb-4 text-bad" />
        <p className="max-w-[70ch] text-sm text-muted-foreground">
          Velte is removing this project&apos;s services, its database, its
          files and its keys. It leaves the list of projects when that is done.
        </p>
      </Frame>
    );

  if (project.state === "pausing")
    return (
      <Frame tone="hold" icon={<Spinner className="size-5" />} title="Pausing…">
        <Working label="Pausing the project" className="mb-4 text-hold" />
        <p className="max-w-[70ch] text-sm text-muted-foreground">
          Velte is stopping this project&apos;s services. Its data, keys and
          settings are kept.
        </p>
      </Frame>
    );

  if (project.state === "paused")
    return (
      <Frame
        tone="hold"
        icon={<PauseCircleIcon aria-hidden weight="fill" className="size-6" />}
        title="This project is paused"
      >
        <p className="max-w-[70ch] text-sm text-muted-foreground">
          Its services are stopped, so it uses no memory and applications cannot
          reach it. Data, keys and settings are kept. Resuming starts the
          services and runs every check again, which usually takes a minute or
          two.
        </p>
        {canAct ? (
          <ActionButton
            className="mt-4"
            busy={pending === "resume"}
            busyLabel="Starting…"
            icon={<PlayIcon aria-hidden weight="fill" />}
            disabled={busy}
            onClick={() => onAct("resume")}
          >
            Resume project
          </ActionButton>
        ) : null}
      </Frame>
    );

  if (project.state === "failed") {
    const stopped =
      progress.failed >= 0 ? progress.steps[progress.failed] : null;
    const tips = advice(project.step, project.ref);
    return (
      <Frame
        tone="bad"
        icon={
          <WarningOctagonIcon aria-hidden weight="fill" className="size-6" />
        }
        title={
          stopped && progress.failed < progress.total
            ? `Setup stopped at step ${progress.failed + 1}: ${stopped.name}`
            : "This project needs attention"
        }
      >
        <p className="rounded-lg bg-bad/8 px-3.5 py-2.5 text-sm font-medium break-words">
          {plain(project.step)}
        </p>
        <div className="mt-4 max-w-[75ch]">
          <h3 className="text-sm font-semibold">What to try</h3>
          <ul className="mt-2 flex list-disc flex-col gap-1.5 pl-5 text-sm text-muted-foreground marker:text-muted-foreground/60">
            {tips.map((tip) => (
              <li key={tip}>
                <Rich text={tip} />
              </li>
            ))}
          </ul>
        </div>
        {canAct ? (
          <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2">
            <ActionButton
              busy={pending === "retry"}
              busyLabel="Retrying…"
              icon={<ArrowClockwiseIcon aria-hidden weight="bold" />}
              disabled={busy}
              onClick={() => onAct("retry")}
            >
              Retry provisioning
            </ActionButton>
            <p className="text-sm text-muted-foreground">
              A retry reuses this project&apos;s keys and data. Nothing is
              thrown away.
            </p>
          </div>
        ) : (
          <p className="mt-4 text-sm text-muted-foreground">
            An owner or developer of this project can retry it.
          </p>
        )}
      </Frame>
    );
  }

  if (!services?.available || !services.built || !services.services.length)
    return (
      <Notice
        tone="hold"
        title={
          services?.configured === false
            ? "Project files need attention"
            : "Service health is unverified"
        }
      >
        {services?.reason || "No current service reading is available."}{" "}
        Database tools will reopen once the project passes its checks.
      </Notice>
    );
  const down =
    services?.available && services.built
      ? services.services.filter((service) => service.status !== "healthy")
      : [];
  if (!down.length) return null;
  return (
    <Notice
      tone="hold"
      title={
        down.length === 1
          ? `${down[0].label} is not healthy right now`
          : `${down.length} services are not healthy right now`
      }
      action={
        canAct ? (
          <ActionButton
            variant="outline"
            size="sm"
            busy={pending === "resume"}
            busyLabel="Starting…"
            icon={<PlayIcon aria-hidden weight="fill" />}
            disabled={busy}
            onClick={() => onAct("resume")}
          >
            Start services
          </ActionButton>
        ) : undefined
      }
    >
      {down.map((service) => service.label).join(", ")}. Check the service list
      below. If services have stopped, starting them runs the setup checks
      again.
    </Notice>
  );
}
