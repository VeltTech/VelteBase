"use client";

import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { CodeBlock, Pill, StatusBadge } from "@/components/bits";
import { Code } from "@/components/rich";
import { IMPORT } from "@/components/screens/guide-import";
import { Bullets, P, Terms, Walk } from "@/components/screens/guide-parts";
import { TOPICS } from "@/components/screens/guide-topics";
import type { ProjectState, Role, ServiceStatus } from "@/lib/api";
import { cn } from "@/lib/utils";
import {
  PAIR_OK,
  ROLES,
  SERVICE_ABOUT,
  SERVICE_WORDS,
  STAGES,
  STATES,
} from "@/lib/vocabulary";

const SERVICE_ROWS: [string, string][] = [
  ["Database", SERVICE_ABOUT.db],
  ["Auth", SERVICE_ABOUT.auth],
  ["Data API", SERVICE_ABOUT.rest],
  ["Realtime", SERVICE_ABOUT.realtime],
  ["Storage", SERVICE_ABOUT.storage],
  ["Edge Functions", SERVICE_ABOUT.functions],
  ["API gateway", SERVICE_ABOUT.kong],
  ["Connection pooler", SERVICE_ABOUT.supavisor],
  ["Studio", SERVICE_ABOUT.studio],
];

const SERVICE_MEANING: Record<ServiceStatus, string> = {
  healthy: "Running and answering its health check.",
  starting:
    "Running, but not yet answering its health check. Normal for the first minute or two.",
  waiting: "Created, and waiting for a service it depends on.",
  unhealthy: "Running, but failing its health check.",
  stopped: "Not running. Expected for a paused project.",
};

