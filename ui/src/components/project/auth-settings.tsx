"use client";

import Link from "next/link";
import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  ArrowUpRightIcon,
  CaretDownIcon,
  FloppyDiskIcon,
} from "@phosphor-icons/react";
import { ActionButton, CopyButton, Notice } from "@/components/bits";
import { AuthSection as Section } from "@/components/project/auth-section";
import { UrlConfiguration } from "@/components/project/auth-urls";
import {
  AuditTrail,
  Hooks,
  OAuthApps,
  OAuthEndpoints,
  hookChange,
  hookDraft,
  type HookDraft,
  type HookSaved,
} from "@/components/project/auth-extras";
import { STUDIO, useProject } from "@/components/project/project-data";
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
import { Skeleton } from "@/components/ui/skeleton";
import { api, ApiError, needsRestart, projectPath } from "@/lib/api";

type Provider = { enabled: boolean; clientId: string; hasSecret: boolean };
type Kept = boolean | number | string | string[];
type Told = {
  values: Record<string, Kept> & {
    providers: Record<string, Provider>;
    hooks: Record<string, HookSaved>;
    siteUrl: string;
    redirectUrls: string[];
    hasMailPassword: boolean;
    hasCaptchaSecret: boolean;
  };
  callback: string;
  /** The addresses an application signing people in through the project uses. */
  oauth: Record<string, string>;
  /** The hooks the sign-in service has, in the order to show them. */
  hooks: string[];
  providers: [string, string][];
  subjects: Record<string, string>;
  limits: Record<string, [number, number]>;
};

type Field = { key: string; label: string; help?: ReactNode } & (
  | { kind: "toggle" }
  | { kind: "number"; unit: string; scale?: number; never?: boolean }
  | { kind: "text"; placeholder?: string; mono?: boolean }
  | { kind: "list"; placeholder: string }
  | { kind: "choice"; options: [string, string][] }
  | { kind: "secret"; has: "hasMailPassword" | "hasCaptchaSecret" }
);

type Group = {
  id: string;
  title: string;
  about?: ReactNode;
  fields: Field[];
  /** The fields are shown and saved only while this switch is on. */
  when?: string;
  /** These fields stay, whatever the switch says. */
  always?: string[];
};

/** Every page of Authentication that is Velte's own: its name in the address,
    its name on the page, and what it is for. */
export const AUTH_PAGES = [
  [
    "apps",
    "OAuth Apps",
    "Manage applications that use this project for OAuth sign-in.",
  ],
  [
    "emails",
    "Emails",
    "Configure your SMTP server and authentication email subjects.",
  ],
  [
    "signin",
    "Sign In / Providers",
    "Manage account creation, password requirements and sign-in providers.",
  ],
  [
    "passkeys",
    "Passkeys",
    "Configure passwordless sign-in with a fingerprint, face or device PIN.",
  ],
  [
    "oauth",
    "OAuth Server",
    "Configure your project as an OAuth identity provider.",
  ],
  ["sessions", "Sessions", "Manage session duration, refresh tokens and access token expiry."],
  [
    "limits",
    "Rate Limits",
    "Control how often users and applications can make authentication requests.",
  ],
  ["mfa", "Multi-Factor", "Manage additional verification methods for sign-in."],
  [
    "urls",
    "URL Configuration",
    "Configure site URL and redirect URLs for authentication",
  ],
  [
    "protection",
    "Attack Protection",
    "Protect sign-in and registration from bots and compromised passwords.",
  ],
  ["hooks", "Auth Hooks", "Customize authentication with database functions or webhooks."],
  [
    "audit",
    "Audit Logs",
    "Review sign-ins, registrations and changes to user accounts.",
  ],
  ["performance", "Performance", "Manage authentication request timeouts and database connections."],
] as const;

type PageId = (typeof AUTH_PAGES)[number][0];

/** The page an address asks for, or the first one of the settings. */
export function authPage(page: string) {
  const [id, title, about] =
    AUTH_PAGES.find(([id]) => id === page) ?? AUTH_PAGES[2];
  return { id, title, about };
}

/** The menu, as the database tools' own Authentication menu is laid out.
    Users and Policies are pages of those tools. */
const AUTH_MENU: [string, (PageId | "users" | "policies")[]][] = [
  ["Manage", ["users", "apps"]],
  ["Notifications", ["emails"]],
  [
    "Configuration",
    [
      "policies",
      "signin",
      "passkeys",
      "oauth",
      "sessions",
      "limits",
      "mfa",
      "urls",
      "protection",
      "hooks",
      "audit",
      "performance",
    ],
  ],
];

const TOOLS = {
  users: ["Users", STUDIO.auth],
  policies: ["Policies", STUDIO.policies],
} as const;

const SUBJECTS: [string, string][] = [
  ["subjectConfirm", "Confirm sign-up"],
  ["subjectInvite", "Invitation"],
  ["subjectMagicLink", "Magic link"],
  ["subjectRecovery", "Password reset"],
  ["subjectEmailChange", "Email address change"],
];

