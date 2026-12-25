"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Spinner } from "@/components/bits";
import { SessionProvider } from "@/components/session";
import { Button } from "@/components/ui/button";
import { api, ApiError, projectPath, type StudioAccess } from "@/lib/api";
import { isRailMode, railMode, setRailMode } from "@/lib/sidebar";
import { STUDIO } from "@/lib/studio";

// A Studio page can return to the project it came from, or to All projects.
// The console never follows an arbitrary destination supplied by a frame.
function returnToConsole(href: unknown, ref: string) {
  if (typeof href !== "string" || !URL.canParse(href)) return;
  const url = new URL(href);
  if (url.origin !== location.origin || url.username || url.password) return;
  if (url.pathname === "/") {
    window.location.assign(window.location.origin);
  } else if (
    url.pathname === "/project" &&
    url.searchParams.get("ref") === ref &&
    url.searchParams.getAll("ref").length === 1
  ) {
    window.location.assign(url.href);
  }
}

function Tool({ project, path }: { project: string; path: string }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [entry, setEntry] = useState("");
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    let studio = "";
    const timer = window.setTimeout(() => {
      controller.abort();
      setError("Studio took too long to open. Check the project and try again.");
    }, 30000);

    function receive(event: MessageEvent) {
      if (!studio || controller.signal.aborted || event.origin !== studio ||
          event.source !== frame.current?.contentWindow) return;
      const data = event.data;
      if (data?.type === "velte:ready") {
        window.clearTimeout(timer);
        setReady(true);
      } else if (data?.type === "velte:navigate") {
        returnToConsole(data.href, project);
      } else if (data?.type === "velte:rail" && isRailMode(data.mode)) {
        setRailMode(data.mode);
      }
    }

    async function open() {
      try {
        const access = await api<StudioAccess>("projects/" + project + "/studio", {
          post: {},
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (!access.open) throw new Error("Missing Studio address");
        const url = new URL(access.open);
        if (url.protocol !== "https:" || !url.hostname.endsWith("." + location.hostname) ||
            url.pathname !== "/velte-studio/enter" || url.username || url.password) {
          throw new Error("Invalid Studio address");
        }
        // The server also limits frame-src to this project's exact Studio origin.
        studio = url.origin;
        url.searchParams.set("to", path);
        url.searchParams.set("rail", railMode());
        setEntry(url.href);
      } catch (e) {
        if (controller.signal.aborted) return;
        window.clearTimeout(timer);
        setError(e instanceof ApiError ? e.message : "Studio could not open. Try again.");
      }
    }

    window.addEventListener("message", receive);
    void open();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      window.removeEventListener("message", receive);
    };
  }, [project, path]);

  return (
    <main className="fixed inset-0 bg-background">
      {entry && !error && (
        <iframe
          ref={frame}
          src={entry}
          title="Project tools"
          className="block size-full border-0"
          referrerPolicy="no-referrer"
          allow="clipboard-write"
          sandbox="allow-scripts allow-same-origin allow-forms allow-downloads allow-modals allow-popups allow-popups-to-escape-sandbox"
        />
      )}
      {!ready && (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-4 bg-background p-6 text-center text-sm">
          {error ? (
            <>
              <p role="alert">{error}</p>
              <Button onClick={() => window.location.reload()}>Try again</Button>
            </>
          ) : (
            <p role="status" className="flex items-center gap-2">
              <Spinner className="size-4" /> Opening Studio…
            </p>
          )}
          <a className="text-muted-foreground underline" href={projectPath(project)}>
            Back to project
          </a>
        </div>
      )}
    </main>
  );
}

function StudioWindow() {
  const params = useSearchParams();
  const project = params.get("ref") ?? "";
  const tool = params.get("tool") ?? "";
  if (!/^[a-f0-9]{20}$/.test(project) || !Object.hasOwn(STUDIO, tool)) {
    return <Link className="m-auto underline" href="/">Back to all projects</Link>;
  }
  return <Tool key={project + tool} project={project} path={STUDIO[tool as keyof typeof STUDIO]} />;
}

export default function StudioPage() {
  return (
    <SessionProvider>
      <Suspense>
        <StudioWindow />
      </Suspense>
    </SessionProvider>
  );
}
