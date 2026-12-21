"use client";

import { useState } from "react";
import { FloppyDiskIcon } from "@phosphor-icons/react";
import { ActionButton, Notice, Pill, Section } from "@/components/bits";
import { useToast } from "@/components/toast";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { usePoll } from "@/hooks/use-poll";
import { api, ApiError } from "@/lib/api";
import { formatDay, formatTime, moment, parse } from "@/lib/format";
import { DISTANCE, size, type Policy } from "@/lib/recovery";
import { cn } from "@/lib/utils";

const FIELD =
  "h-10 w-full rounded-lg border border-input bg-card px-3 text-base outline-none transition-[border-color,box-shadow] duration-150 ease-out focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-60 md:h-9 md:text-sm";

function when(value: string) {
  const date = parse(value);
  return date ? formatDay(date) + ", " + formatTime(date) : value;
}

const two = (n: number) => String(n).padStart(2, "0");

/** Whether Velte can remove a set that retention no longer keeps. */
const REMOVAL: Record<string, string> = {
  allowed: "Velte removes expired sets from this one.",
  "the writing keys":
    "Velte removes expired sets from this one, with the same keys it writes with.",
  "separate keys":
    "Velte removes expired sets from this one with keys kept apart from the ones it writes with.",
  "not allowed from here":
    "Velte can only add to this one. Expired sets stay until they are removed there.",
};

function zones(current: string): string[] {
  let known: string[] = [];
  try {
    known = Intl.supportedValuesOf("timeZone");
  } catch {
    // An older browser: the zone already saved and UTC are still offered.
  }
  return Array.from(new Set(["UTC", current, ...known]));
}

interface Draft {
  enabled: boolean;
  time: string;
  timezone: string;
  keepDaily: string;
  keepWeekly: string;
  repository: string;
}

const draftOf = (policy: Policy): Draft => ({
  enabled: policy.schedule.enabled,
  time: two(policy.schedule.hour) + ":" + two(policy.schedule.minute),
  timezone: policy.schedule.timezone,
  keepDaily: String(policy.schedule.keepDaily),
  keepWeekly: String(policy.schedule.keepWeekly),
  repository: policy.schedule.repository ?? policy.repository.name,
});

function Form({
  projectRef,
  policy,
  owner,
  saved,
}: {
  projectRef: string;
  policy: Policy;
  owner: boolean;
  saved: () => Promise<void>;
}) {
  // A project that never had a schedule starts with daily backups ticked:
  // an owner who only picks a time means them to run.
  const fresh = owner && policy.schedule.saved === false;
  const [draft, setDraft] = useState<Draft>(() => ({
    ...draftOf(policy),
    enabled: policy.schedule.enabled || fresh,
  }));
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState("");
  const notify = useToast();
  const changed =
    fresh || JSON.stringify(draft) !== JSON.stringify(draftOf(policy));
  const set = (change: Partial<Draft>) => setDraft({ ...draft, ...change });

  async function save() {
    const [hour, minute] = draft.time.split(":").map(Number);
    setSaving(true);
    setProblem("");
    try {
      await api<Policy>(`projects/${projectRef}/backup-policy`, {
        put: {
          enabled: draft.enabled,
          hour,
          minute,
          timezone: draft.timezone,
          keepDaily: Number(draft.keepDaily),
          keepWeekly: Number(draft.keepWeekly),
          repository: draft.repository,
        },
      });
      notify(draft.enabled ? "Schedule saved" : "Schedule saved. It is off.");
      await saved();
    } catch (caught) {
      setProblem(
        caught instanceof ApiError
          ? caught.message
          : "The schedule was not saved. Try again.",
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (owner && changed) save();
      }}
    >
      <fieldset disabled={!owner} className="grid gap-5">
        <label className="flex items-start gap-3 text-sm">
          <input
            type="checkbox"
            checked={draft.enabled}
            className="mt-0.5 size-4 accent-[var(--primary)]"
            onChange={(event) => set({ enabled: event.target.checked })}
          />
          <span>
            <span className="font-medium">Back up every day</span>
            <span className="block text-muted-foreground">
              Velte&apos;s worker starts the backup by itself. A run that was
              missed while this computer was off is made up when it is next on.
            </span>
          </span>
        </label>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="grid gap-1.5">
            <Label htmlFor="schedule-time">At</Label>
            <Input
              id="schedule-time"
              type="time"
              required
              value={draft.time}
              onChange={(event) => set({ time: event.target.value })}
            />
          </div>
          <div className="grid gap-1.5 lg:col-span-1">
            <Label htmlFor="schedule-zone">Time zone</Label>
            <select
              id="schedule-zone"
              value={draft.timezone}
              className={FIELD}
              onChange={(event) => set({ timezone: event.target.value })}
            >
              {zones(draft.timezone).map((zone) => (
                <option key={zone} value={zone}>
                  {zone.replaceAll("_", " ")}
                </option>
              ))}
            </select>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="schedule-daily">Keep daily sets for</Label>
            <div className="flex items-center gap-2">
              <Input
                id="schedule-daily"
                type="number"
                min={1}
                max={90}
                required
                value={draft.keepDaily}
                className="w-20"
                onChange={(event) => set({ keepDaily: event.target.value })}
              />
              <span className="text-sm text-muted-foreground">days</span>
            </div>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="schedule-weekly">Keep weekly sets for</Label>
            <div className="flex items-center gap-2">
              <Input
                id="schedule-weekly"
                type="number"
                min={0}
                max={104}
                required
                value={draft.keepWeekly}
                className="w-20"
                onChange={(event) => set({ keepWeekly: event.target.value })}
              />
              <span className="text-sm text-muted-foreground">weeks</span>
            </div>
          </div>
        </div>
        <div className="grid max-w-md gap-1.5">
          <Label htmlFor="schedule-repository">Keep sets in</Label>
          <select
            id="schedule-repository"
            value={draft.repository}
            className={FIELD}
            onChange={(event) => set({ repository: event.target.value })}
          >
            {policy.repositories.map((repository) => (
              <option key={repository.name} value={repository.name}>
                {repository.name} ·{" "}
                {(
                  DISTANCE[repository.distance] ?? repository.distance
                ).toLowerCase()}
              </option>
            ))}
          </select>
          <p className="text-xs text-muted-foreground">
            Repositories are set up on the Velte computer, where their addresses
            and keys stay.{" "}
            {REMOVAL[
              policy.repositories.find((r) => r.name === draft.repository)
                ?.removal ?? ""
            ] ?? ""}
          </p>
        </div>
      </fieldset>
      {problem ? (
        <p role="alert" className="mt-4 text-sm text-bad">
          {problem}
        </p>
      ) : null}
      {fresh && draft.enabled ? (
        <p
          role="status"
          className="mt-5 max-w-xl text-sm text-muted-foreground"
        >
          This project has no schedule yet. Turn on daily backups to back it up
          at this time every day.
        </p>
      ) : null}
      {owner && changed && !draft.enabled ? (
        <p role="status" className="mt-5 max-w-xl text-sm text-hold">
          {policy.schedule.enabled
            ? "Saving turns the schedule off. No backup will run by itself."
            : "“Back up every day” is off, so no backup will run at this time. Tick it to turn the schedule on."}
        </p>
      ) : null}
      {owner ? (
        <ActionButton
          type="submit"
          className="mt-5"
          busy={saving}
          busyLabel="Saving…"
          disabled={!changed}
          icon={<FloppyDiskIcon aria-hidden />}
        >
          {changed && draft.enabled && !policy.schedule.enabled
            ? "Turn on daily backups"
            : "Save schedule"}
        </ActionButton>
      ) : (
        <p className="mt-5 text-sm text-muted-foreground">
          Only a workspace owner can change the schedule.
        </p>
      )}
    </form>
  );
}

