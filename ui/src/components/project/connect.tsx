"use client";

import { useEffect, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowUpRightIcon,
  DatabaseIcon,
  DownloadSimpleIcon,
  EyeIcon,
  EyeSlashIcon,
  KeyIcon,
  ShieldCheckIcon,
  PlugsConnectedIcon,
} from "@phosphor-icons/react";
import { ActionButton, CodeBlock, CopyButton, Notice } from "@/components/bits";
import { useProject } from "@/components/project/project-data";
import { Secret } from "@/components/project/secret";
import { useSession } from "@/components/session";
import { useToast } from "@/components/toast";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import {
  api,
  ApiError,
  projectPath,
  type Connection,
  type StudioAccess,
  needsRestart,
} from "@/lib/api";

/** A key short enough to show. The newer keys say what they are at the
    start, so more of the start is kept. */
export const shortKey = (key: string) => {
  if (key.length <= 24) return key;
  const named = key.match(/^[a-z]+_(?:publishable|secret)_/);
  return named
    ? key.slice(0, named[0].length + 6) + "…" + key.slice(-4)
    : key.slice(0, 14) + "…" + key.slice(-6);
};

export function Fact({
  label,
  about,
  value,
  what,
  children,
  extra,
}: {
  label: string;
  about: string;
  value: string;
  what: string;
  children?: ReactNode;
  extra?: ReactNode;
}) {
  return (
    <div className="grid grid-cols-1 gap-x-6 gap-y-2 py-3.5 first:pt-0 last:pb-0 md:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <dt>
        <span className="block text-sm font-medium">{label}</span>
        <span className="mt-0.5 block text-[0.8125rem] leading-snug font-normal text-muted-foreground">
          {about}
        </span>
      </dt>
      <dd className="flex min-w-0 items-center gap-1 self-start rounded-md border bg-muted/60 py-0.5 pr-0.5 pl-3">
        <span
          translate="no"
          className="min-w-0 flex-1 truncate font-mono text-[0.8125rem]"
        >
          {children ?? value}
        </span>
        {extra}
        <CopyButton value={value} what={what} />
      </dd>
    </div>
  );
}

const PLACEHOLDER = "[YOUR-PASSWORD]";

/** What the Connect screen asks the console for beyond the project itself. */
interface ConnectExtra {
  /** The project's own tables, or null when they could not be read. */
  tables:
    | { name: string; rowSecurity: boolean; policies: number; open: boolean }[]
    | null;
  agent: { name: string; python: string; script: string; skill: string };
  /** The file names of Velte's client packages, served by the console. */
  clients?: { js?: string; python?: string };
}

export type ConnectTab = "keys" | "app" | "database" | "storage" | "agent";
const TABS: [ConnectTab, string][] = [
  ["keys", "Overview"],
  ["app", "App code"],
  ["database", "Database"],
  ["storage", "Storage (S3)"],
  ["agent", "AgentX"],
];

/** Storage through the S3 protocol, for tools and code that speak S3. */
function S3Details({
  s3,
  owner,
}: {
  s3: NonNullable<Connection["s3"]>;
  owner: boolean;
}) {
  const code = [
    'import { S3Client, ListBucketsCommand } from "@aws-sdk/client-s3";',
    "",
    "const s3 = new S3Client({",
    "  forcePathStyle: true,",
    `  region: ${quoted(s3.region)},`,
    `  endpoint: ${quoted(s3.endpoint)},`,
    "  credentials: {",
    `    accessKeyId: ${quoted(s3.accessKeyId)},`,
    "    secretAccessKey: process.env.S3_SECRET_ACCESS_KEY,",
    "  },",
    "});",
    "",
    "console.log(await s3.send(new ListBucketsCommand({})));",
  ].join("\n");
  return (
    <>
      <p className="mb-4 max-w-[68ch] text-[0.8125rem] text-muted-foreground">
        For S3 tools and libraries: the AWS SDKs, rclone, Cyberduck and the
        like. Make buckets under Storage. These keys reach every bucket and skip
        row-level security, so keep them on a server, never in a browser or app.
      </p>
      <dl className="divide-y">
        <Fact
          label="Endpoint"
          about="The S3 address of this project's storage."
          value={s3.endpoint}
          what="S3 endpoint"
        />
        <Fact
          label="Region"
          about="Any S3 client asks for one. Use this."
          value={s3.region}
          what="S3 region"
        />
        <Fact
          label="Access key ID"
          about="Names the key. It does nothing without the secret."
          value={s3.accessKeyId}
          what="S3 access key ID"
        />
        <Secret
          name="s3"
          label="Secret access key"
          about="Full access to storage. Showing it is recorded in Activity."
          what="S3 secret access key"
          owner={owner}
        />
      </dl>
      <div className="mt-5">
        <Sample name="s3.mjs" code={code} what="S3 example" />
      </div>
    </>
  );
}

