"""Hands a project's connection details to an application on this computer.

A person reads them on the Connect screen. This is the same thing for a
terminal or an AI session working in the application's folder: it lists the
projects, shows one project's addresses, and writes the values an application
needs straight into its settings file, so no password or key has to be read
out or pasted on the way."""

from pathlib import Path
import re
from urllib.parse import quote

from sqlalchemy import select

from .runtime import directory, ports, settings
from .store import projects


class ConnectingIssue(ValueError):
    """Something in the request that the person can put right."""


# What can be written into a settings file, and what each one is for.
KINDS = {
    "api-url": "Address of the data API, sign-in, files, realtime and functions",
    "publishable-key": "Key for browsers and apps; row security decides what it may read",
    "secret-key": "Key for servers only; it passes row security",
    "anon-key": "Older form of the publishable key, for libraries that want a JWT",
    "service-role-key": "Older form of the secret key, for libraries that want a JWT",
    "jwt-secret": "Signs and checks the project's sign-in tokens",
    "database-url": "Postgres address on the session port, for a server that keeps connections open",
    "transaction-url": "Postgres address on the transaction port, for many short-lived clients",
    "database-host": "Host of both database ports",
    "database-port": "The session port",
    "transaction-port": "The transaction port",
    "database-user": "User name; its ending tells the pooler which project is meant",
    "database-password": "Password of that user",
    "database-name": "Always postgres",
    "s3-endpoint": "Storage through the S3 protocol, for S3 libraries and tools",
    "s3-region": "The region an S3 client asks for",
    "s3-access-key-id": "Names the project's S3 key",
    "s3-secret-access-key": "The S3 key itself; it reaches every bucket and passes row security",
}
PLAIN = re.compile(r"[A-Za-z0-9_./:@%+=,~?&-]*")
ADDRESSES = ("database-url", "transaction-url")
SHARED = re.compile(r"example|sample|template|\.dist$", re.I)


def found(store, word):
    """The project meant by a reference, a name, or part of a name."""
    with store.db.connect() as con:
        rows = [dict(p) for p in con.execute(select(projects).order_by(projects.c.id)).mappings()]
    word = word.strip().lower()
    for fits in (
        lambda p: p["ref"] == word,
        lambda p: p["name"].lower() == word,
        lambda p: word in p["name"].lower(),
    ):
        matches = [p for p in rows if fits(p)]
        if len(matches) == 1:
            return matches[0]
        if matches:
            raise ConnectingIssue(
                "More than one project fits that: "
                + ", ".join(p["name"] + " (" + p["ref"] + ")" for p in matches)
                + ". Use the reference."
            )
    raise ConnectingIssue(
        "No project fits that. There "
        + ("are: " + ", ".join(p["name"] for p in rows) + "." if rows else "are no projects yet.")
    )


def values(root, project, host="127.0.0.1"):
    """Every value of KINDS for one project."""
    try:
        cfg = settings(directory(root, project))
    except (OSError, ValueError) as exc:
        raise ConnectingIssue("This project's settings could not be read.") from exc
    api, session, transaction = ports(project["id"])
    user = "postgres." + (cfg.get("POOLER_TENANT_ID") or project["ref"])
    password = cfg.get("POSTGRES_PASSWORD", "")

    def address(port):
        return "postgresql://" + user + ":" + quote(password, safe="") + "@" + host + ":" + str(port) + "/postgres"

    api_url = "http://" + host + ":" + str(api)
    return {
        "api-url": api_url,
        "publishable-key": cfg.get("SUPABASE_PUBLISHABLE_KEY", ""),
        "secret-key": cfg.get("SUPABASE_SECRET_KEY", ""),
        "anon-key": cfg.get("ANON_KEY", ""),
        "service-role-key": cfg.get("SERVICE_ROLE_KEY", ""),
        "jwt-secret": cfg.get("JWT_SECRET", ""),
        "database-url": address(session),
        "transaction-url": address(transaction),
        "database-host": host,
        "database-port": str(session),
        "transaction-port": str(transaction),
        "database-user": user,
        "database-password": password,
        "database-name": "postgres",
        "s3-endpoint": api_url + "/storage/v1/s3",
        "s3-region": cfg.get("REGION") or "local",
        "s3-access-key-id": cfg.get("S3_PROTOCOL_ACCESS_KEY_ID", ""),
        "s3-secret-access-key": cfg.get("S3_PROTOCOL_ACCESS_KEY_SECRET", ""),
        "pool-size": cfg.get("POOLER_DEFAULT_POOL_SIZE", "20"),
        "client-limit": cfg.get("POOLER_MAX_CLIENT_CONN", "100"),
    }


def listing(store):
    with store.db.connect() as con:
        rows = [dict(p) for p in con.execute(select(projects).order_by(projects.c.id)).mappings()]
    if not rows:
        return ["There are no projects yet. Create one in the console."]
    lines = []
    for p in rows:
        api, session, transaction = ports(p["id"])
        lines.append(
            f'{p["name"]}  |  ref {p["ref"]}  |  {p["state"]}  |  API http://127.0.0.1:{api}'
            f"  |  database ports {session} (session) and {transaction} (transaction)"
        )
    lines += ["", 'For one project:  python manage.py connection "<name or ref>"']
    return lines


