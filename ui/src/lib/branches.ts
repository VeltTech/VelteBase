import type { ProjectState } from "@/lib/api";
import type { Job } from "@/lib/recovery";

/** Production ("main") or one of its branches: each is a project of its own. */
export interface Branch {
  ref: string;
  /** "main" for production, or the branch's own name. */
  name: string;
  /** The project's name, as the projects list shows it. */
  project: string;
  state: ProjectState;
  step: string;
  created: string;
  /** What the branch was given: the structure only, or the data too. */
  copy: "schema" | "data" | null;
  production: boolean;
}

export interface BranchReport {
  branch: string;
  copy: "schema" | "data";
  ok: boolean;
  target: { ref: string; name: string };
  copied?: {
    tables: number;
    rows: number;
    accounts: number;
    files: number;
    fileBytes: number;
    functions: string[];
  };
  checks: { name: string; ok: boolean; detail: string }[];
  differences: { component: string; what: string; detail: string }[];
  notCopied?: string[];
}

export interface BranchJob extends Job {
  branch: string | null;
  copy: "schema" | "data" | null;
  report: BranchReport | null;
}

export interface Branches {
  production: Branch;
  branches: Branch[];
  /** The project this page is open on. */
  current: string;
  jobs: BranchJob[];
  canCreate: boolean;
  canCopyData: boolean;
  notCopied: { schema: string[]; data: string[] };
}

export const COPY = {
  schema: {
    label: "Structure only",
    about:
      "Tables, views, functions, policies, grants, extensions and storage buckets. Every table starts empty.",
  },
  data: {
    label: "Structure and data",
    about:
      "All of the structure, and every row, account and stored file production has now.",
  },
} as const;

export const branchesPath = (ref: string) =>
  "/project?ref=" + encodeURIComponent(ref) + "&view=branches";

/** What a branch name may be: what the console accepts. */
export const BRANCH_NAME = /^[A-Za-z0-9][A-Za-z0-9._/-]{0,39}$/;
const RESERVED = ["main", "production", "prod", "master"];

export function nameProblem(name: string, taken: string[]): string | null {
  const wanted = name.trim();
  if (!wanted) return null;
  if (!BRANCH_NAME.test(wanted))
    return "Use 1 to 40 letters, digits, dots, dashes, underscores or slashes, starting with a letter or digit.";
  if (RESERVED.includes(wanted.toLowerCase()))
    return `"${wanted}" is production's own name.`;
  if (taken.some((t) => t.toLowerCase() === wanted.toLowerCase()))
    return `There is already a branch called "${wanted}".`;
  return null;
}
