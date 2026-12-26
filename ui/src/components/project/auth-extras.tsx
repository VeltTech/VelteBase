"use client";

import Link from "next/link";
import { Fragment, useEffect, useId, useState, type ReactNode } from "react";
import {
  ArrowsClockwiseIcon, CaretRightIcon, InfoIcon, MagnifyingGlassIcon, WebhooksLogoIcon,
  CaretDownIcon,
  KeyIcon,
  PlusIcon,
  TrashIcon,
} from "@phosphor-icons/react";
import {
  ActionButton,
  CodeBlock,
  CopyButton,
  Notice,
} from "@/components/bits";
import { AuthSection as Section } from "@/components/project/auth-section";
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
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError, needsRestart } from "@/lib/api";

const CONTROL =
  "rounded-md border border-input bg-transparent px-3 text-sm outline-none transition-colors focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40 disabled:opacity-60";

const CHIP =
  "cursor-pointer rounded-md border px-3 py-1.5 text-sm outline-none transition-colors duration-150 hover:bg-muted peer-checked:border-foreground peer-checked:bg-foreground peer-checked:text-background peer-focus-visible:ring-2 peer-focus-visible:ring-ring peer-focus-visible:ring-offset-2 peer-focus-visible:ring-offset-background peer-disabled:cursor-not-allowed peer-disabled:opacity-55";

const moment = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeStyle: "medium",
});

function when(text: string) {
  const time = new Date(text);
  return Number.isNaN(time.getTime()) ? "" : moment.format(time);
}

/* ------------------------------------------------------------------ hooks */

export type HookSaved = { enabled: boolean; uri: string; hasSecret: boolean };
export type HookDraft = {
  enabled: boolean;
  calls: "function" | "web";
  schema: string;
  name: string;
  address: string;
  secret: string;
  /** The secret was made here, so it is shown for copying. */
  made: boolean;
};

const HOOKS: Record<string, { title: string; about: string }> = {
  customAccessToken: {
    title: "Customize access token",
    about:
      "Runs before each access token is issued, and can add to or change what the token says about the user.",
  },
  sendEmail: {
    title: "Send email",
    about:
      "Takes the place of the mail server. Your code is handed each email to send, with its link or code, and sends it its own way.",
  },
  beforeUserCreated: {
    title: "Before user created",
    about:
      "Runs before a new user is saved, and can turn the sign-up away with a message of its own.",
  },
  passwordVerification: {
    title: "Password verification attempt",
    about:
      "Runs after each password check, and can refuse the sign-in, for example after too many wrong passwords.",
  },
  mfaVerification: {
    title: "MFA verification attempt",
    about:
      "Runs after each second-step code is checked, and can refuse the sign-in.",
  },
};

const FUNCTION = /^pg-functions:\/\/postgres\/([^/]+)\/([^/]+)$/;
const NAME = /^[A-Za-z_][A-Za-z0-9_]{0,62}$/;

export function hookDraft(saved: HookSaved): HookDraft {
  const found = FUNCTION.exec(saved.uri);
  return {
    enabled: saved.enabled,
    calls: saved.uri && !found ? "web" : "function",
    schema: found ? found[1] : "public",
    name: found ? found[2] : "",
    address: saved.uri && !found ? saved.uri : "",
    secret: "",
    made: false,
  };
}

/** What a hook calls, as it is saved. Empty when nothing is filled in. */
export function hookUri(draft: HookDraft) {
  if (draft.calls === "web") return draft.address.trim();
  const name = draft.name.trim();
  return name
    ? "pg-functions://postgres/" +
        (draft.schema.trim() || "public") +
        "/" +
        name
    : "";
}

/** What to send for a hook, or nothing when it is as saved. */
export function hookChange(saved: HookSaved, draft: HookDraft) {
  const uri = hookUri(draft);
  if (draft.enabled === saved.enabled && uri === saved.uri && !draft.secret)
    return null;
  return {
    enabled: draft.enabled,
    uri,
    ...(draft.secret && draft.calls === "web" ? { secret: draft.secret } : {}),
  };
}

function newSecret() {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  let text = "";
  for (const byte of bytes) text += String.fromCharCode(byte);
  return "v1,whsec_" + btoa(text);
}