def summary(project, got):
    running = project["state"] == "ready"
    return [
        f'{project["name"]}  (ref {project["ref"]})  -  '
        + ("ready" if running else project["state"] + ": not running, so nothing answers at these addresses"),
        "",
        "API address          " + got["api-url"],
        "                     data API /rest/v1, sign-in /auth/v1, files /storage/v1,",
        "                     realtime /realtime/v1, functions /functions/v1",
        f'Database, session    {got["database-host"]}:{got["database-port"]}'
        f'   at most {got["pool-size"]} connections at once',
        f'Database, transaction {got["database-host"]}:{got["transaction-port"]}'
        f'  at most {got["client-limit"]} clients at once, no prepared statements',
        "Database user        " + got["database-user"] + "   database: postgres",
        "Storage over S3      " + got["s3-endpoint"] + "   region: " + got["s3-region"],
        "Encryption           none on these local ports: do not ask for sslmode=require",
        "From a container     add --container; it uses host.docker.internal for 127.0.0.1",
        "",
        "What can be written into an application's settings file. Passwords and",
        "keys go into the file and are never printed:",
        *("  " + kind.ljust(max(map(len, KINDS)) + 2) + about for kind, about in KINDS.items()),
        "",
        "Write them with, for example:",
        f'  python manage.py connection {project["ref"]} --env <path to the .env file>'
        " --set DATABASE_URL=database-url --set VELTE_URL=api-url --set VELTE_KEY=publishable-key",
        "Options a driver wants go on a database address after a question mark:",
        "  --set DATABASE_URL=transaction-url?pgbouncer=true",
        "",
        "To check the API address and a key: GET <api-url>/auth/v1/settings with the header",
        "apikey: <key> answers 200. <api-url>/rest/v1/ itself answers 403 to the publishable key.",
    ]


def write(path, wanted):
    """Set each name in the settings file, keeping every other line as it is."""
    try:
        old = path.read_text(encoding="utf8") if path.exists() else ""
    except (OSError, ValueError) as exc:
        raise ConnectingIssue("That settings file could not be read.") from exc
    ending = "\r\n" if "\r\n" in old else "\n"
    lines = old.splitlines()
    for name, _, value in wanted:
        if not PLAIN.fullmatch(value):
            value = '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
        line = name + "=" + value
        at = [i for i, existing in enumerate(lines) if re.match(r"\s*(export\s+)?" + name + r"\s*=", existing)]
        if at:
            lines[at[0]] = line
            for extra in reversed(at[1:]):
                del lines[extra]
        else:
            lines.append(line)
    try:
        with open(path, "w", encoding="utf8", newline="") as file:
            file.write(ending.join(lines) + ending)
    except OSError as exc:
        raise ConnectingIssue("That settings file could not be written.") from exc


def run(store, word, env=None, pairs=None, container=False):
    """The `connection` command: list, show one project, or write its values."""
    if not word:
        if env or pairs:
            raise ConnectingIssue("Name the project to take the values from.")
        print("\n".join(listing(store)))
        return
    project = found(store, word)
    got = values(store.root, project, "host.docker.internal" if container else "127.0.0.1")
    if not env and not pairs:
        print("\n".join(summary(project, got)))
        return
    if not env:
        raise ConnectingIssue("Say which file to write with --env.")
    if not pairs:
        raise ConnectingIssue("Say what to write with --set NAME=kind, for example --set DATABASE_URL=database-url.")
    wanted = []
    for pair in pairs:
        name, equals, kind = pair.partition("=")
        if not equals or not re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
            raise ConnectingIssue(
                f"{pair} is not NAME=kind. The name is in capitals, for example DATABASE_URL=database-url."
            )
        # Options a driver wants on the address, such as ?pgbouncer=true.
        kind, asked, options = kind.partition("?")
        if kind not in KINDS:
            raise ConnectingIssue(f"{kind} is not one of: " + ", ".join(KINDS) + ".")
        if not got[kind]:
            raise ConnectingIssue(f"This project has no {kind}.")
        if asked and (kind not in ADDRESSES or not re.fullmatch(r"[A-Za-z0-9_.-]+=[A-Za-z0-9_.-]*(&[A-Za-z0-9_.-]+=[A-Za-z0-9_.-]*)*", options)):
            raise ConnectingIssue(
                f"{pair}: options go after database-url or transaction-url only, as in transaction-url?pgbouncer=true."
            )
        wanted.append((name, kind + asked + options, got[kind] + asked + options))
    path = Path(env).expanduser()
    if SHARED.search(path.name):
        raise ConnectingIssue(
            f"{path.name} looks like an example file that gets shared. Write to the real settings file, such as .env."
        )
    if not path.parent.is_dir():
        raise ConnectingIssue(f"The folder {path.parent} does not exist.")
    write(path, wanted)
    print(f'Wrote {len(wanted)} values from {project["name"]} into {path}:')
    for name, kind, _ in wanted:
        print("  " + name + "  <-  " + kind)
    if project["state"] != "ready":
        print("This project is not running. Resume it in the console before the application starts.")
    print("Keep that file out of version control.")
