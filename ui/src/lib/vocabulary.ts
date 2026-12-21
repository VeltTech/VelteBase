import type { LiveState, ProjectState, Role, ServiceStatus } from "@/lib/api";

// One vocabulary for the whole console. Every screen and the Guide read from
// here, so a word always means the same thing wherever it appears.

export type Tone = "ok" | "busy" | "bad" | "hold" | "idle";

export const STATES: Record<
  ProjectState,
  { label: string; plural: string; tone: Tone; meaning: string }
> = {
  queued: {
    label: "Queued",
    plural: "queued",
    tone: "busy",
    meaning:
      "The request is saved and waiting for the worker. Nothing is running yet.",
  },
  provisioning: {
    label: "Setting up",
    plural: "setting up",
    tone: "busy",
    meaning:
      "Velte is building or starting the project. Its page shows the current step and each service coming up.",
  },
  ready: {
    label: "Ready",
    plural: "ready",
    tone: "ok",
    meaning:
      "Every service check passed. Applications can connect and the sample app opens.",
  },
  failed: {
    label: "Failed",
    plural: "failed",
    tone: "bad",
    meaning:
      "A step did not pass. The project page shows the reason, what to try, and a retry button.",
  },
  pausing: {
    label: "Pausing",
    plural: "pausing",
    tone: "hold",
    meaning: "Velte is stopping the project's services.",
  },
  paused: {
    label: "Paused",
    plural: "paused",
    tone: "hold",
    meaning:
      "The services are stopped to free memory. Data, keys and settings are kept, and Resume brings it back.",
  },
  deleting: {
    label: "Deleting",
    plural: "deleting",
    tone: "bad",
    meaning:
      "Velte is removing the project's services, data and files. It leaves the list when that is done.",
  },
};

export const LIVE: Record<
  LiveState,
  { label: string; plural: string; tone: Tone }
> = {
  ...STATES,
  unknown: { label: "Unverified", plural: "unverified", tone: "hold" },
  degraded: { label: "Degraded", plural: "degraded", tone: "bad" },
  stopped: { label: "Stopped", plural: "stopped", tone: "hold" },
};

export const BUILDING: ProjectState[] = [
  "queued",
  "provisioning",
  "pausing",
  "deleting",
];

/** A recorded message as people read it. Older records name the upstream
    project the template comes from, which says nothing a reader needs. */
export const plain = (text: string) => text.replace(/\bSupabase /g, "");

// `match` is the exact progress message the worker records for each step.
export const STAGES = [
  {
    match: "Checking the local Docker engine",
    name: "Check the Docker engine",
    about: "Check that Docker Desktop is running and Velte can reach it.",
    optional: false,
  },
  {
    match: "Fetching the pinned Supabase project template",
    name: "Fetch the project template",
    about: "Download the template if this computer doesn’t have it yet.",
    optional: true,
  },
  {
    match: "Configuring the isolated Supabase project",
    name: "Configure the project",
    about:
      "Generate this project’s keys and passwords, assign ports and prepare storage.",
    optional: false,
  },
  {
    match: "Starting project containers",
    name: "Start the services",
    about:
      "Wait for each service to report healthy. First-time downloads can take several minutes.",
    optional: false,
  },
  {
    match: "Applying database and storage policies",
    name: "Apply the access rules",
    about:
      "Create the sample tables and set access rules for each user’s rows and files.",
    optional: false,
  },
  {
    match: "Verifying authentication, SQL, storage, realtime and functions",
    name: "Run the service checks",
    about:
      "Test sign-in, database permissions, files, Realtime and an Edge Function before marking the project ready.",
    optional: false,
  },
] as const;

export const REQUESTS = [
  "Project requested",
  "Retry requested",
  "Start requested",
];
export const PASSED = "All project service checks passed";
export const PAIR_OK = "Two-project SDK isolation verified";
export const PAIR_FAILED = /isolation check failed/i;
export const PAIR_STAGE = {
  name: "Check isolation between the two pilot projects",
  about:
    "Runs both pilot projects side by side and confirms that neither one accepts the other's keys, users or files.",
};

export const ROLES: Record<Role, { label: string; can: string }> = {
  owner: {
    label: "Owner",
    can: "Sees every project in the workspace. Creates, pauses and retries projects, reads connection details, opens the sample app and opens the database tools.",
  },
  developer: {
    label: "Developer",
    can: "Creates projects, and works with the ones they created or were granted. Reads connection details, opens the sample app, and can pause or resume. The database tools stay with owners.",
  },
  viewer: {
    label: "Viewer",
    can: "Sees the status, services and activity of projects they were granted. Cannot create or change projects, and cannot read connection details.",
  },
};

export const SERVICE_WORDS: Record<
  ServiceStatus,
  { label: string; tone: Tone }
> = {
  healthy: { label: "Healthy", tone: "ok" },
  starting: { label: "Starting", tone: "busy" },
  waiting: { label: "Waiting", tone: "idle" },
  unhealthy: { label: "Unhealthy", tone: "bad" },
  stopped: { label: "Stopped", tone: "hold" },
};

// What each service is for, in one line.
export const SERVICE_ABOUT: Record<string, string> = {
  db: "PostgreSQL, where your tables and rows live.",
  auth: "Sign-up, sign-in and user sessions.",
  rest: "Reads and writes tables over HTTP.",
  realtime: "Pushes database changes to connected apps.",
  storage: "Stores files and enforces who may read them.",
  functions: "Runs your server-side functions.",
  kong: "The single address in front of every service.",
  "api-gw": "The single address in front of every service.",
  supavisor: "Shares database connections between tools.",
  studio: "The dashboard for this project's tables, users and files.",
  meta: "Lets Studio inspect tables and columns.",
  imgproxy: "Resizes images stored in Storage.",
};
