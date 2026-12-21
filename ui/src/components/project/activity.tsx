import {
  ArrowBendDownRightIcon,
  CheckCircleIcon,
  WarningCircleIcon,
} from "@phosphor-icons/react";
import { Section } from "@/components/bits";
import type { Project, ProjectEvent } from "@/lib/api";
import { dayName, formatTime, parse } from "@/lib/format";
import { eventKinds, type EventKind } from "@/lib/progress";
import { plain } from "@/lib/vocabulary";
import { cn } from "@/lib/utils";

function Mark({ kind }: { kind: EventKind }) {
  if (kind === "good")
    return (
      <CheckCircleIcon aria-hidden weight="fill" className="size-4 text-ok" />
    );
  if (kind === "bad")
    return (
      <WarningCircleIcon
        aria-hidden
        weight="fill"
        className="size-4 text-bad"
      />
    );
  if (kind === "request")
    return <ArrowBendDownRightIcon aria-hidden className="size-4 text-busy" />;
  return <span aria-hidden className="size-1.5 rounded-full bg-idle/60" />;
}

const SAID: Record<EventKind, string> = {
  good: "Passed: ",
  bad: "Problem: ",
  request: "Request: ",
  step: "",
};

export function Activity({ project }: { project: Project }) {
  const kinds = eventKinds(project);
  // Newest first, grouped under the day each entry happened.
  const days: {
    name: string;
    entries: { event: ProjectEvent; kind: EventKind }[];
  }[] = [];
  project.events.forEach((event, index) => {
    const date = parse(event.time);
    const name = date ? dayName(date) : "Earlier";
    const last = days[days.length - 1];
    const entry = { event, kind: kinds[index] };
    if (last?.name === name) last.entries.push(entry);
    else days.push({ name, entries: [entry] });
  });

  return (
    <Section
      id="activity"
      title="Activity"
      about="What Velte did with this project, newest first."
    >
      {!days.length ? (
        <p className="text-sm text-muted-foreground">
          Nothing has happened yet.
        </p>
      ) : (
        <div className="flex flex-col gap-5">
          {days.map((day) => (
            <div key={day.name}>
              <h3 className="text-xs font-semibold text-muted-foreground">
                {day.name}
              </h3>
              <ol className="mt-2 flex flex-col">
                {day.entries.map(({ event, kind }, index) => {
                  const date = parse(event.time);
                  return (
                    <li
                      key={event.time + index}
                      className="grid grid-cols-[4.75rem_1.25rem_minmax(0,1fr)] items-baseline gap-x-2 py-1.5 text-sm"
                    >
                      <time
                        dateTime={event.time}
                        className="text-[0.8125rem] text-muted-foreground tabular-nums"
                      >
                        {date ? formatTime(date) : ""}
                      </time>
                      <span className="flex h-5 items-center justify-center self-start">
                        <Mark kind={kind} />
                      </span>
                      <span
                        className={cn(
                          "break-words",
                          kind === "bad" && "font-medium text-bad",
                          kind === "good" && "font-medium",
                          kind === "step" && "text-muted-foreground",
                        )}
                      >
                        <span className="sr-only">{SAID[kind]}</span>
                        {plain(event.message)}
                      </span>
                    </li>
                  );
                })}
              </ol>
            </div>
          ))}
          {project.events.length >= 30 ? (
            <p className="text-[0.8125rem] text-muted-foreground">
              Showing the 30 most recent entries.
            </p>
          ) : null}
        </div>
      )}
    </Section>
  );
}