const CONSOLE: { id: string; title: string; body: ReactNode }[] = [
  {
    id: "start",
    title: "Start here",
    body: (
      <>
        <P>
          Velte runs private backend projects on this computer. Each project is
          a complete backend of its own: a PostgreSQL database, user sign-in,
          file storage, realtime updates and server functions. Projects share
          nothing. Each one has separate keys, passwords, ports and data.
        </P>
        <Walk
          items={[
            {
              title: "Create a project",
              body: "On the Projects page, choose New project and give it a name. Owners and developers can do this.",
            },
            {
              title: "Wait for Ready",
              body: "Velte builds the project in six steps and shows which one it is on, how long it has taken, and each service as it comes up. The first project takes the longest, because Docker downloads the services. Keep the Velte window open.",
            },
            {
              title: "Look inside it",
              body: "The sidebar of a Ready project opens its database tools: Table Editor, SQL Editor, Authentication, Storage and the rest. They open Studio in this tab, already signed in, so there is no second password to type. All projects, at the top left of Studio, returns to Velte, and so does the browser's Back button. Sample app, in the same sidebar, lets you try sign-in, data, files and a function with one click.",
            },
            {
              title: "Connect your own application",
              body: "Choose Connect at the top of the project's page, and copy the Project URL and client key into your code.",
            },
          ]}
        />
        <p className="mt-6 rounded-lg bg-hold/12 px-4 py-3 text-[0.9375rem] leading-relaxed">
          This is a pilot on a single computer and it is not backed up yet. Use
          made-up names, emails and files.
        </p>
      </>
    ),
  },
  {
    id: "statuses",
    title: "What each status means",
    body: (
      <>
        <P>
          Every project shows one status. The same word and colour are used on
          every page.
        </P>
        <Terms
          items={(Object.keys(STATES) as ProjectState[]).map((state) => ({
            term: <StatusBadge state={state} />,
            meaning: STATES[state].meaning,
          }))}
        />
        <P>
          Ready means setup succeeded and Docker currently reports the expected
          services running. Unverified means Velte could not confirm the
          services. Open a stopped or degraded project to review the affected
          services and choose Start services. Activity shows the history of
          setup checks.
        </P>
      </>
    ),
  },
  {
    id: "setup",
    title: "What happens during setup",
    body: (
      <>
        <P>
          Setup is how a request becomes a running project. Every project goes
          through the same steps in the same order, and a failure at any step
          leaves the project in Failed with the reason.
        </P>
        <Walk
          items={STAGES.map((stage) => ({
            title: stage.name,
            body: stage.about,
          }))}
        />
        <P>
          The Windows launcher only opens your own workspace. When you
          explicitly run
          <code> python manage.py serve --pilot </code> and both demos are
          Ready, it runs one more check across the pair and records “{PAIR_OK}”
          in both activity lists.
        </P>
        <P>
          Retrying a failed project reuses its folder, keys and data. Nothing
          already stored is thrown away.
        </P>
      </>
    ),
  },
  {
    id: "services",
    title: "The services inside a project",
    body: (
      <>
        <P>
          A project is several small programs working together. The Services
          section of a project&apos;s overview lists each one with its live
          state, read straight from Docker every few seconds.
        </P>
        <Terms
          items={SERVICE_ROWS.map(([term, meaning]) => ({ term, meaning }))}
        />
        <P>Each service shows one of these states:</P>
        <Terms
          items={(Object.keys(SERVICE_WORDS) as ServiceStatus[]).map(
            (status) => ({
              term: (
                <Pill tone={SERVICE_WORDS[status].tone}>
                  {SERVICE_WORDS[status].label}
                </Pill>
              ),
              meaning: SERVICE_MEANING[status],
            }),
          )}
        />
      </>
    ),
  },
  {
    id: "connect",
    title: "Connecting an application",
    body: (
      <>
        <P>
          A Ready project has a Connect button at the top of its page. It holds
          everything an application needs, and owners and developers of the
          project can open it. The Project URL is an address for code to call.
          It is not a page to visit, which is why opening it in a browser asks
          for a sign-in: to look at the database, use the tools in the sidebar
          instead.
        </P>
        <Terms
          items={[
            {
              term: "Project URL",
              meaning: (
                <>
                  The address your application talks to, for example{" "}
                  <Code>http://127.0.0.1:24000</Code>. Sign-in, data, files and
                  functions all go through it.
                </>
              ),
            },
            {
              term: "Client key",
              meaning:
                "Identifies your application to the project. It is meant to be used in browser and mobile code, because the access rules decide what each signed-in user can reach.",
            },
            {
              term: "Database, session mode",
              meaning:
                "For direct PostgreSQL connections that stay open, such as psql, migrations or an ORM.",
            },
            {
              term: "Database, transaction mode",
              meaning:
                "For many short-lived connections, such as serverless functions.",
            },
          ]}
        />
        <P>
          There are two kinds of account, and they never mix. A{" "}
          <strong className="font-semibold">workspace member</strong> signs in
          to this console. An{" "}
          <strong className="font-semibold">application account</strong> is a
          user of one project, created through that project&apos;s own sign-up,
          like the test account in the sample app.
        </P>
        <P>
          The database tools in a project&apos;s sidebar belong to{" "}
          <strong className="font-semibold">Studio</strong>, the dashboard for
          browsing a project&apos;s tables, users and files. Each project has
          its own Studio with its own generated sign-in. Velte signs workspace
          owners in automatically, so there is no second password to type. If a
          browser ever asks for it by hand, the sign-in is under Project
          settings.
        </P>
      </>
    ),
  },
  {
    id: "pause",
    title: "Pausing and resuming",
    body: (
      <>
        <P>
          A running project uses memory even when nobody is using it. Pause
          stops its services and keeps everything else: data, keys, settings and
          ports. Applications cannot reach a paused project.
        </P>
        <P>
          Resume starts the services again and repeats the service checks, so a
          project is only marked Ready once it has been verified after starting.
          This usually takes a minute or two, and the project&apos;s page shows
          the same live progress as a first setup. Pause and Resume are under
          Project settings.
        </P>
        <P>
          Owners and developers of a project can pause and resume it. Closing
          the Velte window does not pause anything: projects that are already
          running keep running in Docker.
        </P>
      </>
    ),
  },
  {
    id: "roles",
    title: "Who can do what",
    body: (
      <>
        <Terms
          items={(Object.keys(ROLES) as Role[]).map((role) => ({
            term: ROLES[role].label,
            meaning: ROLES[role].can,
          }))}
        />
        <P>
          An owner adds people under Settings, Members: their email address, a
          role and a starting password to pass on. The same place changes a
          role, gives a developer or viewer a project they did not create, sets
          a new password for someone who forgot theirs, and removes people.
        </P>
      </>
    ),
  },
  {
    id: "failed",
    title: "When a project fails",
    body: (
      <>
        <P>
          Open the project. The panel at the top names the step that stopped,
          gives the reason and suggests what to try. Then choose Retry
          provisioning.
        </P>
        <P>The usual causes:</P>
        <Bullets
          items={[
            <>
              <strong className="font-semibold">Docker is not running.</strong>{" "}
              Start Docker Desktop. Queued work resumes automatically when the
              engine and worker are available. For a failed project, select
              Retry provisioning.
            </>,
            <>
              <strong className="font-semibold">
                No internet on the first start.
              </strong>{" "}
              The first project needs to reach GitHub and the container
              registries.
            </>,
            <>
              <strong className="font-semibold">A port is taken.</strong> The
              first project uses ports 24000 to 24002, and each later project
              takes the next three. Free the port, then retry.
            </>,
            <>
              <strong className="font-semibold">
                The SDK is not installed.
              </strong>{" "}
              Run <Code>npm ci --ignore-scripts</Code> in the Velte folder.
            </>,
          ]}
        />
        <P>
          To look inside a project, open a terminal in its folder,{" "}
          <Code>.velte/projects/PROJECT_REF/</Code>, and list its services:
        </P>
        <CodeBlock
          className="mt-3"
          what="command"
          code="docker compose -f compose.yml ps"
        />
        <P>To read one service&apos;s own log, for example the database:</P>
        <CodeBlock
          className="mt-3"
          what="command"
          code="docker compose -f compose.yml logs db"
        />
      </>
    ),
  },
  {
    id: "storage",
    title: "Where everything is kept",
    body: (
      <Bullets
        items={[
          <>
            Generated settings and private credentials live in the{" "}
            <Code>.velte</Code> folder next to Velte, under the current Windows
            user.
          </>,
          "The console and every project listen on this computer only (127.0.0.1). Nothing is reachable from the network.",
          "Each project keeps its database and files in its own Docker volumes.",
          <>
            To back up, copy the catalog and the <Code>.velte</Code> folder
            together. Tested backups and point-in-time recovery are planned for
            a later release.
          </>,
        ]}
      />
    ),
  },
  {
    id: "terms",
    title: "Words used in this console",
    body: (
      <Terms
        items={[
          [
            "Project",
            "One complete backend: database, sign-in, storage, realtime and functions.",
          ],
          [
            "Project reference",
            "The 20-character ID that names a project in commands and on disk.",
          ],
          [
            "Worker",
            "The part of Velte that builds, starts and pauses projects. It runs inside the Velte window.",
          ],
          [
            "Gateway",
            "The single address in front of a project's services. The Project URL points at it.",
          ],
          [
            "Client key",
            "The key an application sends with every request so the project knows which app is calling.",
          ],
          [
            "Connection pooler",
            "A shared set of database connections, for tools that speak PostgreSQL directly.",
          ],
          [
            "Access rules",
            "Rules inside the database and storage that limit each signed-in user to their own rows and files. Their technical name is row-level security policies.",
          ],
          [
            "Studio",
            "The dashboard for one project's tables, users and files. It carries Velte's mark and links back to all projects.",
          ],
          [
            "Isolation check",
            "A test that two projects cannot use each other's keys, users or files.",
          ],
        ].map(([term, meaning]) => ({ term, meaning }))}
      />
    ),
  },
];

