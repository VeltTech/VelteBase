// Everything the console knows comes from the Python API on the same origin.

export type Role = "owner" | "developer" | "viewer";
export type ProjectState =
  | "queued"
  | "provisioning"
  | "ready"
  | "failed"
  | "pausing"
  | "paused"
  | "deleting";

export type LiveState = ProjectState | "unknown" | "stopped" | "degraded";

export interface Host {
  docker: boolean;
  dockerStatus?: "checking" | "delayed" | "timeout";
  lastConfirmed?: number;
  resources?: {
    cpus: number | null;
    load: number;
    availableMiB: number;
    totalMiB: number;
  };
  worker: boolean;
  template: boolean;
  reason: string | null;
}

export function dockerUnavailable(host: Host) {
  return !host.docker && host.dockerStatus !== "checking";
}

export interface Overview {
  host: Host;
  projects: ProjectSummary[];
}

export interface Member {
  email: string;
  role: Role;
  organization: string;
  csrf: string;
  region: string;
  /** Whether signing in also asks for a code from an authenticator app. */
  second?: boolean;
  /** Whether this workspace makes every member use an authenticator app. */
  secondRequired?: boolean;
  /** How many one-time recovery codes are left. */
  recoveryCodes?: number;
}

export interface ProjectSummary {
  ref: string;
  name: string;
  state: ProjectState;
  live: LiveState;
  checks?: Service[];
  healthy: number;
  total: number;
  position: number | null;
  reason: string | null;
  step: string;
  created: string;
  region: string;
  /** Set on a branch: the production project it was made from. */
  parent?: string | null;
  /** Set on a branch: its name. */
  branch?: string | null;
}

export interface ProjectEvent {
  time: string;
  message: string;
}

export interface Connection {
  url: string;
  anonKey: string;
  /** The newer client key. Absent until the project has been given one. */
  publishableKey?: string | null;
  poolPort: number;
  transactionPort: number;
  /** The database user name the pooler expects. */
  databaseUser?: string;
  /** The key pair that signs sessions: its name and kind, never the key. */
  signingKey?: { id: string; algorithm: string; curve?: string } | null;
  /** How long a signed-in session's token lasts. */
  sessionSeconds?: number;
  /** Storage's S3 address and key ID. The secret key is asked for apart. */
  s3?: { endpoint: string; region: string; accessKeyId: string };
}

export interface ImportReview {
  revision: number;
  checked: string[];
  rows: number | null;
  accounts: number | null;
  buckets: number | null;
  files: number | null;
}

export interface Project extends ProjectSummary {
  host: Host;
  services: ServiceReport;
  metricsAvailable?: boolean;
  /** Studio is available through the installed console on this domain. */
  studioInApp?: boolean;
  events: ProjectEvent[];
  imports?: ProjectEvent[];
  importReview?: ImportReview;
  connection?: Connection;
}

export type ServiceStatus =
  "waiting" | "starting" | "healthy" | "unhealthy" | "stopped";

export interface Service {
  name: string;
  label: string;
  status: ServiceStatus;
}

export interface ServiceReport {
  available: boolean;
  built?: boolean;
  configured?: boolean;
  reason?: string;
  services: Service[];
}

export interface StudioAccess {
  url: string;
  username?: string;
  password?: string;
  /** The gateway path that signs the browser in and redirects to Studio. */
  entry: string | null;
  /** Through the domain: the project's address with a one-use ticket. */
  open?: string;
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    /** Set when signing in needs the code from an authenticator app. */
    public second = false,
  ) {
    super(message);
  }
}

/** True when the running Velte is older than this page and does not know the
    request yet. It answers 404 for a missing address and 405 when the address
    exists for reading only. A restart brings the two back in step. */
export const needsRestart = (caught: unknown) =>
  caught instanceof ApiError &&
  (caught.status === 404 || caught.status === 405);

export const SIGNED_OUT = "velte:signed-out";
/** Sent when Velte refuses a request until the authenticator app is set up. */
export const SETUP_NEEDED = "velte:setup-needed";

let csrf = "";
export function setCsrf(value: string) {
  csrf = value;
}

export async function api<T>(
  path: string,
  options: {
    post?: unknown;
    /** Replace what is stored with this. Sent as PUT. */
    put?: unknown;
    headers?: Record<string, string>;
    signal?: AbortSignal;
    /** How long to wait for an answer, in milliseconds, for the few requests
        that restart a project's services before they answer. */
    wait?: number;
  } = {},
): Promise<T> {
  const putting = "put" in options;
  const posting = putting || "post" in options;
  let response: Response;
  try {
    const timeout = AbortSignal.timeout(options.wait ?? 16000);
    response = await fetch("/api/" + path, {
      method: putting ? "PUT" : posting ? "POST" : "GET",
      credentials: "same-origin",
      cache: "no-store",
      signal: options.signal
        ? AbortSignal.any([options.signal, timeout])
        : timeout,
      headers: posting
        ? {
            "Content-Type": "application/json",
            "X-CSRF-Token": csrf,
            ...options.headers,
          }
        : {
            ...(csrf && path !== "session" ? { "X-CSRF-Token": csrf } : {}),
            ...options.headers,
          },
      body: posting
        ? JSON.stringify((putting ? options.put : options.post) ?? {})
        : undefined,
    });
  } catch {
    throw new ApiError(
      "Velte is taking too long to respond. Check your connection and try again.",
      0,
    );
  }
  if (response.status === 401 && path !== "login") {
    window.dispatchEvent(new Event(SIGNED_OUT));
    throw new ApiError("Your session ended. Sign in again.", 401);
  }
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    // A non-JSON body is treated as an unexplained failure below.
  }
  // A refusal may reflect an account change in another tab. Never replay a
  // mutation with the credentials of whoever is signed in now.
  if (
    response.status === 403 &&
    body &&
    typeof body === "object" &&
    (body as { setup?: unknown }).setup
  ) {
    window.dispatchEvent(new Event(SETUP_NEEDED));
  } else if (response.status === 403 && !posting) {
    window.dispatchEvent(new Event(SIGNED_OUT));
  }
  if (!response.ok) {
    const reason =
      body && typeof body === "object" && "error" in body
        ? String((body as { error: unknown }).error)
        : "";
    throw new ApiError(
      reason && !reason.startsWith("<")
        ? reason
        : "The request did not go through. Try again.",
      response.status,
      Boolean(
        body &&
        typeof body === "object" &&
        (body as { second?: unknown }).second,
      ),
    );
  }
  if (body === null || typeof body !== "object") {
    throw new ApiError(
      "Velte returned an incomplete response. Please try again.",
      0,
    );
  }
  return body as T;
}

export const projectPath = (ref: string) =>
  "/project?ref=" + encodeURIComponent(ref);
