"use client";

import {
  useCallback,
  useEffect,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { useSearchParams } from "next/navigation";
import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import {
  ArrowLeftIcon,
  DownloadSimpleIcon,
  LightningIcon,
  PlusIcon,
  SignInIcon,
  SignOutIcon,
  UploadSimpleIcon,
  UserPlusIcon,
} from "@phosphor-icons/react";
import { ActionButton, Notice, Pill } from "@/components/bits";
import { Mark } from "@/components/mark";
import { useToast } from "@/components/toast";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  api,
  ApiError,
  projectPath,
  type Connection,
  type Project,
} from "@/lib/api";

interface Job {
  id: string;
  title: string;
}
interface Account {
  id: string;
  email: string;
}

// Stored names start with a random ID so two uploads never collide.
const shown = (name: string) => /^[0-9a-f-]{36}-(.+)$/.exec(name)?.[1] ?? name;

const said = (caught: unknown) =>
  caught instanceof Error && caught.message
    ? caught.message
    : "That did not work. Try again.";

function Panel({
  title,
  uses,
  about,
  children,
}: {
  title: string;
  uses: string[];
  about: string;
  children: ReactNode;
}) {
  return (
    <section className="flex flex-col rounded-lg border bg-card p-5 sm:p-6">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="mr-1 text-base font-semibold">{title}</h2>
        {uses.map((service) => (
          <Pill key={service} tone="idle">
            {service}
          </Pill>
        ))}
      </div>
      <p className="mt-1.5 text-sm text-muted-foreground">{about}</p>
      <div className="mt-5 flex flex-1 flex-col">{children}</div>
    </section>
  );
}

