"use client";

import { useCallback, useEffect, useState } from "react";
import { KeyIcon, XIcon } from "@phosphor-icons/react";
import { ActionButton, CopyButton, Pill, Spinner } from "@/components/bits";
import { useToast } from "@/components/toast";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import { ago } from "@/lib/recovery";

interface Access {
  id: number;
  /** "signin": an agent signed in through the browser; "key": made here. */
  kind: "signin" | "key";
  label: string;
  readOnly: boolean;
  created: number;
  used: number | null;
  email: string;
  mine: boolean;
}

/** Who can use this project's tools from an agent: sign-ins made through
    AgentX and keys made here for scripts. Each can be ended. Owners see
    everyone's; others see their own. */
export function AgentAccess({
  projectRef,
  owner,
}: {
  projectRef: string;
  owner: boolean;
}) {
  const notify = useToast();
  const [listed, setListed] = useState<Access[] | null>(null);
  const [problem, setProblem] = useState("");
  const [looking, setLooking] = useState(true);
  const [label, setLabel] = useState("");
  const [making, setMaking] = useState(false);
  const [made, setMade] = useState<string | null>(null);
  const [ending, setEnding] = useState<number | null>(null);
  // When the list was read, for "last used" times.
  const [now, setNow] = useState(0);
  const path = "projects/" + encodeURIComponent(projectRef) + "/agents";

  const load = useCallback(async () => {
    try {
      const answer = await api<{ agents: Access[] }>(path);
      setListed(answer.agents);
      setNow(Date.now() / 1000);
      setProblem("");
    } catch (caught) {
      setProblem(
        caught instanceof ApiError && caught.status === 404
          ? "Restart Velte once to turn this on."
          : caught instanceof ApiError
            ? caught.message
            : "Velte is not answering.",
      );
    }
  }, [path]);

  useEffect(() => {
    // The list is set when the request answers, not during the effect.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    load();
  }, [load]);

  async function make() {
    setMaking(true);
    try {
      const answer = await api<{ key: string }>(path, {
        post: { label: label.trim() || "Key", readOnly: looking },
      });
      setMade(answer.key);
      setLabel("");
      await load();
    } catch (caught) {
      notify(
        caught instanceof ApiError ? caught.message : "The key was not made.",
        "bad",
      );
    } finally {
      setMaking(false);
    }
  }

  async function end(item: Access) {
    setEnding(item.id);
    try {
      await api(path + "/" + item.id + "/end", { post: {} });
      notify(`Ended “${item.label}”`);
      await load();
    } catch (caught) {
      notify(
        caught instanceof ApiError ? caught.message : "It was not ended.",
        "bad",
      );
    } finally {
      setEnding(null);
    }
  }

  return (
    <div className="grid gap-3">
      <div className="rounded-lg border p-3">
        <p className="text-sm font-medium">Make a key for a script</p>
        <p className="mt-0.5 text-[0.8125rem] text-muted-foreground">
          A script cannot sign in in a browser, so it sends a key instead. The
          key works as you, on this project only, until you end it.
        </p>
        <div className="mt-2.5 flex flex-wrap items-center gap-2">
          <input
            value={label}
            onChange={(event) => setLabel(event.target.value)}
            maxLength={80}
            placeholder="Name, e.g. nightly check"
            aria-label="Key name"
            className="h-8 min-w-0 flex-1 basis-48 rounded-md border bg-background px-2.5 text-sm"
          />
          <ActionButton
            size="sm"
            busy={making}
            busyLabel="Making…"
            icon={<KeyIcon aria-hidden />}
            onClick={make}
          >
            Make key
          </ActionButton>
        </div>
        <label className="mt-2 flex items-center gap-2 text-[0.8125rem]">
          <input
            type="checkbox"
            checked={looking}
            onChange={(event) => setLooking(event.target.checked)}
            className="size-4 accent-primary"
          />
          Looking only: the key cannot change the database
        </label>
        {made ? (
          <div
            role="status"
            className="mt-3 rounded-md border border-hold/35 bg-hold/10 p-2.5"
          >
            <p className="text-[0.8125rem] font-medium">
              Copy the key now. It is not shown again.
            </p>
            <div className="mt-1.5 flex min-w-0 items-center gap-1 rounded-md border bg-background py-0.5 pr-0.5 pl-2.5">
              <span
                translate="no"
                className="min-w-0 flex-1 font-mono text-xs break-all"
              >
                {made}
              </span>
              <CopyButton value={made} what="agent key" />
            </div>
            <p className="mt-1.5 text-xs text-muted-foreground">
              Put it in your script&apos;s environment as VELTE_AGENT_KEY.
            </p>
            <Button
              variant="ghost"
              size="sm"
              className="mt-1 -ml-2"
              onClick={() => setMade(null)}
            >
              Done
            </Button>
          </div>
        ) : null}
      </div>

      <div>
        <p className="text-sm font-medium">Who can use these tools now</p>
        {problem ? (
          <p className="mt-1 text-[0.8125rem] text-muted-foreground">
            {problem}
          </p>
        ) : listed === null ? (
          <p
            role="status"
            className="mt-1 flex items-center gap-2 text-[0.8125rem] text-muted-foreground"
          >
            <Spinner /> Loading…
          </p>
        ) : listed.length === 0 ? (
          <p className="mt-1 text-[0.8125rem] text-muted-foreground">
            No agent is signed in and no key is in use.
            {owner ? "" : " Only your own are listed."}
          </p>
        ) : (
          <ul className="mt-1.5 divide-y rounded-lg border">
            {listed.map((item) => (
              <li
                key={item.id}
                className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2"
              >
                <div className="min-w-0 flex-1 basis-48">
                  <p className="truncate text-sm font-medium">
                    {item.label}
                    <span className="font-normal text-muted-foreground">
                      {item.kind === "key" ? " · key" : " · signed in"}
                    </span>
                  </p>
                  <p className="truncate text-xs text-muted-foreground">
                    {owner && !item.mine ? item.email + " · " : ""}
                    {item.used
                      ? "Last used " + ago(Math.max(0, now - item.used))
                      : "Not used yet"}
                  </p>
                </div>
                <Pill tone={item.readOnly ? "idle" : "hold"}>
                  {item.readOnly ? "Looks only" : "Can change"}
                </Pill>
                <ActionButton
                  variant="ghost"
                  size="sm"
                  busy={ending === item.id}
                  busyLabel="Ending…"
                  icon={<XIcon aria-hidden />}
                  aria-label={`End “${item.label}”`}
                  onClick={() => end(item)}
                >
                  End
                </ActionButton>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
