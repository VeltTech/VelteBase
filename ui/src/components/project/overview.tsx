"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import {
  AppWindowIcon,
  ArrowClockwiseIcon,
  CalendarBlankIcon,
  CaretDownIcon,
  CheckIcon,
  DatabaseIcon,
  DotsNineIcon,
  GlobeHemisphereWestIcon,
  HardDrivesIcon,
  KeyIcon,
  MapPinIcon,
  SealCheckIcon,
  TableIcon,
  TreeStructureIcon,
  type Icon,
} from "@phosphor-icons/react";
import { TONES } from "@/components/bits";
import { STUDIO, useProject } from "@/components/project/project-data";
import { ProtectionSummary } from "@/components/project/protection-summary";
import { ServiceDots } from "@/components/project/service-dots";
import {
  Traffic,
  useMetrics,
  type Resources,
} from "@/components/project/overview-traffic";
import { useToast } from "@/components/toast";
import { type Project, type Connection, projectPath } from "@/lib/api";
import { moment } from "@/lib/format";
import { PAIR_OK, PASSED, STATES, type Tone } from "@/lib/vocabulary";

function CopyMenu({
  connection,
  reference,
}: {
  connection: Connection;
  reference: string;
}) {
  const [open, setOpen] = useState(false);
  const [done, setDone] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const dismiss = useRef<HTMLButtonElement>(null);
  const notify = useToast();
  useEffect(() => {
    if (!open) return;
    const close = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        dismiss.current?.focus();
      }
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);
  useEffect(() => {
    if (!done) return;
    const timer = setTimeout(() => setDone(false), 1500);
    return () => clearTimeout(timer);
  }, [done]);
  async function copy(label: string, value: string) {
    setOpen(false);
    try {
      await navigator.clipboard.writeText(value);
      setDone(true);
      notify("Copied the " + label);
    } catch {
      notify(
        "Clipboard access is blocked. Select the value and copy it manually.",
        "bad",
      );
    }
  }
  return (
    <div
      className="url-copy"
      ref={root}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null))
          setOpen(false);
      }}
    >
      <button
        onClick={() => copy("project URL", connection.url)}
        aria-label="Copy the project URL"
      >
        {done ? (
          <CheckIcon size={15} weight="bold" className="text-ok" />
        ) : (
          "Copy"
        )}
      </button>
      <button
        ref={dismiss}
        aria-label="More copy options"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <CaretDownIcon aria-hidden size={13} />
      </button>
      {open && (
        <div className="overview-popover">
          <button onClick={() => copy("project URL", connection.url)}>
            Project URL
          </button>
          <button onClick={() => copy("project reference", reference)}>
            Project reference
          </button>
          {connection.publishableKey ? (
            <button
              onClick={() =>
                copy("publishable key", connection.publishableKey ?? "")
              }
            >
              Publishable key
            </button>
          ) : null}
          <button onClick={() => copy("client key", connection.anonKey)}>
            Client key (anon)
          </button>
        </div>
      )}
    </div>
  );
}

function Fact({
  icon: Glyph,
  label,
  children,
  href,
  onOpen,
  outside = false,
  tone,
  hint,
  dim = false,
}: {
  icon: Icon;
  label: string;
  children: ReactNode;
  href?: string;
  /** What choosing the fact does, when it is not a page of this console. */
  onOpen?: () => void;
  /** The link opens in a new tab. */
  outside?: boolean;
  tone?: Tone;
  hint?: string;
  dim?: boolean;
}) {
  const content = (
    <>
      <span className={"fact-symbol " + (tone ? TONES[tone].text : "")}>
        <Glyph
          aria-hidden
          size={tone ? 31 : 22}
          weight={tone ? "bold" : "regular"}
        />
      </span>
      <span className="min-w-0">
        <span className="v-label">{label}</span>
        <span className={"fact-value" + (dim ? " quiet" : "")}>{children}</span>
      </span>
    </>
  );
  return (
    <li>
      {onOpen ? (
        <button
          type="button"
          className="project-fact"
          title={hint}
          onClick={onOpen}
        >
          {content}
        </button>
      ) : href && outside ? (
        <a
          href={href}
          target="_blank"
          rel="noopener"
          className="project-fact"
          title={hint}
        >
          {content}
        </a>
      ) : href ? (
        <Link href={href} className="project-fact" title={hint}>
          {content}
        </Link>
      ) : (
        <div className="project-fact" title={hint}>
          {content}
        </div>
      )}
    </li>
  );
}