const GROUPS: Record<PageId, Group[]> = {
  signin: [
    {
      id: "signups",
      title: "User sign-ups",
      fields: [
        {
          kind: "toggle",
          key: "signups",
          label: "Allow new users to sign up",
          help: "When this is off, only people who already have an account can sign in. You can still add a user by hand under Authentication, Users.",
        },
        {
          kind: "toggle",
          key: "confirmEmail",
          label: "Confirm email",
          help: "A new user has to open the link in a confirmation email before they can sign in. When this is off, a new account works straight away.",
        },
        {
          kind: "toggle",
          key: "anonymous",
          label: "Allow anonymous sign-ins",
          help: "Lets your application sign a visitor in with no email or password, as a temporary user of their own.",
        },
        {
          kind: "toggle",
          key: "manualLinking",
          label: "Allow manual linking",
          help: "Lets a signed-in user add another way of signing in to their own account from your application.",
        },
      ],
    },
    {
      id: "email",
      title: "Email and password",
      fields: [
        {
          kind: "toggle",
          key: "emailSignIn",
          label: "Email sign-in",
          help: "People sign up and sign in with an email address and a password, or with a link sent by email.",
        },
        {
          kind: "toggle",
          key: "secureEmailChange",
          label: "Secure email change",
          help: "A change of email address has to be confirmed from both the old address and the new one. When this is off, only from the new one.",
        },
        {
          kind: "toggle",
          key: "securePasswordChange",
          label: "Secure password change",
          help: "A user who signed in more than 24 hours ago has to confirm with a code sent by email before changing their password.",
        },
        {
          kind: "number",
          key: "passwordLength",
          label: "Minimum password length",
          unit: "characters",
        },
        {
          kind: "choice",
          key: "passwordCharacters",
          label: "Password requirements",
          help: "What a new password must contain.",
          options: [
            ["any", "No required characters"],
            ["letters_digits", "Letters and digits"],
            ["mixed_digits", "Lowercase, uppercase and digits"],
            [
              "mixed_digits_symbols",
              "Lowercase, uppercase, digits and symbols",
            ],
          ],
        },
      ],
    },
  ],
  emails: [
    {
      id: "mail",
      title: "Mail server",
      about:
        "Velte sends no email by itself. Connect a mail server (SMTP) and this project sends its confirmation, password reset, magic link and invitation emails through it.",
      when: "mail",
      fields: [
        {
          kind: "toggle",
          key: "mail",
          label: "Send email through a mail server",
          help: "While this is off, anything that needs an email fails, and new accounts are confirmed without one.",
        },
        {
          kind: "text",
          key: "mailFrom",
          label: "Sender email address",
          help: "The address emails come from.",
          placeholder: "noreply@example.com",
        },
        {
          kind: "text",
          key: "mailName",
          label: "Sender name",
          help: "The name shown beside that address.",
          placeholder: "Your application",
        },
        {
          kind: "text",
          key: "mailHost",
          label: "Host",
          help: "A mail server running on this computer is reached as host.docker.internal.",
          placeholder: "smtp.example.com",
          mono: true,
        },
        { kind: "number", key: "mailPort", label: "Port", unit: "" },
        {
          kind: "text",
          key: "mailUser",
          label: "Username",
          help: "Leave empty for a server that asks for none.",
          mono: true,
        },
        {
          kind: "secret",
          key: "mailPassword",
          has: "hasMailPassword",
          label: "Password",
          help: "Kept in the project's own settings file. It is never shown again.",
        },
        {
          kind: "number",
          key: "mailGapSeconds",
          label: "Minimum time between emails to one person",
          help: "A second email to the same address inside this time is refused.",
          unit: "seconds",
        },
      ],
    },
    {
      id: "subjects",
      title: "Subject lines",
      about:
        "The subject of each email this project sends. Leave one empty to use the standard subject shown in it.",
      fields: SUBJECTS.map(([key, label]) => ({ kind: "text", key, label })),
    },
  ],
  sessions: [
    {
      id: "refresh",
      title: "Refresh tokens",
      fields: [
        {
          kind: "toggle",
          key: "refreshRotation",
          label: "Detect and revoke potentially compromised refresh tokens",
          help: "If a refresh token that was replaced some time ago turns up again, the whole session is ended, on the grounds that the token may have been stolen.",
        },
        {
          kind: "number",
          key: "refreshReuseSeconds",
          label: "Refresh token reuse interval",
          help: "For this long after a refresh token is replaced, using it again is let through. It covers an application that sends the same renewal twice.",
          unit: "seconds",
        },
      ],
    },
    {
      id: "sessions",
      title: "User sessions",
      about:
        "A session is checked when it renews its access token, so an end takes hold once the current access token runs out.",
      fields: [
        {
          kind: "toggle",
          key: "singleSession",
          label: "Enforce a single session per user",
          help: "Signing in ends that user's earlier sessions on other devices.",
        },
        {
          kind: "number",
          key: "sessionSeconds",
          label: "Time-box user sessions",
          help: "A session ends this long after sign-in, however active the user is. 0 means never.",
          unit: "hours",
          scale: 3600,
          never: true,
        },
        {
          kind: "number",
          key: "idleSeconds",
          label: "Inactivity timeout",
          help: "A session ends when it has not been renewed for this long. 0 means never.",
          unit: "hours",
          scale: 3600,
          never: true,
        },
      ],
    },
    {
      id: "tokens",
      title: "Access tokens",
      fields: [
        {
          kind: "number",
          key: "accessTokenSeconds",
          label: "Access token lifetime",
          help: "How long each access token works before the client library renews it. Shorter means a sign-out or an ended session takes hold sooner.",
          unit: "seconds",
        },
      ],
    },
  ],
  limits: [
    {
      id: "email-limit",
      title: "Email",
      fields: [
        {
          kind: "number",
          key: "emailsPerHour",
          label: "Emails sent",
          help: "The most emails this project sends in an hour, to everyone together.",
          unit: "an hour",
        },
      ],
    },
    {
      id: "address-limits",
      title: "Requests by client address",
      about:
        "For the three five-minute limits, an address can always make a burst of 30 requests, and after the burst it gets the number below, spread over five minutes. Anonymous sign-ins have no burst.",
      when: "limitByAddress",
      fields: [
        {
          kind: "toggle",
          key: "limitByAddress",
          label: "Limit requests by client address",
          help: "While this is off, none of these limits is applied. An application that signs its users in from its own server calls from one address for all of them, so give it room before turning this on.",
        },
        {
          kind: "number",
          key: "tokensPer5",
          label: "Sign-ins and session renewals",
          help: "Password sign-ins and refresh token renewals.",
          unit: "every 5 minutes",
        },
        {
          kind: "number",
          key: "signInsPer5",
          label: "Sign-ups, email links and codes",
          help: "Requests to sign up, or to be sent a sign-in link or code.",
          unit: "every 5 minutes",
        },
        {
          kind: "number",
          key: "verifyPer5",
          label: "Verifications",
          help: "Opening a confirmation link or entering a code.",
          unit: "every 5 minutes",
        },
        {
          kind: "number",
          key: "anonymousPerHour",
          label: "Anonymous sign-ins",
          help: "Exactly this many from one address in an hour.",
          unit: "an hour",
        },
      ],
    },
  ],
  mfa: [
    {
      id: "totp",
      title: "Authenticator app (TOTP)",
      about:
        "Your application adds the second step with the client library's mfa functions. These settings decide whether the project accepts it.",
      fields: [
        {
          kind: "choice",
          key: "totp",
          label: "Authenticator apps",
          help: "Verify only: no new one can be added, and the ones users already have keep working.",
          options: [
            ["enabled", "Enabled"],
            ["verify", "Verify only"],
            ["disabled", "Disabled"],
          ],
        },
        {
          kind: "number",
          key: "maxFactors",
          label: "Second steps per user",
          help: "How many a single user may add.",
          unit: "",
        },
      ],
    },
  ],
  urls: [], // The site and the redirect list are saved independently.
  passkeys: [
    {
      id: "passkeys",
      title: "Passkeys",
      about:
        "Set the relying party name, domain and permitted origins for passkeys.",
      when: "passkeys",
      fields: [
        { kind: "toggle", key: "passkeys", label: "Allow passkeys" },
        {
          kind: "text",
          key: "passkeyName",
          label: "Application name",
          help: "Shown by the browser or the device when it asks to create a passkey.",
          placeholder: "Your application",
        },
        {
          kind: "text",
          key: "passkeyDomain",
          label: "Domain",
          help: "The domain your application runs on, with no https:// and no port. For development on this computer, localhost. A passkey made for one domain does not work on another.",
          placeholder: "localhost",
          mono: true,
        },
        {
          kind: "list",
          key: "passkeyOrigins",
          label: "Origins",
          help: "The addresses your application is opened at, one on each line.",
          placeholder: "http://localhost:3000",
        },
      ],
    },
  ],
  apps: [],
  hooks: [],
  oauth: [
    {
      id: "oauth-server",
      title: "OAuth server",
      about:
        "Register clients under OAuth Apps and choose a consent page for authorization requests.",
      when: "oauthServer",
      fields: [
        {
          kind: "toggle",
          key: "oauthServer",
          label: "Turn the OAuth server on",
          help: "While it is off, the addresses below answer that it is disabled, and no application can sign anyone in through this project.",
        },
        {
          kind: "text",
          key: "oauthConsentPath",
          label: "Consent page",
          help: "A page of your own site, added to the site URL. People are sent there to approve an application. The page shows who is asking, and tells this project the answer through the client library.",
          placeholder: "/oauth/consent",
          mono: true,
        },
        {
          kind: "toggle",
          key: "oauthDynamic",
          label: "Allow dynamic registration",
          help: "Lets an application register itself, with nobody adding it under OAuth Apps first. Tools that follow the Model Context Protocol do this. Anyone who can reach this project can then register one, so your consent page has to say clearly who is asking.",
        },
      ],
    },
  ],
  protection: [
    {
      id: "captcha",
      title: "CAPTCHA protection",
      about:
        "Has sign-up, sign-in and password-reset forms prove that a person is filling them in. You need an account with hCaptcha or Cloudflare Turnstile, and your forms have to show its challenge and pass the answer along.",
      when: "captcha",
      fields: [
        {
          kind: "toggle",
          key: "captcha",
          label: "Turn CAPTCHA protection on",
          help: "While it is on, a sign-up, sign-in or password reset that carries no CAPTCHA answer is turned away. Add the challenge to your forms first.",
        },
        {
          kind: "choice",
          key: "captchaProvider",
          label: "Provider",
          options: [
            ["hcaptcha", "hCaptcha"],
            ["turnstile", "Cloudflare Turnstile"],
          ],
        },
        {
          kind: "secret",
          key: "captchaSecret",
          has: "hasCaptchaSecret",
          label: "Secret key",
          help: "From the provider's dashboard. The site key goes in your application, not here.",
        },
      ],
    },
    {
      id: "leaked",
      title: "Leaked passwords",
      fields: [
        {
          kind: "toggle",
          key: "leakedPasswords",
          label: "Refuse passwords found in known leaks",
          help: "Each new password is checked against the public list at haveibeenpwned.com. Only the first five characters of a fingerprint of the password leave this computer, never the password itself. This needs an internet connection.",
        },
      ],
    },
  ],
  audit: [
    {
      id: "audit",
      title: "Audit trail",
      fields: [
        {
          kind: "toggle",
          key: "auditLogs",
          label: "Record sign-in events in the database",
          help: "Each sign-up, sign-in, sign-out and change to a user is written to the table auth.audit_log_entries. While this is off nothing new is written, and what is already there stays.",
        },
      ],
    },
  ],
  performance: [
    {
      id: "requests",
      title: "Requests",
      fields: [
        {
          kind: "number",
          key: "requestSeconds",
          label: "Longest request",
          help: "A request to the sign-in service that takes longer than this is stopped and told to try again. 10 or more is a safe choice: sending an email, or checking a password against known leaks, can take a few seconds.",
          unit: "seconds",
        },
      ],
    },
    {
      id: "connections",
      title: "Database connections",
      fields: [
        {
          kind: "number",
          key: "dbConnections",
          label: "Most connections at once",
          help: "How many connections the sign-in service may hold open to this project's database. 0 sets no limit. A limit leaves room for your own application when many people sign in at once; sign-ins beyond it wait their turn.",
          unit: "connections",
          never: true,
        },
      ],
    },
  ],
};

