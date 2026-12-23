"""Operator-run transfers from a trusted hosted project into a fresh Velte project.

Only schema definitions pass through pg_dump. Data travels directly between
Postgres connections, never through the web server or a saved SQL file.
"""

from dataclasses import dataclass, field
from getpass import getpass
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from filelock import FileLock, Timeout
import psycopg
from psycopg import sql
from sqlalchemy import select

from .filecopy import Refused, Service, copy_bucket
from .runtime import directory, ports, project_settings, storage_host, url
from .store import events, projects


class ImportIssue(ValueError):
    """Safe for the terminal. Never display connection details or SQL errors."""


class Terminal:
    """Whoever runs an import answers its questions. This one sits at the
    keyboard of the computer running Velte. The console has its own, in
    importing.py, for an import started from the Import data page."""

    certificate_hint = "add --ca 'PATH' to the command."
    PROMPTS = {
        "database": "Cloud database password (hidden): ",
        "s3 id": "Cloud S3 access key ID (hidden): ",
        "s3 secret": "Cloud S3 secret access key (hidden): ",
    }

    def ready(self):
        if not sys.stdin.isatty():
            raise ImportIssue(
                "Run the import in an interactive terminal on the Velte computer."
            )

    def say(self, *words):
        print(*words, flush=True)

    def secret(self, name):
        return getpass(self.PROMPTS[name])

    def certificate(self):
        print(
            "Download the database CA certificate from the source project's Database Settings."
        )
        return (
            input("Path to that certificate on this computer (Enter to cancel): ")
            .strip()
            .strip('"')
        )

    def review(self, project, ref, plan):
        show_plan(project, ref, plan)

    def confirm(self, ref, what):
        prompt = (
            f"\nType the destination reference {ref} to copy, or press Enter to cancel: "
            if what == "database"
            else f"Type {ref} to continue: "
        )
        return input(prompt).strip() == ref


# These namespaces belong to the platform. Restore their supported records
# into Velte's existing service schemas instead of replacing those schemas.
MANAGED = frozenset(
    """
    information_schema auth storage extensions realtime _realtime _analytics
    _supavisor supabase_functions supabase_migrations pgbouncer graphql
    graphql_public vault pgsodium pgsodium_masks pgtle pgmq cron dbdev
    net repack tiger tiger_data topology timescaledb_information etl
""".split()
)
SERVICE_TABLES = (
    ("auth", "users"),
    ("auth", "identities"),
    ("auth", "mfa_factors"),
    ("storage", "buckets"),
)
PROJECT = re.compile(r"[a-z0-9]{20}")
POOLER = re.compile(r"aws-[0-9]+-[a-z]{2}(?:-[a-z0-9]+)+-[0-9]+\.pooler\.supabase\.com")


def source_address(ref, host, ca=None):
    if not PROJECT.fullmatch(ref):
        raise ImportIssue("Copy the project reference from the cloud dashboard.")
    if POOLER.fullmatch(host):
        user = "postgres." + ref
    elif host == f"db.{ref}.supabase.co":
        user = "postgres"
    else:
        raise ImportIssue(
            "Use the session pooler or direct database host from Connect."
        )
    if ca and not Path(ca).is_file():
        raise ImportIssue("The specified database CA certificate was not found.")
    return dict(
        host=host,
        port=5432,
        user=user,
        dbname="postgres",
        sslmode="verify-full",
        sslrootcert=str(Path(ca).resolve()) if ca else "system",
        connect_timeout=12,
        prepare_threshold=None,
    )


def destination(project, config):
    tenant = config.get("POOLER_TENANT_ID") or project["ref"]
    if tenant != project["ref"]:
        raise ImportIssue("The destination connection does not match this project.")
    return dict(
        host="127.0.0.1",
        hostaddr="127.0.0.1",
        port=ports(project["id"])[1],
        user="postgres." + tenant,
        dbname="postgres",
        password=config["POSTGRES_PASSWORD"],
        connect_timeout=8,
        sslmode="disable",
        prepare_threshold=None,
    )


def cloud_connection(address, operator=None):
    """Retry once with the project's CA if libpq cannot validate the chain."""
    try:
        return psycopg.connect(**address)
    except psycopg.OperationalError as exc:
        if (
            address["sslrootcert"] != "system"
            or "certificate verify failed" not in str(exc).lower()
        ):
            raise
    filename = (operator or Terminal()).certificate()
    if not filename or not Path(filename).is_file():
        raise ImportIssue("No certificate selected. The connection was cancelled.")
    # pg_dump must authenticate the same host with the very same CA.
    address["sslrootcert"] = str(Path(filename).resolve())
    return psycopg.connect(**address)


def client(major):
    """Prefer the matching PostgreSQL installation on Windows."""
    candidates = []
    if os.environ.get("PG_BIN"):
        candidates.append(
            Path(os.environ["PG_BIN"])
            / ("pg_dump.exe" if os.name == "nt" else "pg_dump")
        )
    if os.name == "nt":
        root = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "PostgreSQL"
        candidates += [
            root / str(v) / "bin" / "pg_dump.exe" for v in range(max(16, major), 21)
        ]
    path = shutil.which("pg_dump")
    if path:
        candidates.append(Path(path))
    for executable in candidates:
        if not executable.is_file():
            continue
        info = subprocess.run(
            [str(executable), "--version"], capture_output=True, timeout=8
        )
        version = re.search(rb"PostgreSQL\)\s+(\d+)", info.stdout)
        if version and int(version[1]) >= max(16, major):
            return str(executable)
    raise ImportIssue(
        f"Install the PostgreSQL {max(16, major)} or newer command line tools, or set PG_BIN to their bin folder."
    )


PLATFORM_DEFAULTS = re.compile(
    r"(?m)^--\n-- Name: DEFAULT PRIVILEGES FOR [A-Z]+; Type: DEFAULT ACL;"
    r" Schema: [^\n]*; Owner: supabase_admin\n--\n\n"
    r'(?:ALTER DEFAULT PRIVILEGES FOR ROLE "supabase_admin" [^\n]*;\n)+'
)


def own_definitions(ddl):
    """Leave out what belongs to the platform, not to the application.

    Every hosted project sets default privileges for its supabase_admin role.
    A project's own postgres role may not change those, and a new Velte
    project already has them. Only whole entries under pg_dump's own heading
    are removed, so the same words inside a function stay part of it."""
    return PLATFORM_DEFAULTS.sub("", ddl)


# Errors whose first line names a role, schema or object and never a row.
NAMED = frozenset({"42501", "42704", "42P01", "42703", "42883", "42710", "42P07", "3F000", "0A000"})


