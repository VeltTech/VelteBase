"use client";

import { useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { PlusIcon } from "@phosphor-icons/react";
import { ActionButton } from "@/components/bits";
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
import { Label } from "@/components/ui/label";
import {
  api,
  ApiError,
  dockerUnavailable,
  projectPath,
  type ProjectSummary,
  type Host,
} from "@/lib/api";

export function CreateProject({
  open,
  onOpenChange,
  host,
  forImport = false,
}: {
  open: boolean;
  host?: Host;
  forImport?: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const router = useRouter();
  const notify = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // One key per name, so pressing the button twice never makes two projects.
  const request = useRef({ name: "", key: "" });

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const name = String(
      new FormData(event.currentTarget).get("name") ?? "",
    ).trim();
    if (!name) {
      setError("Give the project a name.");
      return;
    }
    if (request.current.name !== name)
      request.current = { name, key: crypto.randomUUID() };
    setBusy(true);
    setError("");
    try {
      const project = await api<ProjectSummary>("projects", {
        post: { name, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone },
        headers: { "Idempotency-Key": request.current.key },
      });
      request.current = { name: "", key: "" };
      notify("Project requested");
      onOpenChange(false);
      router.push(projectPath(project.ref) + (forImport ? "&view=import" : ""));
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "The project was not created. Try again.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) setError("");
        onOpenChange(next);
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>New project</DialogTitle>
          <DialogDescription>
            Velte builds a private project with its own database, sign-in, file
            storage, realtime and functions. You can watch every step on the
            project&apos;s page.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="flex flex-col gap-5" noValidate>
          <div className="flex flex-col gap-2">
            <Label htmlFor="project-name">Project name</Label>
            <Input
              id="project-name"
              name="name"
              maxLength={70}
              autoComplete="off"
              required
              autoFocus
              aria-invalid={error ? true : undefined}
              aria-describedby="project-name-help"
            />
            <p
              id="project-name-help"
              role={error ? "alert" : undefined}
              className={
                error
                  ? "text-sm font-medium text-bad"
                  : "text-sm text-muted-foreground"
              }
            >
              {error ||
                "Up to 70 characters. It is a label for people, so it does not have to be unique."}
            </p>
          </div>
          <p className="rounded-lg bg-muted px-3 py-2.5 text-sm text-muted-foreground">
            {host && (!host.worker || dockerUnavailable(host))
              ? "The request will enter the queue. Setup begins once Docker and the project worker are online."
              : host?.template
                ? "Each project uses separate containers and volumes on this computer. Pause unused projects to free memory."
                : "First setup downloads the project template and Docker images. This may take several minutes."}
          </p>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" type="button" />}>
              Cancel
            </DialogClose>
            <ActionButton
              type="submit"
              busy={busy}
              busyLabel="Creating…"
              icon={<PlusIcon aria-hidden weight="bold" />}
            >
              Create project
            </ActionButton>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
