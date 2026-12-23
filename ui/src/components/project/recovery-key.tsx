"use client";

import { useRef, useState, type ComponentProps } from "react";
import {
  CheckCircleIcon,
  DownloadSimpleIcon,
  KeyIcon,
  UploadSimpleIcon,
} from "@phosphor-icons/react";
import { ActionButton, Notice, Section } from "@/components/bits";
import { useToast } from "@/components/toast";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import type { KeyDraft, Protection } from "@/lib/recovery";

/** A recovery kit is a few hundred bytes of text. */
const KIT_BYTES = 64 * 1024;

/**
 * Hands a recovery kit to the page as the text of a file the person picks.
 * The kit holds the key that reads every recovery set, so it is never typed,
 * never pasted into an address and never kept by the page longer than the
 * request that needs it.
 */
export function KitPicker({
  children,
  onKit,
  onRefused,
  busy = false,
  busyLabel = "Reading the kit…",
  disabled,
  variant = "outline",
}: {
  children: string;
  onKit: (text: string, name: string) => void;
  onRefused: (why: string) => void;
  busy?: boolean;
  busyLabel?: string;
  disabled?: boolean;
  variant?: ComponentProps<typeof Button>["variant"];
}) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={input}
        type="file"
        accept=".txt,text/plain"
        hidden
        onChange={async (event) => {
          const file = event.target.files?.[0];
          // The same file can be chosen again after a refusal.
          event.target.value = "";
          if (!file) return;
          if (file.size > KIT_BYTES) {
            onRefused("That file is too large to be a recovery kit.");
            return;
          }
          try {
            onKit(await file.text(), file.name);
          } catch {
            onRefused("That file could not be read. Choose it again.");
          }
        }}
      />
      <ActionButton
        type="button"
        variant={variant}
        busy={busy}
        busyLabel={busyLabel}
        disabled={disabled}
        icon={<UploadSimpleIcon aria-hidden />}
        onClick={() => input.current?.click()}
      >
        {children}
      </ActionButton>
    </>
  );
}

/** Saves text as a file through the browser's own download. */
function save(text: string, name: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10000);
}

const said = (caught: unknown, otherwise: string) =>
  caught instanceof ApiError ? caught.message : otherwise;

/**
 * The installation's recovery key, set up and replaced from here.
 *
 * New keys come into use in two steps. The first makes the kit and saves it
 * as a file; nothing on the Velte computer changes. The second takes that
 * saved file back, and only then are recovery sets sealed for the new key.
 * A kit that was never saved can therefore never be the key in use.
 */
