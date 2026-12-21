"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  CertificateIcon,
  DatabaseIcon,
  FolderOpenIcon,
  MagnifyingGlassIcon,
} from "@phosphor-icons/react";
import { ActionButton, Notice } from "@/components/bits";
import { ImportTracker } from "@/components/project/import-tracker";
import type { ImportJob } from "@/lib/import-progress";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError, needsRestart } from "@/lib/api";
import { regionPattern, type ImportAddress } from "@/lib/import-address";

type Answer = {
  job: ImportJob | null;
  fileCopier?: boolean;
  certificate?: boolean;
  buckets?: number | null;
};

export type ImportRun = {
  stale: boolean;
  job: ImportJob | null;
  /** False only while an older Velte is still running, which could not copy
      files by itself. */
  fileCopier: boolean;
  /** Whether Velte kept the certificate from an earlier import. */
  certificateKept: boolean;
  /** Buckets the database import brought across, once that is known. */
  buckets: number | null;
  /** Why imports cannot be run from this page, when they cannot. */
  unavailable: "restart" | "owner" | null;
  send: (path: string, body: unknown) => Promise<void>;
};

export const running = (job: ImportJob | null) =>
  job !== null && ["checking", "review", "copying"].includes(job.state);

const count = (n: number, noun: string) =>
  n.toLocaleString("en") + " " + noun + (n === 1 ? "" : "s");

/** Follows this project's import while one runs, and starts or answers one.
    `finished` is called once each time an import ends well. */
