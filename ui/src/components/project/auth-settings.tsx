"use client";

import Link from "next/link";
import {
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  ArrowUpRightIcon,
  CaretDownIcon,
  CaretRightIcon, InfoIcon, GoogleLogoIcon, GithubLogoIcon, GitlabLogoIcon,
  FacebookLogoIcon, SlackLogoIcon, DiscordLogoIcon, LinkedinLogoIcon,
  TwitchLogoIcon, SpotifyLogoIcon, NotionLogoIcon, WindowsLogoIcon, FigmaLogoIcon,
  SnapchatLogoIcon, XLogoIcon, GitBranchIcon, VideoCameraIcon, ChatCircleIcon,
  KeyIcon, EnvelopeSimpleIcon, WalletIcon,
} from "@phosphor-icons/react";
import { CopyButton, Notice } from "@/components/bits";
import { AuthSection as Section } from "@/components/project/auth-section";
import { Actions, Docs, Tabs, Templates, type Values, type Save } from "@/components/project/auth-panels";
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
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { api, needsRestart, projectPath } from "@/lib/api";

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
  mailFields: Record<string, string[]>;
  templates?: Record<string, string>;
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
};

/** Every page of Authentication that is Velte's own: its name in the address,
    its name on the page, and what it is for. */
export const AUTH_PAGES = [
  [
    "apps",
    "OAuth Apps",
    "",
  ],
  [
    "emails",
    "Emails",
    "Configure the emails your users receive and how they are sent.",
  ],
  [
    "signin",
    "Sign In / Providers",
    "Configure authentication providers and login methods for your users.",
  ],
  [
    "passkeys",
    "Passkeys",
    "Configure passwordless sign-in with a fingerprint, face or device PIN.",
  ],
  [
    "oauth",
    "OAuth Server",
    "Configure your project as an identity provider for third-party applications.",
  ],
  ["sessions", "Sessions", "Manage session duration, refresh tokens and access token expiry."],
  [
    "limits",
    "Rate Limits",
    "Protect your application from bursts of traffic and abuse.",
  ],
  ["mfa", "Multi-Factor", "Require additional verification factors when users sign in."],
  [
    "urls",
    "URL Configuration",
    "Configure site URL and redirect URLs for authentication",
  ],
  [
    "protection",
    "Attack Protection",
    "Configure security settings to protect your project from attacks.",
  ],
  ["hooks", "Auth Hooks", "Customize your authentication flow."],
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

const toggle = (key: string, label: string, help: string): Field => ({ kind: "toggle", key, label, help });
const number = (key: string, label: string, help: string, unit: string, scale = 1, never = false): Field =>
  ({ kind: "number", key, label, help, unit, scale, never });
const textField = (key: string, label: string, help: string, placeholder = ""): Field =>
  ({ kind: "text", key, label, help, placeholder });
const GROUPS: Record<PageId, Group[]> = {
  signin: [
    { id: "signups", title: "User Signups", fields: [
      toggle("signups", "Allow new users to sign up", "When disabled, only existing users can sign in to your application."),
      toggle("manualLinking", "Allow manual linking", "Let signed-in users link another identity to their account."),
      toggle("anonymous", "Allow anonymous sign-ins", "Let users start a session without an email address or password."),
      toggle("confirmEmail", "Confirm email", "Require users to verify their email address before signing in for the first time."),
    ] },
    { id: "email", title: "Email", fields: [
      toggle("emailSignIn", "Enable email provider", "Allow users to sign up and sign in with their email."),
      toggle("secureEmailChange", "Secure email change", "Require confirmation from both addresses when an email changes."),
      toggle("securePasswordChange", "Secure password change", "Require recent authentication before a password change."),
      toggle("currentPassword", "Require current password when updating", "Ask for the existing password before accepting a new one."),
      toggle("leakedPasswords", "Prevent use of leaked passwords", "Check new passwords against the Have I Been Pwned service."),
      number("passwordLength", "Minimum password length", "Longer passwords help protect accounts.", "characters"),
      { kind: "choice", key: "passwordCharacters", label: "Password requirements", options: [
        ["any", "No required characters"], ["letters_digits", "Letters and digits"],
        ["mixed_digits", "Uppercase, lowercase and digits"],
        ["mixed_digits_symbols", "Mixed case, digits and symbols"],
      ] },
      toggle("magicLink", "Enable magic links and email OTP", "Allow users to sign in with a link or one-time code."),
      number("otpExpiry", "Email OTP expiration", "How long a code remains valid.", "seconds"),
      number("otpLength", "Email OTP length", "Number of digits in the code.", "digits"),
    ] },
    { id: "wallet", title: "Web3 Wallet", fields: [
      toggle("web3Ethereum", "Ethereum", "Allow users to sign in with an Ethereum wallet."),
      toggle("web3Solana", "Solana", "Allow users to sign in with a Solana wallet."),
    ] },
  ],
  emails: [
    { id: "mail", title: "SMTP Settings", when: "mail", fields: [
      toggle("mail", "Enable custom SMTP", "Send authentication emails through your own SMTP provider."),
      textField("mailFrom", "Sender email address", "The verified address that appears in the From field.", "support@example.com"),
      textField("mailName", "Sender name", "The name recipients see in their inbox."),
      textField("mailHost", "Host", "Host name of your email server.", "smtp.example.com"),
      number("mailPort", "Port", "Use the port supplied by your SMTP provider.", ""),
      textField("mailUser", "Username", "Leave blank if your server does not require a username."),
      { kind: "secret", key: "mailPassword", has: "hasMailPassword", label: "Password", help: "Only enter a value to set or replace the password." },
    ] },
  ],
  sessions: [
    { id: "sessions", title: "User Sessions", fields: [
      toggle("singleSession", "Enforce single session per user", "Keep only the most recent session for each user when tokens renew."),
      number("sessionSeconds", "Time-box user sessions", "End a session after this period regardless of activity. Set to 0 for no limit.", "hours", 3600, true),
      number("idleSeconds", "Inactivity timeout", "End sessions that have not refreshed within this period. Set to 0 for no limit.", "hours", 3600, true),
    ] },
    { id: "tokens", title: "Access Tokens", fields: [
      number("accessTokenSeconds", "Access token expiry time", "Time before the client must refresh its access token.", "seconds"),
    ] },
    { id: "refresh", title: "Refresh Tokens", fields: [
      toggle("refreshRotation", "Detect and revoke potentially compromised refresh tokens", "End the session if a replaced refresh token is used outside the reuse interval."),
      number("refreshReuseSeconds", "Refresh token reuse interval", "Allow retries within this window to handle concurrent requests.", "seconds"),
    ] },
  ],
  limits: [
    { id: "limits", title: "Rate limits", fields: [
      number("emailsPerHour", "Rate limit for sending emails", "Maximum emails sent across your project each hour.", "emails/h"),
      number("smsPerHour", "Rate limit for sending SMS messages", "Maximum messages sent each hour when SMS is configured.", "sms/h"),
      number("tokensPer5", "Rate limit for sign-ins and token refreshes", "Password sign-ins and session renewals per IP address.", "requests/5 min"),
      number("verifyPer5", "Rate limit for token verifications", "OTP and magic link verification requests per IP address.", "requests/5 min"),
      number("anonymousPerHour", "Rate limit for anonymous users", "Anonymous sign-ins per IP address each hour.", "requests/h"),
      number("signInsPer5", "Rate limit for sign-ups and one-time codes", "Requests for email links and codes per IP address.", "requests/5 min"),
      number("web3Per5", "Rate limit for Web3 sign-ups and sign-ins", "Wallet authentication requests per IP address.", "requests/5 min"),
      number("mailGapSeconds", "Minimum interval per user", "Time between emails to the same address when custom SMTP is enabled.", "seconds"),
    ] },
    { id: "address-limits", title: "IP Address Forwarding", fields: [
      toggle("limitByAddress", "Limit requests by client address", "Enable the per-IP limits above using the address reported by the project gateway. Requests from the same application server share a limit."),
    ] },
  ],
  mfa: [
    { id: "totp", title: "Verification methods", fields: [
      { kind: "choice", key: "totp", label: "TOTP (App Authenticator)", help: "Verify only lets existing users keep using their factors while preventing new enrollments.", options: [
        ["enabled", "Enabled"], ["verify", "Verify only"], ["disabled", "Disabled"],
      ] },
      number("maxFactors", "Maximum number of per-user MFA factors", "Limit the number of factors a user may enroll.", "factors"),
    ] },
    { id: "enhanced", title: "Enhanced MFA Security", fields: [
      number("lowAalSeconds", "Limit duration of AAL1 sessions", "For users with MFA, limit the time before a second factor is required. Set to 0 for no limit.", "minutes", 60, true),
    ] },
  ],
  passkeys: [
    { id: "passkeys", title: "Passkeys", when: "passkeys", fields: [
      toggle("passkeys", "Enable Passkey authentication", "Allow users to sign in using a passkey on a trusted device."),
      textField("passkeyName", "Application name", "Shown when users create or use a passkey.", "Your application"),
      textField("passkeyDomain", "Relying party ID", "Enter a domain without a scheme or port.", "example.com"),
      { kind: "list", key: "passkeyOrigins", label: "Allowed origins", help: "Enter one origin per line, including the scheme and port if applicable.", placeholder: "https://app.example.com" },
    ] },
  ],
  oauth: [
    { id: "oauth-server", title: "OAuth Server", when: "oauthServer", fields: [
      toggle("oauthServer", "Enable the Velte OAuth Server", "Let other applications request access using accounts from this project."),
      textField("oauthConsentPath", "Consent page", "Path on your site where users review and approve access.", "/oauth/consent"),
      toggle("oauthDynamic", "Allow dynamic registration", "Allow applications to register themselves. Your consent page must clearly identify the requesting application."),
    ] },
  ],
  protection: [
    { id: "captcha", title: "Bot and Abuse Protection", when: "captcha", fields: [
      toggle("captcha", "Enable CAPTCHA protection", "Require a CAPTCHA response during sign-up, sign-in and password recovery. Add the challenge to your forms first."),
      { kind: "choice", key: "captchaProvider", label: "Provider", options: [["hcaptcha", "hCaptcha"], ["turnstile", "Cloudflare Turnstile"]] },
      { kind: "secret", key: "captchaSecret", has: "hasCaptchaSecret", label: "Secret key", help: "Use your provider’s secret key here and the site key in your application." },
    ] },
  ],
  audit: [
    { id: "audit", title: "Settings", fields: [
      toggle("auditLogs", "Write audit logs to the database", "Store new sign-ins, registrations and account changes in auth.audit_log_entries. Existing entries are preserved."),
    ] },
  ],
  performance: [
    { id: "requests", title: "Request duration", fields: [
      number("requestSeconds", "Longest request", "Maximum time for an authentication request. Allow at least 10 seconds for email delivery.", "seconds"),
    ] },
    { id: "connections", title: "Connection management", fields: [
      number("dbConnections", "Maximum connections", "Maximum number of database connections for authentication. Set to 0 for no limit.", "connections", 1, true),
    ] },
  ],
  urls: [], hooks: [], apps: [],
};

const FIELDS = Object.values(GROUPS).flatMap(groups => groups.flatMap(group => group.fields));

type Form = Record<string, string | boolean>;

const trimmed = (n: number) => String(Number(n.toFixed(4)));

function formOf(told: Told): Form {
  const form: Form = { siteUrl: told.values.siteUrl };
  for (const field of FIELDS) {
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

/** Whether a field is shown and saved, given the switch of its group. */
const live = (group: Group, field: Field, form: Form) =>
  !group.when ||
  field.key === group.when ||
  form[group.when] === true;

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
  if (scale === 1 && !Number.isInteger(Number(text))) return { range: "a whole number from " + range, value: null };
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
      className="auth-toggle"
    />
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
    const invalid = number === null;
    const estimate = !invalid && field.unit === "requests/5 min" ? number * 12 + " requests per hour" : "";
    return (
      <div className="auth-input-row">
        <div>{label}{help}</div>
        <div className="min-w-0">
          <div className="auth-measure" data-invalid={invalid}>
            <Input id={id} inputMode="decimal" autoComplete="off" value={String(value)}
              disabled={locked} aria-invalid={invalid}
              aria-describedby={id + "-range" + (help ? " " + id + "-help" : "")}
              onChange={event => set(field.key, event.target.value.trim())} />
            {field.unit && <span>{field.never && number === 0 ? (field.key === "dbConnections" ? "unlimited" : "never") : field.unit}</span>}
          </div>
          <p id={id + "-range"} className={invalid ? "auth-error" : estimate ? "auth-estimate" : "sr-only"}>
            {invalid ? "Enter " + range : estimate || range}
          </p>
        </div>
      </div>
    );
  }
  if (field.kind === "choice") {
    const custom = value === "custom";
    return (
      <div className="auth-input-row">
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
            className={CONTROL + " min-w-0 w-full appearance-none pr-9"}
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

const LOGOS: Record<string, typeof GoogleLogoIcon> = {
  email: EnvelopeSimpleIcon, wallet: WalletIcon, google: GoogleLogoIcon, github: GithubLogoIcon,
  gitlab: GitlabLogoIcon, facebook: FacebookLogoIcon, slack_oidc: SlackLogoIcon, discord: DiscordLogoIcon,
  linkedin_oidc: LinkedinLogoIcon, twitch: TwitchLogoIcon, spotify: SpotifyLogoIcon, notion: NotionLogoIcon,
  azure: WindowsLogoIcon, figma: FigmaLogoIcon, snapchat: SnapchatLogoIcon, x: XLogoIcon,
  bitbucket: GitBranchIcon, zoom: VideoCameraIcon, kakao: ChatCircleIcon,
};

function changes(group: Group, form: Form, told: Told) {
  const values: Values = {};
  let invalid = false;
  for (const field of group.fields) {
    if (!live(group, field, form)) continue;
    const text = form[field.key];
    let value: Kept;
    if (field.kind === "toggle") value = text === true;
    else if (field.kind === "number") {
      const result = numberOf(field, String(text), told).value;
      if (result === null) {
        invalid = true;
        continue;
      }
      value = result;
    } else if (field.kind === "list") {
      value = String(text).split(/\n/).map(line => line.trim()).filter(Boolean);
    } else if (field.kind === "secret") {
      if (text) values[field.key] = text;
      continue;
    } else value = String(text).trim();
    if (JSON.stringify(value) !== JSON.stringify(told.values[field.key])) values[field.key] = value;
  }
  // Disabling the server also turns off the registration endpoint. It is
  // hidden when disabled, so leaving the saved switch on would block the save.
  if (values.oauthServer === false && told.values.oauthDynamic === true) values.oauthDynamic = false;
  return { values, invalid, dirty: invalid || Object.keys(values).length > 0 };
}

function ProviderEditor({ provider, label, name, told, save, locked, close }: {
  provider: string; label: string; name: string; told: Told; save: Save; locked: boolean; close: () => void;
}) {
  const id = useId();
  const original = told.values.providers[provider];
  const [draft, setDraft] = useState({ enabled: original.enabled, clientId: original.clientId, secret: "" });
  const { enabled, clientId, secret } = draft;
  const dirty = original.enabled !== enabled || clientId.trim() !== original.clientId || Boolean(secret);
  const invalid = enabled && (!clientId.trim() || !(original.hasSecret || secret));
  return <>
    <div className="auth-sheet-form">
      <div className="auth-check-row">
        <label htmlFor={id}>Enable sign in with {label}</label>
        <Toggle id={id} checked={enabled} disabled={locked} onChange={enabled => setDraft({ ...draft, enabled })} />
      </div>
      <label htmlFor={id + "client"}>Client ID</label>
      <Input id={id + "client"} disabled={locked} autoComplete="off" value={clientId}
        aria-invalid={enabled && !clientId.trim()} onChange={e => setDraft({ ...draft, clientId: e.target.value })} />
      <label htmlFor={id + "secret"}>Client Secret</label>
      <Input id={id + "secret"} type="password" autoComplete="new-password" disabled={locked}
        aria-invalid={enabled && !original.hasSecret && !secret}
        placeholder={original.hasSecret ? "Saved. Enter a new value to replace it." : ""}
        value={secret} onChange={e => setDraft({ ...draft, secret: e.target.value })} />
      {invalid && <p className="auth-error">Enter a client ID and client secret to enable this provider.</p>}
      <label>Callback URL</label>
      <div className="auth-copy"><code>{told.callback}</code><CopyButton value={told.callback} what="callback URL" /></div>
      <p className="auth-help">Add this callback URL to your {label} application’s list of authorized redirect addresses.</p>
      {!enabled && !clientId.trim() && original.hasSecret && <p className="auth-error">Saving with an empty client ID removes the stored secret.</p>}
    </div>
    <Actions name={name} dirty={dirty} invalid={invalid} locked={locked} cancel={close}
      discard={() => setDraft({ enabled: original.enabled, clientId: original.clientId, secret: "" })}
      save={async () => {
        await save({ providers: { [provider]: { enabled, clientId: clientId.trim(), ...(secret ? {secret} : {}) } } });
        close();
      }} />
  </>;
}

type EditorProps = {
  name: string; told: Told; locked: boolean; owner: boolean; form: Form;
  save: Save; set: (key: string, value: string | boolean) => void; reset: (group: Group) => void;
  current: PageId; base: string; ready: boolean; projectRef: string; canChange: boolean; saving: boolean;
};

function AuthEditor({ name, told, locked, owner, form, save, set, reset, current, base, ready,
  projectRef, canChange, saving }: EditorProps) {
  const [provider, setProvider] = useState<string | null>(null);
  const [third, setThird] = useState(false);
  const [emailView, setEmailView] = useState("Templates");
  const [hooks, setHooks] = useState<Record<string, HookDraft>>(() =>
    Object.fromEntries(Object.entries(told.values.hooks).map(([key, saved]) => [key, hookDraft(saved)])));
  const providers = [...told.providers].sort((a, b) => a[1].localeCompare(b[1]));
  const options: [string, string][] = [["email", "Email"], ["wallet", "Web3 Wallet"], ...providers];
  const providerName = options.find(([key]) => key === provider)?.[1] || "";
  const group = GROUPS.signin.find(one => one.id === provider);
  function closeProvider() {
    if (group) reset(group);
    setProvider(null);
  }

  function card(group: Group, inSheet = false) {
    const { id, title, fields } = group;
    const { values, dirty, invalid } = changes(group, form, told);
    const needsOwner = id === "mail" && !owner;
    const plain = inSheet || ["passkeys", "oauth-server", "limits", "mail"].includes(id);
    const controls = <>
      <div className="auth-fields divide-y">
        {id === "connections" && <div className="auth-input-row">
          <div><strong>Allocation strategy</strong><p>This server uses an absolute connection limit.</p></div>
          <span className="auth-fixed-value">Absolute</span>
        </div>}
        {fields.filter(field => live(group, field, form)).map(field => (
          <Row key={field.key} field={field} form={form} set={set} told={told}
            locked={locked || needsOwner || (field.key === "mailGapSeconds" && id === "limits" && !told.values.mail)}
            blocked={field.key === "confirmEmail" && !told.values.mail ?
              <>Set up a mail server under <Link href={base + "emails"} className="underline">Emails</Link> first.</> : undefined} />
        ))}
        {values.oauthDynamic === false && values.oauthServer === false &&
          <p className="auth-readonly" role="status">Turning off OAuth Server also turns off dynamic registration.</p>}
        {id === "totp" && <div className="auth-check-row">
          <div><strong>Phone (SMS)</strong><p>Phone verification requires an SMS provider configured on the authentication server.</p></div>
          <span className="auth-fixed-value">Managed on server</span>
        </div>}
        {id === "captcha" && <div className="auth-check-row">
          <div><strong>Prevent use of leaked passwords</strong><p>Reject new passwords found in known data breaches.</p></div>
          <div className="auth-inline">
            <Status enabled={told.values.leakedPasswords === true} />
            <Button type="button" size="sm" variant="outline" onClick={() => setProvider("email")}>Configure in email provider</Button>
          </div>
        </div>}
      </div>
      {needsOwner ? <p className="auth-readonly">Only owners can change the mail server.</p> :
        <Actions name={name} locked={locked} invalid={invalid} dirty={dirty} discard={() => reset(group)}
          cancel={inSheet ? closeProvider : ["passkeys", "oauth-server"].includes(id) ? () => reset(group) : undefined}
          save={async () => { await save(values); if (inSheet) setProvider(null); }} />}
    </>;
    if (inSheet) return <div className="auth-sheet-options">{controls}</div>;
    if (plain) return <section key={id} className="auth-card" id={id} aria-label={title}>{controls}</section>;
    return <Section key={id} id={id} title={title} flush>{controls}</Section>;
  }

  function providerRow([key, label]: [string, string]) {
    const Icon = LOGOS[key] || KeyIcon;
    const enabled = key === "email" ? told.values.emailSignIn === true :
      key === "wallet" ? Boolean(told.values.web3Ethereum || told.values.web3Solana) :
      told.values.providers[key].enabled;
    return <button type="button" className="auth-provider" key={key} onClick={() => setProvider(key)}
      aria-haspopup="dialog">
      <Icon aria-hidden /><span>{label}</span><Status enabled={enabled} /><CaretRightIcon aria-hidden />
    </button>;
  }

  let body: ReactNode;
  if (current === "signin") {
    body = <>
      <Tabs items={["Velte Auth", "Third-Party Auth"]} active={third ? "Third-Party Auth" : "Velte Auth"}
        select={value => setThird(value === "Third-Party Auth")} />
      {third ? <>
        <div className="auth-banner"><InfoIcon aria-hidden /><div><strong>External identity providers</strong>
          <p>Connect OAuth accounts to Velte below. Direct acceptance of a third party’s JWT requires a separate trust integration, which this server does not provide.</p>
        </div></div>
        <Section id="third-party" title="Third-Party Auth" about="Configure external OAuth sign-in with your project’s callback URL." flush>
          {providers.map(providerRow)}
        </Section>
      </> : <>
        {card(GROUPS.signin[0])}
        <Section id="providers" title="Auth Providers" about="Manage how users sign in to your application." flush>
          {options.map(providerRow)}
        </Section>
      </>}
    </>;
  } else if (current === "emails") {
    body = <>
      <Tabs items={["Templates", "SMTP Settings"]} active={emailView} select={setEmailView} />
      <div hidden={emailView !== "Templates"}>
        <Templates name={name} config={told} owner={owner} locked={locked || saving} save={save}
          smtp={() => setEmailView("SMTP Settings")} />
      </div>
      {emailView === "SMTP Settings" && card(GROUPS.emails[0])}
    </>;
  } else if (current === "hooks") {
    const changes: Values = {};
    for (const [key, draft] of Object.entries(hooks)) {
      const change = hookChange(told.values.hooks[key], draft);
      if (change) changes[key] = change;
    }
    body = <Hooks order={told.hooks} saved={told.values.hooks} drafts={hooks}
      setDrafts={setHooks} locked={locked || !owner}
      actions={owner ? <Actions name={name} dirty={Object.keys(changes).length > 0} locked={locked}
        discard={() => setHooks(Object.fromEntries(Object.entries(told.values.hooks).map(([key, stored]) => [key, hookDraft(stored)])))}
        save={async () => { await save({ hooks: changes }); }} /> :
        <p className="auth-readonly">Only owners can change auth hooks.</p>} />;
  } else {
    body = <>
      {GROUPS[current].map(one => card(one))}
      {current === "oauth" && told.values.oauthServer === true &&
        <OAuthEndpoints oauth={told.oauth} on consent={told.values.siteUrl.replace(/\/+$/, "") + String(told.values.oauthConsentPath)} />}
      {current === "audit" && <AuditTrail projectRef={projectRef} ready={ready} allowed={canChange}
        writing={told.values.auditLogs === true} />}
    </>;
  }
  return <div className="auth-form">
    {!canChange || !ready ? <p className="auth-readonly">{!canChange ? "You have read-only access to this project." : "Start the project to change these settings."}</p> : null}
    {body}
    <Dialog open={provider !== null} onOpenChange={open => { if (!open && !saving) closeProvider(); }}>
      {provider && <DialogContent className="auth-sheet" showCloseButton={!saving}>
        <DialogHeader><DialogTitle>{providerName}</DialogTitle>
          <DialogDescription>Configure {providerName} sign-in for {name}.</DialogDescription></DialogHeader>
        {group ? card(group, true) : <ProviderEditor key={provider} provider={provider} label={providerName}
          name={name} told={told} locked={locked} save={save} close={closeProvider} />}
      </DialogContent>}
    </Dialog>
  </div>;
}

function Status({ enabled }: { enabled: boolean }) {
  return <span className="auth-status" data-enabled={enabled}>{enabled ? "Enabled" : "Disabled"}</span>;
}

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
  const [hookRevision, setHookRevision] = useState(0);
  const [missing, setMissing] = useState<"restart" | "failed" | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const address = "projects/" + projectRef + "/authentication";

  // Refresh unchanged fields while keeping drafts in other sections intact.
  async function save(values: Values) {
    if (!told || saving) throw new Error("Busy");
    setSaving(true);
    try {
      const next = await api<Told>(address, { post: { values }, wait: 90000 });
      const before = formOf(told);
      const after = formOf(next);
      setForm(previous => {
        const merged = { ...previous };
        for (const key of Object.keys(after)) {
          if (key in values || previous[key] === before[key]) merged[key] = after[key];
        }
        for (const group of Object.values(GROUPS).flat()) {
          if (group.when && values[group.when] === false) {
            for (const field of group.fields) merged[field.key] = after[field.key];
          }
        }
        return merged;
      });
      setTold(next);
      if (values.hooks) setHookRevision(n => n + 1);
      notify("Authentication settings saved");
    } finally {
      setSaving(false);
    }
  }

  useEffect(() => {
    let active = true;
    api<Told>(address)
      .then((next) => {
        if (!active) return;
        setTold(next);
        setForm(formOf(next));
        setMissing(null);
      })
      .catch((caught) => {
        if (active) setMissing(needsRestart(caught) ? "restart" : "failed");
      });
    return () => {
      active = false;
    };
  }, [address, ready, attempt]);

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
        commit={save}
      />
    );
  else body = (
    <AuthEditor key={current === "hooks" ? current + hookRevision : current} name={name}
      current={current} base={base} projectRef={projectRef} told={told} form={form}
      save={save} owner={owner} canChange={canChange} ready={ready} saving={saving}
      locked={!canChange || !ready || saving}
      set={(key, value) => setForm(before => ({ ...before, [key]: value }))}
      reset={group => {
        const original = formOf(told);
        setForm(previous => {
          const copy = { ...previous };
          for (const {key} of group.fields) copy[key] = original[key];
          return copy;
        });
      }}
    />
  );

  const shown = authPage(current);
  return (
    <div className="auth-layout">
      <aside className="auth-sidebar">
        <p>Authentication</p>
        {nav}
      </aside>
      <div className="auth-body">
        <div className="auth-content" data-page={current}>
          <header className="auth-page-title">
            <div>
              <h1>{current === "sessions" ? "User Sessions" : current === "mfa" ? "Multi-Factor Authentication (MFA)" : shown.title}</h1>
              {shown.about && <p>{shown.about}</p>}
            </div>
            <Docs topic={current} />
          </header>
          {body}
        </div>
      </div>
    </div>
  );
}
