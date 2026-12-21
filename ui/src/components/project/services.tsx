import { ArrowUpRightIcon, PlugsConnectedIcon } from "@phosphor-icons/react";
import { ServiceIndex, WaitingDots } from "@/components/project/service-dots";
import { Pill } from "@/components/bits";
import { Skeleton } from "@/components/ui/skeleton";
import type { ProjectState, ServiceReport } from "@/lib/api";
import { SERVICE_ABOUT, SERVICE_WORDS } from "@/lib/vocabulary";

// The order people think about a backend in, not the order Docker lists it.
const ORDER = [
  "db",
  "auth",
  "rest",
  "realtime",
  "storage",
  "functions",
  "kong",
  "api-gw",
  "supavisor",
  "studio",
  "meta",
  "imgproxy",
];

function rank(name: string) {
  const index = ORDER.indexOf(name);
  return index < 0 ? ORDER.length : index;
}

/** What choosing a service's card does. */
export interface ServiceAction {
  /** Says what happens, for example "Open users". */
  label: string;
  /** True when it opens the project's Studio. */
  external: boolean;
  run: () => void;
}

const CARD = "h-full rounded-lg border bg-card px-4 py-3.5";

/** One card per service, with its live state as Docker reports it. */
export function Services({
  report,
  state,
  actionFor,
}: {
  report: ServiceReport | null;
  state: ProjectState;
  /** The action for a service, or null when there is nothing to open. */
  actionFor: (name: string) => ServiceAction | null;
}) {
  const services = [...(report?.services ?? [])].sort(
    (a, b) => rank(a.name) - rank(b.name) || a.label.localeCompare(b.label),
  );
  const healthy = services.filter((service) => service.status === "healthy");

  return (
    <section
      id="services"
      aria-labelledby="services-title"
      className="scroll-mt-20"
    >
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 id="services-title" className="text-lg">
          Services
        </h2>
        {services.length ? (
          <p
            className="text-sm text-muted-foreground tabular-nums"
            aria-live="polite"
          >
            {healthy.length} of {services.length} healthy
          </p>
        ) : null}
        {report ? (
          <ServiceIndex services={services} />
        ) : (
          <WaitingDots large className="h-9" />
        )}
        <p className="basis-full text-sm text-muted-foreground">
          {report?.available && report.built
            ? state === "ready"
              ? "Select a dot to find its service. Select a service to open its tool."
              : "Select a dot to find its service. Tools open when setup is complete."
            : "This list updates automatically when service information is available."}
        </p>
      </div>

      <div className="mt-4">
        {!report ? (
          <div
            aria-hidden
            className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3"
          >
            {[0, 1, 2, 3, 4, 5].map((card) => (
              <Skeleton key={card} className="h-[6.5rem] rounded-lg" />
            ))}
          </div>
        ) : !report.available ? (
          <p className="rounded-lg border border-hold/35 bg-hold/12 px-4 py-3 text-sm">
            <span className="font-medium">Service health is unknown.</span>{" "}
            <span className="text-muted-foreground">{report.reason}</span>
          </p>
        ) : !services.length ? (
          <p className="rounded-lg border border-dashed px-4 py-6 text-sm text-muted-foreground">
            {state === "failed"
              ? "This project stopped before its services were created."
              : "Services appear here as soon as Velte has configured the project."}
          </p>
        ) : (
          <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {services.map((service) => {
              const word = SERVICE_WORDS[service.status];
              const action =
                service.status === "healthy" ? actionFor(service.name) : null;
              const body = (
                <>
                  <span className="flex items-center justify-between gap-3">
                    <span className="truncate font-mono text-[0.6875rem] tracking-wider text-muted-foreground uppercase">
                      {service.label}
                    </span>
                    <Pill
                      tone={word.tone}
                      live={state === "ready" && service.status === "starting"}
                    >
                      {word.label}
                    </Pill>
                  </span>
                  <span className="mt-2 block text-[0.8125rem] leading-snug text-muted-foreground">
                    {SERVICE_ABOUT[service.name] ?? "Part of this project."}
                  </span>
                  {action ? (
                    <span className="mt-3 flex items-center gap-1.5 text-[0.8125rem] font-medium text-foreground">
                      {action.external ? (
                        <ArrowUpRightIcon aria-hidden className="size-3.5" />
                      ) : (
                        <PlugsConnectedIcon aria-hidden className="size-3.5" />
                      )}
                      {action.label}
                      {action.external ? (
                        <span className="sr-only">(opens Studio)</span>
                      ) : null}
                    </span>
                  ) : null}
                </>
              );
              return (
                <li
                  key={service.name}
                  id={"service-" + service.name}
                  tabIndex={-1}
                  className="scroll-mt-24 rounded-lg target:ring-2 target:ring-ring focus-visible:outline-ring"
                >
                  {action ? (
                    <button
                      type="button"
                      onClick={action.run}
                      className={
                        CARD +
                        " block w-full text-left outline-none transition-[background-color,border-color,scale] duration-150 ease-out hover:border-input hover:bg-muted/50 focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/50 active:scale-[0.99]"
                      }
                    >
                      {body}
                    </button>
                  ) : (
                    <div className={CARD}>{body}</div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}
