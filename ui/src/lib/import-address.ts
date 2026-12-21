export type ImportAddress = {
  host: string;
  ref: string;
  region: string;
  fromProjectUrl: boolean;
  changedPort: boolean;
  removedPassword: boolean;
};

export const regionPattern = /^[a-z]{2}(?:-[a-z0-9]+)+-[0-9]+$/;

// Only these fields can enter React state or a PowerShell command. Never
// pass through a URL, database password, driver options or arbitrary host.
export function parseImportAddress(value: string): ImportAddress {
  let text = value.trim();
  if (text.length > 4096 || /[\r\n]/.test(text))
    throw new Error("Paste one project URL or PostgreSQL connection string.");
  // Applications often keep the address in a single quoted environment setting.
  text = text.replace(
    /^(?:[A-Z0-9_]+_)?(?:DATABASE|POSTGRES|SUPABASE)_URL\s*=\s*/i,
    "",
  );
  if (/^(['"]).*\1$/.test(text)) text = text.slice(1, -1);

  const project = text.match(
    /^https:\/\/([a-z0-9]{20})\.supabase\.co(?:\/rest\/v1)?\/?$/i,
  );
  if (project) {
    const ref = project[1].toLowerCase();
    return {
      ref,
      host: "db." + ref + ".supabase.co",
      region: "",
      fromProjectUrl: true,
      changedPort: false,
      removedPassword: false,
    };
  }
  if (!/^postgres(ql)?:\/\//i.test(text))
    throw new Error(
      "Use your project URL (https://…supabase.co) or the PostgreSQL URI from Connect → Session pooler. API keys and custom domains cannot identify the database.",
    );

  // Keep credential parsing separate from host validation. Handle encoded
  // characters, password placeholders and even a literal @ in the password.
  const parts = text.match(
    /^postgres(?:ql)?:\/\/(postgres(?:\.[a-z0-9]{20})?)(?::([^@]*|[^/?#]*))?@([a-z0-9.-]+)(?::([0-9]+))?\/postgres(?:\?([^#\s]*))?$/i,
  );
  if (!parts)
    throw new Error(
      "Copy the PostgreSQL URI for the postgres database from Connect → Session pooler. Leave the password placeholder in place.",
    );
  const [, user, password, hostname, port = "5432", options] = parts;
  if (port !== "5432" && port !== "6543")
    throw new Error("Choose Session pooler on port 5432 in Connect.");
  if (
    options &&
    [...new URLSearchParams(options).keys()].some((key) =>
      /^(host|hostaddr|port|user|password|dbname|service)$/i.test(key),
    )
  )
    throw new Error(
      "This URL overrides the connection details. Copy the original URI from Connect → Session pooler.",
    );
  const host = hostname.toLowerCase();
  const direct = host.match(/^db\.([a-z0-9]{20})\.supabase\.co$/);
  const pool = host.match(/^aws-\d+-(.+)\.pooler\.supabase\.com$/);
  const ref =
    direct && user === "postgres"
      ? direct[1]
      : pool && regionPattern.test(pool[1])
        ? user.match(/^postgres\.([a-z0-9]{20})$/)?.[1]
        : undefined;
  if (!ref)
    throw new Error(
      "Choose Supabase’s shared session pooler or direct connection. Check that the hostname and user belong to the same project.",
    );
  return {
    ref,
    host,
    region: pool?.[1] ?? "",
    fromProjectUrl: false,
    changedPort: port === "6543",
    removedPassword:
      Boolean(password) &&
      !/^(?:\[|%5B)YOUR[-_ ](?:(?:DB|DATABASE)[-_ ])?PASSWORD(?:\]|%5D)$/i.test(
        password,
      ),
  };
}

// Reconstruct from validated fields so even clipboard paste cannot put a
// password into the field or the browser's form history.
export function safeAddress(source: ImportAddress) {
  if (source.fromProjectUrl) return "https://" + source.ref + ".supabase.co";
  const user = source.region ? "postgres." + source.ref : "postgres";
  return "postgresql://" + user + "@" + source.host + ":5432/postgres";
}