/** A text value written the way JavaScript and Python both read it. */
const quoted = (value: string) => JSON.stringify(value);
/** A path or word as one argument on a command line. */
const word = (value: string) => (/\s/.test(value) ? `"${value}"` : value);

function Choice<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: [T, string][];
  onChange: (next: T) => void;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="inline-flex max-w-full flex-wrap gap-0.5 rounded-lg border bg-muted/60 p-0.5"
    >
      {options.map(([id, name]) => (
        <button
          key={id}
          type="button"
          role="radio"
          aria-checked={value === id}
          tabIndex={value === id ? 0 : -1}
          onKeyDown={(event) => {
            const step = ["ArrowRight", "ArrowDown"].includes(event.key)
              ? 1
              : ["ArrowLeft", "ArrowUp"].includes(event.key)
                ? -1
                : 0;
            if (!step) return;
            event.preventDefault();
            const index = options.findIndex(([candidate]) => candidate === id);
            const next = (index + step + options.length) % options.length;
            onChange(options[next][0]);
            event.currentTarget.parentElement
              ?.querySelectorAll("button")
              [next]?.focus();
          }}
          onClick={() => onChange(id)}
          className={cn(
            "min-h-8 rounded-md px-3 text-[0.8125rem] font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring",
            value === id
              ? "bg-background text-foreground shadow-sm"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          {name}
        </button>
      ))}
    </div>
  );
}

/** One numbered step: what to do, then the thing to copy. */
function Step({
  number,
  title,
  about,
  children,
}: {
  number: number;
  title: string;
  about?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <li className="grid grid-cols-[1.75rem_minmax(0,1fr)] gap-x-3">
      <span
        aria-hidden
        className="flex size-7 items-center justify-center rounded-full border bg-muted/60 text-[0.8125rem] font-medium tabular-nums"
      >
        {number}
      </span>
      <div className="min-w-0 pb-5">
        <h4 className="pt-1 text-sm font-medium">{title}</h4>
        {about ? (
          <p className="mt-0.5 text-[0.8125rem] text-muted-foreground">
            {about}
          </p>
        ) : null}
        {children ? (
          <div className="mt-2.5 grid gap-2.5">{children}</div>
        ) : null}
      </div>
    </li>
  );
}

/** A file or command to copy, named so it is clear where it goes. */
function Sample({
  name,
  code,
  display,
  what,
}: {
  name: string;
  code: string;
  display?: string;
  what: string;
}) {
  return (
    <div className="min-w-0" data-sample={name}>
      <p
        translate="no"
        className="mb-1 font-mono text-xs text-muted-foreground"
      >
        {name}
      </p>
      <CodeBlock code={code} display={display} what={what} />
    </div>
  );
}

type Language = "js" | "python";
type Way = "library" | "plain";

/** The files of an example that reads a few rows from one table. */
function appExample(
  language: Language,
  way: Way,
  table: string,
  url: string,
  key: string,
  /** Where the console serves Velte's client package for this language. */
  client: string,
) {
  const path = `/rest/v1/${encodeURIComponent(table)}?select=*&limit=5`;
  if (language === "js" && way === "library")
    return {
      install: client && "npm install " + client,
      env: `VELTE_URL=${url}\nVELTE_KEY=${key}`,
      file: "app.mjs",
      run: "node --env-file=.env app.mjs",
      code: [
        'import { createClient } from "velte-client";',
        "",
        "const velte = createClient(process.env.VELTE_URL, process.env.VELTE_KEY);",
        "",
        `const { data, error } = await velte.from(${quoted(table)}).select("*").limit(5);`,
        "if (error) throw error;",
        "console.log(data);",
      ].join("\n"),
    };
  if (language === "python" && way === "library")
    return {
      install: client && "pip install " + client,
      env: `VELTE_URL=${url}\nVELTE_KEY=${key}`,
      file: "app.py",
      run: "python app.py",
      code: [
        "from velte_client import create_client, load_env",
        "",
        "load_env()  # reads VELTE_URL and VELTE_KEY from .env",
        "velte = create_client()",
        "",
        `answer = velte.table(${quoted(table)}).select("*").limit(5).execute()`,
        "print(answer.data)",
      ].join("\n"),
    };
  if (language === "js")
    return {
      file: "app.mjs",
      run: "node app.mjs",
      code: [
        `const url = ${quoted(url)};`,
        `const key = ${quoted(key)};`,
        "",
        `const answer = await fetch(url + ${quoted(path)}, {`,
        "  headers: { apikey: key },",
        "});",
        "if (!answer.ok) throw new Error(await answer.text());",
        "console.log(await answer.json());",
      ].join("\n"),
    };
  return {
    file: "app.py",
    run: "python app.py",
    code: [
      "import json",
      "import urllib.error",
      "import urllib.request",
      "",
      `URL = ${quoted(url)}`,
      `KEY = ${quoted(key)}`,
      "",
      "request = urllib.request.Request(",
      `    URL + ${quoted(path)},`,
      '    headers={"apikey": KEY},',
      ")",
      "try:",
      "    with urllib.request.urlopen(request) as answer:",
      "        print(json.load(answer))",
      "except urllib.error.HTTPError as refused:",
      "    raise SystemExit(refused.read().decode())",
    ].join("\n"),
  };
}

