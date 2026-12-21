"use client";

import { useEffect, useId, useState } from "react";
import {
  ArrowsClockwiseIcon,
  ClockCountdownIcon,
  EyeIcon,
  EyeSlashIcon,
  PlusIcon,
  TrashIcon,
} from "@phosphor-icons/react";
import { ActionButton, CopyButton, Pill, Spinner } from "@/components/bits";
import { useToast } from "@/components/toast";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError, needsRestart } from "@/lib/api";

export type KeyKind = "publishable" | "secret";

/** When a key stops working, as the console is asked for it. */
type Ends = "never" | "now" | { in: number } | { at: number };

/** A key the project holds beside its two main ones. */
export interface OtherKey {
  id: string;
  kind: KeyKind;
  name: string;
  created: number;
  /** Seconds since 1970, or null for a key with no end date. */
  ends: number | null;
  ended: boolean;
  /** How the key begins, for example velte_publishable_. */
  start: string;
  tail: string;
  /** Publishable keys only. A secret key is shown when an owner asks. */
  value?: string;
}

interface Listing {
  now: number;
  most: number;
  shortest: number;
  longest: number;
  keys: OtherKey[];
}

type Asking =
  | { type: "add"; kind: KeyKind }
  | { type: "roll"; kind: KeyKind }
  // `over` is whether the key had ended when its button was pressed.
  | { type: "end"; key: OtherKey; over: boolean }
  | { type: "remove"; key: OtherKey; over: boolean }
  | {
      type: "made";
      kind: KeyKind;
      name: string;
      value: string;
      ends: number | null;
    };

const RESTART = "Restart Velte once to turn this on, then try again.";

type Option = "now" | "1h" | "24h" | "7d" | "30d" | "at" | "never";

const SECONDS: Partial<Record<Option, number>> = {
  "1h": 3600,
  "24h": 86400,
  "7d": 7 * 86400,
  "30d": 30 * 86400,
};

const LABELS: Record<Option, string> = {
  now: "Now",
  "1h": "1 hour",
  "24h": "24 hours",
  "7d": "7 days",
  "30d": "30 days",
  at: "Pick a time",
  never: "No end date",
};

interface Choice {
  option: Option;
  /** The picked date and time, in the form a date-and-time field holds. */
  at: string;
}

const pad = (n: number) => String(n).padStart(2, "0");

function fieldValue(seconds: number) {
  const d = new Date(seconds * 1000);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** The moment a choice names, in seconds since 1970; null when it names none. */
function moment(choice: Choice, now: number): number | "never" | null {
  if (choice.option === "never") return "never";
  if (choice.option === "now") return now;
  if (choice.option === "at") {
    const picked = new Date(choice.at).getTime();
    return Number.isFinite(picked) ? Math.floor(picked / 1000) : null;
  }
  return now + (SECONDS[choice.option] ?? 0);
}

function asked(choice: Choice): Ends | null {
  if (choice.option === "never" || choice.option === "now")
    return choice.option;
  if (choice.option === "at") {
    const picked = new Date(choice.at).getTime();
    return Number.isFinite(picked) ? { at: Math.floor(picked / 1000) } : null;
  }
  return { in: SECONDS[choice.option] ?? 0 };
}

function exact(seconds: number) {
  return new Intl.DateTimeFormat(undefined, {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(seconds * 1000));
}

/** How long is left, in the largest units that say it. */
function left(seconds: number) {
  if (seconds < 60) return Math.max(1, Math.ceil(seconds)) + " s";
  if (seconds < 3600) return Math.ceil(seconds / 60) + " min";
  if (seconds < 86400) {
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.round((seconds % 3600) / 60);
    return minutes ? `${hours} h ${minutes} min` : `${hours} h`;
  }
  const days = Math.round(seconds / 86400);
  return days === 1 ? "1 day" : days + " days";
}

/** This computer's clock, in seconds, read again every so often. */
function useNow(every: number) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now() / 1000), every);
    return () => window.clearInterval(timer);
  }, [every]);
  return now;
}

const said = (caught: unknown, fallback: string) =>
  caught instanceof ApiError && !needsRestart(caught)
    ? caught.message
    : fallback + " " + RESTART;

