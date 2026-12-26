"use client";

import { useId, useRef, useState } from "react";
import { BookOpenIcon, CaretRightIcon, WarningIcon } from "@phosphor-icons/react";
import { Spinner } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { AuthSection } from "@/components/project/auth-section";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ApiError } from "@/lib/api";

export type Values = Record<string, unknown>;
export type Save = (values: Values) => Promise<void>;

export function Actions({ name, dirty, invalid, locked, discard, save, cancel }: {
  name: string; dirty: boolean; invalid?: boolean; locked: boolean;
  discard: () => void; save: () => Promise<void>; cancel?: () => void;
}) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function apply() {
    if (locked || !dirty || invalid || busy) return;
    setError("");
    setBusy(true);
    try {
      await save();
      setAsking(false);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Could not confirm the change. Check your connection and retry.");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="auth-actions">
      {invalid && <span className="auth-error mr-auto" role="status">Check the highlighted fields.</span>}
      {dirty && <Button size="sm" type="button" variant="ghost" disabled={locked} onClick={discard}>Discard</Button>}
      {cancel && <Button size="sm" type="button" variant="outline" disabled={busy} onClick={cancel}>Cancel</Button>}
      <Button size="sm" type="button" disabled={locked || !dirty || invalid}
        onClick={() => { setError(""); setAsking(true); }}>Save changes</Button>
      <Dialog open={asking} onOpenChange={open => { if (!busy) setAsking(open); }}>
        <DialogContent showCloseButton={!busy}>
          <DialogHeader>
            <DialogTitle>Save and restart sign-in for {name}?</DialogTitle>
            <DialogDescription>Saving restarts the authentication service. Sign-ins and session renewals may be unavailable for about 10 seconds.</DialogDescription>
          </DialogHeader>
          {error && <p role="alert" className="auth-error">{error}</p>}
          <DialogFooter>
            <DialogClose render={<Button type="button" variant="outline" disabled={busy} />}>Cancel</DialogClose>
            <Button type="button" disabled={busy || locked || !dirty || invalid} onClick={() => void apply()}>
              {busy && <Spinner className="size-4" />}{busy ? "Saving…" : "Save and restart"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

export function Tabs({ items, active, select }: {
  items: string[]; active: string; select: (next: string) => void;
}) {
  return (
    <div className="auth-subnav" role="group" aria-label="View">
      {items.map(item => <button key={item} type="button" aria-pressed={item === active}
        onClick={() => select(item)}>{item}</button>)}
    </div>
  );
}

const HELP: Record<string, string[]> = {
  apps: ["Register an OAuth app", "Enable OAuth Server and configure a consent page before registering a client. Choose Public for apps that cannot protect a secret, such as a mobile app.", "Use Confidential for a backend that can store a secret. Copy the secret immediately after creation. Rotating it requires updating the client."],
  oauth: ["OAuth Server", "Set a consent page on your application’s site. Show the requesting client and permissions to the signed-in user before authorizing access.", "Register clients in OAuth Apps. Only enable dynamic registration if your consent flow supports untrusted clients."],
  hooks: ["Auth Hooks", "Choose a hook to run a database function or call an HTTPS endpoint. Configure the function permissions or store the signing secret on your server.", "Test your handler before enabling a hook. A failed response can interrupt authentication."],
  audit: ["Audit Logs", "When recording is enabled, authentication events are stored in auth.audit_log_entries. Turning it off keeps earlier entries.", "Use the event filters to locate a sign-in or account change. Open an entry for the available details."],
  limits: ["Rate Limits", "Email and SMS limits apply across the project. The other limits are per client address. An hourly estimate is the five-minute allowance multiplied by twelve.", "Check how your application forwards requests before applying per-address limits. A server shared by many users can reach the limit quickly."],
  templates: ["Email templates", "Use the source editor to include a verification code or a link. The preview uses sample values and does not contact external websites.", "Your project’s authentication service fetches the template from Velte. Keep personal data, keys and passwords out of the template. Use SMTP Settings to configure delivery."],
};

export function Docs({ topic }: { topic: string }) {
  const [open, setOpen] = useState(false);
  const info = HELP[topic];
  if (!info) return null;
  return <>
    <Button type="button" variant="outline" size="sm" onClick={() => setOpen(true)}><BookOpenIcon aria-hidden /> Docs</Button>
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent>
        <DialogHeader><DialogTitle>{info[0]}</DialogTitle><DialogDescription>{info[1]}</DialogDescription></DialogHeader>
        <p>{info[2]}</p>
      </DialogContent>
    </Dialog>
  </>;
}

type Template = [string, string, string, string?];
const MESSAGES: Template[] = [
  ["Confirm", "Confirm sign up", "Ask users to verify their email address after signing up.", "Confirm email"],
  ["Invite", "Invite user", "Invite someone to create an account.", "Accept invitation"],
  ["MagicLink", "Magic link or OTP", "Send a one-time sign-in link or code.", "Sign in"],
  ["EmailChange", "Change email address", "Verify a new email address after an update.", "Confirm new address"],
  ["Recovery", "Reset password", "Send a password reset link or code.", "Reset password"],
  ["Reauth", "Reauthentication", "Confirm a user’s identity before a sensitive operation."],
];
const SECURITY: Template[] = [
  ["Password", "Password changed", "Notify users when their password changes."],
  ["Email", "Email address changed", "Notify users when their email address changes."],
  ["Phone", "Phone number changed", "Notify users when their phone number changes."],
  ["Linked", "Sign-in method linked", "Send an alert when an identity is linked."],
  ["Unlinked", "Sign-in method removed", "Send an alert when an identity is removed."],
  ["Enrolled", "MFA method added", "Notify users when they enroll a new verification method."],
  ["Unenrolled", "MFA method removed", "Notify users when a verification method is removed."],
];

export type MailConfig = {
  values: Values; subjects: Record<string, string>;
  mailFields: Record<string, string[]>; templates?: Record<string, string>;
};
type EmailProps = {
  name: string; config: MailConfig; locked: boolean; owner: boolean; save: Save;
  smtp: () => void;
};

function starter([kind, title, , action]: Template) {
  const heading = "<h2>" + title + "</h2>\n\n";
  if (action) return heading + '<p><a href="{{ .ConfirmationURL }}">' + action + "</a></p>";
  return heading + (kind === "Reauth" ? "<p>Your verification code is {{ .Token }}.</p>" :
    "<p>This change was made to your account. If this was not you, contact support.</p>");
}

// Render only text and basic formatting. Never load remote resources or execute
// markup from a user-edited email in the console.
function Preview({ source }: { source: string }) {
  const sample: Record<string, string> = {
    Email: "alex@example.com", SiteURL: "https://example.com", ConfirmationURL: "https://example.com/verify",
    Token: "123456", TokenHash: "sample-token", RedirectTo: "https://example.com/account",
    Phone: "+1 555 0100", OldPhone: "+1 555 0101", OldEmail: "previous@example.com",
    NewEmail: "new@example.com", SendingTo: "alex@example.com", Provider: "Google", FactorType: "TOTP",
  };
  const text = source.replace(/{{\s*\.(\w+)\s*}}/g, (match, key) => Object.hasOwn(sample, key) ? sample[key] : match)
    .replace(/<(style|script)\b[^>]*>[\s\S]*?<\/\1>/gi, "");
  const plain = (part: string) => part.replace(/<[^>]*>/g, "").replaceAll("&amp;", "&")
    .replaceAll("&lt;", "<").replaceAll("&gt;", ">").replaceAll("&nbsp;", " ").trim();
  return <div className="mail-preview">
    {text.split(/(<h[1-6]\b[^>]*>[\s\S]*?<\/h[1-6]>|<a\b[^>]*>[\s\S]*?<\/a>|<\/p>|<br\s*\/?>)/ig)
      .map((part, i) => /^<h[1-6]\b/i.test(part) ? <h3 key={i}>{plain(part)}</h3>
        : /^<a\b/i.test(part) ? <span key={i}>{plain(part)}</span>
        : plain(part) ? <p key={i}>{plain(part)}</p> : null)}
  </div>;
}

function TemplateEditor({ item, config, name, locked, owner, save, close }: EmailProps & {
  item: Template; close: () => void;
}) {
  const [kind, title, description] = item;
  const key = "subject" + kind;
  const current = String(config.values[key] || "");
  const original = config.templates?.[key];
  const editable = owner && original !== undefined;
  const [subject, setSubject] = useState(current);
  const [source, setSource] = useState(original || starter(item));
  const [custom, setCustom] = useState(!!original);
  const [mode, setMode] = useState("Source");
  const input = useRef<HTMLTextAreaElement>(null);
  const id = useId();
  const changed = custom ? source.trim() !== original : !!original;
  const variables = config.mailFields?.[key] ?? [];
  const bodyError = custom && !source.trim() ? "Enter a message or choose Use default body." :
    custom && variables.includes("Token") && !/{{\s*\.(ConfirmationURL|Token|TokenHash)\s*}}/.test(source) ?
      "Include a verification link or code." : "";
  function discard() {
    setSubject(current);
    setSource(original || starter(item));
    setCustom(!!original);
  }
  function insert(token: string) {
    const field = input.current;
    if (!field) return;
    const pos = field.selectionStart;
    setSource(source.slice(0, pos) + token + source.slice(field.selectionEnd));
    setCustom(true);
    requestAnimationFrame(() => {
      field.focus();
      field.setSelectionRange(pos + token.length, pos + token.length);
    });
  }
  return <div className="auth-form">
    <button className="auth-back" type="button" onClick={close}>← Emails</button>
    <AuthSection id="message" title={title} about={description} action={<Docs topic="templates" />} flush>
      <div className="mail-edit">
        <label htmlFor={id}>Subject</label>
        <Input id={id} value={subject} disabled={locked} maxLength={300} autoComplete="off"
          placeholder={config.subjects[key]} onChange={e => setSubject(e.target.value)} />
        <div className="mail-tools"><label htmlFor={id + "body"}>Body</label>
          <Tabs active={mode} select={setMode} items={["Preview", "Source"]} /></div>
        {mode === "Preview" ? <Preview source={source} /> :
          <textarea ref={input} id={id + "body"} rows={10} value={source} spellCheck={false}
            readOnly={!editable || locked} onChange={e => { setCustom(true); setSource(e.target.value); }} />}
        {bodyError && <p role="alert" className="auth-error">{bodyError}</p>}
        <p className="auth-help">{!editable ? "This is a sample body. Only owners can edit Velte-managed templates on a hosted console." :
          custom ? "The preview uses sample values and basic formatting. Keep secrets and personal information out of the template." :
          "The service uses its default body. Edit this starter HTML to replace it."}</p>
        {mode === "Source" && editable && !locked && <div className="mail-variables">
          {variables.map(v => <Button key={v} type="button" variant="outline" size="sm"
            onClick={() => insert("{{ ." + v + " }}")}>{"{{ ." + v + " }}"}</Button>)}
          {custom && <Button type="button" variant="ghost" size="sm" onClick={() => {
            setCustom(false); setSource(starter(item));
          }}>Use default body</Button>}
        </div>}
      </div>
      <Actions name={name} locked={locked} dirty={subject.trim() !== current || changed}
        invalid={!!bodyError} cancel={close} discard={discard} save={async () => {
          await save({ ...(subject.trim() === current ? {} : { [key]: subject.trim() }),
            ...(changed && editable ? { template: { key, body: custom ? source.trim() : "" } } : {}) });
          close();
        }} />
    </AuthSection>
  </div>;
}

export function Templates(props: EmailProps) {
  const [selected, setSelected] = useState<Template | null>(null);
  const [changes, setChanges] = useState<Record<string, boolean>>({});
  const { config, locked, save, name, smtp } = props;
  const pending = Object.fromEntries(Object.entries(changes).filter(([key, value]) => config.values[key] !== value));
  if (selected) return <TemplateEditor {...props} item={selected} close={() => setSelected(null)} />;
  function group(title: string, entries: Template[], security = false) {
    return <AuthSection id={security ? "security-emails" : "auth-emails"} title={title} flush>
      {entries.map(item => {
        const [key, label, help] = item;
        const state = "notify" + key;
        const enabled = changes[state] ?? Boolean(config.values[state]);
        return <div className="mail-option" key={key}>
          <button type="button" onClick={() => setSelected(item)}>
            <strong>{label}</strong><span>{help}</span>
          </button>
          {security && <button type="button" role="switch" className="auth-toggle" aria-checked={enabled}
            aria-label={label} disabled={locked} onClick={() => setChanges({ ...changes, [state]: !enabled })} />}
          <CaretRightIcon aria-hidden />
        </div>;
      })}
      {security && <Actions name={name} locked={locked} dirty={Object.keys(pending).length > 0}
        discard={() => setChanges({})} save={async () => { await save(pending); setChanges({}); }} />}
    </AuthSection>;
  }
  return <div className="auth-form">
    {!config.values.mail && <div className="auth-banner warn">
      <WarningIcon aria-hidden weight="fill" /><div><strong>Set up custom SMTP</strong>
        <p>Connect an SMTP provider to deliver authentication emails from this project.</p></div>
      <Button type="button" variant="outline" size="sm" onClick={smtp}>Set up SMTP</Button>
    </div>}
    {group("Authentication", MESSAGES)}
    {group("Security", SECURITY, true)}
  </div>;
}
