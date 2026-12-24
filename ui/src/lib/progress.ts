import { dockerUnavailable, type Project } from "@/lib/api";
import {
  PAIR_FAILED,
  PAIR_OK,
  PAIR_STAGE,
  PASSED,
  REQUESTS,
  STAGES,
} from "@/lib/vocabulary";

export type StepStatus =
  "done" | "active" | "failed" | "skipped" | "pending" | "waiting";

export interface Step {
  name: string;
  about: string;
  status: StepStatus;
}

export interface Progress {
  steps: Step[];
  /** Index of the step in progress, or -1. */
  active: number;
  /** Index of the step that stopped, or -1. */
  failed: number;
  /** How many of the core steps are finished. */
  completed: number;
  total: number;
  /** When the current attempt began. */
  since: string | null;
}

/**
 * Work out how far the latest attempt got from the project's activity log.
 * An attempt begins at the most recent request (first build, retry or start).
 */
export function readProgress(project: Project, stale = false): Progress {
  const chronological = [...project.events].reverse();
  let from = 0;
  chronological.forEach((event, index) => {
    if (REQUESTS.includes(event.message)) from = index;
  });
  const attempt = chronological.slice(from);
  const messages = attempt.map((event) => event.message);
  const seen = STAGES.map((stage) => messages.includes(stage.match));
  const reached = seen.lastIndexOf(true);
  const passed = project.state === "ready" || messages.includes(PASSED);
  const building = project.state === "provisioning";
  const blocked = stale || !project.host.worker || dockerUnavailable(project.host);

  const steps: Step[] = STAGES.map((stage, index) => {
    let status: StepStatus = "pending";
    if (passed || index < reached)
      status = seen[index] || !stage.optional ? "done" : "skipped";
    else if (index === reached) {
      if (project.state === "failed") status = "failed";
      else if (building) status = blocked ? "waiting" : "active";
    }
    return { name: stage.name, about: stage.about, status };
  });

  const pair = messages.includes(PAIR_OK)
    ? "done"
    : messages.some((message) => PAIR_FAILED.test(message))
      ? "failed"
      : null;
  if (pair) steps.push({ ...PAIR_STAGE, status: pair });

  const position = (status: StepStatus) =>
    steps.findIndex((step) => step.status === status);
  return {
    steps,
    active: building && !passed ? reached : -1,
    failed: position("failed"),
    completed: steps
      .slice(0, STAGES.length)
      .filter((step) => step.status === "done" || step.status === "skipped")
      .length,
    total: STAGES.length,
    since: attempt[0]?.time ?? null,
  };
}

export type EventKind = "good" | "bad" | "request" | "step";

/** Classify each activity entry so the timeline can mark outcomes. */
export function eventKinds(project: Project): EventKind[] {
  const chronological = [...project.events].reverse();
  const kinds = chronological.map((event, index): EventKind => {
    if (event.message === PASSED || event.message === PAIR_OK) return "good";
    if (event.message.startsWith("Paused.")) return "request";
    if (REQUESTS.includes(event.message) || event.message === "Pause requested")
      return "request";
    const next = chronological[index + 1]?.message;
    const last = index === chronological.length - 1;
    // Only a failed project can be retried, so whatever precedes a retry is
    // the failure. The newest entry of a failed project is its reason.
    if (next === "Retry requested" || (last && project.state === "failed"))
      return "bad";
    return "step";
  });
  return kinds.reverse();
}
