"use client";

import { useState, type FormEvent } from "react";
import {
  ShieldCheckIcon,
  SignOutIcon,
  WarningCircleIcon,
} from "@phosphor-icons/react";
import { Pill, Section, Spinner } from "@/components/bits";
import { Members } from "@/components/members";
import { SecondSetup } from "@/components/second-setup";
import { useSession } from "@/components/session";
import { Button } from "@/components/ui/button";
import { api, ApiError, SIGNED_OUT, type Role, needsRestart } from "@/lib/api";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useToast } from "@/components/toast";
import { cn } from "@/lib/utils";
import { ROLES } from "@/lib/vocabulary";

function ChangePassword() {
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const notify = useToast();
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    if (data.get("new") !== data.get("confirmation")) {
      setMessage("The new passwords do not match.");
      return;
    }
    setSaving(true);
    setMessage("");
    try {
      await api("password", {
        post: { current: data.get("current"), new: data.get("new") },
      });
      window.dispatchEvent(new Event(SIGNED_OUT));
      notify("Password updated. Sign in with your new password.");
    } catch (error) {
      setMessage(
        error instanceof ApiError ? error.message : "Password change failed.",
      );
    } finally {
      setSaving(false);
    }
  }
  return (
    <Section
      id="password"
      title="Change password"
      about="Use at least 12 characters. Changing your console password ends all your console sessions."
    >
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={submit}>
        {[
          ["current", "Current password"],
          ["new", "New password"],
          ["confirmation", "Confirm new password"],
        ].map(([name, label]) => (
          <div
            key={name}
            className={cn("grid gap-2", name === "current" && "sm:col-span-2")}
          >
            <Label htmlFor={name}>{label}</Label>
            <Input
              name={name}
              id={name}
              type="password"
              required
              minLength={name === "current" ? 1 : 12}
              maxLength={name === "current" ? undefined : 1024}
              autoComplete={
                name === "current" ? "current-password" : "new-password"
              }
            />
          </div>
        ))}
        {message && (
          <p className="text-sm text-bad sm:col-span-2" role="alert">
            {message}
          </p>
        )}
        <Button
          type="submit"
          className="justify-self-start sm:col-span-2"
          disabled={saving}
        >
          {saving ? "Updating…" : "Update password"}
        </Button>
      </form>
    </Section>
  );
}

/** The authenticator app step for this account: setting it up, and turning
    it off or, where the workspace requires it, setting it up afresh. It uses
    the same fields, code boxes and motion as the sign-in screen. */
