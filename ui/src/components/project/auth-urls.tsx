"use client";

import { useId, useState } from "react";
import {
  BookOpenIcon,
  GlobeIcon,
  PencilSimpleIcon,
  TrashIcon,
} from "@phosphor-icons/react";
import { Spinner } from "@/components/bits";
import { AuthSection } from "@/components/project/auth-section";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogClose, DialogContent, DialogDescription,
  DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api";

type Change = { siteUrl: string } | { redirectUrls: string[] };
type Panel = { kind: "docs" | "site" | "add" } |
  { kind: "edit"; url: string } | { kind: "remove"; urls: string[] };

function issue(address: string, site = false) {
  if (!address) return "Enter a URL.";
  if (address.length > (site ? 300 : 2000)) return "This URL is too long.";
  if (site && address.includes("*")) return "The Site URL cannot contain wildcards.";
  if (!/^[a-z][a-z0-9+.-]*:\/\/[a-z0-9_./:@%+=~*?&-]*$/i.test(address))
    return "Enter a complete URL such as https://example.com/account.";
  if (/^(javascript|data|vbscript|file|blob):/i.test(address))
    return "Use a web address or an application link.";
  const authority = address.split("://")[1].split(/[/?]/)[0];
  if (authority.includes("@")) return "Remove the username and password from the URL.";
  const [host, port] = authority.split(":");
  if (/^https?:/i.test(address)) {
    if (!host) return "Enter a host name.";
    if (port !== undefined && !/^\d{1,5}$/.test(port)) return "Check the port number.";
  }
  if (host.includes("*")) {
    const labels = host.split(".");
    if (host.includes("**") || labels.length < 3 || labels.slice(-2).join("").includes("*"))
      return "Use a wildcard only in a subdomain, for example https://*.example.com.";
  }
  try {
    new URL(address);
  } catch {
    return "Check the host name and port.";
  }
  return "";
}

const TITLES = {
  docs: "How authentication URLs work",
  site: "Save Site URL?",
  add: "Add redirect URLs",
  edit: "Edit redirect URL",
  remove: "Remove redirect URLs?",
};