// Working inside a project comes straight after connecting to one, and
// bringing an existing project in comes after that.
const AFTER = CONSOLE.findIndex((section) => section.id === "connect") + 1;
const SECTIONS = [
  ...CONSOLE.slice(0, AFTER),
  ...TOPICS,
  ...IMPORT,
  ...CONSOLE.slice(AFTER),
];

export function GuideScreen() {
  const [active, setActive] = useState(SECTIONS[0].id);

  // A link from Studio names the section to open. The page is drawn after
  // the address is read, so the browser's own jump comes too early.
  useEffect(() => {
    const wanted = decodeURIComponent(window.location.hash.slice(1));
    const section = SECTIONS.find((item) => item.id === wanted);
    if (section) document.getElementById(section.id)?.scrollIntoView();
  }, []);

  // Highlight the section being read in the table of contents: the last one
  // whose heading has reached the line where a chosen section comes to rest.
  // At the very end of the page the last sections cannot scroll that far up,
  // so there the last one counts as being read.
  useEffect(() => {
    let frame = 0;
    const mark = () => {
      frame = 0;
      const root = document.documentElement;
      const line =
        (parseFloat(getComputedStyle(root).scrollPaddingTop) || 0) + 96 + 12;
      let reading = SECTIONS[0].id;
      for (const section of SECTIONS) {
        const element = document.getElementById(section.id);
        if (element && element.getBoundingClientRect().top <= line)
          reading = section.id;
      }
      if (window.innerHeight + window.scrollY >= root.scrollHeight - 2)
        reading = SECTIONS[SECTIONS.length - 1].id;
      setActive(reading);
    };
    const later = () => {
      if (!frame) frame = requestAnimationFrame(mark);
    };
    mark();
    window.addEventListener("scroll", later, { passive: true });
    window.addEventListener("resize", later);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", later);
      window.removeEventListener("resize", later);
    };
  }, []);

  return (
    <>
      <h1 className="text-2xl">Guide</h1>
      <p className="mt-1.5 max-w-[65ch] text-[0.9375rem] text-muted-foreground">
        How this console and your projects work, in plain language. Every term
        used on the other pages is explained here, and the documentation links
        inside a project open this page.
      </p>

      <div className="mt-8 gap-12 lg:grid lg:grid-cols-[13.5rem_minmax(0,1fr)]">
        <nav
          aria-label="On this page"
          className="mb-10 rounded-lg border bg-card p-4 lg:sticky lg:top-24 lg:mb-0 lg:self-start lg:border-0 lg:bg-transparent lg:p-0"
        >
          <h2 className="px-2.5 text-xs font-semibold text-muted-foreground">
            On this page
          </h2>
          <ol className="mt-2 flex flex-col">
            {SECTIONS.map((section) => (
              <li key={section.id}>
                <Link
                  href={"#" + section.id}
                  aria-current={active === section.id ? "location" : undefined}
                  className={cn(
                    "block rounded-lg px-2.5 py-2 text-sm leading-snug text-muted-foreground transition-colors duration-150 outline-none hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 lg:py-1.5",
                    active === section.id &&
                      "font-medium text-foreground lg:bg-secondary",
                  )}
                >
                  {section.title}
                </Link>
              </li>
            ))}
          </ol>
        </nav>

        <div className="flex max-w-[70ch] min-w-0 flex-col gap-14">
          {SECTIONS.map((section) => (
            <section
              key={section.id}
              id={section.id}
              aria-labelledby={section.id + "-title"}
              className="scroll-mt-24"
            >
              <h2 id={section.id + "-title"} className="text-xl font-medium">
                {section.title}
              </h2>
              <div className="mt-4">{section.body}</div>
            </section>
          ))}
        </div>
      </div>
    </>
  );
}