/** The project's other keys and everything that can be done with them. */
export function useKeyControl(
  projectRef: string,
  enabled: boolean,
  onRolled: () => Promise<unknown> | void,
) {
  const notify = useToast();
  const [listing, setListing] = useState<Listing | null>(null);
  /** The console's clock minus this one, in seconds. */
  const [skew, setSkew] = useState(0);
  const [missing, setMissing] = useState(false);
  const [failed, setFailed] = useState("");
  const [asking, setAsking] = useState<Asking | null>(null);
  const [busy, setBusy] = useState(false);
  const [rolling, setRolling] = useState<KeyKind | null>(null);

  function take(answer: Listing) {
    setListing(answer);
    setSkew(answer.now - Date.now() / 1000);
  }

  useEffect(() => {
    if (!enabled) return;
    let current = true;
    api<Listing>(`projects/${projectRef}/keys`)
      .then((answer) => {
        if (!current) return;
        setListing(answer);
        setSkew(answer.now - Date.now() / 1000);
      })
      .catch((caught) => {
        if (!current) return;
        if (needsRestart(caught)) setMissing(true);
        else
          setFailed(
            caught instanceof ApiError
              ? caught.message
              : "The other keys could not be loaded.",
          );
      });
    return () => {
      current = false;
    };
  }, [projectRef, enabled]);

  // The first other key restarts the gateway, and a new main key restarts
  // three services, before the console answers.
  const post = <T,>(body: Record<string, unknown>) =>
    api<T>(`projects/${projectRef}/keys`, {
      post: body,
      wait: body.action === "roll" ? 300000 : 90000,
    });

  async function add(kind: KeyKind, name: string, ends: Ends) {
    setBusy(true);
    try {
      const answer = await post<
        Listing & { made: { id: string; value: string } }
      >({ action: "add", kind, name, ends });
      take(answer);
      const key = answer.keys.find((k) => k.id === answer.made.id);
      setAsking({
        type: "made",
        kind,
        name: key?.name ?? name,
        value: answer.made.value,
        ends: key?.ends ?? null,
      });
      notify("Key added");
    } catch (caught) {
      notify(said(caught, "The key was not added."), "bad");
    } finally {
      setBusy(false);
    }
  }

  async function roll(kind: KeyKind, ends: Ends) {
    setAsking(null);
    setRolling(kind);
    try {
      take(await post<Listing>({ action: "roll", kind, ends }));
      notify(`The ${kind} key was replaced`);
      await onRolled();
    } catch (caught) {
      notify(said(caught, "The key was not replaced."), "bad");
    } finally {
      setRolling(null);
    }
  }

  async function setEnd(key: OtherKey, ends: Ends) {
    setBusy(true);
    try {
      take(await post<Listing>({ action: "end", id: key.id, ends }));
      setAsking(null);
      notify(ends === "now" ? "Key ended" : "End time saved");
    } catch (caught) {
      notify(said(caught, "The end time was not saved."), "bad");
    } finally {
      setBusy(false);
    }
  }

  async function remove(key: OtherKey) {
    setBusy(true);
    try {
      take(await post<Listing>({ action: "remove", id: key.id }));
      setAsking(null);
      notify("Key removed");
    } catch (caught) {
      notify(said(caught, "The key was not removed."), "bad");
    } finally {
      setBusy(false);
    }
  }

  async function show(key: OtherKey) {
    try {
      return (await post<{ value: string }>({ action: "show", id: key.id }))
        .value;
    } catch (caught) {
      notify(said(caught, "The key could not be shown."), "bad");
      return null;
    }
  }

  return {
    listing,
    skew,
    missing,
    failed,
    asking,
    setAsking,
    busy,
    rolling,
    add,
    roll,
    setEnd,
    remove,
    show,
  };
}

export type KeyControl = ReturnType<typeof useKeyControl>;

/** One of the other keys: its name, how long it has left, and what an owner
    can do with it. */
