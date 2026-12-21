"use client";

import { useState } from "react";
import { GlobeIcon, LockKeyIcon, ShieldCheckIcon } from "@phosphor-icons/react";
import { Notice, Section, Working } from "@/components/bits";
import { Fact, shortKey } from "@/components/project/connect";
import { RESTART, Secret } from "@/components/project/secret";
import {
  KeyDialogs,
  KindKeys,
  useKeyControl,
} from "@/components/project/other-keys";
import { useProject } from "@/components/project/project-data";
import { type Connection } from "@/lib/api";

function NotReady() {
  return (
    <Notice tone="hold" title="Keys are shown while the project is Ready">
      Start or resume this project to see its keys. Developers and owners can
      see them. Viewers cannot.
    </Notice>
  );
}

/** The keys an application uses to reach this project. */
export function ApiKeys({
  connection,
  owner,
}: {
  connection?: Connection;
  owner: boolean;
}) {
  const { ref, refresh } = useProject();
  const [stamp, setStamp] = useState(0);
  const control = useKeyControl(ref, Boolean(connection), async () => {
    setStamp((n) => n + 1);
    await refresh();
  });
  // The project is not Ready while its services restart with a new main
  // key, so this is shown in place of the keys until they are back.
  const replacing = control.rolling ? (
    <div role="status" className="flex max-w-md flex-col gap-2">
      <Working label="Replacing the key" className="text-busy" />
      <p className="text-[0.8125rem] text-muted-foreground">
        Restarting the gateway, the functions and the tools with the new key.
        This takes up to a minute.
      </p>
    </div>
  ) : null;

  if (!connection) return replacing ?? <NotReady />;

  return (
    <>
      {connection.publishableKey ? (
        <>
          <Section
            id="publishable"
            title="Publishable key"
            action={
              <span className="key-purpose">
                <GlobeIcon size={14} aria-hidden />
                Client
              </span>
            }
            about="Use in web and mobile apps. Row-level security controls which records each user can access."
          >
            <dl className="divide-y">
              <Fact
                label="Public API key"
                about="Copy the complete key into your app."
                value={connection.publishableKey}
                what="publishable key"
              >
                {shortKey(connection.publishableKey)}
              </Fact>
            </dl>
            <KindKeys kind="publishable" owner={owner} control={control} />
          </Section>

          <Section
            id="secret"
            title="Secret key"
            action={
              <span className="key-purpose restricted">
                <LockKeyIcon size={14} aria-hidden />
                Server only
              </span>
            }
            about="Bypasses row-level security. Keep this key on a trusted server and out of client code."
          >
            <dl className="divide-y">
              <Secret
                name="secret"
                label="Private API key"
                about="Revealing this key is recorded in Activity."
                what="secret key"
                owner={owner}
                stamp={stamp}
              />
            </dl>
            <KindKeys kind="secret" owner={owner} control={control} />
          </Section>
        </>
      ) : null}

      {replacing}

      <Section
        id="older"
        title="Legacy API keys"
        about="Existing integrations can continue to use these JWTs. Adding or replacing a publishable or secret key leaves these legacy keys unchanged."
      >
        <dl className="divide-y">
          <Fact
            label="anon"
            about="The older publishable key. Safe in a browser."
            value={connection.anonKey}
            what="anon key"
          >
            {shortKey(connection.anonKey)}
          </Fact>
          <Secret
            name="service"
            label="service_role"
            about="Privileged access for backend services only."
            what="service_role key"
            owner={owner}
          />
        </dl>
      </Section>

      <KeyDialogs control={control} />
    </>
  );
}

function lasting(seconds: number) {
  if (seconds % 3600 === 0)
    return seconds === 3600 ? "1 hour" : seconds / 3600 + " hours";
  if (seconds % 60 === 0)
    return seconds === 60 ? "1 minute" : seconds / 60 + " minutes";
  return seconds + " seconds";
}

/** The keys that sign the tokens signed-in users carry. */
export function SigningKeys({
  connection,
  owner,
}: {
  connection?: Connection;
  owner: boolean;
}) {
  if (!connection) return <NotReady />;
  const key = connection.signingKey;
  const published = connection.url + "/auth/v1/.well-known/jwks.json";

  return (
    <>
      <Section
        id="signing"
        title="Signing key"
        action={
          key ? (
            <span className="key-purpose">
              <ShieldCheckIcon size={14} aria-hidden />
              {key.algorithm}
            </span>
          ) : undefined
        }
        about="Use the public key set to verify session tokens. The private signing key stays on the server."
      >
        {key ? (
          <dl className="divide-y">
            <Fact
              label="Key ID"
              about="Names the key inside each token, as its kid."
              value={key.id}
              what="key ID"
            />
            <Fact
              label="Public keys address"
              about="Where a server or library fetches the public half to check tokens."
              value={published}
              what="public keys address"
            />
            <div className="grid grid-cols-1 gap-x-6 gap-y-1 py-3.5 last:pb-0 md:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
              <dt className="text-sm font-medium">Kind</dt>
              <dd className="text-sm">
                {key.algorithm}
                {key.curve ? ", curve " + key.curve : ""}
              </dd>
            </div>
            <div className="grid grid-cols-1 gap-x-6 gap-y-1 py-3.5 last:pb-0 md:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
              <dt className="text-sm font-medium">A session token lasts</dt>
              <dd className="text-sm">
                {lasting(connection.sessionSeconds ?? 3600)}, then the app
                renews it by itself
              </dd>
            </div>
          </dl>
        ) : (
          <p className="text-sm text-muted-foreground">
            This project signs sessions with its older shared secret.{" "}
            {connection.publishableKey
              ? RESTART
              : "Start it once to add a key pair."}
          </p>
        )}
      </Section>

      <Section
        id="shared"
        title="Legacy JWT secret"
        about="This shared secret signs the legacy anon and service_role keys. Anyone who has it can issue privileged tokens. Keep it private."
      >
        <dl className="divide-y">
          <Secret
            name="jwt"
            label="JWT secret"
            about="Tokens signed with it are still accepted."
            what="JWT secret"
            owner={owner}
          />
        </dl>
      </Section>
    </>
  );
}