export function UrlConfiguration({
  name, site, saved, urls, onSiteChange, canChange, ready, saving, commit,
}: {
  name: string;
  site: string;
  saved: string;
  urls: string[];
  onSiteChange: (value: string) => void;
  canChange: boolean;
  ready: boolean;
  saving: boolean;
  commit: (values: Change) => Promise<void>;
}) {
  const id = useId();
  const [panel, setPanel] = useState<Panel | null>(null);
  const [draft, setDraft] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [problem, setProblem] = useState("");
  const locked = !canChange || !ready || saving;
  const changed = site.trim() !== saved;
  const invalidSite = changed ? issue(site.trim(), true) : "";
  const entries = draft.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const editing = panel?.kind === "edit";
  const adding = panel?.kind === "add";
  const removed = panel?.kind === "remove" ? panel.urls : [];
  const invalid = entries.map((item, i) => {
    const error = issue(item);
    if (error) return (entries.length > 1 ? "Line " + (i + 1) + ". " : "") + error;
    if ((urls.includes(item) && (!editing || item !== panel.url)) || entries.indexOf(item) !== i)
      return "That redirect URL is already on the list.";
    return "";
  }).find(Boolean) || (adding && entries.length + urls.length > 100
    ? "You can have up to 100 redirect URLs." : "");
  const valid = !locked && (panel?.kind === "site" ? changed && !invalidSite :
    panel?.kind === "remove" ? removed.length > 0 :
    !invalid && (adding ? entries.length > 0 : editing && entries.length === 1 && entries[0] !== panel.url));

  function open(next: Panel) {
    setProblem("");
    setDraft(next.kind === "edit" ? next.url : "");
    setPanel(next);
  }

  async function save() {
    if (!panel || !valid) return;
    setProblem("");
    try {
      if (panel.kind === "site") {
        await commit({ siteUrl: site.trim() });
      } else {
        const next = panel.kind === "edit"
          ? urls.map((url) => url === panel.url ? entries[0] : url)
          : adding ? [...urls, ...entries] : urls.filter((url) => !removed.includes(url));
        await commit({ redirectUrls: next });
        setSelected([]);
      }
      setPanel(null);
    } catch (error) {
      setProblem(error instanceof ApiError ? error.message :
        "Could not confirm the change. Check your connection and try again.");
    }
  }

  return (
    <div className="auth-form">
      {(!canChange || !ready) && (
        <p role="status" className="text-sm text-muted-foreground">
          {!canChange ? "Only workspace owners can change authentication URLs." :
            "Start the project to change authentication URLs."}
        </p>
      )}
      <AuthSection id="site-url" title="Site URL" flush>
        <form onSubmit={(event) => {
          event.preventDefault();
          if (!locked && changed && !invalidSite) open({ kind: "site" });
        }}>
          <div className="auth-input-row auth-site">
            <div>
              <label htmlFor={id}>Site URL</label>
              <p id={id + "-help"}>
                Users return here after sign-in if your app omits the redirect URL or requests
                an address outside the allow list. You can also use this URL in email templates.
                Enter an exact address without wildcards.
              </p>
            </div>
            <div className="min-w-0">
              <Input id={id} inputMode="url" autoCapitalize="off" autoComplete="off"
                spellCheck={false} value={site} placeholder="https://example.com"
                onChange={(event) => onSiteChange(event.target.value)} disabled={locked}
                aria-invalid={!!invalidSite}
                aria-describedby={id + "-help" + (invalidSite ? " " + id + "-error" : "")}
              />
              {invalidSite && <p id={id + "-error"} role="alert" className="auth-error">{invalidSite}</p>}
            </div>
          </div>
          <div className="auth-actions">
            {changed && <Button size="sm" type="button" variant="ghost" disabled={locked}
              onClick={() => onSiteChange(saved)}>Discard</Button>}
            <Button size="sm" type="submit" disabled={!changed || locked || !!invalidSite}>Save changes</Button>
          </div>
        </form>
      </AuthSection>
      <AuthSection id="redirect-urls" title="Redirect URLs" flush
        about="Allowed destinations after sign-in. Use wildcards to match subdomains or paths, for example https://*.example.com."
        action={<Button size="sm" variant="outline" onClick={() => open({ kind: "docs" })}>
          <BookOpenIcon aria-hidden /> Docs
        </Button>}
      >
        <div className="auth-url-toolbar">
          {selected.length ? (
            <>
              <span aria-live="polite">{selected.length} selected</span>
              <Button variant="ghost" size="sm" disabled={locked} onClick={() =>
                setSelected(selected.length === urls.length ? [] : [...urls])}>
                {selected.length === urls.length ? "Clear selection" : "Select all"}
              </Button>
              <Button variant="destructive" size="sm" disabled={locked}
                onClick={() => open({ kind: "remove", urls: selected })}>
                <TrashIcon aria-hidden /> Remove selected
              </Button>
            </>
          ) : (
            <>
              <span aria-live="polite">Total URLs: {urls.length}</span>
              <Button size="sm" disabled={locked || urls.length >= 100}
                onClick={() => open({ kind: "add" })}>Add URL</Button>
            </>
          )}
        </div>
        <ul aria-label="Allowed redirect URLs" className="auth-url-list">
          {urls.map((url) => (
            <li key={url} data-selected={selected.includes(url)}>
              <label>
                <input type="checkbox" aria-label={"Select " + url}
                  disabled={locked} checked={selected.includes(url)}
                  onChange={() => setSelected((before) => before.includes(url)
                    ? before.filter((item) => item !== url) : [...before, url])}
                />
                <GlobeIcon aria-hidden />
                <code translate="no">{url}</code>
              </label>
              {canChange && ready && (
                <div className="auth-url-actions">
                  <Button variant="ghost" size="icon-sm" aria-label={"Edit " + url} title="Edit URL"
                    disabled={locked} onClick={() => open({ kind: "edit", url })}>
                    <PencilSimpleIcon aria-hidden />
                  </Button>
                  <Button variant="ghost" size="icon-sm" aria-label={"Remove " + url} title="Remove URL"
                    disabled={locked} onClick={() => open({ kind: "remove", urls: [url] })}>
                    <TrashIcon aria-hidden />
                  </Button>
                </div>
              )}
            </li>
          ))}
        </ul>
        {!urls.length && <p className="auth-no-urls">No redirect URLs configured</p>}
      </AuthSection>
      <Dialog open={!!panel} onOpenChange={(value) => { if (!value && !saving) setPanel(null); }}>
        {panel && (
          <DialogContent className="auth-url-dialog sm:max-w-lg" showCloseButton={!saving}>
            <DialogHeader>
              <DialogTitle>{TITLES[panel.kind]}</DialogTitle>
              <DialogDescription>
                {panel.kind === "docs" ? "Choose where users land after signing in or opening an email link." :
                  adding ? "Enter one URL per line. You can add several in one restart." :
                  editing ? "Replace the selected address in the allow list." :
                  panel.kind === "site" ? "This will change the default destination for " + name + "." :
                  "Users will no longer be redirected to these addresses."}
              </DialogDescription>
            </DialogHeader>
            {panel.kind === "docs" ? (
              <div className="space-y-4 text-muted-foreground">
                <p>Use your application’s address as the Site URL. Your authentication email templates can reference it.</p>
                <p>List each sign-in and password reset callback, including its scheme, port and path. For example, <code>https://example.com/account/reset</code>.</p>
                <p>Use exact URLs in production. For development, <code>http://localhost:3000/**</code> matches paths on that port. A pattern like <code>https://*.example.com</code> allows a subdomain.</p>
              </div>
            ) : (
              <form className="grid min-w-0 gap-5" onSubmit={(event) => {
                event.preventDefault();
                void save();
              }}>
                {adding || editing ? (
                  <div className="grid gap-2">
                    <label htmlFor={id + "-draft"}>{adding ? "Redirect URLs" : "Redirect URL"}</label>
                    {adding ? (
                      <textarea id={id + "-draft"} rows={4} value={draft} disabled={saving}
                        spellCheck={false} autoCapitalize="off" autoComplete="off"
                        placeholder="https://example.com/account"
                        aria-invalid={!!invalid} aria-describedby={invalid ? id + "-issue" : undefined}
                        onChange={(event) => { setDraft(event.target.value); setProblem(""); }}
                      />
                    ) : (
                      <Input id={id + "-draft"} value={draft} disabled={saving} autoCapitalize="off"
                        spellCheck={false} autoComplete="off" aria-invalid={!!invalid}
                        aria-describedby={invalid ? id + "-issue" : undefined}
                        onChange={(event) => { setDraft(event.target.value); setProblem(""); }}
                      />
                    )}
                    {invalid && <p role="alert" id={id + "-issue"} className="auth-error">{invalid}</p>}
                  </div>
                ) : (
                  <div className="grid max-h-48 gap-2 overflow-auto rounded-md border bg-background p-3 font-mono text-xs break-all">
                    {(panel.kind === "site" ? [site.trim()] : removed).map(url => <span key={url}>{url}</span>)}
                  </div>
                )}
                <p className="text-sm text-muted-foreground">
                  Saving restarts authentication for {name}. Sign-ins and session renewals may be unavailable for about 10 seconds.
                </p>
                {problem && <p role="alert" className="auth-error">{problem}</p>}
                <DialogFooter>
                  <DialogClose render={<Button type="button" variant="outline" disabled={saving} />}>Cancel</DialogClose>
                  <Button type="submit" disabled={!valid} aria-busy={saving}
                    variant={panel.kind === "remove" ? "destructive" : "default"}>
                    {saving && <Spinner className="size-4" />}
                    {saving ? "Saving…" : panel.kind === "remove" ? "Remove and restart" : "Save and restart"}
                  </Button>
                </DialogFooter>
              </form>
            )}
          </DialogContent>
        )}
      </Dialog>
    </div>
  );
}
