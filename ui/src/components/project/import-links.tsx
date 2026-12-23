"use client";

import { useState } from "react";
import { CheckCircleIcon, LinkIcon } from "@phosphor-icons/react";
import { Notice, Section, Spinner } from "@/components/bits";
import { useToast } from "@/components/toast";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { usePoll } from "@/hooks/use-poll";
import { api, ApiError, needsRestart } from "@/lib/api";

type Place = {
  schema: string;
  table: string;
  column: string;
  rows: number;
  signed?: number;
};

export type LinkReport = {
  source: string;
  from: string;
  to: string;
  places: Place[];
  rows: number;
};

const count = (n: number, one: string, many = one + "s") =>
  n.toLocaleString() + " " + (n === 1 ? one : many);

/** Which columns still link to the cloud project's files. Counted again when
    the page comes back, and after each file copy. */
export function useFileLinks(ref: string, key: string | null) {
  return usePoll<LinkReport>(
    key && "links:" + ref + ":" + key,
    () => api<LinkReport>(`projects/${ref}/import/links`),
    300000,
  );
}

/** Step 4 of an import: point the links the rows hold at this project. */
export function FileLinks({
  projectRef,
  links,
  imported,
  filesReady,
  owner,
}: {
  projectRef: string;
  links: ReturnType<typeof useFileLinks>;
  imported: boolean;
  filesReady: boolean;
  owner: boolean;
}) {
  const notify = useToast();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<number | null>(null);
  const { data, error, loading } = links;
  const verified = data?.rows === 0 && !error;
  const signed = data?.places.reduce((sum, p) => sum + (p.signed ?? 0), 0) ?? 0;

  async function update() {
    if (!filesReady || error || !data?.rows) return;
    setBusy(true);
    try {
      const answer = await api<{ rows: number }>(
        `projects/${projectRef}/import/links`,
        { post: {} },
      );
      setDone(answer.rows);
      setAsking(false);
      notify("Updated " + count(answer.rows, "link"));
      await links.refresh();
    } catch (caught) {
      notify(
        caught instanceof ApiError && !needsRestart(caught)
          ? caught.message
          : "Restart Velte once to update links from this page.",
        "bad",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <Section
      id="step-links"
      className="scroll-mt-20 lg:scroll-mt-0"
      title={verified ? "4. File links verified" : "4. Update file links"}
      action={verified ? (
        <CheckCircleIcon className="size-5 text-ok" aria-hidden />
      ) : (
        <LinkIcon className="size-5 text-muted-foreground" aria-hidden />
      )}
    >
      {(!imported || (data && data.rows > 0 && !error)) && (
        <p className="max-w-[80ch] text-sm leading-6 text-muted-foreground">
          Check for file links in imported rows and point them at the copies in this project.
        </p>
      )}
      {!imported ? (
        <p className="mt-2 text-xs text-muted-foreground">
          This opens once the database has been imported.
        </p>
      ) : !owner ? (
        <p className="mt-2 text-xs text-muted-foreground">
          Links are updated by workspace owners.
        </p>
      ) : error && needsRestart(error) ? (
        <Notice
          className="mt-4"
          tone="hold"
          title="Restart Velte once to update links from this page"
        >
          Then open Import data again.
        </Notice>
      ) : loading ? (
        <p
          role="status"
          className="mt-4 flex items-center gap-2 text-sm text-muted-foreground"
        >
          <Spinner /> Looking through your tables…
        </p>
      ) : error ? (
        <Notice className="mt-4" title="The tables could not be read">
          {error.message}{" "}
          <button
            type="button"
            className="underline underline-offset-4"
            onClick={() => void links.refresh()}
          >
            Try again
          </button>
        </Notice>
      ) : data && data.rows === 0 ? (
        <p role="status" className="text-sm">
          {done
            ? "Updated " +
              count(done, "link") +
              ". No cloud file links remain."
            : "No cloud file links found. No changes needed."}
        </p>
      ) : data ? (
        <div className="mt-4 space-y-4">
          <p className="text-sm">
            <span className="font-medium">
              {count(data.rows, "value")} in{" "}
              {count(data.places.length, "column")}
            </span>{" "}
            link to the cloud project&apos;s files.
          </p>
          <dl className="space-y-1 font-mono text-xs">
            <div className="flex flex-wrap gap-x-2">
              <dt className="text-muted-foreground">From</dt>
              <dd className="break-all">{data.from}…</dd>
            </div>
            <div className="flex flex-wrap gap-x-2">
              <dt className="text-muted-foreground">To</dt>
              <dd className="break-all">{data.to}…</dd>
            </div>
          </dl>
          <div className="overflow-x-auto rounded-lg border">
            <table className="w-full text-sm">
              <thead className="bg-muted/40 text-left text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="px-3 py-2 font-medium">
                    Table
                  </th>
                  <th scope="col" className="px-3 py-2 font-medium">
                    Column
                  </th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">
                    Rows
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {data.places.map((p) => (
                  <tr key={p.schema + "." + p.table + "." + p.column}>
                    <td className="px-3 py-2 font-mono text-xs" translate="no">
                      {p.schema}.{p.table}
                    </td>
                    <td className="px-3 py-2 font-mono text-xs" translate="no">
                      {p.column}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">
                      {p.rows.toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {signed > 0 && (
            <p className="text-xs leading-5 text-muted-foreground">
              {count(signed, "value")} {signed === 1 ? "is a" : "are"} signed
              link{signed === 1 ? "" : "s"} for private files. Those stop
              working after the change, as they would have expired anyway: your
              app makes new ones.
            </p>
          )}
          {filesReady ? (
            <Button size="sm" onClick={() => setAsking(true)}>
              Update {count(data.rows, "link")}
            </Button>
          ) : (
            <p className="text-xs text-muted-foreground">
              Copy the storage files first, so the new links find them.
            </p>
          )}
        </div>
      ) : null}

      <Dialog open={asking} onOpenChange={(open) => !busy && setAsking(open)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Update {count(data?.rows ?? 0, "link")}?</DialogTitle>
            <DialogDescription>
              Every link to the cloud project&apos;s files, in{" "}
              {count(data?.places.length ?? 0, "column")}, changes to this
              project&apos;s address in one step. Nothing else in those rows
              changes, and triggers and webhooks do not run. To go back, restore
              a backup made before.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => setAsking(false)}
            >
              Cancel
            </Button>
            <Button disabled={busy || !filesReady || Boolean(error) || !data?.rows} onClick={() => void update()}>
              {busy ? <Spinner /> : null}
              Update links
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </Section>
  );
}