def refusal(exc):
    """What the database said, for the errors that only ever name an object."""
    if getattr(exc, "sqlstate", None) not in NAMED:
        return ""
    said = getattr(getattr(exc, "diag", None), "message_primary", None)
    if not said:
        return ""
    said = "".join(c if c.isprintable() else " " for c in said)[:200]
    return ' The database said: "' + said + '".'


def schema_dump(address, snapshot, schemas, section, binary):
    # Only explicitly selected application schemas. No shell, psql interpreter,
    # password in arguments, or role/database changes from a cluster dump.
    args = [
        binary,
        "--no-password",
        "--schema-only",
        "--section=" + section,
        "--quote-all-identifiers",
        "--no-publications",
        "--no-subscriptions",
        "--encoding=UTF8",
        "--snapshot=" + snapshot,
        "--lock-wait-timeout=12s",
    ]
    for name in schemas:
        args.append('--schema="' + name.replace('"', '""') + '"')
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PG")}
    for key in ("host", "port", "user", "password", "sslmode", "sslrootcert"):
        if key in address:
            env["PG" + key.upper()] = str(address[key])
    env["PGDATABASE"] = address["dbname"]
    env["PGCONNECT_TIMEOUT"] = "12"
    result = subprocess.run(args, env=env, capture_output=True, timeout=600)
    if result.returncode:
        raise ImportIssue(
            "Schema export failed. Check the source permissions, snapshot support and pg_dump version."
        )
    ddl = result.stdout.decode("utf8")
    # pg_dump on Windows writes in text mode: every newline it writes becomes
    # CR LF, a CR in a function body becoming CR CR LF. Undo just that, seen
    # in its first line. Elsewhere a CR LF is the source's own and is kept.
    first = ddl.find("\n")
    if first > 0 and ddl[first - 1] == "\r":
        ddl = ddl.replace("\r\n", "\n")
    # pg_dump adds a psql-only wrapper. Execute SQL through the database driver
    # so no local psql commands can run. Public already exists in a new project.
    # Match only dump headers, not a matching line inside a function body.
    ddl = re.sub(r"\A((?:--[^\n]*\n|\n)*)\\restrict [A-Za-z0-9]+\n", r"\1", ddl)
    ddl = re.sub(r"\n\\unrestrict [A-Za-z0-9]+\s*\Z", "\n", ddl)
    ddl = re.sub(
        r'(?m)^(-- Name: public; Type: SCHEMA;[^\n]*\n--\n\n)CREATE SCHEMA "public";$',
        r"\1",
        ddl,
        count=1,
    )
    ddl = re.sub(
        r"(?m)^(SET idle_in_transaction_session_timeout = 0;\n)SET transaction_timeout = 0;$",
        r"\1",
        ddl,
        count=1,
    )
    return own_definitions(ddl)


def namespaces(db):
    return tuple(
        name
        for (name,) in db.execute(
            "SELECT nspname FROM pg_catalog.pg_namespace ORDER BY nspname"
        )
        if name not in MANAGED
        and not name.startswith(("pg_", "timescaledb_", "_timescaledb_"))
    )


def relations(db, schemas, kinds):
    return db.execute(
        """
        SELECT n.nspname, c.relname FROM pg_catalog.pg_class c
        JOIN pg_catalog.pg_namespace n ON c.relnamespace = n.oid
        WHERE n.nspname = ANY(%s) AND c.relkind::text = ANY(%s)
        AND NOT EXISTS (SELECT FROM pg_catalog.pg_depend d WHERE
          d.classid='pg_class'::regclass AND d.objid=c.oid AND d.deptype='e')
        ORDER BY 1, 2
    """,
        (list(schemas), list(kinds)),
    ).fetchall()


def scalar(db, statement, args=None):
    """The first value of the first row, or None when there is no row (an
    extension that is not installed, say), never a crash."""
    row = db.execute(statement, args).fetchone()
    return row[0] if row else None


def quantity(count, noun):
    return f"{count:,} {noun}" + ("" if count == 1 else "s")


def check_destination(db):
    # A normal Velte project contains one synthetic table and a private bucket.
    # Refuse any populated pilot, extra user objects, users, buckets or uploads.
    schemas = namespaces(db)
    existing = set(relations(db, schemas, "rpmfvS"))
    demo = ("public", "pilot_jobs")
    if (
        existing - {demo}
        or set(schemas) - {"public"}
        or (
            demo in existing
            and scalar(db, "SELECT EXISTS(SELECT FROM public.pilot_jobs)")
        )
        or scalar(
            db,
            """SELECT EXISTS(SELECT FROM auth.users)
            OR EXISTS(SELECT FROM auth.identities)
            OR EXISTS(SELECT FROM storage.objects)
            OR EXISTS(SELECT FROM storage.buckets WHERE id <> 'pilot-files')
            OR EXISTS(SELECT FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
                WHERE n.nspname='public' AND t.typtype IN ('d','e','r','m')
                AND NOT EXISTS(SELECT FROM pg_depend d WHERE d.classid='pg_type'::regclass
                AND d.objid=t.oid AND d.deptype='e'))
            OR EXISTS(SELECT FROM pg_proc p JOIN pg_namespace n ON p.pronamespace=n.oid
                WHERE n.nspname='public' AND NOT EXISTS(SELECT FROM pg_depend d
                WHERE d.classid='pg_proc'::regclass AND d.objid=p.oid AND d.deptype='e'))""",
        )
    ):
        raise ImportIssue(
            "This Velte project is already in use. Create a fresh project and open Import data there."
        )


def extensions(db):
    """The extensions that are turned on, each with the schema it lives in."""
    return dict(
        db.execute(
            "SELECT e.extname, n.nspname FROM pg_catalog.pg_extension e "
            "JOIN pg_catalog.pg_namespace n ON n.oid = e.extnamespace"
        )
    )


# The cloud turns these on for its own services. pg_dump leaves them out, and
# a real dependency on one that is absent still fails the transaction.
CLOUD_ONLY = frozenset(
    """
    supabase_vault pg_stat_statements pg_cron pg_graphql pg_net pgsodium
    pg_tle pgjwt wrappers hypopg index_advisor pg_repack
""".split()
)


def extension_plan(wanted, installed, available, places):
    """Which of the source's extensions the copy turns on in the destination
    first, each in the schema the source keeps it in, and which it cannot:
    ones this Postgres does not have, or kept in a schema not made yet."""
    enable, blocked = [], []
    for name, schema in sorted(wanted.items()):
        if name in installed or name in CLOUD_ONLY:
            continue
        if name in available and schema in places:
            enable.append((name, schema))
        else:
            blocked.append(name)
    return enable, blocked


def columns(db, table):
    return [
        name
        for (name,) in db.execute(
            """
        SELECT a.attname FROM pg_catalog.pg_attribute a
        JOIN pg_catalog.pg_class c ON a.attrelid=c.oid
        JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname=%s AND c.relname=%s AND a.attnum>0
          AND NOT a.attisdropped AND a.attgenerated=''
        ORDER BY a.attnum
    """,
            table,
        )
    ]


