"use client";

import { useEffect, useId, useState, type FormEvent } from "react";
import { FloppyDiskIcon } from "@phosphor-icons/react";
import { ActionButton, Notice, Section } from "@/components/bits";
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
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError, needsRestart } from "@/lib/api";

type Pooling = {
  poolSize: number;
  maxClients: number;
  /** Whether the running pooler confirmed the numbers. */
  live: boolean;
  limits: { poolSize: [number, number]; maxClients: [number, number] };
  sessionPort: number;
  transactionPort: number;
};

const whole = (text: string) => (/^\d{1,5}$/.test(text) ? Number(text) : null);

function Field({
  label,
  value,
  onChange,
  range,
  disabled,
  children,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  range: [number, number];
  disabled: boolean;
  children: React.ReactNode;
}) {
  const id = useId();
  const number = whole(value);
  const outside = number === null || number < range[0] || number > range[1];
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      <div className="flex items-center gap-3">
        <Input
          id={id}
          inputMode="numeric"
          autoComplete="off"
          className="w-24 tabular-nums"
          value={value}
          disabled={disabled}
          aria-invalid={outside}
          aria-describedby={id + "-range " + id + "-note"}
          onChange={(event) => onChange(event.target.value.trim())}
        />
        <span
          id={id + "-range"}
          className={
            "text-[0.8125rem] tabular-nums " +
            (outside ? "text-destructive" : "text-muted-foreground")
          }
        >
          {outside ? "Enter " : ""}
          {range[0]} to {range[1]}
        </span>
      </div>
      <p
        id={id + "-note"}
        className="max-w-[44ch] text-[0.8125rem] leading-5 text-muted-foreground"
      >
        {children}
      </p>
    </div>
  );
}

/** How many connections this project's pooler gives out, and the two numbers
    that decide it. Saving closes the pooler's open connections, so it asks. */
