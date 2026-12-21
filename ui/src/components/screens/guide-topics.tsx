import { type ReactNode } from "react";
import { CodeBlock } from "@/components/bits";
import { Code } from "@/components/rich";

function P({ children }: { children: ReactNode }) {
  return <p className="mt-4 leading-relaxed first:mt-0">{children}</p>;
}

function Example({ what, lines }: { what: string; lines: string[] }) {
  return <CodeBlock className="mt-3" what={what} code={lines.join("\n")} />;
}

/**
 * How to work inside a project. Studio's own "Docs" links open these
 * sections, so each one has to stand on its own. The ids are named in
 * runtime/studio-brand.js: change them in both places.
 */
export const TOPICS: { id: string; title: string; body: ReactNode }[] = [
  {
    id: "tables",
    title: "Tables and data",
    body: (
      <>
        <P>
          A project&apos;s data lives in tables in its PostgreSQL database.
          Table Editor works like a spreadsheet: choose New table, name the
          columns, then add and edit rows. SQL Editor runs any SQL you write,
          which is the quicker way to make several changes at once.
        </P>
        <Example
          what="table"
          lines={[
            "create table public.tasks (",
            "  id uuid primary key default gen_random_uuid(),",
            "  owner_id uuid not null default auth.uid() references auth.users (id),",
            "  title text not null,",
            "  done boolean not null default false,",
            "  created_at timestamptz not null default now()",
            ");",
          ]}
        />
        <P>
          Every table in the <Code>public</Code> schema can be reached from your
          application through the project&apos;s Data API, with no server code
          of your own. Connect, under App code, shows how to set up the client
          in JavaScript or Python. With that client, named <Code>velte</Code> in
          these examples:
        </P>
        <Example
          what="query"
          lines={[
            'const { data, error } = await velte.from("tasks").select("*").order("created_at");',
            'await velte.from("tasks").insert({ title: "Write the first task" });',
            'await velte.from("tasks").update({ done: true }).eq("id", taskId);',
          ]}
        />
        <P>
          A database function is SQL saved under a name, for work that should
          happen in one step inside the database. Create one under Database,
          then Functions, and call it with{" "}
          <Code>{'velte.rpc("function_name", { argument: value })'}</Code>.
        </P>
        <P>
          What a client can read or change is decided by access rules, in the
          next section. A new table with no rules returns nothing to the client
          key.
        </P>
      </>
    ),
  },
  {
    id: "access",
    title: "Access rules",
    body: (
      <>
        <P>
          The client key is visible to anyone who uses your application, so the
          database itself has to decide who may see which rows. PostgreSQL calls
          this row level security. When it is on for a table, a request sees
          only the rows that a rule, called a policy, allows.
        </P>
        <P>
          This policy lets each signed-in user read and change only the rows
          they own:
        </P>
        <Example
          what="policy"
          lines={[
            "alter table public.tasks enable row level security;",
            "",
            'create policy "Owners manage their own tasks" on public.tasks',
            "  for all to authenticated",
            "  using (owner_id = (select auth.uid()))",
            "  with check (owner_id = (select auth.uid()));",
          ]}
        />
        <P>
          <Code>using</Code> decides which existing rows can be seen or changed,
          and <Code>with check</Code> decides which new values are accepted.{" "}
          <Code>auth.uid()</Code> is the ID of the user making the request.
          Policies are listed and edited under Authentication, then Policies.
        </P>
        <P>
          Advisors, in the sidebar, checks the database for tables that are open
          to everyone and other common mistakes, and says how to fix each one.
          The project&apos;s server key skips every rule, so it belongs in
          server code only and never in a browser or mobile app.
        </P>
        <P>
          To let someone try your project for a while, give them a key that ends
          by itself: Project Settings, then API Keys, then Add a publishable
          key, and choose when it ends. Replacing a main key there asks how long
          the earlier one keeps working, so nothing breaks while your
          applications switch to the new one.
        </P>
      </>
    ),
  },
  {
    id: "sign-in",
    title: "Users and sign-in",
    body: (
      <>
        <P>
          Each project has its own users, separate from the people who sign in
          to this console. Authentication, then Users, lists them and lets you
          add or remove one by hand.
        </P>
        <Example
          what="sign-in code"
          lines={[
            "await velte.auth.signUp({ email, password });",
            "await velte.auth.signInWithPassword({ email, password });",
            "const { data: { user } } = await velte.auth.getUser();",
            "await velte.auth.signOut();",
          ]}
        />
        <P>
          After sign-in the client library sends the user&apos;s session with
          every request, which is how access rules know who is asking. A new
          account is confirmed straight away until you connect a mail server:
          Authentication, then Emails. With one connected you can turn on
          Confirm email, and password-reset and magic-link emails are sent
          through it.
        </P>
        <P>
          Authentication has a menu of its own, beside Users. Its pages decide
          who may sign up, what a password must contain, how long a session
          lasts, how many attempts one address gets, and whether authenticator
          apps and passkeys are offered. Sign-in through Google, GitHub and ten
          other services is switched on under Sign In / Providers, with a client
          ID and secret from that service. Saving restarts the project&apos;s
          sign-in service, which takes a few seconds. People who are signed in
          stay signed in.
        </P>
        <P>
          Attack Protection can ask for a CAPTCHA answer (you need your own
          hCaptcha or Turnstile account) and refuse passwords found in known
          leaks. Auth Hooks run your own code at moments of sign-in: a function
          in the project&apos;s database, or an address on the web. Audit Logs
          lists who signed in, who signed up and what was changed. Performance
          limits how long a sign-in request may take and how many database
          connections the sign-in service holds.
        </P>
        <P>
          OAuth Server lets other applications sign people in with their account
          in this project, the way &ldquo;Sign in with Google&rdquo; works. Each
          application is registered under OAuth Apps and gets a client ID, and a
          secret that is shown once. Your own site provides the page where
          people approve an application.
        </P>
      </>
    ),
  },
  {
    id: "notifications",
    title: "Notifications",
    body: (
      <>
        <P>
          The bell at the top of every page lists what has happened in the
          projects you can open, newest first: a new user, a service that
          stopped answering and when it came back, an API key that reached its
          end, an import, and changes to keys, sign-in settings or connection
          pooling. Each one says which project and which part of it, and leads
          to the page that shows it.
        </P>
        <P>
          The number on the bell counts what is new to you. Opening the list and
          closing it marks those as read, for you only. Anything wrong at this
          moment is listed first under &ldquo;Needs attention now&rdquo;, and
          the bell keeps a red dot until it is put right. Velte looks at each
          running project once a minute, so something that happens by itself
          shows up within a minute or so.
        </P>
      </>
    ),
  },
  {
    id: "files",
    title: "Files",
    body: (
      <>
        <P>
          Storage keeps files such as images and documents. Files are grouped
          into buckets. A private bucket, the default, serves a file only to
          requests its access rules allow. A public bucket serves any file to
          anyone who has its address.
        </P>
        <Example
          what="file code"
          lines={[
            'const path = user.id + "/report.pdf";',
            'await velte.storage.from("documents").upload(path, file);',
            'const { data } = await velte.storage.from("documents").createSignedUrl(path, 60);',
          ]}
        />
        <P>
          Rules for files are policies on the <Code>storage.objects</Code>{" "}
          table. This one gives each user a folder of their own, named after
          their user ID:
        </P>
        <Example
          what="file policy"
          lines={[
            'create policy "Users manage their own folder" on storage.objects',
            "  for all to authenticated",
            "  using (bucket_id = 'documents' and (storage.foldername(name))[1] = (select auth.uid())::text)",
            "  with check (bucket_id = 'documents' and (storage.foldername(name))[1] = (select auth.uid())::text);",
          ]}
        />
      </>
    ),
  },
  {
    id: "functions",
    title: "Edge Functions",
    body: (
      <>
        <P>
          An Edge Function is a small piece of server code, written in
          TypeScript, for work that must not run in the browser: calling a paid
          service with a secret key, sending a message, or checking a payment.
          Each function is a folder inside the project, at{" "}
          <Code>
            .velte/projects/PROJECT_REF/volumes/functions/NAME/index.ts
          </Code>
          . Every project starts with one, <Code>pilot-status</Code>, which you
          can copy.
        </P>
        <Example
          what="function"
          lines={[
            "Deno.serve(async (request) => {",
            "  const { name } = await request.json();",
            '  return Response.json({ message: "Hello " + name });',
            "});",
          ]}
        />
        <P>
          Call it from your application by its folder name. A call must carry
          the client key or a signed-in user&apos;s session, or it is refused.
        </P>
        <Example
          what="function call"
          lines={[
            'const { data, error } = await velte.functions.invoke("hello", {',
            '  body: { name: "Ada" },',
            "});",
          ]}
        />
        <P>
          If a saved change does not show, restart the functions service from a
          terminal in the project&apos;s folder:
        </P>
        <Example
          what="command"
          lines={["docker compose -f compose.yml restart functions"]}
        />
      </>
    ),
  },
  {
    id: "realtime",
    title: "Realtime",
    body: (
      <>
        <P>
          Realtime tells your application about changes as they happen, without
          asking again and again. It can report rows that are added, changed or
          removed in a table, and it can pass messages between people using the
          application at the same time.
        </P>
        <Example
          what="realtime code"
          lines={[
            "velte",
            '  .channel("tasks")',
            '  .on("postgres_changes", { event: "*", schema: "public", table: "tasks" }, (change) => {',
            "    console.log(change);",
            "  })",
            "  .subscribe();",
          ]}
        />
        <P>
          A table reports its changes only after it is added to the{" "}
          <Code>supabase_realtime</Code> publication, under Database, then
          Publications. Access rules still apply: a user hears only about rows
          they are allowed to read. The Realtime page in the sidebar shows the
          messages passing through, which helps when nothing seems to arrive.
        </P>
      </>
    ),
  },
  {
    id: "integrations",
    title: "Integrations",
    body: (
      <>
        <P>
          Integrations, in the sidebar, lists extra features a project can turn
          on. Each one starts switched off. Open it, choose its Enable button
          and confirm, and its own pages appear. These are checked on a running
          Velte project:
        </P>
        <dl className="mt-5 divide-y rounded-lg border bg-card px-5">
          {[
            [
              "Cron",
              "Runs SQL, a database function or a web request on a schedule, as often as every few seconds. Jobs and their last result are listed under Jobs.",
            ],
            [
              "Queues",
              "Holds messages for work that should happen later or be retried. Create a queue, then send and read messages from SQL or your application.",
            ],
            [
              "Vault",
              "Stores secrets such as outside API keys encrypted in the database. On from the start.",
            ],
            [
              "Database Webhooks",
              "Sends a web request whenever rows in a table are added, changed or removed. On from the start.",
            ],
            [
              "GraphQL",
              "Adds a GraphQL API beside the Data API, with a page for trying queries.",
            ],
            [
              "Data API",
              "The API every project already has. Its settings are read-only here because they live in the project's settings file.",
            ],
          ].map(([term, meaning]) => (
            <div
              key={term}
              className="grid grid-cols-1 gap-x-6 gap-y-1 py-3.5 sm:grid-cols-[11rem_minmax(0,1fr)]"
            >
              <dt className="text-[0.9375rem] font-semibold">{term}</dt>
              <dd className="text-[0.9375rem] leading-relaxed text-muted-foreground">
                {meaning}
              </dd>
            </div>
          ))}
        </dl>
        <P>
          Three parts of Studio are left out because they depend on services
          Velte does not run, so nothing here could confirm they work. The AI
          assistant needs a paid key from an outside AI provider. The Stripe
          sync is deployed through a hosted service Velte does not run. The
          connectors to outside services such as Airtable, Stripe and BigQuery
          each need an account and a key at that service.
        </P>
        <P>
          The database can still reach an outside service without them. The{" "}
          <Code>wrappers</Code> extension stays available under Database, then
          Extensions, and is set up from SQL Editor.
        </P>
      </>
    ),
  },
  {
    id: "extensions",
    title: "Database extensions",
    body: (
      <>
        <P>
          An extension adds a feature to PostgreSQL. Database, then Extensions,
          lists the ones that come with the project and turns each on or off.
          Common ones are <Code>vector</Code> for search by meaning,{" "}
          <Code>pg_trgm</Code> for search that forgives typing mistakes,{" "}
          <Code>pg_cron</Code> for work on a schedule and{" "}
          <Code>pg_stat_statements</Code> for finding slow queries.
        </P>
        <P>
          Turn an extension on before using it. Scheduled work, for example,
          needs <Code>pg_cron</Code> turned on first. Turning one off removes
          anything that depends on it, so check before you do.
        </P>
        <P>
          Each extension is written by its own authors. Where Studio links to
          PostgreSQL&apos;s manual or an extension&apos;s own page, that link
          still opens their site, because that is where its reference lives.
        </P>
      </>
    ),
  },
];