export function SchedulePanel({
  projectRef,
  owner,
  live,
  changed,
}: {
  projectRef: string;
  owner: boolean;
  live: boolean;
  changed: () => Promise<void>;
}) {
  const policy = usePoll<Policy>(
    "backup-policy:" + projectRef,
    () => api<Policy>(`projects/${projectRef}/backup-policy`),
    live ? 15000 : 3600000,
  );
  if (policy.error && !policy.data)
    return (
      <Notice title="The schedule did not load">{policy.error.message}</Notice>
    );
  if (!policy.data)
    return (
      <>
        <Skeleton aria-hidden className="h-64 rounded-lg" />
        <p role="status" className="sr-only">
          Loading the schedule…
        </p>
      </>
    );
  const data = policy.data;
  const { schedule, retention } = data;
  return (
    <div className="space-y-6">
      <Section
        id="schedule"
        title="Schedule"
        about="When this project is backed up by itself, and how long its sets are kept."
        action={
          <Pill
            tone={
              !schedule.enabled
                ? "idle"
                : schedule.schedulerOnline
                  ? "ok"
                  : "bad"
            }
          >
            {!schedule.enabled
              ? "Off"
              : schedule.schedulerOnline
                ? "On"
                : "On, but no worker is running"}
          </Pill>
        }
      >
        {schedule.enabled && schedule.nextUtc ? (
          <p className="mb-5 text-sm">
            Next backup {moment(schedule.nextUtc)} your time.
            {!schedule.schedulerOnline
              ? " It will not start until Velte's worker is running on this computer."
              : ""}
          </p>
        ) : null}
        <Form
          key={JSON.stringify(data.schedule)}
          projectRef={projectRef}
          policy={data}
          owner={owner}
          saved={async () => {
            await Promise.all([policy.refresh(), changed()]);
          }}
        />
      </Section>
      <Section
        id="retention"
        title="What retention keeps"
        about="The newest set of each of the last days and weeks that have one. The latest good set, sets on hold, sets being restored and anything from the last 24 hours are never removed."
      >
        {retention.keep.length + retention.expire.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            There are no recovery sets yet.
          </p>
        ) : (
          <ul className="divide-y text-sm">
            {retention.keep.map((item) => (
              <li
                key={item.set}
                className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2 first:pt-0"
              >
                <span>{when(item.created)}</span>
                <span className="text-muted-foreground">
                  Kept: {item.why.join(", ")}
                </span>
              </li>
            ))}
            {retention.expire.map((item) => (
              <li
                key={item.set}
                className={cn(
                  "flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2 last:pb-0",
                )}
              >
                <span>
                  {when(item.created)}{" "}
                  <span className="text-muted-foreground">
                    · {size(item.size)}
                  </span>
                </span>
                <span className="font-medium text-hold">
                  Will be removed after the next backup
                </span>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </div>
  );
}