const capital = (text: string) => text.replace(/^./, (c) => c.toUpperCase());

function ResourceLine({ resources }: { resources?: Resources }) {
  const db = resources;
  const percent = (value?: number) => (value == null ? "—" : value + "%");
  return (
    <span className="db-resources">
      <span>
        CPU <b>{percent(db?.cpu)}</b>
      </span>
      <span title="PostgreSQL database size">
        Disk{" "}
        <b>
          {db?.bytes == null
            ? "—"
            : db.bytes >= 1073741824
              ? (db.bytes / 1073741824).toFixed(1) + " GB"
              : Math.round(db.bytes / 1048576) + " MB"}
        </b>
      </span>
      <span>
        RAM <b>{percent(db?.ram)}</b>
      </span>
      <span>
        <b>
          {db?.connections == null ? "—" : db.connections + "/" + db.capacity}
        </b>{" "}
        conns
      </span>
    </span>
  );
}

function DatabaseMap({
  project,
  resources,
}: {
  project: Project;
  resources?: Resources;
}) {
  const [network, setNetwork] = useState(false);
  const { toolsBlocked, openStudio, setConnecting } = useProject();
  const db = project.services.services.find((s) => s.name === "db");
  const { connection } = project;
  const online = project.services.available && db?.status === "healthy";
  const open = !toolsBlocked
    ? () => openStudio(STUDIO.database)
    : connection
      ? () => setConnecting(true)
      : undefined;
  const content = (
    <>
      <span className="db-content">
        <span className={"db-icon" + (online ? " online" : "")}>
          <DatabaseIcon aria-hidden size={21} />
        </span>
        <span className="min-w-0">
          <strong>Primary Database</strong>
          <span>{project.region}</span>
          <span>PostgreSQL</span>
        </span>
        <HardDrivesIcon
          aria-hidden
          className="ml-auto text-muted-foreground"
          size={25}
        />
      </span>
      <ResourceLine resources={resources} />
    </>
  );
  return (
    <section className="database-map" aria-label="Project infrastructure">
      <div className="map-switch">
        <button
          aria-label="Database view"
          title="Database view"
          aria-pressed={!network}
          onClick={() => setNetwork(false)}
        >
          <TreeStructureIcon aria-hidden size={17} />
        </button>
        <button
          aria-label="Network view"
          title="Network view"
          aria-pressed={network}
          onClick={() => setNetwork(true)}
        >
          <GlobeHemisphereWestIcon aria-hidden size={17} />
        </button>
      </div>
      {network ? (
        <div className="db-node network-details">
          <strong>Project network</strong>
          {connection ? (
            <>
              <dl>
                <div>
                  <dt>API gateway</dt>
                  <dd>{new URL(connection.url).host}</dd>
                </div>
                <div>
                  <dt>Session pooler</dt>
                  <dd>{connection.poolPort}</dd>
                </div>
                <div>
                  <dt>Transaction pooler</dt>
                  <dd>{connection.transactionPort}</dd>
                </div>
              </dl>
              <button onClick={() => setConnecting(true)}>
                View connection details
              </button>
            </>
          ) : (
            <p>
              Connection details require a ready project and developer or owner
              access.
            </p>
          )}
        </div>
      ) : open ? (
        <button
          className="db-node"
          onClick={open}
          title={toolsBlocked ? "Connection details" : "Open database tables"}
        >
          {content}
        </button>
      ) : (
        <div className="db-node">{content}</div>
      )}
    </section>
  );
}