# Settings a newer cloud Storage keeps for a bucket, in the words people use.
BUCKET_SETTINGS = {
    "versioning_status": "file versioning",
    "lifecycle_configuration": "lifecycle rules",
    "lifecycle_configuration_generation": "lifecycle rules",
}


def unknown_columns(src, dst, table):
    """What the cloud keeps for a service table that this Velte's version of
    the service has no column for, as (column, rows that use it). A row uses a
    column when it holds something other than nothing or the column's own
    default: a setting nobody changed has nothing to bring across."""
    have = set(columns(dst, table))
    identifier = sql.Identifier(*table)
    found = []
    for col in columns(src, table):
        if col in have:
            continue
        name = sql.Identifier(col)
        default = src.execute(
            """
            SELECT pg_get_expr(d.adbin, d.adrelid) FROM pg_catalog.pg_attribute a
            JOIN pg_catalog.pg_attrdef d ON d.adrelid=a.attrelid AND d.adnum=a.attnum
            WHERE a.attrelid=%s::regclass AND a.attname=%s
        """,
            (identifier.as_string(src), col),
        ).fetchone()
        used = sql.SQL("SELECT count(*) FROM ONLY {} WHERE {} IS NOT NULL").format(
            identifier, name
        )
        rows = None
        if default and default[0]:
            # The default is the source's own expression, read from its
            # catalogue and run in its read-only transaction.
            changed = used + sql.SQL(" AND {} IS DISTINCT FROM (").format(name)
            try:
                with src.transaction():
                    rows = scalar(src, changed + sql.SQL(default[0]) + sql.SQL(")"))
            except psycopg.Error:
                # A default that cannot be compared: count every value instead.
                rows = None
        if rows is None:
            rows = scalar(src, used)
        found.append((col, rows))
    return found


def unknown_issue(table, col, rows):
    return ImportIssue(
        f"The cloud project keeps {'.'.join(table)} data that this Velte's "
        f"{'sign-in' if table[0] == 'auth' else 'Storage'} service has no place for: "
        f"the column {ascii(col)}, used by {quantity(rows, 'row')}. "
        "Nothing was copied. Velte needs a newer version of that service to import it."
    )


def left_out_notes(left_out):
    """One plain sentence for each bucket setting that cannot come across."""
    counted = {}
    for col, rows in left_out:
        what = BUCKET_SETTINGS.get(col) or "the cloud Storage setting " + ascii(col)
        counted[what] = max(rows, counted.get(what, 0))
    return [
        f"{quantity(rows, 'bucket')} {'uses' if rows == 1 else 'use'} {what} in the cloud. "
        f"Velte's Storage does not offer that yet, so {'the bucket is' if rows == 1 else 'they are'} "
        "copied without it."
        for what, rows in counted.items()
    ]


@dataclass
class Plan:
    schemas: tuple
    tables: list
    sequences: list
    users: int
    buckets: int
    files: int
    snapshot: str
    major: int
    # Extensions to turn on before the tables are made, as (name, schema).
    enable: list = field(default_factory=list)
    # Buckets of kinds this import does not copy, counted by kind.
    elsewhere: dict = field(default_factory=dict)
    # Bucket settings in use that this Velte's Storage has no column for, as
    # (column, buckets using it). The buckets are copied without them.
    left_out: list = field(default_factory=list)


def inspect_source(src, dst, say=print):
    src.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    src.execute("SET LOCAL row_security = off")
    src.execute("SET LOCAL search_path = pg_catalog")
    snapshot = scalar(src, "SELECT pg_export_snapshot()")
    major = src.info.server_version // 10000
    if major > dst.info.server_version // 10000:
        raise ImportIssue(
            "This database is newer than Velte's Postgres. Upgrade the new project before importing."
        )
    check_destination(dst)
    schemas = namespaces(src)
    if not schemas:
        raise ImportIssue("No application schemas found. Check the source project.")
    tables = relations(src, schemas, "r")
    if ("public", "pilot_jobs") in tables or scalar(
        src, "SELECT EXISTS(SELECT FROM storage.buckets WHERE id='pilot-files')"
    ):
        raise ImportIssue(
            "The source uses a reserved Velte sample name (pilot_jobs or pilot-files). Resolve that conflict first."
        )
    if relations(src, schemas, "f") or scalar(
        src, "SELECT EXISTS(SELECT FROM pg_largeobject_metadata)"
    ):
        raise ImportIssue(
            "Foreign tables or PostgreSQL large objects need a separate export plan. No changes made."
        )
    wanted, installed = extensions(src), extensions(dst)
    enable, blocked = extension_plan(
        wanted,
        set(installed),
        {name for (name,) in dst.execute("SELECT name FROM pg_available_extensions")},
        {name for (name,) in dst.execute("SELECT nspname FROM pg_namespace")},
    )
    if blocked:
        raise ImportIssue(
            "The source uses extensions this project cannot turn on by itself: "
            + ", ".join(ascii(n) for n in blocked)
            + ". Enable them under Database, Extensions in the new project, then check again."
        )
    # pg_cron is turned on later, with the jobs it runs.
    absent = sorted(set(wanted) - set(installed) - {name for name, _ in enable} - {"pg_cron"})
    if absent:
        say("Cloud extensions absent locally: " + ", ".join(ascii(n) for n in absent))
    # The cloud's services are often newer than the ones a project runs here.
    # A column nobody uses is left behind without a word. A bucket setting in
    # use is left behind and said so. Sign-in data in use stops the import
    # here, before anything is written.
    left_out = []
    for table in SERVICE_TABLES:
        for col, rows in unknown_columns(src, dst, table):
            if rows and table[0] == "auth":
                raise unknown_issue(table, col, rows)
            if rows:
                left_out.append((col, rows))
    for note in left_out_notes(left_out):
        say(note)
    return Plan(
        schemas,
        tables,
        relations(src, schemas, "S"),
        scalar(src, "SELECT count(*) FROM auth.users"),
        scalar(src, "SELECT count(*) FROM storage.buckets"),
        scalar(src, "SELECT count(*) FROM storage.objects"),
        snapshot,
        major,
        enable,
        other_buckets(src),
        left_out,
    )


