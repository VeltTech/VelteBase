"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowRightIcon,
  CheckCircleIcon,
  PlugsConnectedIcon,
  ShieldCheckIcon,
  ShieldWarningIcon,
} from "@phosphor-icons/react";
import { Pill, Section } from "@/components/bits";
import { useProject } from "@/components/project/project-data";
import { useProtection } from "@/components/project/protection-summary";
import { Button, buttonVariants } from "@/components/ui/button";
import { api, ApiError, projectPath, type ImportReview, type Project } from "@/lib/api";
import { PROTECTION } from "@/lib/recovery";
import { cn } from "@/lib/utils";

const checks = [
  ["access", "Data and access rules", "Compare row counts. Test reads, writes and Realtime subscriptions with two users."],
  ["auth", "Sign-in and recovery", "Check email, providers and redirects. Test a fresh sign-in and a password reset. Existing sessions do not transfer."],
  ["files", "Private files and temporary keys", "Test private file access and ownership. Revoke the temporary cloud S3 keys when copying is finished."],
  ["services", "Functions and scheduled jobs", "Redeploy functions, secrets and jobs. Review extensions, roles and grants. Refresh materialized views."],
  ["recovery", "Recovery test", "Confirm the backup schedule and test restoring a backup to a separate project."],
  ["app", "Application connection", "Connect a test app with the Velte URL and new keys. Verify HTTPS and core workflows before switching live traffic."],
] as const;

export function reviewItems(review: ImportReview, copiedStorage: boolean) {
  const items = checks.filter(([name]) => name !== "files" || copiedStorage);
  const done = items.filter(([name]) => review.checked.includes(name)).length;
  return { items, done, complete: done === items.length };
}

export function ImportResults({
  project, review, copiedStorage, progress,
}: {
  project: Project;
  review: ImportReview;
  copiedStorage: boolean;
  progress: ReturnType<typeof reviewItems>;
}) {
  const { setConnecting } = useProject();
  const base = projectPath(project.ref);
  const { protection, missingKey, loading } = useProtection(project.ref);
  const protectedNow = protection?.status === "protected";
  const Shield = protectedNow ? ShieldCheckIcon : ShieldWarningIcon;
  const totals = [
    ["Application rows", review.rows],
    ["Auth accounts", review.accounts],
    ["Storage buckets", copiedStorage ? review.buckets : 0],
    ["Files verified", copiedStorage ? review.files : 0],
  ] as const;
  return (
    <header className="min-w-0 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            <CheckCircleIcon aria-hidden weight="fill" className="size-6 shrink-0 text-ok" />
            Import verified
          </h1>
          <p className="mt-1 max-w-xl text-sm text-muted-foreground [overflow-wrap:anywhere]">
            {project.name} · {progress.done} of {progress.items.length} application checks complete
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" className="max-sm:h-10" onClick={() => setConnecting(true)}>
            <PlugsConnectedIcon aria-hidden /> Connect your app
          </Button>
          <Link href={base} className={buttonVariants({ variant: "outline", size: "sm", className: "max-sm:h-10" })}>
            Open dashboard
          </Link>
        </div>
      </div>
      <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-border sm:grid-cols-4">
        {totals.map(([label, value]) => (
          <div key={label} className="bg-card px-4 py-3">
            <dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className="mt-0.5 text-lg font-medium tabular-nums">
              {value === null ? <span className="text-sm text-muted-foreground">Count unavailable</span> : value.toLocaleString()}
            </dd>
          </div>
        ))}
      </dl>
      <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
        <Link
          href={base + "&view=backups"}
          className={cn("inline-flex items-center gap-1.5 font-medium hover:underline", protectedNow ? "text-ok" : "text-hold")}
        >
          <Shield className="size-4" aria-hidden />
          {missingKey ? "Set up recovery key" : protection ? "Backups · " + PROTECTION[protection.status].label
            : loading ? "Checking backups…" : "Check backup status"}
          <ArrowRightIcon aria-hidden />
        </Link>
        <a href="#step-after" className="inline-flex items-center gap-1.5 font-medium text-link hover:underline">
          {progress.complete ? "Review completed checks" : "Review next steps"} <ArrowRightIcon aria-hidden />
        </a>
      </div>
      {!progress.complete && (
        <p className="text-sm text-muted-foreground">
          Velte does not switch your apps automatically.{" "}
          {copiedStorage && !review.checked.includes("files") &&
            "Test private file access and revoke the temporary cloud S3 keys when copying is finished."}
        </p>
      )}
    </header>
  );
}

export function ImportChecklist({
  projectRef, review, copiedStorage,
}: {
  projectRef: string;
  review: ImportReview;
  copiedStorage: boolean;
}) {
  const { refresh } = useProject();
  const { items, done, complete } = reviewItems(review, copiedStorage);
  const [saving, setSaving] = useState<{ name: string; checked: boolean } | null>(null);
  const [error, setError] = useState("");

  async function save(name: string, checked: boolean) {
    setError("");
    setSaving({ name, checked });
    try {
      await api(`projects/${projectRef}/import/checks`, {
        post: { revision: review.revision, name, checked },
      });
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Could not save this check. Try again.");
    } finally {
      await refresh();
      setSaving(null);
    }
  }

  return (
    <Section
      id="step-after"
      className="scroll-mt-24 lg:scroll-mt-0"
      title="5. Verify before switching apps"
      about="Mark each test after you perform it. Owners share this checklist. A new verified copy starts a fresh review."
      action={<Pill tone={complete ? "ok" : "hold"}>{done} of {items.length} checked</Pill>}
    >
      <div className="divide-y">
        {items.map(([name, title, about]) => (
          <label key={name} className="flex cursor-pointer items-start gap-3 py-3 first:pt-0">
            <input
              type="checkbox"
              className="mt-0.5 size-4 shrink-0 accent-primary"
              checked={saving?.name === name ? saving.checked : review.checked.includes(name)}
              aria-label={title}
              aria-disabled={Boolean(saving)}
              onChange={(e) => { if (!saving) void save(name, e.target.checked); }}
            />
            <span className="text-sm">
              <span className="block font-medium">{title}{saving?.name === name ? " · Saving…" : ""}</span>
              <span className="mt-0.5 block leading-5 text-muted-foreground">{about}</span>
            </span>
          </label>
        ))}
      </div>
      {error && <p role="alert" className="mt-2 text-sm text-bad">{error}</p>}
      <p className="mt-3 text-sm text-muted-foreground" role="status">
        {complete && "All checks marked complete. "}Keep the source available until you verify the switch.
      </p>
      <Link className="mt-3 inline-flex text-sm underline underline-offset-4" href="/guide#import-after">
        What to check after an import
      </Link>
    </Section>
  );
}
