"use client";

import Link from "next/link";
import { BookOpenIcon } from "@phosphor-icons/react";
import { Fact } from "@/components/project/connect";
import { STUDIO, useProject } from "@/components/project/project-data";
import { Secret } from "@/components/project/secret";
import { Notice } from "@/components/bits";
import { projectPath, type Connection } from "@/lib/api";

/** Storage's own menu, as the database tools lay it out: Files is a page of
    those tools, S3 is Velte's. */
const ITEM =
  "flex shrink-0 items-center justify-between gap-2 rounded-md px-3 py-1.5 text-left text-sm text-muted-foreground outline-none transition-colors duration-150 hover:bg-muted hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring aria-[current=page]:bg-muted aria-[current=page]:font-medium aria-[current=page]:text-foreground aria-disabled:cursor-not-allowed aria-disabled:opacity-50 lg:mx-3 lg:py-[3px] lg:text-[0.8125rem] lg:leading-[1.43] lg:text-foreground/80 lg:aria-[current=page]:font-semibold";

function Group({
  heading,
  first,
  children,
}: {
  heading: string;
  first?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div
      role="group"
      aria-label={heading}
      className={
        "flex shrink-0 gap-1 lg:flex-col lg:gap-px lg:py-4 " +
        (first ? "" : "lg:border-t")
      }
    >
      <p
        aria-hidden
        className="hidden px-6 pb-[7px] font-mono text-[0.8125rem] leading-[1.43] text-muted-foreground uppercase lg:block"
      >
        {heading}
      </p>
      {children}
    </div>
  );
}

/** A section heading and its line, as Supabase's S3 page has them. */
function Section({
  title,
  about,
  action,
}: {
  title: string;
  about: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
        <p className="mt-0.5 text-sm text-muted-foreground">{about}</p>
      </div>
      {action}
    </div>
  );
}

function S3Page({
  s3,
  owner,
}: {
  s3: NonNullable<Connection["s3"]>;
  owner: boolean;
}) {
  return (
    <div className="space-y-10">
      <section>
        <Section
          title="Connection"
          about="Connect to your buckets with any S3-compatible tool or library through the S3 protocol."
          action={
            <Link
              href="/guide#files"
              className="inline-flex h-7 items-center gap-1.5 rounded-md border px-2.5 text-[0.8125rem] font-medium hover:bg-muted"
            >
              <BookOpenIcon aria-hidden className="size-3.5" />
              Docs
            </Link>
          }
        />
        <div className="rounded-lg border bg-card">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b px-5 py-4">
            <div>
              <p className="text-sm font-medium">S3 protocol connection</p>
              <p className="mt-0.5 text-[0.8125rem] text-muted-foreground">
                Clients can reach this project&apos;s storage through the S3
                protocol. It is always on in Velte.
              </p>
            </div>
            <span className="local-chip">On</span>
          </div>
          <dl className="divide-y px-5 py-4">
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
          </dl>
        </div>
      </section>
      <section>
        <Section
          title="Access keys"
          about="The key this project's storage accepts. It reaches every bucket and skips row-level security, so keep it on a server, never in a browser or app."
        />
        <div className="rounded-lg border bg-card px-5 py-4">
          <dl className="divide-y">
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
        </div>
      </section>
    </div>
  );
}

export function StorageSettings({
  connection,
  owner,
}: {
  connection: Connection | undefined;
  owner: boolean;
}) {
  const { ref, openStudio, toolsBlocked } = useProject();
  const s3 = connection?.s3;
  return (
    <div className="flex flex-col lg:flex-row">
      <div className="min-w-0 px-4 pt-6 sm:px-6 lg:sticky lg:top-12 lg:h-[calc(100dvh-3rem)] lg:w-64 lg:shrink-0 lg:overflow-y-auto lg:border-r lg:bg-card lg:p-0">
        <p className="pb-2 text-[0.8125rem] text-muted-foreground lg:flex lg:h-12 lg:items-center lg:border-b lg:px-6 lg:pb-0 lg:text-base lg:font-semibold lg:tracking-tight lg:text-foreground">
          Storage
        </p>
        <nav
          aria-label="Storage"
          className="flex gap-1 overflow-x-auto pb-3 lg:flex-col lg:gap-0 lg:overflow-visible lg:pb-0"
        >
          <Group heading="Manage" first>
            <button
              type="button"
              aria-disabled={toolsBlocked ? true : undefined}
              title={toolsBlocked || undefined}
              onClick={() => void openStudio(STUDIO.storage)}
              className={ITEM}
            >
              Files
            </button>
          </Group>
          <Group heading="Configuration">
            <Link
              href={projectPath(ref) + "&view=storage&page=s3"}
              aria-current="page"
              className={ITEM}
            >
              S3
            </Link>
          </Group>
        </nav>
      </div>
      <div className="min-w-0 flex-1">
        <div className="px-4 pt-4 sm:px-6 lg:flex lg:h-12 lg:items-center lg:border-b lg:pt-0">
          <h1 className="text-2xl font-semibold tracking-tight lg:text-lg">
            S3 Configuration
          </h1>
        </div>
        <div className="max-w-4xl px-4 pt-6 pb-20 sm:px-6">
          {s3 ? (
            <S3Page s3={s3} owner={owner} />
          ) : (
            <Notice title="S3 is not available for this project yet">
              Its storage has no S3 key of its own. Open the project&apos;s
              overview once it is Ready.
            </Notice>
          )}
        </div>
      </div>
    </div>
  );
}