def copy_table(src, dst, table):
    """Stream COPY in text format so integers, nulls, binary columns and CSV-like strings round trip."""
    identifier = sql.Identifier(*table)
    names = columns(src, table)
    if not names:
        raise ImportIssue(
            f"Cannot copy a table without ordinary columns: {ascii(table)}."
        )
    # The service here may be older than the cloud's and lack some of its
    # columns. The check already said which bucket settings are left behind.
    available = set(columns(dst, table))
    if set(names) - available:
        if table not in SERVICE_TABLES:
            raise ImportIssue(
                f"The table {'.'.join(table)} was not made with every column of the "
                "original. Nothing was copied."
            )
        for col, rows in unknown_columns(src, dst, table):
            if rows and table != ("storage", "buckets"):
                raise unknown_issue(table, col, rows)
    fields = sql.SQL(", ").join(
        sql.Identifier(name) for name in names if name in available
    )
    read = sql.SQL("COPY (SELECT {} FROM ONLY {}) TO STDOUT").format(fields, identifier)
    write = sql.SQL("COPY {} ({}) FROM STDIN").format(identifier, fields)
    with src.cursor() as outgoing, dst.cursor() as incoming:
        with outgoing.copy(read) as rows, incoming.copy(write) as writer:
            for block in rows:
                writer.write(block)
        if outgoing.rowcount < 0 or outgoing.rowcount != incoming.rowcount:
            raise ImportIssue(f"Row count failed for {ascii(table)}.")
        return outgoing.rowcount


def service_rules(src, dst, plan):
    """Include app triggers on new signups and the app's Storage and Realtime policies."""
    for (ddl,) in src.execute(
        """
        SELECT pg_get_triggerdef(t.oid) FROM pg_trigger t
        JOIN pg_proc p ON t.tgfoid=p.oid JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE NOT t.tgisinternal AND t.tgrelid IN
            ('auth.users'::regclass,'auth.identities'::regclass,
             'storage.objects'::regclass,'storage.buckets'::regclass)
          AND n.nspname=ANY(%s)
    """,
        (list(plan.schemas),),
    ):
        dst.execute(ddl)
    # Storage's file rules and Realtime's private-channel rules are the app's
    # own, kept in tables the platform owns, so pg_dump leaves them out.
    for name, schema, table, mode, roles, command, using, check in src.execute("""
        SELECT policyname, schemaname, tablename, permissive, roles::text[], cmd, qual, with_check
        FROM pg_policies WHERE (schemaname='storage' AND tablename IN ('objects','buckets'))
           OR (schemaname='realtime' AND tablename='messages')
    """):
        who = sql.SQL(", ").join(
            sql.SQL("PUBLIC") if role == "public" else sql.Identifier(role)
            for role in roles
        )
        rule = sql.SQL("CREATE POLICY {} ON {} AS {} FOR {} TO {}").format(
            sql.Identifier(name),
            sql.Identifier(schema, table),
            sql.SQL(mode),
            sql.SQL(command),
            who,
        )
        if using:
            rule += sql.SQL(" USING ({})").format(sql.SQL(using))
        if check:
            rule += sql.SQL(" WITH CHECK ({})").format(sql.SQL(check))
        dst.execute(rule)
    # Do not accidentally broaden publication filters on the target.
    for schema, table, predicate, filtered in src.execute("""
        SELECT schemaname, tablename, rowfilter,
          cardinality(attnames) <> (SELECT count(*) FROM pg_attribute
            WHERE attrelid=format('%I.%I', schemaname, tablename)::regclass
              AND attnum>0 AND NOT attisdropped AND attgenerated='')
        FROM pg_publication_tables WHERE pubname='supabase_realtime'
    """):
        if schema not in plan.schemas:
            continue
        if predicate or filtered:
            raise ImportIssue(
                "Filtered Realtime publications need a separate migration plan."
            )
        dst.execute(
            sql.SQL("ALTER PUBLICATION supabase_realtime ADD TABLE {}").format(
                sql.Identifier(schema, table)
            )
        )


def api_grants(db, schemas):
    """Inspect actual object grants, including implicit public function access."""
    return set(
        db.execute(
            """
        WITH objects AS (
            SELECT CASE WHEN c.relkind='S' THEN 'SEQUENCE' ELSE 'TABLE' END AS kind,
                c.oid::regclass::text AS object_name, c.relacl AS acl
            FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
            WHERE n.nspname=ANY(%s) AND c.relkind IN ('r','p','v','m','S')
              AND (n.nspname,c.relname) <> ('public','pilot_jobs')
              AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid='pg_class'::regclass
                AND d.objid=c.oid AND d.deptype='e')
            UNION ALL
            SELECT 'ROUTINE', p.oid::regprocedure::text,
                coalesce(p.proacl, acldefault('f', p.proowner))
            FROM pg_proc p JOIN pg_namespace n ON p.pronamespace=n.oid
            WHERE n.nspname=ANY(%s) AND NOT EXISTS (SELECT FROM pg_depend d
                WHERE d.classid='pg_proc'::regclass AND d.objid=p.oid AND d.deptype='e')
        )
        SELECT kind, object_name, coalesce(r.rolname, 'PUBLIC'), a.privilege_type, a.is_grantable
        FROM objects CROSS JOIN LATERAL aclexplode(acl) a LEFT JOIN pg_roles r ON r.oid=a.grantee
        WHERE a.grantee=0 OR r.rolname IN ('anon','authenticated','service_role')
    """,
            (list(schemas), list(schemas)),
        )
    )


def column_grants(db, schemas):
    """What the API roles may do with single columns of a table, for example
    update a profile's name but nothing else on that row."""
    return set(
        db.execute(
            """
        SELECT c.oid::regclass::text, a.attname, coalesce(r.rolname, 'PUBLIC'),
               g.privilege_type, g.is_grantable
        FROM pg_attribute a
        JOIN pg_class c ON c.oid=a.attrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        CROSS JOIN LATERAL aclexplode(a.attacl) g
        LEFT JOIN pg_roles r ON r.oid=g.grantee
        WHERE n.nspname=ANY(%s) AND a.attnum > 0 AND NOT a.attisdropped
          AND a.attacl IS NOT NULL
          AND (g.grantee=0 OR r.rolname IN ('anon','authenticated','service_role'))
    """,
            (list(schemas),),
        )
    )


def keep_column_grants(db, before, schemas):
    """Taking a privilege away from a whole table takes it away from each of
    its columns too. Put back the column grants that were there before, so a
    table that lets signed-in people update only some columns still does.
    Returns how many were put back."""
    lost = sorted(set(before) - column_grants(db, schemas))
    for table, column, role, privilege, grantable in lost:
        # The table name is regclass text rendered by this server with a
        # fixed search path; the column and role are quoted as identifiers.
        db.execute(
            sql.SQL("GRANT {} ({}) ON TABLE {} TO {}{}").format(
                sql.SQL(privilege),
                sql.Identifier(column),
                sql.SQL(table),
                sql.SQL("PUBLIC") if role == "PUBLIC" else sql.Identifier(role),
                sql.SQL(" WITH GRANT OPTION" if grantable else ""),
            )
        )
    return len(lost)