function SecondStep() {
  const { member, refresh } = useSession();
  const notify = useToast();
  const [stage, setStage] = useState<"idle" | "setup" | "removing">("idle");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [shaking, setShaking] = useState(false);
  const on = Boolean(member.second);
  const required = Boolean(member.secondRequired);

  function leave() {
    setStage("idle");
    setMessage("");
  }

  async function remove(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const data = new FormData(event.currentTarget);
    const password = String(data.get("second-password") ?? "");
    setBusy(true);
    setMessage("");
    try {
      await api("second/remove", {
        post: {
          password,
          code: String(data.get("second-proof") ?? "").trim(),
        },
      });
      setStage("idle");
      // Where the step is required, this opens its setup again at once, with
      // the password that was just typed.
      await refresh(required ? password : undefined);
      if (!required) notify("The authenticator step is off");
    } catch (error) {
      setMessage(
        error instanceof ApiError && !needsRestart(error)
          ? error.message
          : "That did not go through. Restart Velte once to turn this on, then try again.",
      );
      setShaking(true);
    } finally {
      setBusy(false);
    }
  }

  const wrong = message ? "second-error" : undefined;
  const cancel = (
    <div className="sign-links">
      <button
        type="button"
        className="sign-link"
        disabled={busy}
        onClick={leave}
      >
        Cancel
      </button>
    </div>
  );

  return (
    <Section
      id="second"
      title="Authenticator app"
      about={
        "A second step when you sign in: after your password, Velte asks for the six-digit code from an app on your phone, such as Google Authenticator, Microsoft Authenticator or 1Password. A stolen password alone then opens nothing." +
        (required ? " Everyone in this workspace has to use it." : "")
      }
      action={on ? <Pill tone="ok">On</Pill> : <Pill tone="hold">Off</Pill>}
    >
      {stage === "idle" ? (
        <div className="second-row" data-on={on ? "" : undefined}>
          <span className="second-tile" aria-hidden>
            <ShieldCheckIcon weight="fill" />
          </span>
          <div className="min-w-0 flex-1 basis-64">
            <p className="text-[0.9375rem] font-medium">
              {on
                ? "Signing in asks for a code from your app"
                : "Your password alone signs you in"}
            </p>
            <p className="mt-0.5 max-w-[60ch] text-sm text-muted-foreground">
              {on ? (
                <>
                  {member.recoveryCodes === 1
                    ? "1 recovery code is left."
                    : `${member.recoveryCodes ?? 0} recovery codes are left.`}{" "}
                  {required
                    ? "To get new recovery codes or move to a new phone, set it up again."
                    : "To get new recovery codes or move to a new phone, turn the step off and on again."}
                </>
              ) : (
                "Your account opens every project you can see, so it is worth the extra step. Setting it up takes about a minute and needs your phone."
              )}
            </p>
          </div>
          {on ? (
            <Button variant="outline" onClick={() => setStage("removing")}>
              {required ? "Set up again" : "Turn off"}
            </Button>
          ) : (
            <Button onClick={() => setStage("setup")}>
              Set up the authenticator app
            </Button>
          )}
        </div>
      ) : (
        <div className="sign-kit second-panel">
          {stage === "setup" ? (
            <SecondSetup
              as="h3"
              onOn={() => refresh()}
              onDone={leave}
              exit={cancel}
            />
          ) : (
            <form
              key="removing"
              className="sign-step"
              data-from="right"
              onSubmit={remove}
            >
              <h3>
                {required
                  ? "Set up the authenticator app again?"
                  : "Turn off the authenticator app?"}
              </h3>
              <p className="sign-lead">
                {required
                  ? "Your current setup and recovery codes stop working, and you set the app up again straight away. Enter both to confirm it is you."
                  : "After this, your password alone signs you in. Enter both to confirm it is you."}
              </p>
              <div
                className="sign-fields"
                data-shake={shaking ? "" : undefined}
                onAnimationEnd={() => setShaking(false)}
              >
                <label className="sign-field">
                  <span>Your password</span>
                  <input
                    name="second-password"
                    type="password"
                    autoComplete="current-password"
                    autoFocus
                    required
                    readOnly={busy}
                    aria-invalid={wrong ? true : undefined}
                    aria-describedby={wrong}
                  />
                </label>
                <label className="sign-field">
                  <span>Code from the app, or a recovery code</span>
                  <input
                    name="second-proof"
                    autoComplete="one-time-code"
                    autoCapitalize="none"
                    spellCheck={false}
                    maxLength={24}
                    required
                    readOnly={busy}
                    className="sign-mono"
                    aria-invalid={wrong ? true : undefined}
                    aria-describedby={wrong}
                  />
                </label>
              </div>
              <div className="sign-slot">
                {busy ? (
                  <p role="status" className="sign-note">
                    <Spinner /> Checking…
                  </p>
                ) : message ? (
                  <p
                    id="second-error"
                    role="alert"
                    className="sign-note sign-bad"
                  >
                    <WarningCircleIcon weight="fill" aria-hidden />
                    <span>{message}</span>
                  </p>
                ) : null}
              </div>
              <button
                type="submit"
                className="sign-go"
                data-tone={required ? undefined : "bad"}
                disabled={busy}
              >
                {required ? "Continue" : "Turn off"}
              </button>
              {cancel}
            </form>
          )}
        </div>
      )}
    </Section>
  );
}

export function SettingsScreen() {
  const { member, signOut } = useSession();
  const org = /^[\w-]+$/.test(member.organization)
    ? member.organization
    : `"${member.organization}"`;

  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="text-2xl">Workspace settings</h1>
      <p className="mt-1.5 max-w-[65ch] text-[0.9375rem] text-muted-foreground">
        Who you are signed in as, what your role allows, and how people are
        given access.
      </p>

      <div className="mt-7 flex flex-col gap-6">
        <Section
          id="account"
          title="Your account"
          action={
            <Button variant="outline" size="sm" onClick={signOut}>
              <SignOutIcon aria-hidden />
              Sign out
            </Button>
          }
        >
          <dl className="-my-3 divide-y text-sm">
            {[
              ["Workspace", member.organization],
              ["Signed in as", member.email],
              ["Role", ROLES[member.role].label],
              ["Region", member.region],
            ].map(([label, value]) => (
              <div
                key={label}
                className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-0.5 py-3"
              >
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="min-w-0 font-medium break-words">{value}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-5 text-[0.8125rem] text-muted-foreground">
            A workspace is the group of people who share projects. The region is
            a label for where projects run, which for this pilot is this
            computer.
          </p>
        </Section>

        <SecondStep />

        <ChangePassword />

        <Section
          id="roles"
          title="What each role can do"
          about="A role applies across the workspace. Owners choose it under Members."
        >
          <ul className="-my-4 divide-y">
            {(Object.keys(ROLES) as Role[]).map((role) => (
              <li key={role} className="py-4">
                <div className="flex flex-wrap items-center gap-2.5">
                  <h3 className="text-[0.9375rem] font-semibold">
                    {ROLES[role].label}
                  </h3>
                  {role === member.role ? (
                    <Pill tone="ok">Your role</Pill>
                  ) : null}
                </div>
                <p
                  className={cn(
                    "mt-1 max-w-[65ch] text-sm",
                    role === member.role
                      ? "text-foreground"
                      : "text-muted-foreground",
                  )}
                >
                  {ROLES[role].can}
                </p>
              </li>
            ))}
          </ul>
        </Section>

        <Members org={org} />
      </div>
    </div>
  );
}