const FIELDS = Object.entries(GROUPS).flatMap(([page, groups]) =>
  groups.flatMap((group) => group.fields.map((field) => ({ field, group, page }))),
);

type Form = Record<string, string | boolean>;
type Draft = { enabled: boolean; clientId: string; secret: string };

const trimmed = (n: number) => String(Number(n.toFixed(4)));

function formOf(told: Told): Form {
  const form: Form = { siteUrl: told.values.siteUrl };
  for (const { field } of FIELDS) {
    const value = told.values[field.key];
    if (field.kind === "toggle") form[field.key] = value === true;
    else if (field.kind === "number")
      form[field.key] = trimmed(Number(value) / (field.scale ?? 1));
    else if (field.kind === "list")
      form[field.key] = (value as string[]).join("\n");
    else if (field.kind === "secret") form[field.key] = "";
    else form[field.key] = String(value ?? "");
  }
  return form;
}

const draftsOf = (told: Told): Record<string, Draft> =>
  Object.fromEntries(
    Object.entries(told.values.providers).map(([key, one]) => [
      key,
      { enabled: one.enabled, clientId: one.clientId, secret: "" },
    ]),
  );

/** Whether a field is shown and saved, given the switch of its group. */
const live = (group: Group, field: Field, form: Form) =>
  !group.when ||
  field.key === group.when ||
  form[group.when] === true ||
  Boolean(group.always?.includes(field.key));