def match_grants(src, dst, schemas):
    # A fresh local stack may grant all new public tables to anon by default.
    # A restricted source with a null ACL produces no REVOKE in pg_dump.
    # Only remove extra destination privileges. Never invent missing grants.
    wanted = api_grants(src, schemas)
    actual = api_grants(dst, schemas)
    columns = column_grants(dst, schemas)
    for kind, name, role, privilege, grantable in sorted(actual - wanted):
        option = (
            "GRANT OPTION FOR "
            if grantable and (kind, name, role, privilege, False) in wanted
            else ""
        )
        # Identifiers come from regclass/regprocedure rendered by the local
        # PostgreSQL server with a fixed pg_catalog search path.
        dst.execute(
            sql.SQL("REVOKE {}{} ON {} {} FROM {}").format(
                sql.SQL(option),
                sql.SQL(privilege),
                sql.SQL(kind),
                sql.SQL(name),
                sql.SQL("PUBLIC") if role == "PUBLIC" else sql.Identifier(role),
            )
        )
    # The restored column grants are the source's own: pg_restore wrote them.
    keep_column_grants(dst, columns, schemas)
    if actual != wanted and api_grants(dst, schemas) != wanted:
        raise ImportIssue(
            "Application grants differ. Review the source and local roles before retrying."
        )


# The kinds of object ALTER DEFAULT PRIVILEGES names, and the privileges it
# may give. Anything else read back is refused rather than written into SQL.
DEFAULT_KINDS = {"r": "TABLES", "S": "SEQUENCES", "f": "FUNCTIONS", "T": "TYPES"}
DEFAULT_RIGHTS = frozenset(
    "SELECT INSERT UPDATE DELETE TRUNCATE REFERENCES TRIGGER MAINTAIN USAGE EXECUTE".split()
)


def default_privileges(db, schemas):
    """What the API roles will be given on tables, sequences, functions and
    types that postgres makes later in the application schemas: the project's
    ALTER DEFAULT PRIVILEGES. An app's migrations run as postgres. The
    platform's own supabase_admin defaults are not the app's to change."""
    return set(
        db.execute(
            """
        SELECT n.nspname, d.defaclobjtype::text, coalesce(g.rolname, 'PUBLIC'),
               a.privilege_type, a.is_grantable
        FROM pg_default_acl d
        JOIN pg_namespace n ON n.oid=d.defaclnamespace
        JOIN pg_roles r ON r.oid=d.defaclrole
        CROSS JOIN LATERAL aclexplode(d.defaclacl) a
        LEFT JOIN pg_roles g ON g.oid=a.grantee
        WHERE r.rolname='postgres' AND n.nspname=ANY(%s)
          AND d.defaclobjtype IN ('r','S','f','T')
          AND (a.grantee=0 OR g.rolname IN ('anon','authenticated','service_role'))
    """,
            (list(schemas),),
        )
    )


def match_default_privileges(db, wanted, schemas):
    """Give postgres's future objects the same default grants as the source.
    A new project gives the API roles everything by default, and an export
    only ever says what to grant, so without this each table a later
    migration adds would be open to visitors here and closed in the source.
    Returns how many changes were made."""
    wanted = {tuple(row) for row in wanted if row[0] in schemas}
    actual = default_privileges(db, schemas)
    for row in actual | wanted:
        if row[1] not in DEFAULT_KINDS or row[3] not in DEFAULT_RIGHTS:
            raise ImportIssue("Unexpected default privileges. Review the source before retrying.")

    def who(role):
        return sql.SQL("PUBLIC") if role == "PUBLIC" else sql.Identifier(role)

    taken = sorted(actual - wanted)
    for schema, kind, role, privilege, grantable in taken:
        option = "GRANT OPTION FOR " if grantable and (schema, kind, role, privilege, False) in wanted else ""
        db.execute(
            sql.SQL("ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA {} REVOKE {}{} ON {} FROM {}").format(
                sql.Identifier(schema), sql.SQL(option), sql.SQL(privilege),
                sql.SQL(DEFAULT_KINDS[kind]), who(role),
            )
        )
    given = sorted(wanted - default_privileges(db, schemas))
    for schema, kind, role, privilege, grantable in given:
        db.execute(
            sql.SQL("ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA {} GRANT {} ON {} TO {}{}").format(
                sql.Identifier(schema), sql.SQL(privilege), sql.SQL(DEFAULT_KINDS[kind]),
                who(role), sql.SQL(" WITH GRANT OPTION" if grantable else ""),
            )
        )
    return len(taken) + len(given)


# What vault.create_secret does after storing a value: encrypt it in place,
# bound to the row's id, with the vault's own key and the row's nonce.
ENCRYPT = (
    "UPDATE vault.secrets s SET secret = encode(vault._crypto_aead_det_encrypt("
    "message := convert_to(%s, 'utf8'), additional := convert_to(s.id::text, 'utf8'),"
    " key_id := 0, context := 'pgsodium'::bytea, nonce := s.nonce), 'base64') WHERE s.id = %s"
)


def vault_secrets(src, writer, moved=None, say=print):
    """Copy every secret in the source's vault, named or not, with the id it
    has there. Apps keep a secret's id in their own rows (a card number, an
    account number) and read the value back by that id; functions read keys
    by name. vault.create_secret cannot keep an id, so this takes its two
    steps itself (store, then encrypt in place bound to the id) and reads
    each value back through the vault's own view; `dst` must be able to
    write the vault's table: the database's administrator. A value
    that is just the source project's address becomes this project's, so a
    job that calls the project calls this one. Names are said; values never
    are. `writer` opens that connection, only when there is something to copy.
    Returns how many were copied."""
    readable = (
        "SELECT CASE WHEN to_regclass('vault.decrypted_secrets') IS NULL THEN false"
        " ELSE has_table_privilege(to_regclass('vault.decrypted_secrets'), 'SELECT') END"
    )
    writable = (
        "SELECT CASE WHEN to_regclass('vault.secrets') IS NULL"
        " OR to_regclass('vault.decrypted_secrets') IS NULL"
        " OR NOT EXISTS (SELECT 1 FROM pg_proc WHERE proname = '_crypto_aead_det_encrypt'"
        " AND pronamespace = 'vault'::regnamespace) THEN false"
        " ELSE has_table_privilege(to_regclass('vault.secrets'), 'INSERT')"
        " AND has_table_privilege(to_regclass('vault.secrets'), 'UPDATE') END"
    )
    if not scalar(src, readable):
        return 0
    rows = src.execute(
        "SELECT id, name, description, decrypted_secret FROM vault.decrypted_secrets"
        " ORDER BY name NULLS LAST, id"
    ).fetchall()
    if not rows:
        return 0
    with writer() as dst:
        return _write_vault(dst, rows, writable, moved, say)


