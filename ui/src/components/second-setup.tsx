"use client";

import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { ShieldCheckIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { CopyButton, Spinner } from "@/components/bits";
import { CodeCells } from "@/components/code-cells";
import { api, ApiError, needsRestart } from "@/lib/api";

/** The picture an authenticator app scans, drawn from rows of "1" and "0". */
function Picture({ rows }: { rows: string[] }) {
  const size = rows.length;
  let path = "";
  rows.forEach((row, y) => {
    for (let x = 0; x < row.length; x++)
      if (row[x] === "1") path += `M${x} ${y}h1v1h-1z`;
  });
  return (
    <svg
      role="img"
      aria-label="QR code for your authenticator app"
      viewBox={`-4 -4 ${size + 8} ${size + 8}`}
      shapeRendering="crispEdges"
      className="second-qr"
    >
      <rect x="-4" y="-4" width={size + 8} height={size + 8} fill="#fff" />
      <path d={path} fill="#000" />
    </svg>
  );
}

type Stage =
  | { name: "password" }
  | { name: "starting" }
  | { name: "scan"; secret: string; picture: string[] | null }
  | { name: "saved"; codes: string[] };

/** Setting up the authenticator app: confirm the password, scan, type the
    first code, save the recovery codes. Used in Settings and, where the
    workspace requires the step, straight after signing in. */
export function SecondSetup({
  as: Heading,
  password: known,
  why,
  onOn,
  onDone,
  exit,
}: {
  /** The heading level that fits where this is shown. */
  as: "h1" | "h3";
  /** The password, when it was typed a moment ago and need not be asked again. */
  password?: string;
  /** One sentence on why this is being asked, shown before the first step. */
  why?: string;
  /** Called once the step is on, before the recovery codes are saved. */
  onOn?: () => void | Promise<void>;
  /** Called when the member says the recovery codes are saved. */
  onDone: () => void;
  /** The way out, shown under every step but the last. */
  exit: ReactNode;
}) {
  const [stage, setStage] = useState<Stage>(
    known ? { name: "starting" } : { name: "password" },
  );
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [shaking, setShaking] = useState(false);
  const [digits, setDigits] = useState("");

  function refuse(text: string) {
    setMessage(text);
    setShaking(true);
    setDigits("");
  }

  function explain(error: unknown) {
    return error instanceof ApiError && !needsRestart(error)
      ? error.message
      : "That did not go through. Restart Velte once to turn this on, then try again.";
  }

  async function start(password: string) {
    setBusy(true);
    setMessage("");
    try {
      const answer = await api<{ secret: string; picture: string[] | null }>(
        "second/start",
        { post: { password } },
      );
      setStage({ name: "scan", ...answer });
    } catch (error) {
      setStage({ name: "password" });
      refuse(explain(error));
    } finally {
      setBusy(false);
    }
  }

  // With the password already in hand, go straight to the code to scan.
  const begun = useRef(false);
  useEffect(() => {
    if (!known || begun.current) return;
    begun.current = true;
    void start(known);
    // Run once, for the password this was opened with.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function confirm(code: string) {
    if (busy) return;
    setBusy(true);
    setMessage("");
    try {
      const answer = await api<{ recovery: string[] }>("second/confirm", {
        post: { code },
      });
      setDigits("");
      setStage({ name: "saved", codes: answer.recovery });
      await onOn?.();
    } catch (error) {
      refuse(explain(error));
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    if (stage.name === "password")
      void start(
        String(new FormData(event.currentTarget).get("second-password") ?? ""),
      );
    else if (stage.name === "scan") {
      if (digits.length === 6) void confirm(digits);
      else refuse("Enter all six digits.");
    }
  }

  const wrong = message ? "second-error" : undefined;
  const slot = (
    <div className="sign-slot">
      {busy ? (
        <p role="status" className="sign-note">
          <Spinner />{" "}
          {stage.name === "starting" ? "Getting ready…" : "Checking…"}
        </p>
      ) : message ? (
        <p id="second-error" role="alert" className="sign-note sign-bad">
          <WarningCircleIcon weight="fill" aria-hidden />
          <span>{message}</span>
        </p>
      ) : null}
    </div>
  );

  if (stage.name === "saved")
    return (
      <div key="saved" className="sign-step" data-from="right">
        <span className="second-tile second-done" aria-hidden>
          <ShieldCheckIcon weight="fill" />
        </span>
        <Heading>Save your recovery codes</Heading>
        <p className="sign-lead">
          The authenticator step is on. Each of these codes signs you in once if
          you lose your phone. They are not shown again, so keep them somewhere
          safe, such as a password manager.
        </p>
        <ul className="second-codes" translate="no">
          {stage.codes.map((code) => (
            <li key={code}>{code}</li>
          ))}
        </ul>
        <div className="second-copy">
          <CopyButton value={stage.codes.join("\n")} what="recovery codes" />
          <span>Copy all eight</span>
        </div>
        <button type="button" className="sign-go" onClick={onDone}>
          I have saved them
        </button>
      </div>
    );

  if (stage.name === "scan")
    return (
      <form
        key="scan"
        className="sign-step"
        data-from="right"
        onSubmit={submit}
        noValidate
      >
        <Heading>
          {stage.picture
            ? "Scan with your authenticator app"
            : "Add Velte to your authenticator app"}
        </Heading>
        <p className="sign-lead">
          {why ? why + " " : ""}
          {stage.picture
            ? "In the app, choose to add an account and point the camera at this code."
            : "In the app, choose to add an account by hand, name it Velte and type in this key."}
        </p>
        {stage.picture ? <Picture rows={stage.picture} /> : null}
        <div className="second-key">
          <p>
            {stage.picture
              ? "Cannot scan? Type this key into the app instead."
              : "Setup key"}
          </p>
          <div>
            <span translate="no">
              {stage.secret.replace(/(.{4})/g, "$1 ").trim()}
            </span>
            <CopyButton value={stage.secret} what="setup key" />
          </div>
        </div>
        <p className="second-next">Then type the six digits the app shows</p>
        <CodeCells
          id="second-code"
          label="Six-digit code"
          value={digits}
          busy={busy}
          describedBy={wrong}
          shaking={shaking}
          onShakeEnd={() => setShaking(false)}
          onChange={(next) => {
            setDigits(next);
            setMessage("");
          }}
          // The sixth digit turns the step on, as it signs in elsewhere.
          onComplete={confirm}
        />
        {slot}
        {exit}
      </form>
    );

  return (
    <form
      key="password"
      className="sign-step"
      data-from={known ? undefined : "right"}
      onSubmit={submit}
    >
      <Heading>
        {stage.name === "starting"
          ? "Set up your authenticator app"
          : "Confirm it is you"}
      </Heading>
      <p className="sign-lead">
        {why ? why + " " : ""}
        {stage.name === "starting"
          ? ""
          : "Enter your password to start setting up the authenticator app."}
      </p>
      {stage.name === "password" ? (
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
        </div>
      ) : null}
      {slot}
      {stage.name === "password" ? (
        <button type="submit" className="sign-go" disabled={busy}>
          Continue
        </button>
      ) : null}
      {exit}
    </form>
  );
}