/** What a number field holds, or why it cannot be used. */
function numberOf(field: Field & { kind: "number" }, text: string, told: Told) {
  const [low, high] = told.limits[field.key] ?? [0, Number.MAX_SAFE_INTEGER];
  const scale = field.scale ?? 1;
  const least = field.never && low === 0 ? 1 : low;
  const range =
    (field.never ? "0, or " : "") +
    trimmed(least / scale) +
    " to " +
    trimmed(high / scale);
  if (!/^\d+(\.\d+)?$/.test(text.trim())) return { range, value: null };
  const value = Math.round(Number(text) * scale);
  const inside =
    (field.never && value === 0) || (value >= least && value <= high);
  return { range, value: inside ? value : null };
}

function Toggle({
  id,
  checked,
  disabled,
  onChange,
  describedBy,
}: {
  id: string;
  checked: boolean;
  disabled: boolean;
  onChange: (next: boolean) => void;
  describedBy?: string;
}) {
  return (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      aria-describedby={describedBy}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={
        "relative inline-flex h-6 w-10 shrink-0 items-center rounded-full outline-none transition-colors duration-200 after:absolute after:-inset-2.5 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background disabled:opacity-50 " +
        (checked ? "bg-primary" : "bg-muted-foreground/30")
      }
    >
      <span
        aria-hidden
        className={
          "size-5 rounded-full bg-background shadow-sm transition-transform duration-200 ease-out motion-reduce:transition-none " +
          (checked ? "translate-x-[1.125rem]" : "translate-x-0.5")
        }
      />
    </button>
  );
}

const CONTROL =
  "h-9 rounded-md border border-input bg-transparent px-3 text-sm outline-none transition-colors focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40 disabled:opacity-60 aria-invalid:border-destructive";