function KeyRow({
  item,
  now,
  owner,
  control,
}: {
  item: OtherKey;
  now: number;
  owner: boolean;
  control: KeyControl;
}) {
  const [shown, setShown] = useState<string | null>(null);
  const [fetching, setFetching] = useState(false);
  const over = item.ended || (item.ends !== null && item.ends <= now);
  const value = item.value ?? shown;

  useEffect(() => {
    if (!shown) return;
    const timer = window.setTimeout(() => setShown(null), 60000);
    return () => window.clearTimeout(timer);
  }, [shown]);

  return (
    <li className="grid grid-cols-[minmax(0,1fr)_auto] items-start gap-x-4 gap-y-1 py-3 first:pt-1 last:pb-0">
      <div className={"min-w-0 " + (over ? "opacity-60" : "")}>
        <p className="truncate text-sm font-medium">{item.name}</p>
        <p
          translate="no"
          className={
            "font-mono text-xs text-muted-foreground " +
            (shown ? "break-all" : "truncate")
          }
        >
          {shown ?? `${item.start}…${item.tail}`}
        </p>
      </div>
      <div className="flex flex-col items-end gap-0.5">
        {over ? (
          <Pill tone="idle">Ended</Pill>
        ) : item.ends === null ? (
          <Pill tone="ok">No end date</Pill>
        ) : (
          <Pill
            tone={item.ends - now < 3600 ? "hold" : "busy"}
            className="tabular-nums"
          >
            Ends in {left(item.ends - now)}
          </Pill>
        )}
        {item.ends !== null ? (
          <span className="text-xs text-muted-foreground">
            {exact(item.ends)}
          </span>
        ) : null}
      </div>
      <div className="col-span-2 -ml-2 flex flex-wrap items-center gap-0.5">
        {value && !over ? (
          <CopyButton value={value} what={`key “${item.name}”`} />
        ) : null}
        {owner && item.kind === "secret" && !over ? (
          shown ? (
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={`Hide the key “${item.name}”`}
              className="text-muted-foreground"
              onClick={() => setShown(null)}
            >
              <EyeSlashIcon aria-hidden />
            </Button>
          ) : (
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={`Show the key “${item.name}”`}
              className="text-muted-foreground"
              disabled={fetching}
              onClick={async () => {
                setFetching(true);
                setShown(await control.show(item));
                setFetching(false);
              }}
            >
              {fetching ? <Spinner /> : <EyeIcon aria-hidden />}
            </Button>
          )
        ) : null}
        {owner ? (
          <>
            <Button
              variant="ghost"
              size="sm"
              aria-label={`Change when “${item.name}” ends`}
              onClick={() =>
                control.setAsking({ type: "end", key: item, over })
              }
            >
              <ClockCountdownIcon aria-hidden />
              {over ? "Extend" : "Change end"}
            </Button>
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={`Remove the key “${item.name}”`}
              className="text-muted-foreground hover:text-destructive"
              onClick={() =>
                control.setAsking({ type: "remove", key: item, over })
              }
            >
              <TrashIcon aria-hidden />
            </Button>
          </>
        ) : null}
      </div>
    </li>
  );
}

/** Under a main key: the other keys of that kind, and the two ways to make
    a new one. */
export function KindKeys({
  kind,
  owner,
  control,
}: {
  kind: KeyKind;
  owner: boolean;
  control: KeyControl;
}) {
  const keys = (control.listing?.keys ?? []).filter((k) => k.kind === kind);
  const counting = keys.some((k) => !k.ended && k.ends !== null);
  const now = useNow(counting ? 1000 : 30000) + control.skew;
  const full =
    control.listing !== null &&
    control.listing.keys.length >= control.listing.most &&
    !control.listing.keys.some((k) => k.ended);

  return (
    <div className="mt-4 flex flex-col gap-4">
      {keys.length ? (
        <div className="border-t pt-4">
          <h3 className="text-[0.8125rem] font-medium text-muted-foreground">
            Other {kind} keys
          </h3>
          <ul className="mt-1 divide-y" aria-label={`Other ${kind} keys`}>
            {keys.map((item) => (
              <KeyRow
                key={item.id}
                item={item}
                now={now}
                owner={owner}
                control={control}
              />
            ))}
          </ul>
        </div>
      ) : null}
      {control.failed ? (
        <p role="alert" className="text-[0.8125rem] text-bad">
          {control.failed}
        </p>
      ) : null}
      {!owner ? null : control.missing ? (
        <p role="status" className="text-[0.8125rem] text-muted-foreground">
          Restart Velte once to add keys that end at a time you choose, and to
          replace this one.
        </p>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={
              control.rolling !== null || control.listing === null || full
            }
            onClick={() => control.setAsking({ type: "add", kind })}
          >
            <PlusIcon aria-hidden />
            Add a {kind} key
          </Button>
          <ActionButton
            variant="outline"
            size="sm"
            busy={control.rolling === kind}
            busyLabel="Replacing the key…"
            icon={<ArrowsClockwiseIcon aria-hidden />}
            disabled={control.rolling !== null || control.listing === null}
            onClick={() => control.setAsking({ type: "roll", kind })}
          >
            Replace {kind} key
          </ActionButton>
          {full ? (
            <span className="text-[0.8125rem] text-muted-foreground">
              This project holds {control.listing?.most} other keys. Remove one
              to add another.
            </span>
          ) : null}
        </div>
      )}
    </div>
  );
}