export function ProjectOverview({
  project,
  status,
  panel,
}: {
  project: Project;
  status: { text: string; tone: Tone };
  panel: ReactNode;
}) {
  const { setConnecting, openStudio, toolsBlocked, refresh, error } = useProject();
  const { connection } = project;
  const endpoint = connection ? new URL(connection.url) : null;
  const apiPort = endpoint?.port || (endpoint?.protocol === "https:" ? "443" : "80");
  const metrics = useMetrics(project);
  const active = project.state === "ready";
  const passed = project.events.find(
    (e) => e.message === PASSED || e.message === PAIR_OK,
  );
  const base = projectPath(project.ref);
  const checks = project.live === "unknown" ? [] : project.services.services;
  const [refreshing, setRefreshing] = useState(false);
  return (
    <div className="project-overview">
      {!active && (
        <h1 className="mb-5 break-words text-3xl font-semibold">
          {project.name}
        </h1>
      )}
      <div className="mb-6 empty:hidden">{panel}</div>
      <div className="overview-split">
        <div className="project-summary">
          {active && <h1>{project.name}</h1>}
          {connection ? (
            <div className="url-line">
              <span translate="no">{connection.url}</span>
              <CopyMenu connection={connection} reference={project.ref} />
            </div>
          ) : (
            <p className="mt-2 text-sm text-muted-foreground">
              {active ? project.region : STATES[project.state].meaning}
            </p>
          )}
          {active && !error && <ProtectionSummary projectRef={project.ref} />}
          <ul className="project-facts">
            <Fact
              label="Status"
              icon={DotsNineIcon}
              tone={status.tone}
              href="#services"
              hint="View services"
            >
              <span>{status.text}</span>
              {checks.length > 0 && (
                <span
                  className="health-mini"
                  title={project.healthy + " of " + checks.length + " healthy"}
                >
                  <span className="sr-only">
                    {project.healthy} of {checks.length} running
                  </span>
                  <ServiceDots services={checks} compact lit={checks.length} />
                </span>
              )}
            </Fact>
            <Fact
              label="Region"
              icon={MapPinIcon}
              href={base + "&view=settings"}
              hint="Where the project services run"
            >
              {project.region}
            </Fact>
            <Fact
              label="Created"
              icon={CalendarBlankIcon}
              href={base + "&view=activity"}
              hint="See everything Velte has done with this project"
            >
              {capital(moment(project.created))}
            </Fact>
            <Fact
              label="Full test"
              icon={SealCheckIcon}
              href={base + "&view=activity"}
              dim={!passed}
              hint="Each time Velte starts this project it signs in, reads and writes data, stores a file and calls a function, then removes what it made. Status shows how its services are doing now."
            >
              {passed ? "Passed " + moment(passed.time) : "Not run yet"}
            </Fact>
            {connection ? (
              <Fact
                label="API keys"
                icon={KeyIcon}
                href={base + "&view=keys"}
                hint="See, copy and reveal this project's keys"
              >
                Publishable and secret
              </Fact>
            ) : null}
            {connection ? (
              <Fact
                label="Sample app"
                icon={AppWindowIcon}
                href={"/demo?ref=" + encodeURIComponent(project.ref)}
                outside
                hint="A small working app that signs in and saves rows in this project. Opens in a new tab."
              >
                Try this project
              </Fact>
            ) : null}
          </ul>
        </div>
        <DatabaseMap project={project} resources={metrics.reading?.resources} />
      </div>
      {active && <Traffic metrics={metrics} />}
      <div className="overview-links">
        {connection && (
          <>
            <button onClick={() => setConnecting(true)}>
              API port <strong>{apiPort}</strong>
            </button>
            <Link
              href={base + "&connect=database&pool=session"}
              replace
              scroll={false}
            >
              Session pooler <strong>{connection.poolPort}</strong>
            </Link>
            <Link
              href={base + "&connect=database&pool=transaction"}
              replace
              scroll={false}
            >
              Transaction pooler <strong>{connection.transactionPort}</strong>
            </Link>
          </>
        )}
        <span className="flex-1" />
        {!toolsBlocked && (
          <button
            className="overview-btn"
            onClick={() => openStudio(STUDIO.tables)}
          >
            <TableIcon aria-hidden size={16} />
            Open Table Editor
          </button>
        )}
        <button
          className="overview-btn"
          disabled={refreshing}
          onClick={async () => {
            setRefreshing(true);
            try {
              await refresh();
            } finally {
              setRefreshing(false);
            }
          }}
        >
          <ArrowClockwiseIcon
            size={16}
            aria-hidden
            className={refreshing ? "animate-spin" : ""}
          />
          Refresh status
        </button>
      </div>
    </div>
  );
}