function Row({
  field,
  form,
  set,
  told,
  locked,
  blocked,
}: {
  field: Field;
  form: Form;
  set: (key: string, value: string | boolean) => void;
  told: Told;
  locked: boolean;
  /** Why this one cannot be turned on yet. */
  blocked?: ReactNode;
}) {
  const id = useId();
  const value = form[field.key];
  const help = (field.help || blocked) && (
    <p
      id={id + "-help"}
      className="mt-1 max-w-[62ch] text-[0.8125rem] leading-5 text-muted-foreground"
    >
      {field.help}
      {blocked ? (
        <span className="block text-foreground">{blocked}</span>
      ) : null}
    </p>
  );
  const label = (
    <label htmlFor={id} className="block text-sm font-medium">
      {field.label}
    </label>
  );
  if (field.kind === "toggle")
    return (
      <div className="flex items-start justify-between gap-6 py-4">
        <div className="min-w-0">
          {label}
          {help}
        </div>
        <Toggle
          id={id}
          checked={value === true}
          disabled={locked || (Boolean(blocked) && value !== true)}
          onChange={(next) => set(field.key, next)}
          describedBy={help ? id + "-help" : undefined}
        />
      </div>
    );
  if (field.kind === "number") {
    const { range, value: number } = numberOf(field, String(value), told);
    return (
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3 py-4">
        <div className="min-w-0 flex-1 basis-64">
          {label}
          {help}
        </div>
        <div>
          <div className="flex items-center gap-2.5">
            <Input
              id={id}
              inputMode="decimal"
              autoComplete="off"
              className="w-24 tabular-nums"
              value={String(value)}
              disabled={locked}
              aria-invalid={number === null}
              aria-describedby={
                id + "-range" + (help ? " " + id + "-help" : "")
              }
              onChange={(event) => set(field.key, event.target.value.trim())}
            />
            {field.unit && (
              <span className="text-[0.8125rem] text-muted-foreground">
                {field.unit}
              </span>
            )}
          </div>
          <p
            id={id + "-range"}
            className={
              "mt-1.5 text-xs tabular-nums " +
              (number === null ? "text-destructive" : "text-muted-foreground")
            }
          >
            {number === null ? "Enter " : ""}
            {range}
          </p>
        </div>
      </div>
    );
  }
  if (field.kind === "choice") {
    const custom = value === "custom";
    return (
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3 py-4">
        <div className="min-w-0 flex-1 basis-64">
          {label}
          {help}
        </div>
        <span className="relative inline-flex">
          <select
            id={id}
            value={String(value)}
            disabled={locked}
            aria-describedby={help ? id + "-help" : undefined}
            onChange={(event) => set(field.key, event.target.value)}
            className={CONTROL + " appearance-none pr-9"}
          >
            {custom && <option value="custom">Set outside Velte</option>}
            {field.options.map(([key, text]) => (
              <option key={key} value={key}>
                {text}
              </option>
            ))}
          </select>
          <CaretDownIcon
            aria-hidden
            className="pointer-events-none absolute right-3 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground"
          />
        </span>
      </div>
    );
  }
  return (
    <div className="auth-input-row">
      <div className="min-w-0">
        {label}
        {help}
      </div>
      {field.kind === "list" ? (
        <textarea
          id={id}
          rows={Math.min(8, Math.max(3, String(value).split("\n").length + 1))}
          spellCheck={false}
          autoComplete="off"
          disabled={locked}
          placeholder={field.placeholder}
          value={String(value)}
          aria-describedby={help ? id + "-help" : undefined}
          onChange={(event) => set(field.key, event.target.value)}
          className={
            CONTROL +
            " block h-auto w-full resize-y py-2 font-mono text-[0.8125rem] leading-6"
          }
        />
      ) : (
        <Input
          id={id}
          type={field.kind === "secret" ? "password" : "text"}
          autoComplete={field.kind === "secret" ? "new-password" : "off"}
          spellCheck={false}
          disabled={locked}
          placeholder={
            field.kind === "secret"
              ? told.values[field.has]
                ? "Saved. Type a new one to replace it."
                : ""
              : (told.subjects[field.key] ?? field.placeholder)
          }
          value={String(value)}
          aria-describedby={help ? id + "-help" : undefined}
          onChange={(event) => set(field.key, event.target.value)}
          className={
            "w-full " +
            (field.kind === "text" && field.mono
              ? "font-mono text-[0.8125rem]"
              : "")
          }
        />
      )}
    </div>
  );
}

