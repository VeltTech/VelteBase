"use client";

import { useEffect, useState } from "react";
import { EyeIcon, EyeSlashIcon } from "@phosphor-icons/react";
import { CopyButton, Spinner } from "@/components/bits";
import { useProject } from "@/components/project/project-data";
import { useToast } from "@/components/toast";
import { Button } from "@/components/ui/button";
import { api, ApiError, needsRestart } from "@/lib/api";

export type SecretName = "secret" | "service" | "jwt" | "s3";

export const RESTART = "Restart Velte once to turn this on, then try again.";

/** A secret that stays hidden until an owner asks to see it. Asking is noted
    in the project's activity. */
export function Secret({
  name,
  label,
  about,
  what,
  owner,
  stamp,
}: {
  name: SecretName;
  label: string;
  about: string;
  /** Names the value in the copy message, for example "secret key". */
  what: string;
  owner: boolean;
  /** Changes when the key is replaced, so a shown value is hidden again. */
  stamp?: number;
}) {
  const { ref } = useProject();
  const notify = useToast();
  const [shown, setShown] = useState<{ value: string; stamp?: number } | null>(
    null,
  );
  const [busy, setBusy] = useState(false);
  const value = shown && shown.stamp === stamp ? shown.value : null;

  useEffect(() => {
    if (!value) return;
    const hide = () => setShown(null);
    const onLeave = () => {
      if (document.hidden) hide();
    };
    const timer = window.setTimeout(hide, 60000);
    document.addEventListener("visibilitychange", onLeave);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onLeave);
    };
  }, [value]);

  async function show() {
    setBusy(true);
    try {
      const answer = await api<{ value: string }>(`projects/${ref}/secrets`, {
        post: { name },
      });
      setShown({ value: answer.value, stamp });
    } catch (caught) {
      notify(
        caught instanceof ApiError && !needsRestart(caught)
          ? caught.message
          : "The key could not be shown. " + RESTART,
        "bad",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid grid-cols-1 gap-x-6 gap-y-2 py-3.5 first:pt-0 last:pb-0 md:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <dt>
        <span className="block text-sm font-medium">{label}</span>
        <span className="mt-0.5 block text-[0.8125rem] leading-snug font-normal text-muted-foreground">
          {about}
        </span>
      </dt>
      <dd className="min-w-0 self-start">
        {owner ? (
          <div className="flex min-w-0 items-center gap-1 rounded-md border bg-muted/60 py-0.5 pr-0.5 pl-3">
            <span
              translate="no"
              className={
                value
                  ? "min-w-0 flex-1 font-mono text-[0.8125rem] break-all"
                  : "min-w-0 flex-1 truncate font-mono text-[0.8125rem] text-muted-foreground"
              }
            >
              {value ?? "•".repeat(16)}
            </span>
            {value ? (
              <>
                <CopyButton value={value} what={what} />
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label={"Hide the " + what}
                  className="text-muted-foreground"
                  onClick={() => setShown(null)}
                >
                  <EyeSlashIcon aria-hidden />
                </Button>
              </>
            ) : (
              <Button
                variant="ghost"
                size="sm"
                disabled={busy}
                onClick={show}
                aria-label={"Show the " + what}
              >
                {busy ? <Spinner /> : <EyeIcon aria-hidden />}
                Show
              </Button>
            )}
          </div>
        ) : (
          <p className="text-[0.8125rem] text-muted-foreground">
            Shown to workspace owners only.
          </p>
        )}
      </dd>
    </div>
  );
}