def _write_vault(dst, rows, writable, moved, say):
    if not scalar(dst, writable):
        raise ImportIssue(
            "The source keeps secrets in its vault and this project's vault cannot take them. No changes made."
        )
    here = dst.execute("SELECT id, name FROM vault.secrets").fetchall()
    ids = {str(key) for key, _ in here}
    names = {name for _, name in here if name is not None}
    for key, name, _, value in rows:
        if value is not None and (str(key) in ids or name in names):
            raise ImportIssue(
                f"The vault secret {ascii(name) if name else str(key)} is already here. Use a fresh project."
            )
    copied, unnamed, unreadable, pointed = 0, 0, [], []
    old, new = (moved or (None, None))
    for key, name, description, value in rows:
        if value is None:
            unreadable.append(ascii(name) if name else "an unnamed one")
            continue
        if old and new and value.strip().rstrip("/") == old:
            value = new
            pointed.append(ascii(name) if name else str(key))
        dst.execute(
            "INSERT INTO vault.secrets (id, name, description, secret) VALUES (%s, %s, %s, %s)",
            (key, name, description or "", value),
        )
        dst.execute(ENCRYPT, (value, key))
        if not scalar(dst, "SELECT decrypted_secret = %s FROM vault.decrypted_secrets WHERE id = %s", (value, key)):
            raise ImportIssue(
                "A vault secret did not read back the same here. Use a fresh project."
            )
        copied += 1
        unnamed += name is None
    say(
        f"Copied {quantity(copied, 'vault secret')} with their ids"
        + (f", {unnamed:,} of them unnamed" if unnamed else "")
    )
    if pointed:
        say("Pointed at this project instead of the cloud: " + ", ".join(pointed))
    if unreadable:
        say("Left out vault secrets the source could not decrypt: " + ", ".join(unreadable))
    return copied


def administrator(address):
    """The destination's address as the database's own administrator, who
    alone may write the vault's table with a chosen id. Only a project on
    this computer: never a cloud address."""
    if address.get("host") != "127.0.0.1" or not str(address.get("user", "")).startswith("postgres."):
        raise ImportIssue("The vault can only be written in the Velte project on this computer.")
    tenant = address["user"].split(".", 1)[1]
    return address | {"user": "supabase_admin." + tenant}


def open_vault(address):
    if not address:
        raise ImportIssue("The source keeps secrets in its vault and this import has no way to write them here.")
    if address.get("host") != "127.0.0.1" or not str(address.get("user", "")).startswith("supabase_admin."):
        raise ImportIssue("The vault can only be written in the Velte project on this computer.")
    return psycopg.connect(**address)


def scheduled_jobs(src, dst, say=print):
    """Copy the source's pg_cron jobs with their schedules, commands and
    on or off state, turning pg_cron on here first. pg_dump never carries
    them, so without this reminders, clean-ups and senders stop on the move.
    Returns how many were copied."""
    place = scalar(
        src,
        "SELECT n.nspname FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace"
        " WHERE e.extname='pg_cron'",
    )
    if not place or not scalar(src, "SELECT to_regclass('cron.job') IS NOT NULL"):
        return 0
    jobs = src.execute(
        "SELECT jobname, schedule, command, database, username, active FROM cron.job ORDER BY jobid"
    ).fetchall()
    if not jobs:
        return 0
    if not scalar(dst, "SELECT EXISTS(SELECT FROM pg_extension WHERE extname='pg_cron')"):
        if not scalar(dst, "SELECT EXISTS(SELECT FROM pg_available_extensions WHERE name='pg_cron')"):
            raise ImportIssue(
                "The source runs scheduled jobs and this project's Postgres has no pg_cron. No changes made."
            )
        dst.execute(
            sql.SQL("CREATE EXTENSION IF NOT EXISTS pg_cron WITH SCHEMA {}").format(sql.Identifier(place))
        )
        say("Turned on the 'pg_cron' extension")
    me, here = dst.execute("SELECT current_user, current_database()").fetchone()
    copied, apart = 0, []
    for name, schedule, command, database, username, active in jobs:
        if database != here or username != me:
            # Another database or role needs a superuser to schedule.
            apart.append(name or schedule)
            continue
        if name:
            job = scalar(dst, "SELECT cron.schedule(%s, %s, %s)", (name, schedule, command))
        else:
            job = scalar(dst, "SELECT cron.schedule(%s, %s)", (schedule, command))
        if not active:
            dst.execute("SELECT cron.alter_job(%s, active := false)", (job,))
        copied += 1
    say(f"Copied {quantity(copied, 'scheduled job')}")
    if apart:
        say(
            "Left out scheduled jobs that run as another role or database: "
            + ", ".join(ascii(n) for n in apart)
        )
    return copied


def quiet_progress(phase, completed=0, total=0, item=None):
    """The terminal and standalone callers already get the text log."""