/** A set of choices for when a key ends, with the exact moment spelled out. */
function EndChoice({
  legend,
  options,
  choice,
  onChange,
  now,
  longest,
  describe,
}: {
  legend: string;
  options: Option[];
  choice: Choice;
  onChange: (next: Choice) => void;
  now: number;
  longest: number;
  /** Says what the chosen moment means, in a sentence. */
  describe: (at: number | "never" | "now") => string;
}) {
  const name = useId();
  const at = moment(choice, now);
  const tooSoon =
    typeof at === "number" && choice.option === "at" && at < now + 60;
  const tooLate = typeof at === "number" && at > now + longest;
  return (
    <fieldset className="space-y-3">
      <legend className="text-sm font-medium">{legend}</legend>
      <div className="flex flex-wrap gap-1.5">
        {options.map((option) => (
          <label key={option}>
            <input
              type="radio"
              name={name}
              className="peer sr-only"
              checked={choice.option === option}
              onChange={() =>
                onChange({
                  option,
                  at:
                    option === "at" && !choice.at
                      ? fieldValue(now + 3600)
                      : choice.at,
                })
              }
            />
            <span className="inline-flex h-8 cursor-pointer items-center rounded-full border bg-background px-3 text-[0.8125rem] font-medium text-muted-foreground transition-[background-color,border-color,color,transform] duration-150 ease-out select-none peer-checked:border-primary peer-checked:bg-primary/12 peer-checked:text-foreground peer-focus-visible:ring-2 peer-focus-visible:ring-ring/60 hover:text-foreground active:scale-[0.97]">
              {LABELS[option]}
            </span>
          </label>
        ))}
      </div>
      {choice.option === "at" ? (
        <div className="space-y-1.5">
          <Label htmlFor={name + "-at"}>Date and time</Label>
          <Input
            id={name + "-at"}
            type="datetime-local"
            className="w-auto"
            value={choice.at}
            min={fieldValue(now + 120)}
            max={fieldValue(now + longest)}
            aria-invalid={tooSoon || tooLate || at === null || undefined}
            onChange={(event) =>
              onChange({ option: "at", at: event.target.value })
            }
          />
        </div>
      ) : null}
      <p
        aria-live="polite"
        className={
          "text-[0.8125rem] " +
          (tooSoon || tooLate || at === null
            ? "text-bad"
            : "text-muted-foreground")
        }
      >
        {at === null
          ? "Choose a date and time."
          : tooSoon
            ? "Choose a time at least a minute from now."
            : tooLate
              ? "Choose a time within a year, or no end date."
              : describe(
                  at === "never"
                    ? "never"
                    : choice.option === "now"
                      ? "now"
                      : at,
                )}
      </p>
    </fieldset>
  );
}

function valid(choice: Choice, now: number, longest: number) {
  const at = moment(choice, now);
  if (at === null) return false;
  if (at === "never" || choice.option === "now") return true;
  return at <= now + longest && (choice.option !== "at" || at >= now + 60);
}

