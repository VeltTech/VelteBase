/** Where each database tool lives inside a project's Studio. */
export const STUDIO = {
  tables: "/project/default/editor",
  sql: "/project/default/sql/new",
  database: "/project/default/database/tables",
  policies: "/project/default/database/policies",
  auth: "/project/default/auth/users",
  storage: "/project/default/storage/files",
  functions: "/project/default/functions",
  realtime: "/project/default/realtime/inspector",
  api: "/project/default/integrations/data_api/overview",
  advisors: "/project/default/advisors/security",
  observability: "/project/default/observability/query-performance",
  integrations: "/project/default/integrations",
} as const;