def restore(src, dst, plan, address, say=print, progress=quiet_progress, moved=None, vault_address=None):
    """Caller owns both transactions. Any error must roll the destination back."""
    progress("schema")
    binary = client(plan.major)
    say("Reading application definitions from the same snapshot as the data...")
    before, after = (
        schema_dump(address, plan.snapshot, plan.schemas, section, binary)
        for section in ("pre-data", "post-data")
    )
    dst.execute("SET LOCAL lock_timeout = '8s'")
    dst.execute(
        "LOCK TABLE auth.users, auth.identities, storage.buckets, storage.objects IN SHARE ROW EXCLUSIVE MODE"
    )
    check_destination(dst)
    for name, schema in plan.enable:
        # Tables may use its types, so it comes before their definitions.
        dst.execute(
            sql.SQL("CREATE EXTENSION IF NOT EXISTS {} WITH SCHEMA {}").format(
                sql.Identifier(name), sql.Identifier(schema)
            )
        )
        say("Turned on the " + ascii(name) + " extension")
    dst.execute(before, prepare=False)
    for db in (src, dst):
        db.execute("SET LOCAL search_path = pg_catalog")
        db.execute("SET LOCAL DateStyle = 'ISO, YMD'")
        db.execute("SET LOCAL IntervalStyle = 'postgres'")
        db.execute("SET LOCAL TIME ZONE 'UTC'")
        db.execute("SET LOCAL row_security = off")
        db.execute("SET LOCAL extra_float_digits = 3")
    expected = {}
    copied = 0
    progress("rows", copied, len(plan.tables))
    # Application constraints and triggers are installed by post-data, after
    # identities and application rows. Leave the service's own checks enabled.
    for table in [*SERVICE_TABLES, *plan.tables]:
        if table in SERVICE_TABLES and not scalar(
            src,
            sql.SQL("SELECT EXISTS(SELECT FROM ONLY {})").format(
                sql.Identifier(*table)
            ),
        ):
            continue
        # Said before the copy, so a large table shows while it is copied.
        progress("rows", copied, len(plan.tables), item=".".join(table))
        count = copy_table(src, dst, table)
        expected[table] = count + (
            1
            if table == ("storage", "buckets")
            and scalar(
                dst, "SELECT EXISTS(SELECT FROM storage.buckets WHERE id='pilot-files')"
            )
            else 0
        )
        say("Copied " + ascii(".".join(table)) + f" ({quantity(count, 'row')})")
        if table not in SERVICE_TABLES:
            copied += 1
            progress("rows", copied, len(plan.tables))
    progress("rules")
    for sequence in plan.sequences:
        identifier = sql.Identifier(*sequence)
        last, called = src.execute(
            sql.SQL("SELECT last_value, is_called FROM {}").format(identifier)
        ).fetchone()
        dst.execute(
            "SELECT pg_catalog.setval(%s::regclass,%s,%s)",
            (identifier.as_string(dst), last, called),
        )
    dst.execute(after, prepare=False)
    dst.execute("SET LOCAL search_path = pg_catalog")
    match_grants(src, dst, plan.schemas)
    defaults = default_privileges(src, plan.schemas)
    match_default_privileges(dst, defaults, plan.schemas)
    if default_privileges(dst, plan.schemas) != defaults:
        raise ImportIssue(
            "Default privileges differ. Review the source and local roles before retrying."
        )
    service_rules(src, dst, plan)
    # `address` is the source's (it is what pg_dump reads). The vault is
    # written through the destination's own administrator, never the source.
    vault_secrets(src, lambda: open_vault(vault_address), moved, say=say)
    scheduled_jobs(src, dst, say=say)
    progress("verify", 0, len(expected))
    for checked, (table, count) in enumerate(expected.items(), 1):
        actual = scalar(
            dst, sql.SQL("SELECT count(*) FROM ONLY {}").format(sql.Identifier(*table))
        )
        if count != actual:
            raise ImportIssue(
                f"Verification failed for {ascii(table)}. The import will roll back."
            )
        progress("verify", checked, len(expected))
    if scalar(dst, "SELECT count(*) FROM auth.users") != plan.users:
        raise ImportIssue("The number of accounts did not match the source.")
    # Rows loaded with COPY carry no planner statistics, and a small table may
    # never be analysed by itself. Gather them now so the first queries are
    # planned on real numbers. A table that cannot be analysed here is left to
    # the database's own housekeeping: it is no reason to undo a verified copy.
    for table in plan.tables:
        try:
            with dst.transaction():
                dst.execute(sql.SQL("ANALYZE {}").format(sql.Identifier(*table)))
        except psycopg.Error:
            pass
    dst.execute("NOTIFY pgrst, 'reload schema'")
    return sum(expected.get(table, 0) for table in plan.tables)


def other_buckets(db):
    """Analytics and vector buckets hold no ordinary files and are kept in
    tables of their own. They are not copied, so the check counts them."""
    found = {}
    for kind, table in (
        ("analytics", ("storage", "buckets_analytics")),
        ("vector", ("storage", "buckets_vectors")),
    ):
        names = columns(db, table)
        if not names:
            continue
        count = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(*table))
        if "deleted_at" in names:
            count += sql.SQL(" WHERE deleted_at IS NULL")
        found[kind] = scalar(db, count)
    return found


def show_plan(project, ref, plan):
    print(f"\nCloud source      {ref}  (PostgreSQL {plan.major}, read-only)")
    print(f"New destination   {ascii(project['name'])}  ({project['ref']})")
    print("App schemas      ", ", ".join(ascii(s) for s in plan.schemas))
    print(
        f"Application       {len(plan.tables)} tables, {len(plan.sequences)} sequences"
    )
    if plan.enable:
        print("Extensions        turned on first:", ", ".join(ascii(n) for n, _ in plan.enable))
    print(f"Auth accounts     {plan.users:,} with identities and MFA factors")
    print(
        f"Storage           {plan.buckets} buckets, {plan.files:,} files to copy separately"
    )
    for kind, count in plan.elsewhere.items():
        if count:
            print(f"                  {quantity(count, kind + ' bucket')} not copied")
    for note in left_out_notes(plan.left_out):
        print("                  " + note)
    print(
        "\nOnly proceed with a database you own and trust. Its SQL will run in Velte."
    )
    print("The source stays online. Later writes are not synchronized.")
    print("Use a private test project. Keep the original and a separate backup.")
    print("Configure providers, secrets, scheduled jobs and functions separately.")