export function useImportRun(
  ref: string,
  enabled: boolean,
  finished: () => void,
): ImportRun {
  const [answer, setAnswer] = useState<Answer>({ job: null });
  const [unavailable, setUnavailable] =
    useState<ImportRun["unavailable"]>(null);
  const [stale, setStale] = useState(false);
  const [tick, setTick] = useState(0);
  const seen = useRef("");
  const done = useRef(finished);
  useEffect(() => {
    done.current = finished;
  });

  const take = useCallback((next: Answer) => {
    setStale(false);
    setAnswer((before) => ({
      job: next.job,
      fileCopier: next.fileCopier ?? before.fileCopier,
      certificate: next.certificate ?? before.certificate,
      buckets: next.buckets === undefined ? before.buckets : next.buckets,
    }));
    const state = next.job ? next.job.kind + ":" + next.job.state : "";
    if (state !== seen.current) {
      const ended = seen.current !== "" && next.job?.state === "done";
      seen.current = state;
      if (ended) done.current();
    }
  }, []);

  useEffect(() => {
    if (!enabled) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const read = async () => {
      try {
        const next = await api<Answer>("projects/" + ref + "/import");
        if (!active) return;
        setUnavailable(null);
        take(next);
        if (running(next.job)) timer = setTimeout(read, 1000);
      } catch (caught) {
        if (!active) return;
        if (needsRestart(caught)) setUnavailable("restart");
        else if (caught instanceof ApiError && caught.status === 403)
          setUnavailable("owner");
        else {
          setStale(true);
          timer = setTimeout(read, 3000);
        }
      }
    };
    void read();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [ref, enabled, tick, take]);

  const send = useCallback(
    async (path: string, body: unknown) => {
      take(await api<Answer>("projects/" + ref + "/" + path, { post: body }));
      setTick((n) => n + 1);
    },
    [ref, take],
  );

  return {
    job: answer.job,
    stale: stale || !enabled,
    fileCopier: answer.fileCopier ?? true,
    certificateKept: answer.certificate ?? false,
    buckets: answer.buckets ?? null,
    unavailable,
    send,
  };
}

function Fact({
  name,
  note,
  children,
}: {
  name: string;
  /** A plain sentence under the value, for a number that needs explaining. */
  note?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="py-2.5">
      <div className="flex flex-wrap justify-between gap-x-6 gap-y-0.5">
        <dt className="text-sm text-muted-foreground">{name}</dt>
        <dd className="text-right text-sm font-medium break-words">
          {children}
        </dd>
      </div>
      {note && (
        <p className="mt-1 max-w-[65ch] text-xs leading-5 text-muted-foreground">
          {note}
        </p>
      )}
    </div>
  );
}

function sendFailed(caught: unknown) {
  return caught instanceof ApiError && !needsRestart(caught)
    ? caught.message
    : "Velte did not answer. Check that it is running, then try again.";
}

/** Step 2: the password is typed here, Velte checks the source, shows what it
    found, and copies only when told to. */
export function DatabaseImport({
  run,
  source,
  destination,
}: {
  run: ImportRun;
  source: ImportAddress | null;
  destination: string;
}) {
  const password = useRef<HTMLInputElement>(null);
  const file = useRef<HTMLInputElement>(null);
  const pick = useRef<HTMLButtonElement>(null);
  const [certificate, setCertificate] = useState<{
    name: string;
    text: string;
  } | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState<"check" | "copy" | "cancel" | null>(null);
  // A check that is under way is always shown. One that has ended is shown
  // only beside the source it was for.
  const job =
    run.job?.kind === "database" &&
    (!source || running(run.job) || run.job.source === source.ref)
      ? run.job
      : null;

  async function choose(chosen: File | undefined) {
    setProblem("");
    if (!chosen) return setCertificate(null);
    const text = chosen.size <= 7000 ? await chosen.text() : "";
    if (!text.includes("-----BEGIN CERTIFICATE-----")) {
      if (file.current) file.current.value = "";
      setCertificate(null);
      return setProblem(
        "That file is not a certificate. Choose the one downloaded from the source project’s Database Settings.",
      );
    }
    setCertificate({ name: chosen.name, text });
  }

  async function check(event: FormEvent) {
    event.preventDefault();
    const field = password.current;
    if (!field || !field.value || !source) return;
    if (!certificate && !run.certificateKept) {
      setProblem(
        "Choose the database certificate first. It is in the source project’s Database Settings, under SSL Configuration.",
      );
      pick.current?.focus();
      return;
    }
    const typed = field.value;
    // The page keeps no copy once the password is on its way.
    field.value = "";
    setProblem("");
    setBusy("check");
    try {
      await run.send("import", {
        source: source.ref,
        host: source.host,
        password: typed,
        ...(certificate ? { certificate: certificate.text } : {}),
      });
    } catch (caught) {
      setProblem(sendFailed(caught));
    } finally {
      setBusy(null);
    }
  }

  async function decide(copy: boolean) {
    setProblem("");
    setBusy(copy ? "copy" : "cancel");
    try {
      await run.send("import/decision", { copy });
    } catch (caught) {
      setProblem(sendFailed(caught));
    } finally {
      setBusy(null);
    }
  }

  if (
    job &&
    (job.state === "checking" ||
      job.state === "copying" ||
      job.state === "done" ||
      (!source && job.state !== "review"))
  )
    return <ImportTracker job={job} stale={run.stale} />;

  if (job?.state === "review" && job.plan)
    return (
      <ImportTracker job={job} stale={run.stale}>
        <div className="space-y-4">
          <dl className="divide-y border-y">
            <Fact name="Cloud source">
              <span className="font-mono">{job.plan.source}</span> · PostgreSQL{" "}
              {job.plan.version}, read only
            </Fact>
            <Fact name="Copied into">{destination}</Fact>
            <Fact name="Schemas">{job.plan.schemas.join(", ")}</Fact>
            <Fact name="Tables">
              {count(job.plan.tables, "table")},{" "}
              {count(job.plan.sequences, "sequence")}
            </Fact>
            {job.plan.extensions?.length ? (
              <Fact name="Extensions">
                {job.plan.extensions.join(", ")}, turned on first
              </Fact>
            ) : null}
            <Fact
              name="Supabase Auth accounts"
              note={
                job.plan.users
                  ? "Copied with their sign-in methods, so people keep their passwords."
                  : "This project has no accounts in Supabase’s own sign-in service. Users your app keeps in its own tables are copied with those tables."
              }
            >
              {job.plan.users ? job.plan.users.toLocaleString("en") : "None"}
            </Fact>
            <Fact
              name="Supabase Storage"
              note={[
                job.plan.buckets
                  ? ""
                  : "This project has no file buckets in Supabase Storage. Files your app keeps in another service, such as its own S3 bucket, are not part of this import and stay where they are.",
                ...Object.entries(job.plan.otherBuckets ?? {}).map(
                  ([kind, n]) =>
                    count(n, kind + " bucket") +
                    (n === 1 ? " is" : " are") +
                    " not copied.",
                ),
                ...(job.plan.leftOut ?? []),
              ]
                .filter(Boolean)
                .join(" ")}
            >
              {job.plan.buckets
                ? count(job.plan.buckets, "bucket") +
                  ", " +
                  count(job.plan.files, "file") +
                  " to copy in step 3"
                : "No buckets"}
            </Fact>
          </dl>
          <Notice title="Use a trusted source and keep a backup" tone="hold">
            Imported SQL runs in this project. This is a one-time copy: the
            cloud project stays online and later changes are not brought across.
            Pause writes before the final migration.
          </Notice>
          {problem && (
            <p role="alert" className="text-sm text-destructive">
              {problem}
            </p>
          )}
          <div className="flex flex-wrap items-center gap-3">
            <ActionButton
              busy={busy === "copy"}
              busyLabel="Starting the copy…"
              disabled={busy !== null}
              icon={<DatabaseIcon aria-hidden />}
              onClick={() => void decide(true)}
            >
              Copy the database
            </ActionButton>
            <Button
              variant="outline"
              disabled={busy !== null}
              onClick={() => void decide(false)}
            >
              Cancel
            </Button>
          </div>
          <p className="text-xs leading-5 text-muted-foreground">
            Nothing has been written yet. The check closes itself after 10
            minutes without an answer.
          </p>
        </div>
      </ImportTracker>
    );

  if (!source) return null;
  return (
    <form onSubmit={check} autoComplete="off" className="space-y-4">
      {job && <ImportTracker job={job} />}
      <div className="space-y-2">
        <Label htmlFor="source-password">Cloud database password</Label>
        <Input
          id="source-password"
          ref={password}
          type="password"
          autoComplete="off"
          required
          maxLength={1024}
          className="max-w-sm"
          aria-describedby="source-password-note"
        />
        <p
          id="source-password-note"
          className="text-xs leading-5 text-muted-foreground"
        >
          Used for this import only. It goes to Velte on this computer, which
          connects to the cloud database with it and keeps no copy.
        </p>
      </div>
      <div className="space-y-2">
        <Label htmlFor="source-certificate">Database certificate</Label>
        <div className="flex flex-wrap items-center gap-3">
          <input
            id="source-certificate"
            ref={file}
            type="file"
            accept=".crt,.pem,.cer"
            className="sr-only"
            aria-describedby="source-certificate-note"
            onChange={(e) => void choose(e.target.files?.[0])}
          />
          <Button
            ref={pick}
            type="button"
            variant="outline"
            size="sm"
            onClick={() => file.current?.click()}
          >
            <CertificateIcon aria-hidden />
            {certificate || run.certificateKept
              ? "Choose another file"
              : "Choose the file"}
          </Button>
          {certificate ? (
            <span className="font-mono text-xs break-all">
              {certificate.name}
            </span>
          ) : (
            run.certificateKept && (
              <span className="text-xs text-ok">
                Velte kept the one from your last import and will use it.
              </span>
            )
          )}
        </div>
        <p
          id="source-certificate-note"
          className="max-w-[65ch] text-xs leading-5 text-muted-foreground"
        >
          Supabase signs its databases with its own certificate, so Velte needs
          it to prove it is talking to yours. Download it from the source
          project’s Database Settings, under SSL Configuration. You choose it
          once: Velte keeps it for later imports.
        </p>
      </div>
      {problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
      <ActionButton
        type="submit"
        busy={busy === "check"}
        busyLabel="Starting the check…"
        icon={<MagnifyingGlassIcon aria-hidden />}
      >
        Check the source
      </ActionButton>
    </form>
  );
}

/** Step 3: the files of the buckets the database import created. */
export function FileImport({
  run,
  source,
  region,
  setRegion,
}: {
  run: ImportRun;
  source: string;
  region: string;
  setRegion: (value: string) => void;
}) {
  const keyId = useRef<HTMLInputElement>(null);
  const secret = useRef<HTMLInputElement>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const job = run.job?.kind === "files" ? run.job : null;
  const valid = regionPattern.test(region);

  async function copy(event: FormEvent) {
    event.preventDefault();
    if (!keyId.current?.value || !secret.current?.value || !valid) return;
    const body = {
      source,
      region,
      keyId: keyId.current.value,
      secret: secret.current.value,
    };
    keyId.current.value = "";
    secret.current.value = "";
    setProblem("");
    setBusy(true);
    try {
      await run.send("import/files", body);
    } catch (caught) {
      setProblem(sendFailed(caught));
    } finally {
      setBusy(false);
    }
  }

  if (run.buckets === 0 && job?.state !== "copying")
    return (
      <div role="status" className="max-w-[65ch] space-y-1.5 text-sm leading-6">
        <p>
          Nothing to copy. The cloud project had no file buckets in Supabase
          Storage.
        </p>
        <p className="text-muted-foreground">
          Files your app keeps in another service, such as its own S3 bucket,
          are not part of this import. They stay where they are, and your app
          keeps reading them from there.
        </p>
      </div>
    );

  if (job?.state === "copying")
    return (
      <div className="mt-4 space-y-3">
        <ImportTracker job={job} stale={run.stale} />
        <p className="text-sm text-muted-foreground">
          Each file is copied and then read back to check it. A file already
          here is compared and never replaced, and nothing is deleted.
        </p>
      </div>
    );

  return (
    <form onSubmit={copy} autoComplete="off" className="mt-4 space-y-4">
      {!run.fileCopier && (
        <Notice title="Restart Velte once to copy files here" tone="hold">
          Velte now copies files itself, with nothing else to install. The copy
          of Velte that is running was started before that. Restart it, then
          copy the files here.
        </Notice>
      )}
      {job?.state === "failed" && <ImportTracker job={job} />}
      {job?.state === "done" &&
        job.lines.includes("No imported buckets to copy.") && (
          <p role="status" className="text-sm text-muted-foreground">
            There are no imported buckets, so there is nothing to copy.
          </p>
        )}
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-2 sm:col-span-2">
          <Label htmlFor="storage-region">Cloud S3 region</Label>
          <Input
            id="storage-region"
            value={region}
            className="max-w-sm"
            placeholder="e.g. eu-west-3"
            required
            aria-invalid={Boolean(region) && !valid}
            onChange={(e) => setRegion(e.target.value.trim())}
          />
          {region && !valid && (
            <p role="alert" className="text-sm text-destructive">
              Use the region listed in the cloud S3 settings.
            </p>
          )}
        </div>
        <div className="space-y-2">
          <Label htmlFor="storage-key">S3 access key ID</Label>
          <Input
            id="storage-key"
            ref={keyId}
            type="password"
            autoComplete="off"
            required
            maxLength={512}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="storage-secret">S3 secret access key</Label>
          <Input
            id="storage-secret"
            ref={secret}
            type="password"
            autoComplete="off"
            required
            maxLength={512}
          />
        </div>
      </div>
      <p className="max-w-[65ch] text-sm leading-6 text-muted-foreground">
        Make temporary keys under Storage → S3 Configuration in the cloud
        project. Velte reads each file from the cloud once, which may add cloud
        transfer charges, then reads its own copy back to check it. A file
        already here is compared and never replaced. Revoke the keys when this
        is done.
      </p>
      {problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
      <ActionButton
        type="submit"
        variant="outline"
        busy={busy}
        busyLabel="Starting the copy…"
        disabled={(Boolean(region) && !valid) || !run.fileCopier}
        icon={<FolderOpenIcon aria-hidden />}
      >
        Copy the files
      </ActionButton>
    </form>
  );
}
