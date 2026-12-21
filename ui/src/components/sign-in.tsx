"use client";

import { useState, type FormEvent } from "react";
import { WarningCircleIcon } from "@phosphor-icons/react";
import { Spinner } from "@/components/bits";
import { CodeCells } from "@/components/code-cells";
import { Mark } from "@/components/mark";
import { SecondSetup } from "@/components/second-setup";
import { api, ApiError } from "@/lib/api";

interface Account {
  email: string;
  password: string;
}

/** The sign-in screen: the account first, then the code from the
    authenticator app when the account has that step turned on. */
export function SignIn({
  onSignedIn,
}: {
  onSignedIn: (password?: string) => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [shaking, setShaking] = useState(false);
  // Held only while the code step is on screen, to send with the code.
  const [account, setAccount] = useState<Account | null>(null);
  const [recovery, setRecovery] = useState(false);
  const [digits, setDigits] = useState("");
  // The side a step comes in from, so going back retraces the way forward.
  const [from, setFrom] = useState<"left" | "right">();

  function refuse(message: string) {
    setError(message);
    setShaking(true);
  }

  async function signIn(who: Account, code?: string) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await api("login", { post: code === undefined ? who : { ...who, code } });
      await onSignedIn(who.password);
    } catch (caught) {
      const wantsCode = caught instanceof ApiError && caught.second;
      if (wantsCode && code === undefined) {
        // The password was right. Ask for the code next.
        setFrom("right");
        setRecovery(false);
        setDigits("");
        setAccount(who);
      } else {
        refuse(
          caught instanceof ApiError
            ? caught.message
            : "Sign-in did not go through. Try again.",
        );
        setDigits("");
        // Anything other than a wrong code means starting again.
        if (code !== undefined && !wantsCode) {
          setFrom("left");
          setAccount(null);
        }
      }
      setBusy(false);
    }
  }

  function startOver() {
    setFrom("left");
    setError("");
    setDigits("");
    setRecovery(false);
    setAccount(null);
  }

  function switchWay(toRecovery: boolean) {
    setFrom(toRecovery ? "right" : "left");
    setError("");
    setDigits("");
    setRecovery(toRecovery);
  }

  function submitAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    signIn({
      email: String(fields.get("email") ?? ""),
      password: String(fields.get("password") ?? ""),
    });
  }

  function submitCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!account) return;
    if (recovery) {
      const typed = String(
        new FormData(event.currentTarget).get("code") ?? "",
      ).trim();
      if (typed) signIn(account, typed);
      else refuse("Enter one of your recovery codes.");
    } else if (digits.length === 6) signIn(account, digits);
    else refuse("Enter all six digits.");
  }

  const message = busy ? (
    <p role="status" className="sign-note">
      <Spinner /> {account ? "Checking…" : "Signing in…"}
    </p>
  ) : error ? (
    <p id="sign-in-error" role="alert" className="sign-note sign-bad">
      <WarningCircleIcon weight="fill" aria-hidden />
      <span>{error}</span>
    </p>
  ) : null;
  const shake = {
    "data-shake": shaking ? "" : undefined,
    onAnimationEnd: () => setShaking(false),
  };

  return (
    <div className="sign">
      <main className="sign-sheet">
        <Mark className="sign-mark" />
        {account ? (
          <form
            key={recovery ? "recovery" : "code"}
            className="sign-step"
            data-from={from}
            onSubmit={submitCode}
            noValidate
          >
            <h1>{recovery ? "Use a recovery code" : "Enter your code"}</h1>
            <p className="sign-lead">
              {recovery
                ? "Type one of the recovery codes you saved when you turned on the authenticator app. Each one works once."
                : "Type the six digits your authenticator app shows for Velte."}
            </p>
            <p className="sign-who">{account.email}</p>

            {recovery ? (
              <div className="sign-fields" {...shake}>
                <label className="sign-field">
                  <span>Recovery code</span>
                  <input
                    name="code"
                    autoFocus
                    autoComplete="off"
                    autoCapitalize="none"
                    spellCheck={false}
                    maxLength={24}
                    readOnly={busy}
                    className="sign-mono"
                    aria-invalid={error ? true : undefined}
                    aria-describedby={error ? "sign-in-error" : undefined}
                  />
                </label>
              </div>
            ) : (
              <CodeCells
                id="code"
                label="Code"
                value={digits}
                busy={busy}
                autoFocus
                describedBy={error ? "sign-in-error" : undefined}
                shaking={shaking}
                onShakeEnd={() => setShaking(false)}
                onChange={(next) => {
                  setDigits(next);
                  setError("");
                }}
                // The sixth digit sends the code, with no button to find.
                onComplete={(code) => signIn(account, code)}
              />
            )}

            <div className="sign-slot">{message}</div>

            {recovery ? (
              <button type="submit" className="sign-go" disabled={busy}>
                Continue
              </button>
            ) : null}

            <div className="sign-links">
              <button
                type="button"
                className="sign-link"
                disabled={busy}
                onClick={() => switchWay(!recovery)}
              >
                {recovery ? "Use the authenticator app" : "Use a recovery code"}
              </button>
              <button
                type="button"
                className="sign-link"
                disabled={busy}
                onClick={startOver}
              >
                Use a different account
              </button>
            </div>
          </form>
        ) : (
          <form
            key="account"
            className="sign-step"
            data-from={from}
            onSubmit={submitAccount}
          >
            <h1>Sign in to Velte</h1>
            <p className="sign-lead">
              Use the account that was created for you on this computer.
            </p>

            <div className="sign-fields" {...shake}>
              <label className="sign-field">
                <span>Email address</span>
                <input
                  name="email"
                  type="email"
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  required
                  readOnly={busy}
                  aria-invalid={error ? true : undefined}
                  aria-describedby={error ? "sign-in-error" : undefined}
                />
              </label>
              <label className="sign-field">
                <span>Password</span>
                <input
                  name="password"
                  type="password"
                  autoComplete="current-password"
                  required
                  readOnly={busy}
                  aria-invalid={error ? true : undefined}
                  aria-describedby={error ? "sign-in-error" : undefined}
                />
              </label>
            </div>

            <div className="sign-slot">{message}</div>

            <button type="submit" className="sign-go" disabled={busy}>
              Sign in
            </button>
          </form>
        )}
      </main>

      <footer className="sign-foot">
        {account ? null : (
          <p>
            No account yet? Ask an owner of the workspace to add you under
            Settings, Members.
          </p>
        )}
        <p>
          Local pilot. Use test data until backup and recovery are verified.
        </p>
      </footer>
    </div>
  );
}

/** Shown after signing in where the workspace requires the authenticator app
    and this member has not set theirs up. Nothing else opens until they do. */
export function Enroll({
  email,
  password,
  onDone,
  signOut,
}: {
  email: string;
  /** The password just used to sign in, so it is not asked for again. */
  password?: string;
  onDone: () => void;
  signOut: () => void;
}) {
  return (
    <div className="sign">
      <main className="sign-sheet sign-tall">
        <Mark className="sign-mark" />
        <SecondSetup
          as="h1"
          password={password}
          why="Everyone in this workspace signs in with a code from an authenticator app, such as Google Authenticator or 1Password."
          onDone={onDone}
          exit={
            <div className="sign-links">
              <button type="button" className="sign-link" onClick={signOut}>
                Sign out
              </button>
            </div>
          }
        />
      </main>
      <footer className="sign-foot">
        <p>
          Signed in as {email}. The rest of Velte opens once this is set up.
        </p>
      </footer>
    </div>
  );
}