def run_import(store, args, operator=None):
    """Copy a database, or its files, into a fresh project. The operator is
    asked for the secrets and for the go-ahead, and told what happens. Says
    how it ended: previewed, cancelled, imported, stored or nothing."""
    operator = operator or Terminal()
    say = operator.say
    progress = getattr(operator, "progress", quiet_progress)
    if not re.fullmatch(r"[a-f0-9]{20}", args.ref):
        raise ImportIssue("Choose a valid Velte project in Import data.")
    operator.ready()
    # Do not inherit libpq overrides (particularly PGHOSTADDR, PGSERVICE or PGOPTIONS).
    for key in list(os.environ):
        if key.upper().startswith("PG") and key.upper() != "PG_BIN":
            del os.environ[key]
    locks = store.root / "locks"
    locks.mkdir(exist_ok=True)
    stage = "opening the local project"
    try:
        with FileLock(str(locks / (args.ref + ".lock")), timeout=0):
            with store.db.connect() as con:
                project = (
                    con.execute(select(projects).where(projects.c.ref == args.ref))
                    .mappings()
                    .one_or_none()
                )
            if not project or project["state"] != "ready":
                raise ImportIssue("Open a fresh, ready project on this Velte computer.")
            config = project_settings(directory(store.root, project))
            if args.action == "import-storage":
                return storage_copy(store, project, config, args, operator)
            address = source_address(args.source, args.host, args.ca)
            with psycopg.connect(**destination(project, config)) as dst:
                check_destination(dst)
                dst.rollback()
                say(f"Destination: {ascii(project['name'])} ({args.ref})")
                say(f"Source: {args.source} via {args.host}:5432")
                password = operator.secret("database")
                if not password:
                    raise ImportIssue("A database password is required.")
                address["password"] = password
                stage = "connecting to the cloud database"
                with cloud_connection(address, operator) as src:
                    # Verified and signed in: the certificate in use is good.
                    getattr(operator, "connected", lambda: None)()
                    stage = "checking compatibility"
                    progress("inspect")
                    plan = inspect_source(src, dst, say=say)
                    client(plan.major)
                    operator.review(project, args.source, plan)
                    if args.preview:
                        say("Preview complete. No data was written.")
                        return "previewed"
                    if not operator.confirm(args.ref, "database"):
                        say("Cancelled. No data was written.")
                        return "cancelled"
                    stage = "copying and verifying the database"
                    # A vault secret holding the cloud project's address is
                    # pointed at this project's public address instead.
                    here = config.get("SUPABASE_PUBLIC_URL") or config.get("API_EXTERNAL_URL")
                    moved = (f"https://{args.source}.supabase.co", here.rstrip("/")) if here else None
                    count = restore(
                        src, dst, plan, address, say=say, progress=progress, moved=moved,
                        vault_address=administrator(destination(project, config)),
                    )
                    stage = "committing the verified copy"
                    progress("commit")
                    dst.commit()
            # The accounts counted are the sign-in service's own. An app's
            # own user tables are among the application rows.
            verified = (
                f"Verified {quantity(count, 'application row')} and "
                f"{quantity(plan.users, 'Auth account')}."
            )
            say("Database copy committed. " + verified)
            with store.db.begin() as con:
                store.log(
                    con,
                    project["id"],
                    f"Database imported from {args.source}. {verified}",
                )
            if plan.files:
                say("Next, use Import data > Storage to copy the actual files.")
            say(
                "Test sign-in and access policies, then follow the remaining checks on Import data."
            )
            return "imported"
    except Timeout:
        raise ImportIssue(
            "This project is busy. Wait for the current operation to finish."
        ) from None
    except (EOFError, KeyboardInterrupt):
        raise ImportIssue("Stopped. Check the destination before retrying.") from None
    except (psycopg.Error, OSError, subprocess.SubprocessError, UnicodeError) as exc:
        # A database error can echo SQL, keys or customer records. Report only a code.
        code = getattr(exc, "sqlstate", None)
        reason = {
            "28P01": "Check the database password and project reference.",
            "42501": "Check database privileges for the affected schemas.",
            "42704": "Check custom roles, types and extensions on the destination.",
            "23505": "Use a fresh destination without conflicting objects.",
            "42P01": "Check service schema versions and foreign key dependencies.",
            "23503": "Check dependencies on Auth and Storage records.",
            "42703": "Check that the local Auth and Storage versions match the cloud.",
        }.get(code, "Check the project, service versions, network and permissions.")
        if stage == "connecting to the cloud database":
            reason = (
                "Check your password, network and session pooler address. If you need a "
                "certificate, download the database CA from the dashboard and "
                + operator.certificate_hint
            )
        if stage == "committing the verified copy":
            reason = (
                "Verify the destination before retrying. The commit may have succeeded."
            )
        raise ImportIssue(
            f"Stopped while {stage} ({code or 'connection or tool error'}). {reason}"
            + (refusal(exc) if stage == "copying and verifying the database" else "")
        ) from None


def storage_copy(store, project, config, args, operator=None):
    """Copy objects into buckets already imported from this source, without overwriting files."""
    operator = operator or Terminal()
    say = operator.say
    if not PROJECT.fullmatch(args.source) or not re.fullmatch(
        r"[a-z]{2}(?:-[a-z0-9]+)+-[0-9]+", args.region
    ):
        raise ImportIssue(
            "Check your source project and the region shown in S3 settings."
        )
    with store.db.connect() as con:
        last = con.scalar(
            select(events.c.message)
            .where(
                events.c.project == project["id"],
                events.c.message.like("Database imported from %"),
            )
            .order_by(events.c.id.desc())
            .limit(1)
        )
    if not last or not last.startswith("Database imported from " + args.source + "."):
        raise ImportIssue(
            "Complete the database import from this source into the selected project first."
        )
    if not all(
        config.get(k)
        for k in (
            "S3_PROTOCOL_ACCESS_KEY_ID",
            "S3_PROTOCOL_ACCESS_KEY_SECRET",
            "REGION",
        )
    ):
        raise ImportIssue(
            "Configure the project's local S3 credentials and region first."
        )
    with psycopg.connect(**destination(project, config)) as db:
        buckets = [
            row[0]
            for row in db.execute(
                "SELECT id FROM storage.buckets WHERE id <> 'pilot-files' ORDER BY id"
            )
        ]
    if not buckets:
        say("No imported buckets to copy.")
        return "nothing"
    say(f"Cloud project {args.source} to {ascii(project['name'])} ({args.ref}).")
    say(f"Copy and verify {len(buckets)} buckets. Existing files will be skipped.")
    say("Each file is read from the cloud once. Cloud egress charges may apply.")
    say("Object ownership can change. Review file access before switching apps.")
    if not operator.confirm(args.ref, "storage"):
        say("Cancelled.")
        return "cancelled"
    source_id = operator.secret("s3 id")
    source_secret = operator.secret("s3 secret")
    if not source_id or not source_secret:
        raise ImportIssue("Both temporary S3 credentials are required.")
    # Velte's own copier: nothing to install, and no settings taken from the
    # environment. It only ever reads from the cloud project.
    cloud = Service(
        f"https://{args.source}.supabase.co/storage/v1/s3",
        args.region,
        source_id,
        source_secret,
        "cloud project",
    )
    local = Service(
        url(project) + "/storage/v1/s3",
        config["REGION"],
        config["S3_PROTOCOL_ACCESS_KEY_ID"],
        config["S3_PROTOCOL_ACCESS_KEY_SECRET"],
        "new project",
        signed_for=storage_host(project, config),
    )
    kept = "Copies already made are kept. No files were deleted."
    copied = present = size = 0
    progress = getattr(operator, "progress", quiet_progress)
    for checked, bucket in enumerate(buckets):
        progress("files", checked, len(buckets), item=bucket)
        say("Copying and checking " + ascii(bucket))
        try:
            outcome = copy_bucket(cloud, local, bucket, say)
        except Refused as refused:
            raise ImportIssue(f"{refused} {kept}") from None
        problems = [
            ascii(name) + " is different from the file already in this project"
            for name in outcome.different
        ] + [ascii(name) + " " + reason for name, reason in outcome.failed]
        if problems:
            more = len(problems) - 3
            raise ImportIssue(
                f"Storage check failed for {ascii(bucket)}: "
                + "; ".join(problems[:3])
                + (f"; and {more:,} more" if more > 0 else "")
                + f". {kept}"
            )
        copied += outcome.copied
        present += outcome.present
        size += outcome.size
    progress("record")
    say(
        f"{quantity(copied, 'file')} copied, {present:,} already there, "
        f"{size / 1048576:,.1f} MB read back and compared."
    )
    with store.db.begin() as con:
        store.log(
            con,
            project["id"],
            f"Storage copied and verified for {quantity(len(buckets), 'bucket')} from {args.source}. "
            f"Verified {quantity(copied + present, 'file')}.",
        )
    say(
        "File contents verified. Revoke the temporary cloud S3 keys and test private file access."
    )
    return "stored"
