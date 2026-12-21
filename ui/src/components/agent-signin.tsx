"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { CheckCircleIcon, WarningCircleIcon } from "@phosphor-icons/react";
import { Spinner } from "@/components/bits";
import { Mark } from "@/components/mark";
import { useSession } from "@/components/session";
import { api, ApiError } from "@/lib/api";

interface Asked {
  client: string;
  /** Where the agent's own page on this computer is, e.g. localhost:33418. */
  back: string;
  project: { name: string; ref: string };
  email: string;
}

type Stage =
  | { at: "loading" }
  | { at: "asking"; asked: Asked }
  | { at: "sending"; asked: Asked; allow: boolean }
  | { at: "done"; asked: Asked; allow: boolean }
  | { at: "stopped"; message: string };

/** An agent such as AgentX asks to use a project's tools as the person
    signed in here. They say yes, looking only or with changes, or no. */
export function AgentSignIn() {
  const token = useSearchParams().get("request") ?? "";
  const { member } = useSession();
  const [stage, setStage] = useState<Stage>({ at: "loading" });
  const [changes, setChanges] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    api<Asked>("agent-signin?request=" + encodeURIComponent(token))
      .then((asked) => live && setStage({ at: "asking", asked }))
      .catch(
        (caught) =>
          live &&
          setStage({
            at: "stopped",
            message:
              caught instanceof ApiError
                ? caught.message
                : "Velte is not answering. Start the sign-in again from the agent.",
          }),
      );
    return () => {
      live = false;
    };
  }, [token, member.email]);

  async function answer(asked: Asked, allow: boolean) {
    setError("");
    setStage({ at: "sending", asked, allow });
    try {
      const { to } = await api<{ to: string }>("agent-signin", {
        post: { request: token, allow, readOnly: !changes },
      });
      setStage({ at: "done", asked, allow });
      // Back to the agent, which is listening on this computer.
      window.location.assign(to);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 404) {
        setStage({ at: "stopped", message: caught.message });
        return;
      }
      setStage({ at: "asking", asked });
      setError(
        caught instanceof ApiError
          ? caught.message
          : "That did not go through. Try again.",
      );
    }
  }

  let body;
  if (stage.at === "loading")
    body = (
      <p role="status" className="sign-note">
        <Spinner /> Opening the sign-in…
      </p>
    );
  else if (stage.at === "stopped")
    body = (
      <div className="sign-step">
        <h1>This sign-in cannot continue</h1>
        <p className="sign-lead">{stage.message}</p>
        <div className="sign-links">
          <Link className="sign-link sign-link-a" href="/">
            Open the console
          </Link>
        </div>
      </div>
    );
  else if (stage.at === "done")
    body = (
      <div className="sign-step" data-from="right">
        {stage.allow ? (
          <CheckCircleIcon weight="fill" aria-hidden className="sign-done" />
        ) : null}
        <h1>{stage.allow ? "You're signed in" : "Not allowed"}</h1>
        <p className="sign-lead">
          {stage.allow
            ? `Go back to ${stage.asked.client}. You can close this tab.`
            : `${stage.asked.client} was not given this project's tools. You can close this tab.`}
        </p>
      </div>
    );
  else {
    const { asked } = stage;
    const sending = stage.at === "sending";
    body = (
      <form
        className="sign-step"
        onSubmit={(event) => {
          event.preventDefault();
          answer(asked, true);
        }}
      >
        <h1>Allow {asked.client}?</h1>
        <p className="sign-lead">
          It wants to use the tools of {asked.project.name}, working as you.
        </p>
        <p className="sign-who">{asked.email}</p>

        <fieldset className="sign-choices" disabled={sending}>
          <legend className="sr-only">What it may do</legend>
          <label className="sign-choice">
            <input
              type="radio"
              name="may"
              checked={!changes}
              onChange={() => setChanges(false)}
            />
            <span>
              <strong>Only look</strong>
              <span>
                Check the project for errors, read its tables and logs. It
                cannot change anything.
              </span>
            </span>
          </label>
          <label className="sign-choice">
            <input
              type="radio"
              name="may"
              checked={changes}
              onChange={() => setChanges(true)}
            />
            <span>
              <strong>Look and change</strong>
              <span>
                Also change the database, with full rights. It asks you before
                each change, and each one is noted in the project&apos;s
                activity.
              </span>
            </span>
          </label>
        </fieldset>

        <div className="sign-slot">
          {sending ? (
            <p role="status" className="sign-note">
              <Spinner /> {stage.allow ? "Allowing…" : "Sending your answer…"}
            </p>
          ) : error ? (
            <p role="alert" className="sign-note sign-bad">
              <WarningCircleIcon weight="fill" aria-hidden />
              <span>{error}</span>
            </p>
          ) : null}
        </div>

        <button type="submit" className="sign-go" disabled={sending}>
          Allow
        </button>
        <div className="sign-links">
          <button
            type="button"
            className="sign-link"
            disabled={sending}
            onClick={() => answer(asked, false)}
          >
            Don&apos;t allow
          </button>
        </div>
      </form>
    );
  }

  return (
    <div className="sign">
      <main className="sign-sheet">
        <Mark className="sign-mark" />
        {body}
      </main>
      {stage.at === "asking" || stage.at === "sending" ? (
        <footer className="sign-foot">
          <p>
            Allowing sends you back to <code>{stage.asked.back}</code> on this
            computer, where {stage.asked.client} is waiting. You can end its
            access at any time on the project&apos;s Connect tab, under
            AgentX.
          </p>
        </footer>
      ) : null}
    </div>
  );
}