function AddForm({
  kind,
  control,
  now,
}: {
  kind: KeyKind;
  control: KeyControl;
  now: number;
}) {
  const id = useId();
  const [name, setName] = useState("");
  const [choice, setChoice] = useState<Choice>({ option: "1h", at: "" });
  const longest = control.listing?.longest ?? 366 * 86400;
  const ends = asked(choice);
  return (
    <form
      className="contents"
      onSubmit={(event) => {
        event.preventDefault();
        if (ends && valid(choice, now, longest) && !control.busy)
          void control.add(kind, name, ends);
      }}
    >
      <DialogHeader>
        <DialogTitle>Add a {kind} key</DialogTitle>
        <DialogDescription>
          {kind === "publishable"
            ? "A further key that works beside the main one. Hand it to someone for a while: when it ends their access stops, and nothing else changes."
            : "A further key that works beside the main one, with the same full access. Hand it only to a server you trust. When it ends that access stops, and nothing else changes."}
        </DialogDescription>
      </DialogHeader>
      <div className="space-y-1.5">
        <Label htmlFor={id + "-name"}>Name</Label>
        <Input
          id={id + "-name"}
          value={name}
          maxLength={60}
          autoComplete="off"
          placeholder="For example, Demo for Sam"
          aria-describedby={id + "-name-about"}
          onChange={(event) => setName(event.target.value)}
        />
        <p
          id={id + "-name-about"}
          className="text-[0.8125rem] text-muted-foreground"
        >
          Shown in this list and in Activity, so you know who has the key.
        </p>
      </div>
      <EndChoice
        legend="This key ends in"
        options={["1h", "24h", "7d", "30d", "at", "never"]}
        choice={choice}
        onChange={setChoice}
        now={now}
        longest={longest}
        describe={(at) =>
          at === "never"
            ? "The key works until you end or remove it."
            : at === "now"
              ? ""
              : `Stops working ${exact(at)}. You can change this later.`
        }
      />
      <DialogFooter>
        <DialogClose render={<Button variant="outline" type="button" />}>
          Cancel
        </DialogClose>
        <ActionButton
          type="submit"
          busy={control.busy}
          busyLabel="Adding the key…"
          icon={<PlusIcon aria-hidden />}
          disabled={!valid(choice, now, longest)}
        >
          Add key
        </ActionButton>
      </DialogFooter>
    </form>
  );
}

function RollForm({
  kind,
  control,
  now,
}: {
  kind: KeyKind;
  control: KeyControl;
  now: number;
}) {
  const [choice, setChoice] = useState<Choice>({ option: "24h", at: "" });
  const longest = control.listing?.longest ?? 366 * 86400;
  const ends = asked(choice);
  return (
    <>
      <DialogHeader>
        <DialogTitle>Replace the {kind} key?</DialogTitle>
        <DialogDescription>
          Velte makes a new main {kind} key. The current one keeps working for
          as long as you choose here, so applications that still use it have
          time to switch. Signed-in users stay signed in, and the legacy keys
          are not changed. The project&apos;s API is unavailable for up to a
          minute while three services restart.
        </DialogDescription>
      </DialogHeader>
      <EndChoice
        legend="The current key stops working in"
        options={["now", "1h", "24h", "7d", "at", "never"]}
        choice={choice}
        onChange={setChoice}
        now={now}
        longest={longest}
        describe={(at) =>
          at === "never"
            ? "The current key keeps working until you end or remove it."
            : at === "now"
              ? "The current key stops as soon as the new one is ready. Every application that uses it needs the new key."
              : `The current key keeps working until ${exact(at)}.`
        }
      />
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>
          Keep the current key
        </DialogClose>
        <Button
          disabled={!ends || !valid(choice, now, longest)}
          onClick={() => {
            if (ends) void control.roll(kind, ends);
          }}
        >
          Replace key
        </Button>
      </DialogFooter>
    </>
  );
}