function Workspace({
  project,
  connection,
}: {
  project: Project;
  connection: Connection;
}) {
  const notify = useToast();
  // This talks straight to the project, exactly as your own app would.
  const [client] = useState<SupabaseClient>(() =>
    createClient(connection.url, connection.anonKey, {
      auth: { persistSession: false, detectSessionInUrl: false },
    }),
  );
  const [account, setAccount] = useState<Account | null>(null);
  const [busy, setBusy] = useState("");
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [files, setFiles] = useState<string[] | null>(null);
  const [answer, setAnswer] = useState("");

  const loadJobs = useCallback(async () => {
    const { data, error } = await client
      .from("pilot_jobs")
      .select("id,title")
      .order("title");
    if (error) throw error;
    setJobs(data as Job[]);
  }, [client]);

  const loadFiles = useCallback(
    async (owner: string) => {
      const { data, error } = await client.storage
        .from("pilot-files")
        .list(owner);
      if (error) throw error;
      setFiles(data.map((file) => file.name));
    },
    [client],
  );

  // Once signed in, list this account's rows and files and listen for changes.
  const owner = account?.id;
  useEffect(() => {
    if (!owner) return;
    // State is set when the request answers, not during the effect itself.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    Promise.all([loadJobs(), loadFiles(owner)]).catch((caught) =>
      notify(said(caught), "bad"),
    );
    const channel = client
      .channel("sample-" + crypto.randomUUID())
      .on(
        "postgres_changes",
        {
          event: "*",
          schema: "public",
          table: "pilot_jobs",
          filter: "owner_id=eq." + owner,
        },
        () => {
          loadJobs().catch(() => {});
        },
      )
      .subscribe();
    return () => {
      client.removeChannel(channel);
    };
  }, [owner, client, loadJobs, loadFiles, notify]);

  /** Run one action, showing its button as busy and any failure as a toast. */
  async function run(name: string, work: () => Promise<void>) {
    setBusy(name);
    try {
      await work();
    } catch (caught) {
      notify(said(caught), "bad");
    } finally {
      setBusy("");
    }
  }

  function signIn(
    creating: boolean,
    credentials: { email: string; password: string },
    name: string,
  ) {
    run(name, async () => {
      const { data, error } = creating
        ? await client.auth.signUp(credentials)
        : await client.auth.signInWithPassword(credentials);
      if (error) throw error;
      if (!data.session || !data.user) {
        notify("Check your email to confirm the account, then sign in.");
        return;
      }
      await client.realtime.setAuth(data.session.access_token);
      setAccount({ id: data.user.id, email: data.user.email ?? "" });
      notify(creating ? "Account created" : "Signed in");
    });
  }

  /** Make a throwaway account, so nobody has to invent a password. */
  function quickStart() {
    signIn(
      true,
      {
        email: `tester-${crypto.randomUUID().slice(0, 8)}@example.test`,
        password: crypto.randomUUID() + crypto.randomUUID().slice(0, 8),
      },
      "quick",
    );
  }

  function enter(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const submitter = (event.nativeEvent as SubmitEvent)
      .submitter as HTMLButtonElement | null;
    const creating = submitter?.value === "signup";
    const fields = new FormData(event.currentTarget);
    signIn(
      creating,
      {
        email: String(fields.get("email") ?? ""),
        password: String(fields.get("password") ?? ""),
      },
      creating ? "signup" : "signin",
    );
  }

  function addJob(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const title = String(new FormData(form).get("title") ?? "").trim();
    if (!title) return;
    run("job", async () => {
      const { error } = await client.from("pilot_jobs").insert({ title });
      if (error) throw error;
      form.reset();
      await loadJobs();
      notify("Job saved");
    });
  }

  function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const file = new FormData(form).get("file");
    if (!(file instanceof File) || !file.name || !account) return;
    run("upload", async () => {
      const { error } = await client.storage
        .from("pilot-files")
        .upload(`${account.id}/${crypto.randomUUID()}-${file.name}`, file);
      if (error) throw error;
      form.reset();
      await loadFiles(account.id);
      notify("File uploaded");
    });
  }

  function download(name: string) {
    if (!account) return;
    run("download:" + name, async () => {
      const { data, error } = await client.storage
        .from("pilot-files")
        .download(`${account.id}/${name}`);
      if (error) throw error;
      const link = URL.createObjectURL(data);
      const anchor = document.createElement("a");
      anchor.href = link;
      anchor.download = shown(name);
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(link), 30000);
    });
  }

  function invoke() {
    run("function", async () => {
      const { data, error } = await client.functions.invoke("pilot-status", {
        body: {},
      });
      if (error) throw error;
      setAnswer(
        `The function answered "${data.status}" and recognised you as user ${data.user_id}.`,
      );
    });
  }

  function leave() {
    run("leave", async () => {
      await client.auth.signOut({ scope: "local" });
      setAccount(null);
      setJobs(null);
      setFiles(null);
      setAnswer("");
      notify("Signed out of the sample app");
    });
  }

  if (!account)
    return (
      <section className="mx-auto mt-8 w-full max-w-md rounded-lg border bg-card p-6">
        <h2 className="text-lg font-medium">Try it with a test account</h2>
        <p className="mt-1.5 text-sm text-muted-foreground">
          The sample app has its own users, separate from your Velte sign-in,
          because that is how your own app&apos;s users will work. One click
          makes a throwaway user in {project.name} and signs it in. There is no
          password for you to choose or remember.
        </p>
        <ActionButton
          className="mt-5"
          busy={busy === "quick"}
          busyLabel="Making the account…"
          icon={<UserPlusIcon aria-hidden />}
          disabled={busy !== ""}
          onClick={quickStart}
        >
          Start with a test account
        </ActionButton>
        <details className="group mt-6 border-t pt-4">
          <summary className="rounded text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring/60">
            Use an email and password instead
          </summary>
          <p className="mt-2 text-sm text-muted-foreground">
            Sign in to an application account you made here before, or create
            one with any email address and a password of at least 12 characters.
          </p>
          <form onSubmit={enter} className="mt-5 flex flex-col gap-5">
            <div className="flex flex-col gap-2">
              <Label htmlFor="app-email">Email address</Label>
              <Input
                id="app-email"
                name="email"
                type="email"
                autoComplete="off"
                spellCheck={false}
                required
              />
            </div>
            <div className="flex flex-col gap-2">
              <Label htmlFor="app-password">Password</Label>
              <Input
                id="app-password"
                name="password"
                type="password"
                autoComplete="off"
                minLength={12}
                required
              />
            </div>
            <div className="flex flex-wrap gap-2">
              <ActionButton
                type="submit"
                value="signin"
                busy={busy === "signin"}
                busyLabel="Signing in…"
                icon={<SignInIcon aria-hidden />}
                disabled={busy !== ""}
              >
                Sign in
              </ActionButton>
              <ActionButton
                type="submit"
                value="signup"
                variant="outline"
                busy={busy === "signup"}
                busyLabel="Creating…"
                icon={<UserPlusIcon aria-hidden />}
                disabled={busy !== ""}
              >
                Create account
              </ActionButton>
            </div>
          </form>
        </details>
      </section>
    );

  return (
    <>
      <div className="mt-8 flex flex-wrap items-center justify-between gap-x-6 gap-y-3 rounded-lg border bg-card px-5 py-3.5">
        <p className="min-w-0 text-sm">
          <span className="text-muted-foreground">Signed in to the app as</span>{" "}
          <span className="font-medium break-all">{account.email}</span>
        </p>
        <Button
          variant="outline"
          size="sm"
          disabled={busy !== ""}
          onClick={leave}
        >
          <SignOutIcon aria-hidden />
          Sign out of the sample app
        </Button>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Panel
          title="My jobs"
          uses={["Database", "Realtime"]}
          about="Each row belongs to the account that added it. The access rules hide it from every other account, and Realtime refreshes this list when a row changes."
        >
          <form onSubmit={addJob} className="flex items-end gap-2">
            <div className="flex min-w-0 flex-1 flex-col gap-2">
              <Label htmlFor="job-title">Job title</Label>
              <Input id="job-title" name="title" maxLength={150} required />
            </div>
            <ActionButton
              type="submit"
              busy={busy === "job"}
              busyLabel="Adding…"
              icon={<PlusIcon aria-hidden weight="bold" />}
              disabled={busy !== ""}
            >
              Add job
            </ActionButton>
          </form>
          <div className="mt-5" aria-live="polite">
            {jobs === null ? (
              <Skeleton className="h-10" />
            ) : !jobs.length ? (
              <p className="rounded-lg border border-dashed px-4 py-5 text-center text-sm text-muted-foreground">
                No jobs yet. Add one to write your first row.
              </p>
            ) : (
              <ul className="divide-y rounded-lg border">
                {jobs.map((job) => (
                  <li
                    key={job.id}
                    className="px-3.5 py-2.5 text-sm break-words"
                  >
                    {job.title}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Panel>

        <Panel
          title="Private files"
          uses={["Storage"]}
          about="Files go into a folder named after your account. The storage rules refuse anyone else who asks for them."
        >
          <form onSubmit={upload} className="flex items-end gap-2">
            <div className="flex min-w-0 flex-1 flex-col gap-2">
              <Label htmlFor="attachment">File to upload</Label>
              <Input
                id="attachment"
                name="file"
                type="file"
                required
                className="py-1.5 md:py-1"
              />
            </div>
            <ActionButton
              type="submit"
              busy={busy === "upload"}
              busyLabel="Uploading…"
              icon={<UploadSimpleIcon aria-hidden />}
              disabled={busy !== ""}
            >
              Upload
            </ActionButton>
          </form>
          <div className="mt-5" aria-live="polite">
            {files === null ? (
              <Skeleton className="h-10" />
            ) : !files.length ? (
              <p className="rounded-lg border border-dashed px-4 py-5 text-center text-sm text-muted-foreground">
                No files yet. Upload any small file to try it.
              </p>
            ) : (
              <ul className="divide-y rounded-lg border">
                {files.map((name) => (
                  <li
                    key={name}
                    className="flex items-center justify-between gap-3 py-1 pr-1 pl-3.5"
                  >
                    <span className="min-w-0 truncate text-sm">
                      {shown(name)}
                    </span>
                    <ActionButton
                      variant="ghost"
                      size="sm"
                      busy={busy === "download:" + name}
                      busyLabel="Downloading…"
                      icon={<DownloadSimpleIcon aria-hidden />}
                      disabled={busy !== ""}
                      onClick={() => download(name)}
                    >
                      Download
                      <span className="sr-only"> {shown(name)}</span>
                    </ActionButton>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Panel>

        <Panel
          title="Server function"
          uses={["Edge Functions"]}
          about="Calls the pilot-status function with your sign-in. The function runs on the server and reports who it thinks you are."
        >
          <div>
            <ActionButton
              variant="outline"
              busy={busy === "function"}
              busyLabel="Running…"
              icon={<LightningIcon aria-hidden weight="fill" />}
              disabled={busy !== ""}
              onClick={invoke}
            >
              Run pilot-status
            </ActionButton>
          </div>
          <p
            aria-live="polite"
            className="mt-4 text-sm break-words text-muted-foreground"
          >
            {answer || "Nothing has been called yet."}
          </p>
        </Panel>
      </div>
    </>
  );
}

export function SampleApp() {
  const ref = useSearchParams().get("ref") ?? "";
  const valid = /^[0-9a-f]{1,24}$/.test(ref);
  const [project, setProject] = useState<Project | null>(null);
  const [problem, setProblem] = useState(
    valid ? "" : "This link does not name a project.",
  );

  useEffect(() => {
    if (!valid) return;
    let current = true;
    api<Project>("projects/" + ref)
      .then((loaded) => {
        if (!current) return;
        document.title = loaded.name + " sample app · Velte console";
        if (loaded.connection) setProject(loaded);
        else
          setProblem(
            "The sample app opens once the project is Ready and you are one of its owners or developers.",
          );
      })
      .catch((caught) => {
        if (!current) return;
        setProblem(
          caught instanceof ApiError && caught.status === 401
            ? "Sign in to the Velte console first, then open the sample app from the project's page."
            : said(caught),
        );
      });
    return () => {
      current = false;
    };
  }, [ref, valid]);

  const back = valid ? projectPath(ref) : "/";

  return (
    <>
      <header className="border-b bg-background">
        <div className="mx-auto flex h-14 max-w-5xl items-center justify-between gap-4 px-4 sm:px-6">
          <p className="flex items-center gap-2.5 text-[0.9375rem] font-semibold">
            <Mark />
            Sample app
          </p>
          <a
            href={back}
            className={buttonVariants({ variant: "ghost", size: "sm" })}
          >
            <ArrowLeftIcon aria-hidden />
            Back to the console
          </a>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl flex-1 px-4 pt-8 pb-16 sm:px-6 sm:pt-10">
        {problem ? (
          <Notice
            tone="hold"
            title="The sample app cannot open yet"
            action={
              <a
                href={back}
                className={buttonVariants({ variant: "outline", size: "sm" })}
              >
                Back to the console
              </a>
            }
          >
            {problem}
          </Notice>
        ) : !project?.connection ? (
          <div role="status" className="space-y-4">
            <Skeleton className="h-8 w-72" />
            <Skeleton className="h-4 w-96 max-w-full" />
            <Skeleton className="mx-auto mt-8 h-72 max-w-md rounded-lg" />
            <span className="sr-only">Loading the sample app…</span>
          </div>
        ) : (
          <>
            <h1 className="text-2xl">{project.name} sample app</h1>
            <p className="mt-1.5 max-w-[70ch] text-[0.9375rem] text-muted-foreground">
              A tiny application that talks straight to your project at{" "}
              <code
                translate="no"
                className="rounded bg-muted px-1 py-0.5 text-[0.8125rem] text-foreground"
              >
                {project.connection.url}
              </code>{" "}
              with its client key, the same way your own app will. Nothing here
              passes through the Velte console.
            </p>
            <Workspace project={project} connection={project.connection} />
          </>
        )}
      </main>
    </>
  );
}