export function Hooks({
  order,
  actions,
  saved,
  drafts,
  setDrafts,
  locked,
}: {
  order: string[];
  actions: ReactNode;
  saved: Record<string, HookSaved>;
  drafts: Record<string, HookDraft>;
  setDrafts: (next: Record<string, HookDraft>) => void;
  locked: boolean;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [choosing, setChoosing] = useState(false);
  const id = useId();
  const available = order.filter(key => HOOKS[key] && drafts[key]);
  const configured = available.filter(key => saved[key].enabled || saved[key].uri ||
    hookChange(saved[key], drafts[key]) || open === key);
  const unused = available.filter(key => !configured.includes(key));
  const add = (title: string) => !locked && unused.length > 0 ?
    <Button size="sm" type="button" onClick={() => setChoosing(true)}><PlusIcon aria-hidden />{title}</Button> : null;
  return (
    <Section id="hooks" title="Hooks" action={add("Add hook")} flush>
      <Dialog open={choosing} onOpenChange={setChoosing}>
        <DialogContent>
          <DialogHeader><DialogTitle>Add hook</DialogTitle>
            <DialogDescription>Select the authentication event to customize.</DialogDescription></DialogHeader>
          <div className="divide-y">
            {unused.map(key => <button key={key} type="button" className="auth-hook-option"
              onClick={() => { setOpen(key); setChoosing(false); }}>
              <strong>{HOOKS[key].title}</strong><span>{HOOKS[key].about}</span>
            </button>)}
          </div>
        </DialogContent>
      </Dialog>
      {!configured.length && <div className="auth-empty">
        <WebhooksLogoIcon aria-hidden />
        <h3>{locked ? "No auth hooks configured" : "Create an auth hook"}</h3>
        <p>Run a database function or call an HTTPS endpoint when an authentication event occurs.</p>
        {add("Add a new hook")}
      </div>}
      <ul className="divide-y px-5">
        {configured
          .map((key) => {
            const draft = drafts[key];
            const shown = open === key;
            const change = (part: Partial<HookDraft>) =>
              setDrafts({ ...drafts, [key]: { ...draft, ...part } });
            const schema = draft.schema.trim() || "public";
            const name = draft.name.trim();
            const named = NAME.test(schema) && NAME.test(name);
            const ready =
              draft.calls === "function"
                ? named
                : Boolean(draft.address.trim()) &&
                  (saved[key].hasSecret || Boolean(draft.secret));
            const target = schema + "." + (name || "your_function");
            return (
              <li key={key}>
                <button
                  type="button"
                  aria-expanded={shown}
                  aria-controls={id + key}
                  onClick={() => setOpen(shown ? null : key)}
                  className="flex w-full items-center gap-3 rounded-sm py-3 text-left text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <span className="font-medium">{HOOKS[key].title}</span>
                  <span
                    className={
                      "ml-auto text-[0.8125rem] " +
                      (draft.enabled
                        ? "text-foreground"
                        : "text-muted-foreground")
                    }
                  >
                    {draft.enabled ? "On" : "Off"}
                  </span>
                  <CaretDownIcon
                    aria-hidden
                    className={
                      "size-3.5 text-muted-foreground transition-transform duration-200 motion-reduce:transition-none " +
                      (shown ? "rotate-180" : "")
                    }
                  />
                </button>
                {shown && (
                  <div id={id + key} className="space-y-4 pb-5">
                    <p className="max-w-[62ch] text-[0.8125rem] leading-5 text-muted-foreground">
                      {HOOKS[key].about}
                    </p>
                    <fieldset disabled={locked}>
                      <legend className="text-sm font-medium">It calls</legend>
                      <div className="mt-2 flex flex-wrap gap-2">
                        {(
                          [
                            ["function", "A database function"],
                            ["web", "A web address"],
                          ] as const
                        ).map(([calls, label]) => (
                          <label key={calls}>
                            <input
                              type="radio"
                              name={id + key + "calls"}
                              className="peer sr-only"
                              checked={draft.calls === calls}
                              onChange={() => change({ calls })}
                            />
                            <span className={CHIP + " block"}>{label}</span>
                          </label>
                        ))}
                      </div>
                    </fieldset>
                    {draft.calls === "function" ? (
                      <>
                        <div className="grid gap-4 sm:grid-cols-[10rem_minmax(0,1fr)]">
                          <div>
                            <label
                              htmlFor={id + key + "s"}
                              className="text-sm font-medium"
                            >
                              Schema
                            </label>
                            <Input
                              id={id + key + "s"}
                              autoComplete="off"
                              spellCheck={false}
                              disabled={locked}
                              value={draft.schema}
                              aria-invalid={!NAME.test(schema)}
                              onChange={(event) =>
                                change({ schema: event.target.value })
                              }
                              className="mt-2 font-mono text-[0.8125rem]"
                            />
                          </div>
                          <div>
                            <label
                              htmlFor={id + key + "f"}
                              className="text-sm font-medium"
                            >
                              Function
                            </label>
                            <Input
                              id={id + key + "f"}
                              autoComplete="off"
                              spellCheck={false}
                              disabled={locked}
                              placeholder="my_hook"
                              value={draft.name}
                              aria-invalid={Boolean(name) && !NAME.test(name)}
                              onChange={(event) =>
                                change({ name: event.target.value })
                              }
                              className="mt-2 font-mono text-[0.8125rem]"
                            />
                          </div>
                        </div>
                        <div>
                          <p className="max-w-[62ch] text-[0.8125rem] leading-5 text-muted-foreground">
                            The function takes one <code>jsonb</code> value and
                            returns one. The sign-in service has to be allowed
                            to call it, and nobody else should be. Run this once
                            in the SQL Editor:
                          </p>
                          <CodeBlock
                            what="grant statements"
                            className="mt-2 max-w-2xl"
                            code={[
                              `grant usage on schema ${schema} to supabase_auth_admin;`,
                              `grant execute on function ${target}(jsonb) to supabase_auth_admin;`,
                              `revoke execute on function ${target}(jsonb)`,
                              `  from authenticated, anon, public;`,
                            ].join("\n")}
                          />
                        </div>
                      </>
                    ) : (
                      <div className="grid max-w-2xl gap-4">
                        <div>
                          <label
                            htmlFor={id + key + "a"}
                            className="text-sm font-medium"
                          >
                            Address
                          </label>
                          <Input
                            id={id + key + "a"}
                            autoComplete="off"
                            spellCheck={false}
                            disabled={locked}
                            placeholder="https://example.com/hooks/sign-in"
                            value={draft.address}
                            onChange={(event) =>
                              change({ address: event.target.value })
                            }
                            className="mt-2 font-mono text-[0.8125rem]"
                          />
                        </div>
                        <div>
                          <label
                            htmlFor={id + key + "k"}
                            className="text-sm font-medium"
                          >
                            Secret
                          </label>
                          <p className="mt-1 text-[0.8125rem] leading-5 text-muted-foreground">
                            Each call is signed with it, so your code can check
                            that the call came from this project.
                          </p>
                          <div className="mt-2 flex flex-wrap items-center gap-2">
                            <Input
                              id={id + key + "k"}
                              type={draft.made ? "text" : "password"}
                              autoComplete="new-password"
                              spellCheck={false}
                              disabled={locked}
                              readOnly={draft.made}
                              placeholder={
                                saved[key].hasSecret
                                  ? "Saved. Type or generate a new one to replace it."
                                  : "v1,whsec_…"
                              }
                              value={draft.secret}
                              onChange={(event) =>
                                change({ secret: event.target.value })
                              }
                              className="min-w-0 flex-1 basis-64 font-mono text-[0.8125rem]"
                            />
                            {draft.made && (
                              <CopyButton
                                value={draft.secret}
                                what="hook secret"
                              />
                            )}
                            <Button
                              type="button"
                              variant="outline"
                              disabled={locked}
                              onClick={() =>
                                change({ secret: newSecret(), made: true })
                              }
                            >
                              <KeyIcon aria-hidden />
                              Generate secret
                            </Button>
                          </div>
                          {draft.made && (
                            <p className="mt-2 text-[0.8125rem] leading-5 text-muted-foreground">
                              Copy it into your code now. After saving it is not
                              shown again.
                            </p>
                          )}
                        </div>
                      </div>
                    )}
                    <div className="flex flex-wrap items-center gap-3">
                      <button
                        id={id + key + "e"}
                        type="button"
                        role="switch"
                        aria-checked={draft.enabled}
                        disabled={locked || (!ready && !draft.enabled)}
                        onClick={() => change({ enabled: !draft.enabled })}
                        className={
                          "relative inline-flex h-6 w-10 shrink-0 items-center rounded-full outline-none transition-colors duration-200 after:absolute after:-inset-2.5 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:opacity-50 " +
                          (draft.enabled
                            ? "bg-primary"
                            : "bg-muted-foreground/30")
                        }
                      >
                        <span
                          aria-hidden
                          className={
                            "size-5 rounded-full bg-background shadow-sm transition-transform duration-200 ease-out motion-reduce:transition-none " +
                            (draft.enabled
                              ? "translate-x-[1.125rem]"
                              : "translate-x-0.5")
                          }
                        />
                      </button>
                      <label htmlFor={id + key + "e"} className="text-sm">
                        Call this hook
                      </label>
                      {!ready && (
                        <span className="text-[0.8125rem] text-muted-foreground">
                          {draft.calls === "function"
                            ? "Needs a schema and a function name."
                            : "Needs an address and a secret."}
                        </span>
                      )}
                    </div>
                  </div>
                )}
              </li>
            );
          })}
      </ul>
      {(configured.length > 0 || locked) && actions}
    </Section>
  );
}

/* ----------------------------------------------------------- OAuth server */

export function OAuthEndpoints({
  oauth,
  consent,
  on,
}: {
  oauth: Record<string, string>;
  /** The page on your own site that people are sent to. */
  consent: string;
  on: boolean;
}) {
  const rows: [string, string, string][] = [
    ["Discovery", oauth.discovery, "discovery address"],
    ["Authorization", oauth.authorize, "authorization address"],
    ["Token", oauth.token, "token address"],
    ["User info", oauth.userinfo, "user info address"],
    ["Signing keys", oauth.keys, "signing keys address"],
  ];
  return (
    <Section
      id="oauth-endpoints"
      title="Addresses"
      about={
        on
          ? "Use these endpoints to connect OAuth clients to your project."
          : "Enable the OAuth server to use these endpoints."
      }
    >
      <dl className="-my-3 divide-y text-sm">
        {rows
          .filter(([, value]) => value)
          .map(([label, value, what]) => (
            <div
              key={label}
              className="grid items-center gap-x-4 gap-y-1 py-3 sm:grid-cols-[8rem_minmax(0,1fr)_auto]"
            >
              <dt className="text-muted-foreground">{label}</dt>
              <dd
                translate="no"
                className="min-w-0 truncate font-mono text-[0.8125rem]"
              >
                {value}
              </dd>
              <CopyButton value={value} what={what} />
            </div>
          ))}
        <div className="grid items-center gap-x-4 gap-y-1 py-3 sm:grid-cols-[8rem_minmax(0,1fr)_auto]">
          <dt className="text-muted-foreground">Consent page</dt>
          <dd
            translate="no"
            className="min-w-0 truncate font-mono text-[0.8125rem]"
          >
            {consent}
          </dd>
          <CopyButton value={consent} what="consent page address" />
        </div>
      </dl>
    </Section>
  );
}

/* ------------------------------------------------------------- OAuth apps */

interface App {
  id: string;
  name: string;
  kind: "confidential" | "public";
  redirects: string[];
  registered: "manual" | "dynamic";
  created: string;
}
interface Listing {
  on: boolean;
  apps: App[];
  most: number;
  made?: App & { secret: string };
}

type Asking =
  | { what: "add" }
  | { what: "secret" | "remove"; app: App }
  | { what: "made"; app: App; secret: string; fresh: boolean };

function AppDirectory({ listing, serverPage, canChange, open }: {
  listing: Listing; serverPage: string; canChange: boolean; open: (next: Asking) => void;
}) {
  const [query, setQuery] = useState("");
  const [registration, setRegistration] = useState("");
  const [client, setClient] = useState("");
  const [expanded, setExpanded] = useState<string | null>(null);
  const [sort, setSort] = useState<{ key: "name" | "registered" | "kind" | "created"; asc: boolean }>({ key: "name", asc: true });
  const visible = listing.apps.filter(app =>
    (!registration || app.registered === registration) && (!client || app.kind === client) &&
    [app.name, app.id].some(value => value.toLowerCase().includes(query.toLowerCase().trim())))
    .sort((a, b) => (sort.asc ? 1 : -1) * (a[sort.key] || "").localeCompare(b[sort.key] || ""));
  function column(key: typeof sort.key, label: string) {
    return <th scope="col" aria-sort={sort.key === key ? (sort.asc ? "ascending" : "descending") : "none"}>
      <button type="button" onClick={() => setSort({ key, asc: key !== sort.key || !sort.asc })}>
        {label} <span aria-hidden>{key === sort.key ? sort.asc ? "↑" : "↓" : "↕"}</span>
      </button>
    </th>;
  }
  return <div className="auth-form">
    {!listing.on && <div className="auth-banner">
      <InfoIcon aria-hidden weight="fill" />
      <div><strong>OAuth Server is disabled</strong>
        <p>Enable OAuth Server to use your project as an identity provider for other applications.</p></div>
      <Link href={serverPage}>OAuth Server Settings</Link>
    </div>}
    <div className="min-w-0">
      <div className="oauth-tools">
        <label><MagnifyingGlassIcon aria-hidden /><Input type="search" placeholder="Search OAuth apps"
          aria-label="Search OAuth apps" value={query} onChange={event => setQuery(event.target.value)} /></label>
        <select aria-label="Registration Type" value={registration} onChange={event => setRegistration(event.target.value)}>
          <option value="">Registration Type</option><option value="manual">Manual</option><option value="dynamic">Dynamic</option>
        </select>
        <select aria-label="Client Type" value={client} onChange={event => setClient(event.target.value)}>
          <option value="">Client Type</option><option value="public">Public</option><option value="confidential">Confidential</option>
        </select>
        <Button size="sm" disabled={!listing.on || !canChange} onClick={() => open({ what: "add" })}>
          <PlusIcon aria-hidden />New OAuth App
        </Button>
      </div>
      <div className="oauth-grid auth-card">
        <table aria-label="OAuth applications">
          <thead><tr>{column("name","Name")}<th scope="col">Client ID</th>{column("kind","Client type")}
            {column("registered","Registration type")}{column("created","Created")}</tr></thead>
          <tbody>
            {visible.map(app => <Fragment key={app.id}>
              <tr>
                <td><button type="button" className="oauth-open" aria-expanded={expanded === app.id}
                  onClick={() => setExpanded(expanded === app.id ? null : app.id)}>
                  <CaretRightIcon aria-hidden />{app.name}
                </button></td>
                <td><div className="auth-inline"><code>{app.id}</code><CopyButton value={app.id} what={"client ID of " + app.name} /></div></td>
                <td className="capitalize">{app.kind}</td><td className="capitalize">{app.registered}</td>
                <td>{when(app.created) || "—"}</td>
              </tr>
              {expanded === app.id && <tr><td colSpan={5}>
                <strong>Redirect URLs</strong>
                {app.redirects.map(uri => <div key={uri} className="my-1 font-mono">{uri}</div>)}
                {canChange && <div className="auth-inline mt-3">
                  {app.kind === "confidential" && <Button size="sm" variant="outline"
                    onClick={() => open({ what: "secret", app })}><ArrowsClockwiseIcon aria-hidden />New secret</Button>}
                  <Button size="sm" variant="destructive" onClick={() => open({ what: "remove", app })}>
                    <TrashIcon aria-hidden />Remove
                  </Button>
                </div>}
              </td></tr>}
            </Fragment>)}
            {!visible.length && <tr><td colSpan={5}>No OAuth apps found</td></tr>}
          </tbody>
        </table>
      </div>
      {!canChange && <p className="auth-readonly">Owners and developers can register and remove applications.</p>}
    </div>
  </div>;
}

export function OAuthApps({
  projectRef,
  ready,
  canChange,
  serverPage,
}: {
  projectRef: string;
  ready: boolean;
  canChange: boolean;
  /** Where the OAuth server is switched on. */
  serverPage: string;
}) {
  const notify = useToast();
  const address = "projects/" + projectRef + "/authentication/apps";
  const [listing, setListing] = useState<Listing | null>(null);
  const [missing, setMissing] = useState<"restart" | "failed" | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [asking, setAsking] = useState<Asking | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [name, setName] = useState("");
  const [kind, setKind] = useState<App["kind"]>("confidential");
  const [redirects, setRedirects] = useState("");
  const id = useId();

  useEffect(() => {
    if (!ready) return;
    let active = true;
    api<Listing>(address)
      .then((next) => {
        if (!active) return;
        setListing(next);
        setMissing(null);
      })
      .catch((caught) => {
        if (active) setMissing(needsRestart(caught) ? "restart" : "failed");
      });
    return () => {
      active = false;
    };
  }, [address, ready, attempt]);

  async function act(post: Record<string, unknown>, done: string) {
    setBusy(true);
    setProblem("");
    try {
      const next = await api<Listing>(address, { post, wait: 60000 });
      setListing(next);
      if (next.made)
        setAsking({
          what: "made",
          app: next.made,
          secret: next.made.secret,
          fresh: post.action === "secret",
        });
      else setAsking(null);
      notify(done);
    } catch (caught) {
      setProblem(
        caught instanceof ApiError && !needsRestart(caught)
          ? caught.message
          : "That was not done. Check that Velte is running, then try again.",
      );
    } finally {
      setBusy(false);
    }
  }

  function open(next: Asking) {
    setProblem("");
    if (next.what === "add") {
      setName("");
      setKind("confidential");
      setRedirects("");
    }
    setAsking(next);
  }

  let body;
  if (!ready)
    body = (
      <Notice
        tone="hold"
        title="Applications are listed while the project is running"
      >
        Resume the project to see and change them.
      </Notice>
    );
  else if (missing === "restart")
    body = (
      <Notice tone="hold" title="Restart Velte once to see OAuth apps">
        This page was added after the copy of Velte that is running was started.
      </Notice>
    );
  else if (missing === "failed")
    body = (
      <Notice
        title="The applications could not be listed"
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
        Check that the project is running.
      </Notice>
    );
  else if (!listing)
    body = (
      <div className="space-y-4 rounded-lg border p-6" aria-hidden>
        <Skeleton className="h-5 w-48" />
        <Skeleton className="h-4 w-80 max-w-full" />
        <Skeleton className="h-4 w-64 max-w-full" />
      </div>
    );
  else
    body = <AppDirectory listing={listing} serverPage={serverPage} canChange={canChange} open={open} />;

  const error = problem && (
    <p role="alert" className="text-sm text-destructive">
      {problem}
    </p>
  );

  return (
    <>
      {body}
      <Dialog
        open={asking !== null}
        onOpenChange={(next) => {
          if (!next && !busy) setAsking(null);
        }}
      >
        <DialogContent>
          {asking?.what === "add" && (
            <form
              className="contents"
              onSubmit={(event) => {
                event.preventDefault();
                void act(
                  {
                    action: "add",
                    name,
                    kind,
                    redirects: redirects.split("\n"),
                  },
                  "Application registered",
                );
              }}
            >
              <DialogHeader>
                <DialogTitle>Register an application</DialogTitle>
                <DialogDescription>
                  An application that will sign people in with their account in
                  this project.
                </DialogDescription>
              </DialogHeader>
              <div className="space-y-4">
                <div>
                  <label htmlFor={id + "n"} className="text-sm font-medium">
                    Name
                  </label>
                  <Input
                    id={id + "n"}
                    autoComplete="off"
                    maxLength={120}
                    placeholder="For example, Field Reports"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    className="mt-2"
                  />
                  <p className="mt-1.5 text-[0.8125rem] text-muted-foreground">
                    People see it when they are asked to approve the
                    application.
                  </p>
                </div>
                <fieldset>
                  <legend className="text-sm font-medium">Where it runs</legend>
                  <div className="mt-2 grid gap-2">
                    {(
                      [
                        [
                          "confidential",
                          "On a server",
                          "It can keep a secret, and gets one.",
                        ],
                        [
                          "public",
                          "In a browser, or on a phone or desktop",
                          "It cannot keep a secret, so it gets none and proves each sign-in another way (PKCE).",
                        ],
                      ] as const
                    ).map(([value, label, about]) => (
                      <label
                        key={value}
                        className="flex cursor-pointer items-start gap-3 rounded-md border p-3 text-sm transition-colors has-checked:border-foreground has-focus-visible:ring-2 has-focus-visible:ring-ring"
                      >
                        <input
                          type="radio"
                          name={id + "kind"}
                          checked={kind === value}
                          onChange={() => setKind(value)}
                          className="mt-1 accent-foreground outline-none"
                        />
                        <span>
                          <span className="block font-medium">{label}</span>
                          <span className="block text-[0.8125rem] text-muted-foreground">
                            {about}
                          </span>
                        </span>
                      </label>
                    ))}
                  </div>
                </fieldset>
                <div>
                  <label htmlFor={id + "r"} className="text-sm font-medium">
                    Redirect addresses
                  </label>
                  <textarea
                    id={id + "r"}
                    rows={3}
                    spellCheck={false}
                    autoComplete="off"
                    placeholder="https://app.example.com/callback"
                    value={redirects}
                    onChange={(event) => setRedirects(event.target.value)}
                    className={
                      CONTROL +
                      " mt-2 block w-full resize-y py-2 font-mono text-[0.8125rem] leading-6"
                    }
                  />
                  <p className="mt-1.5 text-[0.8125rem] text-muted-foreground">
                    One on each line. After someone approves, they are sent back
                    to one of these and nowhere else.
                  </p>
                </div>
                {error}
              </div>
              <DialogFooter>
                <DialogClose
                  render={<Button type="button" variant="outline" />}
                >
                  Cancel
                </DialogClose>
                <ActionButton
                  type="submit"
                  busy={busy}
                  busyLabel="Registering…"
                  icon={<PlusIcon aria-hidden />}
                  disabled={!name.trim() || !redirects.trim()}
                >
                  Register application
                </ActionButton>
              </DialogFooter>
            </form>
          )}
          {asking?.what === "made" && (
            <>
              <DialogHeader>
                <DialogTitle>
                  {asking.fresh ? "New secret made" : "Application registered"}
                </DialogTitle>
                <DialogDescription>
                  {asking.secret
                    ? "Copy the secret into the application now. It is not shown again: if it is lost, make a new one."
                    : "Give the application its client ID. It has no secret."}
                </DialogDescription>
              </DialogHeader>
              <dl className="space-y-3 text-sm">
                {(
                  [
                    ["Client ID", asking.app.id, "client ID"],
                    ...(asking.secret
                      ? [["Client secret", asking.secret, "client secret"]]
                      : []),
                  ] as [string, string, string][]
                ).map(([label, value, what]) => (
                  <div key={label}>
                    <dt className="text-[0.8125rem] text-muted-foreground">
                      {label}
                    </dt>
                    <dd className="mt-1 flex items-center gap-1 rounded-md border bg-muted/40 py-0.5 pl-3 pr-0.5">
                      <span
                        translate="no"
                        className="min-w-0 flex-1 break-all py-1.5 font-mono text-[0.8125rem]"
                      >
                        {value}
                      </span>
                      <CopyButton value={value} what={what} />
                    </dd>
                  </div>
                ))}
              </dl>
              <DialogFooter>
                <Button onClick={() => setAsking(null)}>Done</Button>
              </DialogFooter>
            </>
          )}
          {(asking?.what === "secret" || asking?.what === "remove") && (
            <>
              <DialogHeader>
                <DialogTitle>
                  {asking.what === "secret"
                    ? `Make a new secret for “${asking.app.name}”?`
                    : `Remove “${asking.app.name}”?`}
                </DialogTitle>
                <DialogDescription>
                  {asking.what === "secret"
                    ? "The current secret stops working at once. The application cannot sign anyone in until it has the new one."
                    : "People can no longer sign in through it, and the sessions it holds stop being renewed. This cannot be undone."}
                </DialogDescription>
              </DialogHeader>
              {error}
              <DialogFooter>
                <DialogClose render={<Button variant="outline" />}>
                  {asking.what === "secret"
                    ? "Keep the current secret"
                    : "Keep the application"}
                </DialogClose>
                <ActionButton
                  variant={asking.what === "remove" ? "destructive" : "default"}
                  busy={busy}
                  busyLabel={asking.what === "secret" ? "Making…" : "Removing…"}
                  icon={
                    asking.what === "secret" ? (
                      <ArrowsClockwiseIcon aria-hidden />
                    ) : (
                      <TrashIcon aria-hidden />
                    )
                  }
                  onClick={() =>
                    void act(
                      { action: asking.what, id: asking.app.id },
                      asking.what === "secret"
                        ? "New secret made"
                        : "Application removed",
                    )
                  }
                >
                  {asking.what === "secret"
                    ? "Make new secret"
                    : "Remove application"}
                </ActionButton>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}

/* ------------------------------------------------------------ audit trail */

interface Entry {
  id: string;
  at: string;
  action: string;
  actor: string;
  actorId: string;
  kind: string;
  provider: string;
  subject: string;
  address: string;
  /** The program that made the request, as it named itself. */
  agent?: string;
  /** "computer" for this computer, "project" for one of the project's own
   * services. */
  where?: string;
}

const BROWSERS = [
  ["Edg/", "Edge"],
  ["OPR/", "Opera"],
  ["Firefox/", "Firefox"],
  ["Chrome/", "Chrome"],
  ["Safari/", "Safari"],
];

/** A short name for the program that asked: a browser, or what a client
 * library calls itself. */
function program(agent = "") {
  const browser = BROWSERS.find(([mark]) => agent.includes(mark));
  return browser ? browser[1] : agent.split(/[\s/(;]/)[0].slice(0, 24);
}

function place(entry: Entry) {
  return entry.where === "computer"
    ? "This computer"
    : entry.where === "project"
      ? "A service of this project"
      : entry.address;
}

const ACTIONS: Record<string, string> = {
  login: "Signed in",
  logout: "Signed out",
  user_signedup: "Signed up",
  user_invited: "Invited",
  user_deleted: "User deleted",
  user_modified: "User changed",
  user_updated_password: "Password changed",
  user_recovery_requested: "Password reset asked for",
  user_reauthenticate_requested: "Asked to sign in again",
  user_confirmation_requested: "Confirmation email asked for",
  user_repeated_signup: "Signed up again",
  token_refreshed: "Session renewed",
  token_revoked: "Session ended",
  invite_accepted: "Invitation accepted",
  factor_in_progress: "Second step being added",
  factor_unenrolled: "Second step removed",
  challenge_created: "Second step asked for",
  verification_attempted: "Second step tried",
  identity_unlinked: "Sign-in method removed",
  generate_recovery_codes: "Recovery codes made",
};

const said = (action: string) =>
  ACTIONS[action] ??
  (action
    ? action[0].toUpperCase() + action.slice(1).replaceAll("_", " ")
    : "—");

export function AuditTrail({
  projectRef,
  ready,
  allowed,
  writing,
}: {
  projectRef: string;
  ready: boolean;
  /** Viewers are not shown who signed in. */
  allowed: boolean;
  /** Whether new entries are being written at all. */
  writing: boolean;
}) {
  const address = "projects/" + projectRef + "/authentication/audit";
  const [entries, setEntries] = useState<Entry[] | null>(null);
  const [total, setTotal] = useState(0);
  const [missing, setMissing] = useState<"restart" | "failed" | null>(null);
  const [page, setPage] = useState<{ after: Entry[] | null }>({ after: null });
  const [loaded, setLoaded] = useState<typeof page | null>(null);
  const busy = page !== loaded;

  useEffect(() => {
    if (!ready || !allowed) return;
    const request = new AbortController();
    const { after } = page;
    const last = after?.[after.length - 1];
    const before = last ? "&before=" + new Date(last.at).getTime() / 1000 : "";
    void api<{ entries: Entry[]; total: number }>(
      address + "?most=50" + before,
      { signal: request.signal },
    ).then(
      (next) => {
        if (request.signal.aborted) return;
        setEntries([...(after ?? []), ...next.entries]);
        setTotal(next.total);
        setMissing(null);
        setLoaded(page);
      },
      (caught) => {
        if (request.signal.aborted) return;
        setMissing(needsRestart(caught) ? "restart" : "failed");
        setLoaded(page);
      },
    );
    return () => request.abort();
  }, [address, ready, allowed, page]);

  let body;
  if (!allowed)
    body = (
      <p className="text-sm text-muted-foreground">
        The audit trail is shown to owners and developers.
      </p>
    );
  else if (!ready)
    body = (
      <p className="text-sm text-muted-foreground">
        The audit trail is read while the project is running.
      </p>
    );
  else if (missing === "restart")
    body = (
      <p className="text-sm text-muted-foreground">
        Restart Velte once to see the audit trail here.
      </p>
    );
  else if (missing === "failed" && !entries)
    body = (
      <p role="alert" className="text-sm text-destructive">
        The audit trail could not be read. Check that the project is running.
      </p>
    );
  else if (!entries)
    body = (
      <div className="space-y-3" aria-hidden>
        {[0, 1, 2, 3].map((n) => (
          <Skeleton key={n} className="h-5 w-full" />
        ))}
      </div>
    );
  else if (entries.length === 0)
    body = (
      <p className="py-4 text-center text-sm text-muted-foreground">
        {writing
          ? "Nothing is recorded yet. Sign-ins, sign-ups and changes to users appear here."
          : "Nothing is recorded, and recording is off."}
      </p>
    );
  else
    body = (
      <>
        <ul className="-my-1 divide-y text-sm sm:hidden">
          {entries.map((entry) => (
            <li key={entry.id} className="py-2.5">
              <div className="flex items-baseline justify-between gap-3">
                <span className="font-medium">{said(entry.action)}</span>
                <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
                  {when(entry.at)}
                </span>
              </div>
              <p
                translate="no"
                className="mt-0.5 truncate text-muted-foreground"
              >
                {entry.actor || entry.actorId || "—"}
                {entry.address ? " · " + place(entry) : ""}
                {program(entry.agent) ? " · " + program(entry.agent) : ""}
              </p>
            </li>
          ))}
        </ul>
        <div className="-mx-6 hidden overflow-x-auto sm:block">
          <table className="w-full min-w-[36rem] text-left text-sm">
            <thead className="text-xs text-muted-foreground">
              <tr className="border-b">
                <th scope="col" className="py-2 pl-5 pr-4 font-normal sm:pl-6">
                  When
                </th>
                <th scope="col" className="py-2 pr-4 font-normal">
                  What
                </th>
                <th scope="col" className="py-2 pr-4 font-normal">
                  Who
                </th>
                <th scope="col" className="py-2 pr-5 font-normal sm:pr-6">
                  From
                </th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {entries.map((entry) => (
                <tr key={entry.id}>
                  <td className="whitespace-nowrap py-2.5 pl-5 pr-4 tabular-nums text-muted-foreground sm:pl-6">
                    {when(entry.at)}
                  </td>
                  <td className="py-2.5 pr-4">
                    {said(entry.action)}
                    {entry.provider && (
                      <span className="text-muted-foreground">
                        {" "}
                        · {entry.provider}
                      </span>
                    )}
                  </td>
                  <td
                    translate="no"
                    className="max-w-[16rem] truncate py-2.5 pr-4"
                    title={entry.actor || entry.actorId}
                  >
                    {entry.actor || entry.actorId || "—"}
                    {entry.subject && entry.subject !== entry.actor && (
                      <span className="text-muted-foreground">
                        {" "}
                        → {entry.subject}
                      </span>
                    )}
                  </td>
                  <td
                    className="max-w-[14rem] truncate py-2.5 pr-5 sm:pr-6"
                    title={
                      entry.address
                        ? entry.address +
                          (entry.agent ? " · " + entry.agent : "")
                        : "The sign-in service's log from that time is gone, and the address was only written there."
                    }
                  >
                    {entry.address ? (
                      <>
                        {place(entry)}
                        {program(entry.agent) && (
                          <span
                            translate="no"
                            className="text-muted-foreground"
                          >
                            {" "}
                            · {program(entry.agent)}
                          </span>
                        )}
                      </>
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          {entries.length < total && (
            <ActionButton
              type="button"
              variant="outline"
              size="sm"
              busy={busy}
              busyLabel="Loading…"
              icon={<CaretDownIcon aria-hidden />}
              onClick={() => setPage({ after: entries })}
            >
              Show older
            </ActionButton>
          )}
          <p className="text-xs tabular-nums text-muted-foreground">
            Showing {entries.length.toLocaleString()} of{" "}
            {total.toLocaleString()}
          </p>
        </div>
      </>
    );

  return (
    <Section
      id="audit-entries"
      title="Recorded events"
      about="Recent activity from auth.audit_log_entries, with the latest event first."
      action={
        allowed && ready && entries ? (
          <ActionButton
            type="button"
            variant="outline"
            size="sm"
            busy={busy}
            busyLabel="Refreshing…"
            icon={<ArrowsClockwiseIcon aria-hidden />}
            onClick={() => setPage({ after: null })}
          >
            Refresh
          </ActionButton>
        ) : undefined
      }
    >
      {body}
    </Section>
  );
}