export function ConnectionPooling({
  projectRef,
  name,
  ready,
  canChange,
}: {
  projectRef: string;
  name: string;
  ready: boolean;
  canChange: boolean;
}) {
  const notify = useToast();
  const [now, setNow] = useState<Pooling | null>(null);
  const [missing, setMissing] = useState<"restart" | "failed" | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [size, setSize] = useState("");
  const [clients, setClients] = useState("");
  const [asking, setAsking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    let active = true;
    api<Pooling>("projects/" + projectRef + "/pooling")
      .then((told) => {
        if (!active) return;
        setNow(told);
        setSize(String(told.poolSize));
        setClients(String(told.maxClients));
        setMissing(null);
      })
      .catch((caught) => {
        if (active) setMissing(needsRestart(caught) ? "restart" : "failed");
      });
    return () => {
      active = false;
    };
  }, [projectRef, ready, attempt]);

  const about =
    "How many connections this project's pooler gives out. An application that keeps its own pool of connections open needs room here.";

  if (missing === "restart")
    return (
      <Section id="pooling" title="Database connections" about={about}>
        <Notice tone="hold" title="Restart Velte once to see these settings">
          They were added after the copy of Velte that is running was started.
        </Notice>
      </Section>
    );

  if (missing === "failed")
    return (
      <Section id="pooling" title="Database connections" about={about}>
        <Notice
          title="These settings could not be read"
          action={
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setMissing(null);
                setAttempt((n) => n + 1);
              }}
            >
              Try again
            </Button>
          }
        >
          Check that Velte is running.
        </Notice>
      </Section>
    );

  if (!now)
    return (
      <Section id="pooling" title="Database connections" about={about}>
        <div className="grid gap-6 sm:grid-cols-2" aria-hidden>
          {[0, 1].map((n) => (
            <div key={n} className="space-y-2">
              <Skeleton className="h-4 w-28" />
              <Skeleton className="h-9 w-32" />
              <Skeleton className="h-4 w-56" />
            </div>
          ))}
        </div>
      </Section>
    );

  const wantSize = whole(size);
  const wantClients = whole(clients);
  const inside = (value: number | null, [low, high]: [number, number]) =>
    value !== null && value >= low && value <= high;
  const order =
    wantSize !== null && wantClients !== null && wantClients < wantSize;
  const valid =
    inside(wantSize, now.limits.poolSize) &&
    inside(wantClients, now.limits.maxClients) &&
    !order;
  const changed = wantSize !== now.poolSize || wantClients !== now.maxClients;
  const locked = !canChange || !ready || saving;

  function ask(event: FormEvent) {
    event.preventDefault();
    if (valid && changed && !locked) setAsking(true);
  }

  async function save() {
    setAsking(false);
    setProblem("");
    setSaving(true);
    try {
      const told = await api<Pooling>("projects/" + projectRef + "/pooling", {
        post: { poolSize: wantSize, maxClients: wantClients },
      });
      setNow(told);
      setSize(String(told.poolSize));
      setClients(String(told.maxClients));
      notify("Connection settings saved");
    } catch (caught) {
      setProblem(
        caught instanceof ApiError && !needsRestart(caught)
          ? caught.message
          : "The settings were not saved. Check that Velte is running, then try again.",
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <Section id="pooling" title="Database connections" about={about}>
      <form onSubmit={ask} className="space-y-6">
        <div className="grid gap-6 sm:grid-cols-2">
          <Field
            label="Pool size"
            value={size}
            onChange={setSize}
            range={now.limits.poolSize}
            disabled={locked}
          >
            Database connections the pooler keeps for this project. The session
            port,{" "}
            <span className="font-mono text-foreground">{now.sessionPort}</span>
            , accepts this many at once.
          </Field>
          <Field
            label="Client connection limit"
            value={clients}
            onChange={setClients}
            range={now.limits.maxClients}
            disabled={locked}
          >
            Connections the transaction port,{" "}
            <span className="font-mono text-foreground">
              {now.transactionPort}
            </span>
            , accepts at once. They take turns on the pool.
          </Field>
        </div>
        <div className="border-t pt-4">
          <p className="max-w-[65ch] text-sm leading-6 text-muted-foreground">
            <span className="font-medium text-foreground">
              For a fast application,
            </span>{" "}
            have it keep 5 to 10 connections open instead of opening one for
            each request. Opening a connection takes many times longer than a
            query. On the session port, keep its largest pool at{" "}
            <span className="tabular-nums">{now.poolSize}</span> or below.
          </p>
        </div>
        {order && (
          <p role="alert" className="text-sm text-destructive">
            The client connection limit cannot be lower than the pool size.
          </p>
        )}
        {problem && (
          <p role="alert" className="text-sm text-destructive">
            {problem}
          </p>
        )}
        {!canChange ? (
          <p className="text-[0.8125rem] text-muted-foreground">
            Viewers can see these settings. Owners and developers change them.
          </p>
        ) : !ready ? (
          <p className="text-[0.8125rem] text-muted-foreground">
            These are the saved settings. They can be changed while the project
            is running.
          </p>
        ) : (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <ActionButton
              type="submit"
              busy={saving}
              busyLabel="Saving…"
              icon={<FloppyDiskIcon aria-hidden />}
              disabled={!valid || !changed}
            >
              Save settings
            </ActionButton>
            {changed && !saving && (
              <Button
                type="button"
                variant="ghost"
                onClick={() => {
                  setSize(String(now.poolSize));
                  setClients(String(now.maxClients));
                  setProblem("");
                }}
              >
                Undo changes
              </Button>
            )}
            {!now.live && (
              <p className="text-[0.8125rem] text-muted-foreground">
                The pooler did not answer just now, so these are the saved
                settings.
              </p>
            )}
          </div>
        )}
      </form>
      <Dialog open={asking} onOpenChange={setAsking}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Save and reconnect {name}?</DialogTitle>
            <DialogDescription>
              The pooler closes the database connections it has open, so the new
              limits hold from then on. Applications connect again by
              themselves. A request that is under way at that moment can fail
              once.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>
              Keep the current settings
            </DialogClose>
            <Button onClick={() => void save()}>Save and reconnect</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Section>
  );
}