function Providers({
  told,
  drafts,
  setDrafts,
  locked,
}: {
  told: Told;
  drafts: Record<string, Draft>;
  setDrafts: (next: Record<string, Draft>) => void;
  locked: boolean;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const id = useId();
  return (
    <Section
      id="providers"
      title="Auth providers"
      about="Configure your provider with this callback URL, then enter its client ID and secret below."
    >
      <div className="flex max-w-xl items-center gap-1 rounded-md border bg-muted/40 py-1 pl-3 pr-1">
        <span
          translate="no"
          className="min-w-0 flex-1 truncate font-mono text-[0.8125rem]"
        >
          {told.callback}
        </span>
        <CopyButton value={told.callback} what="callback address" />
      </div>
      <ul className="mt-5 divide-y border-t">
        {told.providers.map(([key, name]) => {
          const draft = drafts[key];
          const saved = told.values.providers[key];
          const shown = open === key;
          const change = (part: Partial<Draft>) =>
            setDrafts({ ...drafts, [key]: { ...draft, ...part } });
          const ready =
            Boolean(draft.clientId.trim()) &&
            (saved.hasSecret || Boolean(draft.secret));
          return (
            <li key={key}>
              <button
                type="button"
                aria-expanded={shown}
                aria-controls={id + key}
                onClick={() => setOpen(shown ? null : key)}
                className="flex w-full items-center gap-3 rounded-sm py-3 text-left text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <span className="font-medium">{name}</span>
                <span
                  className={
                    "ml-auto text-[0.8125rem] " +
                    (draft.enabled
                      ? "text-foreground"
                      : "text-muted-foreground")
                  }
                >
                  {draft.enabled ? "On" : "Off"}
                </span>
                <CaretDownIcon
                  aria-hidden
                  className={
                    "size-3.5 text-muted-foreground transition-transform duration-200 motion-reduce:transition-none " +
                    (shown ? "rotate-180" : "")
                  }
                />
              </button>
              {shown && (
                <div id={id + key} className="grid gap-4 pb-5 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor={id + key + "c"}
                      className="text-sm font-medium"
                    >
                      Client ID
                    </label>
                    <Input
                      id={id + key + "c"}
                      autoComplete="off"
                      spellCheck={false}
                      disabled={locked}
                      value={draft.clientId}
                      onChange={(event) =>
                        change({ clientId: event.target.value })
                      }
                      className="mt-2 font-mono text-[0.8125rem]"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor={id + key + "s"}
                      className="text-sm font-medium"
                    >
                      Client secret
                    </label>
                    <Input
                      id={id + key + "s"}
                      type="password"
                      autoComplete="new-password"
                      disabled={locked}
                      placeholder={
                        saved.hasSecret
                          ? "Saved. Type a new one to replace it."
                          : ""
                      }
                      value={draft.secret}
                      onChange={(event) =>
                        change({ secret: event.target.value })
                      }
                      className="mt-2"
                    />
                  </div>
                  <div className="flex items-center gap-3 sm:col-span-2">
                    <Toggle
                      id={id + key + "e"}
                      checked={draft.enabled}
                      disabled={locked || (!ready && !draft.enabled)}
                      onChange={(enabled) => change({ enabled })}
                    />
                    <label htmlFor={id + key + "e"} className="text-sm">
                      Let people sign in with {name}
                    </label>
                    {!ready && (
                      <span className="text-[0.8125rem] text-muted-foreground">
                        Needs the client ID and the client secret.
                      </span>
                    )}
                  </div>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </Section>
  );
}

/** A project's sign-in settings, one page at a time. Saving starts the
    project's sign-in service again with them, so it asks first. */
/** Settings that decide where people's sign-in links and codes are sent.
 *  The server takes them from workspace owners only. */
const OWNERS_ONLY = new Set([
  "mail",
  "mailHost",
  "mailPort",
  "mailUser",
  "mailPassword",
  "mailFrom",
  "mailName",
  "siteUrl",
  "redirectUrls",
]);

export function AuthSettings({
  projectRef,
  name,
  ready,
  canChange,
  owner,
  page,
}: {
  projectRef: string;
  name: string;
  ready: boolean;
  canChange: boolean;
  owner: boolean;
  page: string;
}) {
  const notify = useToast();
  const { toolsBlocked, openStudio } = useProject();
  const current: PageId = authPage(page).id;
  const [told, setTold] = useState<Told | null>(null);
  const [form, setForm] = useState<Form>({});
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [hooks, setHooks] = useState<Record<string, HookDraft>>({});
  const [missing, setMissing] = useState<"restart" | "failed" | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [asking, setAsking] = useState(false);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<{ page: PageId; message: string } | null>(null);
  const address = "projects/" + projectRef + "/authentication";

  // A save only owns the fields on its page. Preserve edits on other tabs,
  // including a pending Site URL while the redirect list is being edited.
  function take(next: Told, scope?: PageId | "redirects") {
    setTold(next);
    const values = formOf(next);
    if (scope) {
      setForm((previous) => {
        const merged = { ...previous };
        for (const { field, page } of FIELDS) {
          if (page === scope) merged[field.key] = values[field.key];
        }
        if (scope === "urls") merged.siteUrl = values.siteUrl;
        return merged;
      });
    } else setForm(values);
    if (!scope || scope === "signin") setDrafts(draftsOf(next));
    if (!scope || scope === "hooks") {
      setHooks(
        Object.fromEntries(
          Object.entries(next.values.hooks).map(([key, saved]) => [
            key,
            hookDraft(saved),
          ]),
        ),
      );
    }
  }

  useEffect(() => {
    let active = true;
    api<Told>(address)
      .then((next) => {
        if (!active) return;
        take(next);
        setMissing(null);
      })
      .catch((caught) => {
        if (active) setMissing(needsRestart(caught) ? "restart" : "failed");
      });
    return () => {
      active = false;
    };
  }, [address, ready, attempt]);

  const { wanted, invalid } = useMemo(() => {
    const wanted: Record<string, unknown> = {};
    let invalid = false;
    if (!told) return { wanted, invalid };
    for (const { field, group, page } of FIELDS) {
      if (page !== current || !live(group, field, form)) continue;
      const text = form[field.key];
      let value: Kept;
      if (field.kind === "toggle") value = text === true;
      else if (field.kind === "number") {
        const number = numberOf(field, String(text), told).value;
        if (number === null) {
          invalid = true;
          continue;
        }
        value = number;
      } else if (field.kind === "list")
        value = String(text)
          .split("\n")
          .map((line) => line.trim())
          .filter(Boolean);
      else if (field.kind === "secret") {
        if (text) wanted[field.key] = text;
        continue;
      } else value = String(text).trim();
      if (JSON.stringify(value) !== JSON.stringify(told.values[field.key]))
        wanted[field.key] = value;
    }
    const providers: Record<string, unknown> = {};
    for (const [key, draft] of Object.entries(drafts)) {
      const saved = told.values.providers[key];
      if (
        draft.enabled !== saved.enabled ||
        draft.clientId.trim() !== saved.clientId ||
        draft.secret
      )
        providers[key] = {
          enabled: draft.enabled,
          clientId: draft.clientId.trim(),
          ...(draft.secret ? { secret: draft.secret } : {}),
        };
    }
    if (current === "signin" && Object.keys(providers).length) wanted.providers = providers;
    const calls: Record<string, unknown> = {};
    for (const [key, draft] of Object.entries(hooks)) {
      const change = hookChange(told.values.hooks[key], draft);
      if (change) calls[key] = change;
    }
    if (current === "hooks" && Object.keys(calls).length) wanted.hooks = calls;
    return { wanted, invalid };
  }, [told, form, drafts, hooks, current]);

  // On a narrow screen the pages are one row that scrolls sideways: keep the
  // current one in sight.
  const row = useRef<HTMLElement>(null);
  useEffect(() => {
    const nav = row.current;
    const link = nav?.querySelector("[aria-current=page]");
    if (nav && link)
      nav.scrollLeft +=
        link.getBoundingClientRect().left -
        nav.getBoundingClientRect().left -
        12;
  }, [current]);

  const base = projectPath(projectRef) + "&view=auth&page=";
  const item = "auth-nav-item";
  const nav = (
    <nav
      ref={row}
      aria-label="Authentication"
      className="auth-nav"
    >
      {AUTH_MENU.map(([heading, items]) => (
        <div key={heading} role="group" aria-label={heading}>
          <p aria-hidden>{heading}</p>
          {items.map((id) => {
            if (id === "users" || id === "policies") {
              const [label, path] = TOOLS[id];
              return (
                <button
                  key={id}
                  type="button"
                  aria-disabled={toolsBlocked ? true : undefined}
                  title={toolsBlocked || undefined}
                  onClick={() => void openStudio(path)}
                  className={item}
                >
                  {label}
                  {id === "policies" && (
                    <ArrowUpRightIcon
                      aria-hidden
                      className="size-3.5 opacity-70"
                    />
                  )}
                </button>
              );
            }
            return (
              <Link
                key={id}
                href={base + id}
                aria-current={current === id ? "page" : undefined}
                className={item}
              >
                {authPage(id).title}
                {["passkeys", "oauth", "hooks"].includes(id) && (
                  <span aria-hidden className="auth-beta">Beta</span>
                )}
              </Link>
            );
          })}
        </div>
      ))}
    </nav>
  );

  let body: ReactNode;
  if (missing === "restart")
    body = (
      <Notice tone="hold" title="Restart Velte once to see these settings">
        They were added after the copy of Velte that is running was started.
      </Notice>
    );
  else if (missing === "failed")
    body = (
      <Notice
        title="These settings could not be read"
        action={
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setMissing(null);
              setAttempt((n) => n + 1);
            }}
          >
            Try again
          </Button>
        }
      >
        Check that Velte is running.
      </Notice>
    );
  else if (current === "apps")
    body = (
      <OAuthApps
        projectRef={projectRef}
        ready={ready}
        canChange={canChange}
        serverPage={base + "oauth"}
      />
    );
  else if (!told)
    body = (
      <div className="space-y-6" aria-hidden>
        {[0, 1].map((n) => (
          <div key={n} className="space-y-5 rounded-lg border p-6">
            <Skeleton className="h-5 w-40" />
            {[0, 1, 2].map((m) => (
              <div key={m} className="flex justify-between gap-6">
                <div className="space-y-2">
                  <Skeleton className="h-4 w-48" />
                  <Skeleton className="h-3.5 w-80 max-w-full" />
                </div>
                <Skeleton className="h-6 w-10 rounded-full" />
              </div>
            ))}
          </div>
        ))}
      </div>
    );
  else if (current === "urls")
    body = (
      <UrlConfiguration
        name={name}
        site={String(form.siteUrl ?? "")}
        saved={told.values.siteUrl}
        urls={told.values.redirectUrls}
        onSiteChange={(value) => setForm((before) => ({ ...before, siteUrl: value }))}
        canChange={canChange && owner}
        ready={ready}
        saving={saving}
        commit={async (values) => {
          setSaving(true);
          try {
            const next = await api<Told>(address, { post: { values }, wait: 90000 });
            take(next, "siteUrl" in values ? "urls" : "redirects");
            notify("Authentication URLs saved");
          } finally {
            setSaving(false);
          }
        }}
      />
    );
  else {
    const locked = !canChange || !ready || saving;
    const count = Object.keys(wanted).length;
    const dirty = invalid || count > 0;
    const set = (key: string, value: string | boolean) =>
      setForm((before) => ({ ...before, [key]: value }));
    body = (
      <form
        className="auth-form"
        onSubmit={(event) => {
          event.preventDefault();
          if (count && !invalid && !locked) setAsking(true);
        }}
      >
        {GROUPS[current].map((group) => (
          <Section
            key={group.id}
            id={group.id}
            title={group.title}
            about={group.about}
            flush
          >
            <div className="auth-fields divide-y">
              {group.fields
                .filter((field) => live(group, field, form))
                .map((field) => (
                  <Row
                    key={field.key}
                    field={field}
                    form={form}
                    set={set}
                    told={told}
                    locked={locked || (!owner && OWNERS_ONLY.has(field.key))}
                    blocked={
                      field.key === "confirmEmail" && told.values.mail !== true ? (
                        <>
                          Needs a mail server.{" "}
                          <Link
                            href={base + "emails"}
                            className="underline underline-offset-4"
                          >
                            Set one under Emails
                          </Link>
                          .
                        </>
                      ) : undefined
                    }
                  />
                ))}
            </div>
          </Section>
        ))}
        {current === "signin" && (
          <Providers
            told={told}
            drafts={drafts}
            setDrafts={setDrafts}
            locked={locked}
          />
        )}
        {current === "hooks" && (
          <Hooks
            order={told.hooks}
            saved={told.values.hooks}
            drafts={hooks}
            setDrafts={setHooks}
            locked={locked || !owner}
          />
        )}
        {current === "oauth" && (
          <OAuthEndpoints
            oauth={told.oauth}
            on={told.values.oauthServer === true}
            consent={
              String(told.values.siteUrl).replace(/\/+$/, "") +
              String(told.values.oauthConsentPath)
            }
          />
        )}
        {current === "audit" && (
          <AuditTrail
            projectRef={projectRef}
            ready={ready}
            allowed={canChange}
            writing={told.values.auditLogs === true}
          />
        )}
        {canChange &&
          !owner &&
          (current === "emails" || current === "hooks") && (
            <p className="text-[0.8125rem] text-muted-foreground">
              {current === "emails"
                ? "The mail server"
                : "Auth hooks"}{" "}
              decide where people&apos;s sign-in links and codes are sent, so
              only workspace owners change them.
            </p>
          )}
        {problem?.page === current && (
          <p role="alert" className="text-sm text-destructive">
            {problem.message}
          </p>
        )}
        {!canChange ? (
          <p className="text-[0.8125rem] text-muted-foreground">
            Viewers can see these settings. Owners and developers change them.
          </p>
        ) : !ready ? (
          <p className="text-[0.8125rem] text-muted-foreground">
            These are the saved settings. They can be changed while the project
            is running.
          </p>
        ) : (
          <div className={"auth-actions" + (dirty || saving ? " has-edits" : "")}>
            <span aria-live="polite" className="mr-auto text-xs text-muted-foreground">
              {invalid ? "Check the highlighted fields." : count ? "Unsaved changes" : ""}
            </span>
            {dirty && !saving && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => {
                  take(told, current);
                  setProblem(null);
                }}
              >
                Discard
              </Button>
            )}
            <ActionButton
              type="submit"
              size="sm"
              busy={saving}
              busyLabel="Saving…"
              icon={<FloppyDiskIcon aria-hidden />}
              disabled={!count || invalid}
            >
              Save changes
            </ActionButton>
          </div>
        )}
      </form>
    );
  }

  async function save() {
    setAsking(false);
    setProblem(null);
    setSaving(true);
    try {
      take(await api<Told>(address, { post: { values: wanted }, wait: 90000 }), current);
      notify("Authentication settings saved");
    } catch (caught) {
      setProblem({
        page: current,
        message: caught instanceof ApiError && !needsRestart(caught)
          ? caught.message
          : "The settings were not saved. Check that Velte is running, then try again.",
      });
    } finally {
      setSaving(false);
    }
  }

  const shown = authPage(current);
  return (
    <div className="auth-layout">
      <aside className="auth-sidebar">
        <p>Authentication</p>
        {nav}
      </aside>
      <div className="auth-body">
        <div className="auth-content">
          <header className="auth-page-title">
            <h1>{shown.title}</h1>
            <p>{shown.about}</p>
          </header>
          {body}
        </div>
      </div>
      <Dialog open={asking} onOpenChange={setAsking}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Save and restart sign-in for {name}?</DialogTitle>
            <DialogDescription>
              The project&apos;s sign-in service starts again with the new
              settings, which takes about ten seconds. People who are signed in
              stay signed in. A sign-in or a session renewal in those seconds
              fails once and works on the next try.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>
              Keep the current settings
            </DialogClose>
            <Button onClick={() => void save()}>Save and restart</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