type Pool = "session" | "transaction";
type Client = "address" | "psql" | "python" | "node" | "sqlalchemy";

/** The files of an example that opens the database and asks it the time. */
function databaseExample(client: Client, pool: Pool, address: string) {
  const env = `DATABASE_URL=${address}`;
  if (client === "psql") return { code: `psql "${address}"`, file: "" };
  if (client === "python")
    return {
      install: 'pip install "psycopg[binary]" python-dotenv',
      env,
      file: "app.py",
      run: "python app.py",
      code: [
        "import os",
        "",
        "import psycopg",
        "from dotenv import load_dotenv",
        "",
        "load_dotenv()",
        pool === "transaction"
          ? 'with psycopg.connect(os.environ["DATABASE_URL"], prepare_threshold=None) as connection:'
          : 'with psycopg.connect(os.environ["DATABASE_URL"]) as connection:',
        '    print(connection.execute("select now()").fetchone())',
      ].join("\n"),
    };
  if (client === "node")
    return {
      install: "npm install pg",
      env,
      file: "app.mjs",
      run: "node --env-file=.env app.mjs",
      code: [
        'import pg from "pg";',
        "",
        "const client = new pg.Client({ connectionString: process.env.DATABASE_URL });",
        "await client.connect();",
        'const { rows } = await client.query("select now()");',
        "console.log(rows);",
        "await client.end();",
      ].join("\n"),
    };
  if (client === "sqlalchemy")
    return {
      install: 'pip install sqlalchemy "psycopg[binary]" python-dotenv',
      env,
      file: "app.py",
      run: "python app.py",
      code: [
        "import os",
        "",
        "from dotenv import load_dotenv",
        "from sqlalchemy import create_engine, text",
        ...(pool === "transaction"
          ? ["from sqlalchemy.pool import NullPool"]
          : []),
        "",
        "load_dotenv()",
        'address = os.environ["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://", 1)',
        pool === "transaction"
          ? 'engine = create_engine(address, poolclass=NullPool, connect_args={"prepare_threshold": None})'
          : "engine = create_engine(address)",
        "with engine.connect() as connection:",
        '    print(connection.execute(text("select now()")).scalar())',
      ].join("\n"),
    };
  return { code: address, file: "" };
}

const STARTER = `create table public.todos (
  id bigint generated always as identity primary key,
  task text not null,
  done boolean not null default false
);
alter table public.todos enable row level security;
create policy "anyone can read todos" on public.todos
  for select to anon, authenticated using (true);
insert into public.todos (task) values ('Connect my app to Velte');`;

const AGENT_TOOLS: [string, string, boolean][] = [
  ["project_status", "Is the project up, service by service", false],
  ["check_project", "Finds errors and risks, by priority", false],
  ["list_tables", "The tables, with their access rules", false],
  ["describe_table", "One table's columns, keys and policies", false],
  ["run_query", "SQL that only reads", false],
  ["read_logs", "Recent log lines of one service", false],
  ["apply_sql", "SQL that changes the database", true],
];