function EndForm({
  item,
  over,
  control,
  now,
}: {
  item: OtherKey;
  over: boolean;
  control: KeyControl;
  now: number;
}) {
  const [choice, setChoice] = useState<Choice>({
    option: over ? "1h" : "now",
    at: "",
  });
  const longest = control.listing?.longest ?? 366 * 86400;
  const ends = asked(choice);
  return (
    <>
      <DialogHeader>
        <DialogTitle>When should “{item.name}” end?</DialogTitle>
        <DialogDescription>
          {over
            ? "This key has ended. Give it a later end and it works again."
            : item.ends === null
              ? "This key has no end date."
              : `This key is set to end ${exact(item.ends)}.`}{" "}
          The time is counted from now.
        </DialogDescription>
      </DialogHeader>
      <EndChoice
        legend="The key ends in"
        options={
          over
            ? ["1h", "24h", "7d", "at", "never"]
            : ["now", "1h", "24h", "7d", "at", "never"]
        }
        choice={choice}
        onChange={setChoice}
        now={now}
        longest={longest}
        describe={(at) =>
          at === "never"
            ? "The key works until you end or remove it."
            : at === "now"
              ? "The key stops working at once. It stays in the list, and you can extend it later."
              : `Stops working ${exact(at)}.`
        }
      />
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <ActionButton
          variant={choice.option === "now" ? "destructive" : "default"}
          busy={control.busy}
          busyLabel="Saving…"
          icon={<ClockCountdownIcon aria-hidden />}
          disabled={!ends || !valid(choice, now, longest)}
          onClick={() => {
            if (ends) void control.setEnd(item, ends);
          }}
        >
          {choice.option === "now" ? "End key now" : "Save end time"}
        </ActionButton>
      </DialogFooter>
    </>
  );
}

/** The dialogs behind the buttons above. One is open at a time. */
export function KeyDialogs({ control }: { control: KeyControl }) {
  const now = useNow(15000) + control.skew;
  // What was last asked stays on screen while the dialog closes.
  const [kept, setKept] = useState<Asking | null>(null);
  if (control.asking && control.asking !== kept) setKept(control.asking);
  const asking = control.asking ?? kept;
  return (
    <Dialog
      open={control.asking !== null}
      onOpenChange={(open) => {
        if (!open && !control.busy) control.setAsking(null);
      }}
    >
      <DialogContent>
        {asking?.type === "add" ? (
          <AddForm kind={asking.kind} control={control} now={now} />
        ) : asking?.type === "roll" ? (
          <RollForm kind={asking.kind} control={control} now={now} />
        ) : asking?.type === "end" ? (
          <EndForm
            key={asking.key.id}
            item={asking.key}
            over={asking.over}
            control={control}
            now={now}
          />
        ) : asking?.type === "remove" ? (
          <>
            <DialogHeader>
              <DialogTitle>Remove “{asking.key.name}”?</DialogTitle>
              <DialogDescription>
                {asking.over
                  ? "This key has already ended. Removing it takes it off the list for good."
                  : "The key stops working at once and leaves the list for good. To stop it and keep it listed, change its end to Now instead."}
              </DialogDescription>
            </DialogHeader>
            <DialogFooter>
              <DialogClose render={<Button variant="outline" />}>
                Keep the key
              </DialogClose>
              <ActionButton
                variant="destructive"
                busy={control.busy}
                busyLabel="Removing…"
                icon={<TrashIcon aria-hidden />}
                onClick={() => void control.remove(asking.key)}
              >
                Remove key
              </ActionButton>
            </DialogFooter>
          </>
        ) : asking?.type === "made" ? (
          <>
            <DialogHeader>
              <DialogTitle>Key added</DialogTitle>
              <DialogDescription>
                “{asking.name}”{" "}
                {asking.ends === null
                  ? "has no end date."
                  : `stops working ${exact(asking.ends)}.`}{" "}
                {asking.kind === "secret"
                  ? "Copy it now, or show it again later from the list."
                  : "Copy it now, or again later from the list."}
              </DialogDescription>
            </DialogHeader>
            <div className="flex min-w-0 items-center gap-1 rounded-md border bg-muted/60 py-0.5 pr-0.5 pl-3">
              <span
                translate="no"
                className="min-w-0 flex-1 font-mono text-[0.8125rem] break-all"
              >
                {asking.value}
              </span>
              <CopyButton value={asking.value} what={`${asking.kind} key`} />
            </div>
            <DialogFooter>
              <DialogClose render={<Button />}>Done</DialogClose>
            </DialogFooter>
          </>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