export function RecoveryKeyPanel({
  keys,
  owner,
  onChanged,
}: {
  keys: Protection["keys"];
  owner: boolean;
  onChanged: () => void;
}) {
  const [asking, setAsking] = useState(false);
  const [earlier, setEarlier] = useState<{ text: string; name: string } | null>(
    null,
  );
  const [draft, setDraft] = useState<KeyDraft | null>(null);
  const [making, setMaking] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [refusal, setRefusal] = useState("");
  const [justDone, setJustDone] = useState(false);
  const notify = useToast();

  function reset() {
    setAsking(false);
    setEarlier(null);
    setDraft(null);
    setRefusal("");
  }

  async function make() {
    setMaking(true);
    setRefusal("");
    setJustDone(false);
    try {
      const made = await api<KeyDraft>("recovery/keys/draft", {
        post: earlier ? { previousKit: earlier.text } : {},
      });
      setDraft(made);
      setAsking(false);
      save(made.kit, made.filename);
    } catch (caught) {
      setRefusal(said(caught, "The recovery kit was not made. Try again."));
    } finally {
      setMaking(false);
    }
  }

  async function confirm(text: string) {
    if (!draft) return;
    setConfirming(true);
    setRefusal("");
    try {
      await api("recovery/keys/confirm", {
        post: {
          token: draft.token,
          kit: text,
          timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        },
      });
      reset();
      setJustDone(true);
      notify("Recovery key is in use");
      onChanged();
    } catch (caught) {
      setRefusal(said(caught, "The kit was not confirmed. Try again."));
    } finally {
      setConfirming(false);
    }
  }

  const where = !keys.ready
    ? "Backups require a confirmed recovery key."
    : keys.lent
      ? `Recovery sets are sealed for key ${keys.key}. Its reading key is on this computer for the restore that is running, and is taken off again when that ends.`
      : keys.identityHere
        ? `Recovery sets are sealed for key ${keys.key}. The key that reads them is kept on this computer, beside what it protects.`
        : `Recovery sets are sealed for key ${keys.key}. The key that reads them is in the recovery kit, kept away from this computer. A restore asks for the kit file.`;

  return (
    <Section
      id="recovery-key"
      title="Recovery key"
      about={keys.ready
        ? "Keep copies of your recovery kit away from this server and your backups."
        : "First, download your recovery kit. Confirm the saved file here to enable backups. Keep copies off this server, separate from your backups."
      }
      action={
        owner && !draft && !asking ? (
          keys.ready ? (
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setRefusal("");
                setJustDone(false);
                setAsking(true);
              }}
            >
              <KeyIcon aria-hidden /> Replace key
            </Button>
          ) : (
            <ActionButton
              type="button"
              busy={making}
              busyLabel="Making the kit…"
              icon={<KeyIcon aria-hidden />}
              onClick={make}
            >
              Set up recovery key
            </ActionButton>
          )
        ) : null
      }
    >
      <p className="max-w-[70ch] text-sm">{where}</p>
      {!owner && !keys.ready ? (
        <p className="mt-2 text-sm text-muted-foreground">
          A workspace owner sets it up.
        </p>
      ) : null}
      {justDone ? (
        <p
          role="status"
          className="mt-3 flex max-w-[70ch] items-start gap-2 text-sm"
        >
          <CheckCircleIcon
            aria-hidden
            weight="fill"
            className="mt-0.5 size-4 shrink-0 text-ok"
          />
          The new key is in use. Move the kit file off this computer now and
          keep a second copy: without it no recovery set can be opened.
        </p>
      ) : null}

      {asking && (
        <div className="mt-4 max-w-[70ch] space-y-3 rounded-lg border p-4 text-sm">
          <p className="font-medium">Replace the recovery key</p>
          <p className="text-muted-foreground">
            Sets made from now on are sealed for a new key with a new kit. Sets
            already made stay sealed for key {keys.key}.
          </p>
          {!keys.identityHere || keys.lent ? (
            <div className="space-y-2">
              <p className="text-muted-foreground">
                If you have the kit for key {keys.key}, choose it and the new
                kit will open the earlier sets as well. Without it, keep that
                kit: only it opens them.
              </p>
              <div className="flex flex-wrap items-center gap-3">
                <KitPicker
                  onKit={(text, name) => {
                    setRefusal("");
                    setEarlier({ text, name });
                  }}
                  onRefused={setRefusal}
                >
                  {earlier ? "Choose a different kit" : "Choose the current kit"}
                </KitPicker>
                {earlier ? (
                  <span className="text-muted-foreground [overflow-wrap:anywhere]">
                    {earlier.name} will be carried into the new kit
                  </span>
                ) : null}
              </div>
            </div>
          ) : null}
          <div className="flex flex-wrap gap-3 pt-1">
            <ActionButton
              type="button"
              busy={making}
              busyLabel="Making the kit…"
              icon={<KeyIcon aria-hidden />}
              onClick={make}
            >
              Make the new kit
            </ActionButton>
            <Button type="button" variant="ghost" onClick={reset}>
              Cancel
            </Button>
          </div>
        </div>
      )}

      {draft && (
        <div className="mt-4 max-w-[70ch] space-y-4 rounded-lg border p-4 text-sm">
          <p className="font-medium">
            Two steps, and the new key ({draft.key}) is in use
          </p>
          <ol className="space-y-4">
            <li className="space-y-2">
              <p>
                <span className="font-medium">1. Save the kit.</span> It was
                saved by your browser as{" "}
                <span className="font-mono text-[0.8125rem] [overflow-wrap:anywhere]">
                  {draft.filename}
                </span>
                , usually in Downloads.
              </p>
              <Button
                type="button"
                variant="outline"
                onClick={() => save(draft.kit, draft.filename)}
              >
                <DownloadSimpleIcon aria-hidden /> Save it again
              </Button>
            </li>
            <li className="space-y-2">
              <p>
                <span className="font-medium">
                  2. Choose the file you just saved.
                </span>{" "}
                That shows Velte the kit really is in your hands. Until you
                do, nothing has changed and the{" "}
                {draft.replaces ? "current key stays in use" : "key is not in use"}
                .
              </p>
              <KitPicker
                variant="default"
                busy={confirming}
                busyLabel="Checking the kit…"
                onKit={(text) => confirm(text)}
                onRefused={setRefusal}
              >
                Choose the saved kit
              </KitPicker>
            </li>
          </ol>
          {draft.notCarried.length ? (
            <Notice tone="hold" title="Keep the kit you already have">
              Sets made until now stay sealed for key{" "}
              {draft.notCarried.join(", ")}. The new kit does not open them.
            </Notice>
          ) : null}
          <Button type="button" variant="ghost" onClick={reset}>
            Cancel, and keep things as they are
          </Button>
        </div>
      )}

      {refusal ? (
        <p role="alert" className="mt-3 max-w-[70ch] text-sm text-bad">
          {refusal}
        </p>
      ) : null}
    </Section>
  );
}