/** Everything an application needs to talk to this project. */
export function ConnectDetails({
  connection,
  start = "keys",
  initialPool = "session",
}: {
  connection: Connection;
  /** The tab to open on. */
  start?: ConnectTab;
  initialPool?: Pool;
}) {
  const { ref, setConnecting } = useProject();
  const router = useRouter();
  const { member } = useSession();
  const notify = useToast();
  const [tab, setTab] = useState<ConnectTab>(start);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [visible, setVisible] = useState(false);
  const [extra, setExtra] = useState<ConnectExtra | null>(null);
  const [language, setLanguage] = useState<Language>("js");
  const [way, setWay] = useState<Way>("library");
  const [chosen, setChosen] = useState("");
  const [pool, setPool] = useState<Pool>(initialPool);
  const [client, setClient] = useState<Client>("address");
  const [looking, setLooking] = useState(false);

  // The project's tables and the agent's start command. Older consoles do
  // not answer this, and the screen then works without them.
  useEffect(() => {
    let live = true;
    api<ConnectExtra>(`projects/${ref}/connect`)
      .then((answer) => {
        if (live) setExtra(answer);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [ref]);

  const key = connection.publishableKey || connection.anonKey;
  const host = new URL(connection.url).hostname;
  const user = connection.databaseUser ?? "postgres." + ref;
  /** A database address, with the password in place once it has been shown. */
  const address = (port: number, secret: string) =>
    `postgresql://${user}:${secret}@${host}:${port}/postgres`;
  const real = password ? encodeURIComponent(password) : PLACEHOLDER;
  const shown = password && !visible ? "•".repeat(12) : real;

  async function reveal() {
    setBusy(true);
    try {
      const answer = await api<{ password: string }>(
        `projects/${ref}/database`,
        { post: {} },
      );
      setPassword(answer.password);
    } catch (caught) {
      notify(
        caught instanceof ApiError && !needsRestart(caught)
          ? caught.message
          : "The password did not load. Restart Velte once to turn this on, then try again.",
        "bad",
      );
    } finally {
      setBusy(false);
    }
  }

  // The connection string can include a password for copying without
  // keeping it visible while the owner switches tasks.
  useEffect(() => {
    if (!password) return;
    const forget = () => {
      setVisible(false);
      setPassword("");
    };
    const hideOnLeave = () => {
      if (document.hidden) forget();
    };
    const timeout = window.setTimeout(forget, 90000);
    document.addEventListener("visibilitychange", hideOnLeave);
    return () => {
      window.clearTimeout(timeout);
      document.removeEventListener("visibilitychange", hideOnLeave);
    };
  }, [password]);

  function selectTab(next: ConnectTab) {
    if (next !== "database") {
      setPassword("");
      setVisible(false);
    }
    setTab(next);
  }

  function openKeys(page: "keys" | "signing") {
    setConnecting(false);
    router.push(projectPath(ref) + "&view=" + page);
  }

  const passwordTools =
    member.role === "owner" ? (
      password ? (
        <>
          <Button
            variant="outline"
            size="sm"
            aria-pressed={visible}
            onClick={() => setVisible((on) => !on)}
          >
            {visible ? <EyeSlashIcon aria-hidden /> : <EyeIcon aria-hidden />}
            {visible ? "Hide the password" : "Show the password"}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setPassword("");
              setVisible(false);
            }}
          >
            Exclude from copies
          </Button>
        </>
      ) : (
        <ActionButton
          variant="outline"
          size="sm"
          busy={busy}
          busyLabel="Adding the password…"
          icon={<KeyIcon aria-hidden />}
          onClick={reveal}
        >
          Include database password
        </ActionButton>
      )
    ) : null;

  const tables = extra?.tables ?? null;
  // Start on a table the app's key may read, when there is one.
  const table =
    chosen ||
    (tables?.find((item) => item.open) ?? tables?.[0])?.name ||
    "todos";
  const facts = tables?.find((item) => item.name === table);
  // Velte's own client packages are fetched from this console.
  const file = extra?.clients?.[language === "js" ? "js" : "python"];
  const library =
    file && typeof window !== "undefined"
      ? `${window.location.origin}/sdk/${file}`
      : "";
  const app = appExample(language, way, table, connection.url, key, library);
  const appShown = appExample(
    language,
    way,
    table,
    connection.url,
    shortKey(key),
    library,
  );
  const port =
    pool === "session" ? connection.poolPort : connection.transactionPort;
  const database = databaseExample(client, pool, address(port, real));
  const databaseShown = databaseExample(client, pool, address(port, shown));
  const agent = extra?.agent;
  const launch = agent
    ? [word(agent.python), word(agent.script), "mcp", ref]
        .concat(looking ? ["--read-only"] : [])
        .join(" ")
    : "";

  let step = 0;
  const next = () => ++step;

  return (
    <div className="connect-tabs min-w-0">
      {member.role === "owner" && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-muted/40 px-3 py-2 text-sm">
          <span>Moving an existing database to Velte?</span>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              setConnecting(false);
              router.push(projectPath(ref) + "&view=import");
            }}
          >
            <DownloadSimpleIcon aria-hidden /> Import data
          </Button>
        </div>
      )}
      <div
        role="tablist"
        aria-label="What to connect"
        className="-mx-1 mb-5 flex gap-1 overflow-x-auto border-b px-1"
      >
        {TABS.map(([id, name]) => (
          <button
            key={id}
            type="button"
            role="tab"
            id={"connect-tab-" + id}
            aria-selected={tab === id}
            aria-controls="connect-panel"
            tabIndex={tab === id ? 0 : -1}
            onClick={() => selectTab(id)}
            onKeyDown={(event) => {
              // Arrow keys move between the parts, as tabs do everywhere.
              const at = TABS.findIndex(([each]) => each === id);
              const to =
                event.key === "ArrowRight"
                  ? (at + 1) % TABS.length
                  : event.key === "ArrowLeft"
                    ? (at + TABS.length - 1) % TABS.length
                    : event.key === "Home"
                      ? 0
                      : event.key === "End"
                        ? TABS.length - 1
                        : -1;
              if (to < 0) return;
              event.preventDefault();
              selectTab(TABS[to][0]);
              document.getElementById("connect-tab-" + TABS[to][0])?.focus();
            }}
            className={cn(
              "-mb-px min-h-10 shrink-0 border-b-2 px-2.5 text-sm font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset",
              tab === id
                ? "border-primary text-foreground"
                : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {name}
          </button>
        ))}
      </div>

      <div
        role="tabpanel"
        id="connect-panel"
        aria-labelledby={"connect-tab-" + tab}
        className="min-w-0"
        key={tab}
      >
        {tab === "keys" ? (
          <>
            <dl className="divide-y">
              <Fact
                label="Project URL"
                about="Use this endpoint in your app. It is not a page to open in a browser."
                value={connection.url}
                what="project URL"
              />
              {connection.publishableKey ? (
                <Fact
                  label="Publishable key"
                  about="For web and mobile apps with row-level security."
                  value={connection.publishableKey}
                  what="publishable key"
                >
                  {shortKey(connection.publishableKey)}
                </Fact>
              ) : null}
              <Fact
                label="Client key (anon)"
                about={
                  connection.publishableKey
                    ? "For existing integrations that use the legacy JWT."
                    : "For client apps with row-level security."
                }
                value={connection.anonKey}
                what="client key"
              >
                {shortKey(connection.anonKey)}
              </Fact>
            </dl>
            <div className="connect-key-links">
              <Button
                variant="outline"
                size="sm"
                onClick={() => openKeys("keys")}
              >
                <KeyIcon aria-hidden /> API Keys{" "}
                <ArrowUpRightIcon aria-hidden />
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={() => openKeys("signing")}
              >
                <ShieldCheckIcon aria-hidden /> JWT Keys{" "}
                <ArrowUpRightIcon aria-hidden />
              </Button>
            </div>
            <div className="pool-choices">
              {(["session", "transaction"] as const).map((mode) => {
                const session = mode === "session";
                const Icon = session ? DatabaseIcon : PlugsConnectedIcon;
                return (
                  <button
                    type="button"
                    key={mode}
                    onClick={() => {
                      setPool(mode);
                      setClient("address");
                      setTab("database");
                      document.getElementById("connect-tab-database")?.focus();
                    }}
                  >
                    <span className="flex items-center gap-2 text-sm font-medium">
                      <Icon size={18} aria-hidden />
                      {session ? "Session pooler" : "Transaction pooler"}
                      <ArrowUpRightIcon
                        className="ml-auto"
                        size={14}
                        aria-hidden
                      />
                    </span>
                    <span>
                      {session
                        ? "Database tools and persistent connections"
                        : "Short queries and serverless functions"}
                    </span>
                    <code>
                      {host}:
                      {session
                        ? connection.poolPort
                        : connection.transactionPort}
                    </code>
                  </button>
                );
              })}
            </div>
          </>
        ) : null}

        {tab === "app" ? (
          <>
            <div className="mb-5 flex flex-wrap items-center gap-2">
              <Choice
                label="Language"
                value={language}
                onChange={setLanguage}
                options={[
                  ["js", "JavaScript"],
                  ["python", "Python"],
                ]}
              />
              <Choice
                label="How to connect"
                value={way}
                onChange={setWay}
                options={[
                  ["library", "Client library"],
                  ["plain", "No library"],
                ]}
              />
              {tables && tables.length > 0 ? (
                <label className="flex items-center gap-2 text-[0.8125rem] text-muted-foreground">
                  Table
                  <select
                    value={table}
                    onChange={(event) => setChosen(event.target.value)}
                    className="min-h-9 max-w-48 rounded-md border bg-background px-2 text-[0.8125rem] text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {tables.map((item) => (
                      <option key={item.name}>{item.name}</option>
                    ))}
                  </select>
                </label>
              ) : null}
            </div>
            <ol>
              {tables && tables.length === 0 ? (
                <Step
                  number={next()}
                  title="Make a table to read"
                  about="This project has no tables yet. Run this in the SQL Editor to add one the example can read."
                >
                  <Sample
                    name="SQL Editor"
                    code={STARTER}
                    what="starter table"
                  />
                </Step>
              ) : null}
              {way === "library" ? (
                <Step
                  number={next()}
                  title="Install Velte's client library"
                  about={
                    language === "js"
                      ? "It comes from this console, complete in one package: tables, sign-in, files, functions and live changes."
                      : "It comes from this console and installs nothing else: tables, sign-in, files and functions."
                  }
                >
                  {app.install ? (
                    <Sample
                      name="Terminal"
                      code={app.install}
                      what="install command"
                    />
                  ) : (
                    <Notice
                      tone="hold"
                      title="Restart Velte once to turn this on"
                    >
                      The client library is served by Velte itself, by a part
                      that starts with the next restart. Until then, choose No
                      library.
                    </Notice>
                  )}
                </Step>
              ) : null}
              {app.env ? (
                <Step
                  number={next()}
                  title="Add your project's address and key"
                  about="Keep them in a file beside your code. Copying includes the full key."
                >
                  <Sample
                    name=".env"
                    code={app.env}
                    display={appShown.env}
                    what="settings file"
                  />
                </Step>
              ) : null}
              <Step
                number={next()}
                title={`Read from ${table}`}
                about={
                  way === "plain"
                    ? "One file with nothing to install. The key shown is the publishable one, which is safe in app code. Copying includes it in full."
                    : undefined
                }
              >
                <Sample
                  name={app.file}
                  code={app.code}
                  display={appShown.code}
                  what="example code"
                />
              </Step>
              <Step
                number={next()}
                title="Run it"
                about={
                  facts && !facts.open
                    ? `It stops with "permission denied" for now: ${table} is closed to the app's key. Grant it reading and add a policy if your app should read it, or choose another table.`
                    : facts && !facts.rowSecurity
                      ? `It prints up to five rows. ${table} has row security off, so anyone with this key can read and change every row in it.`
                      : facts && facts.policies === 0
                        ? `It prints an empty list for now: ${table} has row security on and no policy, so this key reads no rows from it. Add a policy that lets your users read their rows.`
                        : "It prints up to five rows. An empty list means the table's policies let this key read none of them."
                }
              >
                <Sample name="Terminal" code={app.run} what="run command" />
              </Step>
            </ol>
          </>
        ) : null}

        {tab === "database" ? (
          <>
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <Choice
                label="Pooler"
                value={pool}
                onChange={setPool}
                options={[
                  ["session", "Session pooler"],
                  ["transaction", "Transaction pooler"],
                ]}
              />
              <Choice
                label="Connect with"
                value={client}
                onChange={setClient}
                options={[
                  ["address", "Address"],
                  ["psql", "psql"],
                  ["python", "Python"],
                  ["node", "Node.js"],
                  ["sqlalchemy", "SQLAlchemy"],
                ]}
              />
            </div>
            <p className="mb-4 text-[0.8125rem] text-muted-foreground">
              {pool === "session"
                ? "Use for migrations, database tools and applications that keep a connection open."
                : "Use for short-lived connections. Disable prepared statements in your client."}{" "}
              <button
                type="button"
                className="rounded-sm underline underline-offset-2 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                onClick={() => {
                  setConnecting(false);
                  router.push(projectPath(ref) + "&view=settings#pooling");
                }}
              >
                Connection limits
              </button>{" "}
              are in Project Settings.
            </p>
            <dl className="db-fields">
              {[
                ["Host", host],
                ["Port", String(port)],
                ["Database", "postgres"],
                ["Username", user],
              ].map(([name, value]) => (
                <div key={name}>
                  <dt>{name}</dt>
                  <dd>
                    <code>{value}</code>
                    <CopyButton
                      what={
                        name === "Database"
                          ? "database name"
                          : "database " + name.toLowerCase()
                      }
                      value={value}
                    />
                  </dd>
                </div>
              ))}
            </dl>
            <div className="credential-options">
              <p role="status">
                {password
                  ? "Copies include your password. Velte clears it after 90 seconds or when you leave this tab."
                  : "Replace [YOUR-PASSWORD] before connecting. Use the full username, including the project reference."}
              </p>
              <div className="flex flex-wrap gap-1.5">{passwordTools}</div>
              {password && (
                <div className="flex items-center gap-2 rounded-md border bg-muted/60 px-3 py-1">
                  <code className="min-w-0 flex-1 break-all">
                    {visible ? password : "••••••••••••"}
                  </code>
                  <CopyButton value={password} what="database password" />
                </div>
              )}
            </div>
            {database.file ? (
              <ol>
                <Step number={next()} title="Install the driver">
                  <Sample
                    name="Terminal"
                    code={database.install ?? ""}
                    what="install command"
                  />
                </Step>
                <Step
                  number={next()}
                  title="Add the database address"
                  about={
                    password
                      ? "Copying includes the password. Keep this file out of version control."
                      : "Put your database password in place of [YOUR-PASSWORD], or add it below."
                  }
                >
                  <Sample
                    name=".env"
                    code={database.env ?? ""}
                    display={databaseShown.env}
                    what="settings file"
                  />
                </Step>
                <Step number={next()} title="Open a connection">
                  <Sample
                    name={database.file}
                    code={database.code}
                    what="example code"
                  />
                </Step>
                <Step
                  number={next()}
                  title="Run it"
                  about="It prints the database's clock, which shows the connection works."
                >
                  <Sample
                    name="Terminal"
                    code={database.run ?? ""}
                    what="run command"
                  />
                </Step>
              </ol>
            ) : (
              <Sample
                name={client === "psql" ? "Terminal" : "Connection URI"}
                code={database.code}
                display={databaseShown.code}
                what={client === "psql" ? "psql command" : "database address"}
              />
            )}
            <details className="mt-4 border-t pt-3 text-[0.8125rem] text-muted-foreground">
              <summary className="font-medium text-foreground">
                Connecting from another device?
              </summary>
              <p className="mt-2 mb-3 max-w-[68ch]">
                Velte listens on this computer only, so on another device {host}{" "}
                points to that device. Open a private tunnel from the other
                device to this one. While it runs, the address, username and
                database above work there unchanged.
              </p>
              <Sample
                name="Terminal on the other device"
                code={`ssh -N -L ${port}:${host}:${port} [USER]@[THIS-COMPUTER]`}
                what="tunnel command"
              />
              <p className="mt-3 max-w-[68ch]">
                Replace [USER] with your account on this computer and
                [THIS-COMPUTER] with its name or address. This computer must
                accept SSH sign-ins. If port {port} is in use on the other
                device, change the first {port} in the command and use that
                number in the address there.
              </p>
            </details>
          </>
        ) : null}

        {tab === "storage" ? (
          connection.s3 ? (
            <S3Details s3={connection.s3} owner={member.role === "owner"} />
          ) : (
            <Notice tone="hold" title="Storage keys are not here yet">
              Restart Velte once, then open this again.
            </Notice>
          )
        ) : null}

        {tab === "agent" ? (
          agent ? (
            <>
              <p className="mb-4 max-w-[68ch] text-[0.8125rem] text-muted-foreground">
                AgentX is an AI assistant for your terminal. Give it this
                project&apos;s tools and it can check the project for errors,
                read the logs and explain what it finds, working on this
                computer only.
              </p>
              <ol>
                <Step
                  number={next()}
                  title="Install AgentX"
                  about="Then start it in your application's folder by typing agentx."
                >
                  <Sample
                    name="Terminal"
                    code="pip install agentx-dev"
                    what="install command"
                  />
                </Step>
                <Step
                  number={next()}
                  title="Give it this project's tools"
                  about="Type this in AgentX. It starts a small program from your Velte folder whenever AgentX runs. Nothing is opened to the network."
                >
                  <Sample
                    name="AgentX"
                    code={`/mcp add ${agent.name} -- ${launch}`}
                    what="AgentX command"
                  />
                  <label className="flex items-center gap-2 text-[0.8125rem]">
                    <input
                      type="checkbox"
                      checked={looking}
                      onChange={(event) => setLooking(event.target.checked)}
                      className="size-4 accent-primary"
                    />
                    Looking only: leave out the tool that changes the database
                  </label>
                </Step>
                <Step
                  number={next()}
                  title="Add the Velte skill"
                  about="It teaches AgentX the order to work in and how to change a database safely. AgentX downloads it from Velte's GitHub repository, shows it to you and asks before saving it. While that repository is private, set GITHUB_TOKEN to a token that can read it before starting AgentX."
                >
                  <Sample
                    name="AgentX"
                    code={`/skills install ${word(agent.skill)}`}
                    what="AgentX command"
                  />
                </Step>
                <Step
                  number={next()}
                  title="Ask it"
                  about="In plain words. For example:"
                >
                  <Sample
                    name="AgentX"
                    code="Check this project for errors and tell me what to fix first."
                    what="example request"
                  />
                </Step>
              </ol>
              <h4 className="mt-1 text-sm font-medium">What AgentX can do</h4>
              <ul className="mt-2 divide-y rounded-lg border">
                {AGENT_TOOLS.filter(
                  ([, , changes]) => !looking || !changes,
                ).map(([name, about, changes]) => (
                  <li
                    key={name}
                    className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 px-3 py-2"
                  >
                    <code translate="no" className="font-mono text-[0.8125rem]">
                      {name}
                    </code>
                    <span className="min-w-0 flex-1 basis-48 text-[0.8125rem] text-muted-foreground">
                      {about}
                    </span>
                    <span
                      className={cn(
                        "text-xs font-medium",
                        changes
                          ? "text-amber-700 dark:text-amber-400"
                          : "text-muted-foreground",
                      )}
                    >
                      {changes ? "Asks you first" : "Only looks"}
                    </span>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-[0.8125rem] text-muted-foreground">
                The looking tools use a database account that cannot change
                anything. Each change made with apply_sql is noted in this
                project&apos;s activity.
              </p>
              <h4 className="mt-6 text-sm font-medium">In your own agent</h4>
              <p className="mt-0.5 mb-2.5 text-[0.8125rem] text-muted-foreground">
                The same tools from Python, with the AgentX framework.
              </p>
              <Sample
                name="agent.py"
                what="agent code"
                code={[
                  "import asyncio",
                  "",
                  "from agentx_dev import AgentType, AsyncAgentRunner, Claude, MCPClient",
                  "",
                  "",
                  "async def main():",
                  "    velte = await MCPClient.connect_stdio(",
                  `        r${quoted(agent.python).replace(/\\\\/g, "\\")},`,
                  `        r${quoted(agent.script).replace(/\\\\/g, "\\")},`,
                  `        "mcp", ${quoted(ref)},${looking ? ' "--read-only",' : ""}`,
                  "    )",
                  "    try:",
                  "        runner = AsyncAgentRunner(",
                  "            model=Claude(), agent=AgentType.ReAct, tools=await velte.list_tools()",
                  "        )",
                  '        answer = await runner.ainvoke("Check this project for errors.")',
                  "        print(answer.content)",
                  "    finally:",
                  "        await velte.close()",
                  "",
                  "",
                  "asyncio.run(main())",
                ].join("\n")}
              />
            </>
          ) : (
            <p className="text-sm text-muted-foreground">
              Restart Velte once to turn this on. AgentX connects through a part
              of Velte that the running copy does not have yet.
            </p>
          )
        ) : null}
      </div>
    </div>
  );
}

/**
 * The project's own dashboard sign-in. The sidebar tools use it for you, so
 * this is only needed if a browser asks for it by hand.
 */
export function StudioSignIn({ projectRef }: { projectRef: string }) {
  const notify = useToast();
  const [access, setAccess] = useState<StudioAccess | null>(null);
  const [busy, setBusy] = useState(false);
  const [visible, setVisible] = useState(false);

  async function reveal() {
    setBusy(true);
    try {
      setAccess(
        await api<StudioAccess>(`projects/${projectRef}/studio`, { post: {} }),
      );
    } catch (caught) {
      notify(
        caught instanceof ApiError
          ? caught.message
          : "The sign-in did not load. Try again.",
        "bad",
      );
    } finally {
      setBusy(false);
    }
  }

  if (!access)
    return (
      <ActionButton
        variant="outline"
        busy={busy}
        busyLabel="Getting the sign-in…"
        icon={<KeyIcon aria-hidden />}
        onClick={reveal}
      >
        Show Studio sign-in
      </ActionButton>
    );

  return (
    <>
      <dl className="divide-y">
        <Fact
          label="Username"
          about="Enter this if a browser asks you to sign in to Studio."
          value={access.username}
          what="Studio username"
        />
        <Fact
          label="Password"
          about="Treat this like any admin password."
          value={access.password}
          what="Studio password"
          extra={
            <Button
              variant="ghost"
              size="icon-sm"
              aria-label={visible ? "Hide the password" : "Show the password"}
              aria-pressed={visible}
              onClick={() => setVisible((shown) => !shown)}
              className="text-muted-foreground"
            >
              {visible ? <EyeSlashIcon aria-hidden /> : <EyeIcon aria-hidden />}
            </Button>
          }
        >
          {visible ? access.password : "•".repeat(16)}
        </Fact>
      </dl>
      <Button
        variant="outline"
        size="sm"
        className="mt-4"
        onClick={() => {
          setAccess(null);
          setVisible(false);
        }}
      >
        Hide sign-in
      </Button>
    </>
  );
}
