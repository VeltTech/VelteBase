"""Recovery sets: one identified, sealed copy of everything a project needs.

A set holds the database as one consistent logical export, every stored file
as the bytes the project serves, the project's settings and functions, and
the facts a restored copy must match. Each part is sealed for the recovery
key (sealing.py) and kept in a repository (repository.py). A signed manifest
names every part with its length and SHA-256 and is written last, so a set is
either whole and signed or it is not a set.

The database and the files are taken at one moment. The export and every
question asked about the database share one snapshot. A stored file never
changes in place: a new upload gets a new version. So the files are read, and
then every one is checked to still be the version the snapshot named. If one
moved on while the backup ran, the backup stops rather than mix two moments.

Nothing here holds a lock on the project's data or stops its services.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tarfile
import time

import psycopg
from psycopg import sql
import requests
import yaml

from . import migration, repository, sealing
from .filecopy import Answer, BLOCK, Service, carriable
from .runtime import (
    storage_host,
    GATEWAY_REVISION,
    PIN,
    ProvisionError,
    compose,
    directory,
    docker_env,
    project_settings,
    service_status,
    url,
)
from .store import now

FORMAT = 1
# The order a backup is done in, and what each stage is called on screen.
STEPS = (
    ("preflight", "Check readiness"),
    ("snapshot", "Establish consistent snapshot"),
    ("database", "Export database"),
    ("files", "Copy files"),
    ("config", "Capture configuration and functions"),
    ("transfer", "Encrypt and transfer"),
    ("verify", "Verify stored set"),
    ("publish", "Publish result"),
)
# A table larger than this is counted but its contents are not hashed.
HASHED_ROWS = 200_000
# Files are packed into parts of about this size before they are sealed.
PART = int(os.environ.get("VELTE_BACKUP_PART_MB", "256")) << 20
SET = re.compile(r"\d{8}T\d{6}Z-[0-9a-f]{6}")
REF = re.compile(r"[0-9a-f]{8,24}")
# Roles every project has. They are never created or changed by a restore.
PLATFORM_ROLES = frozenset(
    """
    postgres anon authenticated service_role authenticator dashboard_user
    pgbouncer supabase_admin supabase_auth_admin supabase_storage_admin
    supabase_functions_admin supabase_replication_admin supabase_read_only_user
    supabase_realtime_admin supabase_etl_admin supabase_privileged_role
""".split()
)
# What a restore does not put back, said in every manifest and every report
# so nobody assumes it does. The export itself holds the whole database.
NOT_RESTORED = (
    "Signed-in sessions and refresh tokens. People sign in again after a restore.",
    "Secrets kept in the database vault, scheduled database jobs and queued outbound requests.",
    "Message queues (pgmq) and the messages waiting in them. The extension is turned on again, with no queues.",
    "Single sign-on providers and OAuth clients registered with the sign-in service.",
    "Email, outside sign-in provider and address settings. A restored copy keeps its own, so a rehearsal cannot send real mail.",
    "Passwords of database login roles. Such a role is made again unable to sign in until a password is set.",
    "Indexes, functions and settings added inside the platform's own schemas (auth, storage, realtime).",
)


class BackupIssue(Exception):
    """Why a backup, a check or a restore stopped. The message is plain words
    and safe to show. `transient` says trying again later may work without
    anything being put right first."""

    def __init__(self, code, message, *, component=None, transient=False):
        super().__init__(message)
        self.code, self.component, self.transient = code, component, transient


class Quiet:
    """Whoever is told how the work is going. This one is told nothing."""

    def step(self, key):
        pass

    def count(self, **counters):
        pass

    def say(self, text):
        pass

    def stop_asked(self):
        """False, "cancel" when someone asked for the work to stop, or "lost"
        when it is no longer this worker's to do."""
        return False

    def publishing(self):
        """Called once, just before a result is made visible. Raises if the
        work is no longer this worker's to publish."""


def checkpoint(reporter):
    """Between two pieces of work: stop here if someone asked to, or if the
    work now belongs to another worker."""
    why = reporter.stop_asked()
    if why == "lost":
        raise BackupIssue("stale", "Another worker has taken this job over.")
    if why:
        raise BackupIssue("cancelled", "Cancelled before anything was published.")


def new_set():
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + secrets.token_hex(3)


def prefix(ref, set_id):
    if not REF.fullmatch(ref) or not SET.fullmatch(set_id):
        raise BackupIssue("unknown_set", "That is not the name of a recovery set.")
    return "sets/%s/%s/" % (ref, set_id)


def index_key(ref, set_id):
    prefix(ref, set_id)
    return "index/%s/%s.json" % (ref, set_id)


def digest(path):
    return repository.digest(path), os.path.getsize(path)


def compose_to_file(path, project, args, target, *, source=None, timeout=3600, error="Command failed"):
    """Run a command in one of the project's containers with its output going
    straight to a file, and a file as its input, so neither passes through
    memory."""
    full = [
        "docker", "compose", "--project-name", "velte-" + project["ref"],
        "--env-file", ".env", "-f", "compose.yml", *args,
    ]
    try:
        with open(target, "wb") as out, (open(source, "rb") if source else nullcontext()) as feed:
            done = subprocess.run(
                full, cwd=path, env=docker_env(path), stdin=feed or subprocess.DEVNULL,
                stdout=out, stderr=subprocess.PIPE, timeout=timeout, check=False,
            )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProvisionError(error) from exc
    if done.returncode:
        failed = ProvisionError(error)
        # What the tool said, for whoever decides what may be shown of it.
        failed.detail = done.stderr[-8000:].decode("utf8", "replace")
        raise failed


PSQL = ["exec", "-T", "db", "psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-U", "supabase_admin", "-d", "postgres"]


# ---- What a database holds, for a copy to be compared with ----------------


def scalar(db, statement, args=None):
    return db.execute(statement, args).fetchone()[0]


def describe(db):
    """Everything about a project's database that a restored copy must
    match. Asked inside one transaction, so it describes one moment. It names
    tables, roles and policies and counts rows; it holds no row."""
    for setting in (
        "SET LOCAL search_path = pg_catalog",
        "SET LOCAL DateStyle = 'ISO, YMD'",
        "SET LOCAL IntervalStyle = 'postgres'",
        "SET LOCAL TIME ZONE 'UTC'",
        "SET LOCAL row_security = off",
        "SET LOCAL extra_float_digits = 3",
    ):
        db.execute(setting)
    schemas = list(migration.namespaces(db))
    found = {"schemas": schemas, "tables": {}, "sequences": {}}
    for schema, table in migration.relations(db, schemas, "r"):
        name = sql.Identifier(schema, table)
        entry = {"rows": scalar(db, sql.SQL("SELECT count(*) FROM ONLY {}").format(name))}
        if entry["rows"] <= HASHED_ROWS:
            # The same rows give the same hash whatever order they are kept in.
            entry["hash"] = scalar(
                db,
                sql.SQL(
                    "SELECT md5(coalesce(string_agg(h, '' ORDER BY h), '')) "
                    "FROM (SELECT md5(t::text) AS h FROM ONLY {} t) s"
                ).format(name),
            )
        found["tables"][schema + "." + table] = entry
    for schema, sequence in migration.relations(db, schemas, "S"):
        last, called = db.execute(
            sql.SQL("SELECT last_value, is_called FROM {}").format(sql.Identifier(schema, sequence))
        ).fetchone()
        found["sequences"][schema + "." + sequence] = [last, called]

    def listed(statement, args=None):
        return [list(row) for row in db.execute(statement, args)]

    found["users"] = dict(
        zip(
            ("count", "hash"),
            db.execute(
                "SELECT count(*), md5(coalesce(string_agg(id::text || ':' || coalesce(email, '') || ':' ||"
                " coalesce(encrypted_password, ''), ',' ORDER BY id), '')) FROM auth.users"
            ).fetchone(),
        )
    )
    found["identities"] = scalar(db, "SELECT count(*) FROM auth.identities")
    found["buckets"] = listed(
        "SELECT id, name, public, file_size_limit, allowed_mime_types FROM storage.buckets ORDER BY id"
    )
    found["objects"] = [
        dict(zip(("bucket", "name", "version", "owner", "owner_id", "size", "etag", "kind", "cache",
                  "user_metadata", "created", "updated"), row))
        for row in db.execute(
            "SELECT bucket_id, name, version, owner::text, owner_id, (metadata->>'size')::bigint,"
            " metadata->>'eTag', metadata->>'mimetype', metadata->>'cacheControl', user_metadata,"
            " created_at::text, updated_at::text FROM storage.objects ORDER BY bucket_id, name"
        )
    ]
    watched = schemas + ["storage", "realtime"]
    found["policies"] = listed(
        "SELECT schemaname, tablename, policyname, permissive, (SELECT array_agg(r ORDER BY r) FROM unnest(roles) r)::text[],"
        " cmd, qual, with_check FROM pg_policies WHERE schemaname = ANY(%s) ORDER BY 1, 2, 3",
        (watched,),
    )
    found["row_security"] = listed(
        "SELECT n.nspname, c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c"
        " JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = ANY(%s) AND c.relkind IN ('r', 'p')"
        " ORDER BY 1, 2",
        (schemas,),
    )
    found["grants"] = sorted(list(row) for row in migration.api_grants(db, schemas))
    found["column_grants"] = sorted(list(row) for row in migration.column_grants(db, schemas))
    found["default_privileges"] = sorted(list(row) for row in migration.default_privileges(db, schemas))
    found["owners"] = listed(
        "SELECT n.nspname, c.relname, c.relkind::text, r.rolname FROM pg_class c"
        " JOIN pg_namespace n ON n.oid = c.relnamespace JOIN pg_roles r ON r.oid = c.relowner"
        " WHERE n.nspname = ANY(%s) AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')"
        " AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_class'::regclass"
        " AND d.objid = c.oid AND d.deptype = 'e') ORDER BY 1, 2",
        (schemas,),
    )
    found["functions"] = listed(
        "SELECT p.oid::regprocedure::text, r.rolname, p.prosecdef, md5(p.prosrc) FROM pg_proc p"
        " JOIN pg_namespace n ON n.oid = p.pronamespace JOIN pg_roles r ON r.oid = p.proowner"
        " WHERE n.nspname = ANY(%s) AND NOT EXISTS (SELECT FROM pg_depend d WHERE"
        " d.classid = 'pg_proc'::regclass AND d.objid = p.oid AND d.deptype = 'e') ORDER BY 1",
        (schemas,),
    )
    found["triggers"] = listed(
        "SELECT t.tgrelid::regclass::text, t.tgname, md5(pg_get_triggerdef(t.oid)) FROM pg_trigger t"
        " JOIN pg_class c ON c.oid = t.tgrelid JOIN pg_namespace n ON n.oid = c.relnamespace"
        " JOIN pg_proc p ON p.oid = t.tgfoid JOIN pg_namespace pn ON pn.oid = p.pronamespace"
        " WHERE NOT t.tgisinternal AND (n.nspname = ANY(%s) OR pn.nspname = ANY(%s)) ORDER BY 1, 2",
        (schemas, schemas),
    )
    found["constraints"] = listed(
        "SELECT conrelid::regclass::text, conname, contype::text, md5(pg_get_constraintdef(c.oid))"
        " FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace"
        " WHERE n.nspname = ANY(%s) AND conrelid <> 0 ORDER BY 1, 2",
        (schemas,),
    )
    found["indexes"] = listed(
        "SELECT schemaname, tablename, indexname, md5(indexdef) FROM pg_indexes"
        " WHERE schemaname = ANY(%s) ORDER BY 1, 2, 3",
        (schemas,),
    )
    found["publication"] = listed(
        "SELECT pubname, schemaname, tablename FROM pg_publication_tables"
        " WHERE schemaname = ANY(%s) ORDER BY 1, 2, 3",
        (schemas,),
    )
    found["extensions"] = listed(
        "SELECT e.extname, n.nspname, e.extversion FROM pg_extension e"
        " JOIN pg_namespace n ON n.oid = e.extnamespace ORDER BY 1"
    )
    found["roles"] = listed(
        "SELECT rolname, rolcanlogin, rolinherit FROM pg_roles WHERE rolname !~ '^pg_' ORDER BY 1"
    )
    found["memberships"] = listed(
        "SELECT r.rolname, m.rolname FROM pg_auth_members a JOIN pg_roles r ON r.oid = a.roleid"
        " JOIN pg_roles m ON m.oid = a.member WHERE r.rolname !~ '^pg_' AND m.rolname !~ '^pg_' ORDER BY 1, 2"
    )
    return json.loads(json.dumps(found, default=str))


def _ahead(have, want):
    """Whether a sequence has moved on from `want` rather than back."""
    return abs(have[0]) > abs(want[0]) or (have[0] == want[0] and have[1] and not want[1])


def custom_roles(described):
    return [r for r in described["roles"] if r[0] not in PLATFORM_ROLES]


# What is compared, the part of the project it belongs to, and how it is said.
COMPARED = (
    ("schemas", "database", "application schemas"),
    ("row_security", "access", "row-level security switches"),
    ("grants", "access", "API grants"),
    ("column_grants", "access", "column grants"),
    ("default_privileges", "access", "default privileges"),
    ("owners", "access", "object ownership"),
    ("functions", "database", "functions"),
    ("triggers", "database", "triggers"),
    ("constraints", "database", "constraints"),
    ("indexes", "database", "indexes"),
    ("publication", "database", "realtime publication"),
    ("buckets", "files", "storage buckets"),
)


def differences(expected, actual):
    """How a restored copy differs from what its set says it should hold.
    Each difference names the part of the project and is safe to show: it
    counts and names objects and never quotes a row."""
    found = []

    def differs(part, what, detail):
        found.append({"component": part, "what": what, "detail": detail})

    for key, part, words in COMPARED:
        # A set made before a part was recorded says nothing about it.
        if key in expected and expected.get(key) != actual.get(key):
            differs(part, words, "The restored copy's %s are not the same as the set's." % words)
    for name, want in sorted(expected["tables"].items()):
        have = actual["tables"].get(name)
        if have is None:
            differs("database", "table " + name, "The table is missing.")
        elif have["rows"] != want["rows"]:
            differs("database", "table " + name, "%s rows where the set has %s." % (have["rows"], want["rows"]))
        elif want.get("hash") and have.get("hash") != want["hash"]:
            differs("database", "table " + name, "The rows are not the same as the set's.")
    for name in sorted(set(actual["tables"]) - set(expected["tables"])):
        differs("database", "table " + name, "The table is not part of the set.")
    for name, (last, called) in sorted(expected["sequences"].items()):
        have = actual["sequences"].get(name)
        # A sequence is not held back by a snapshot, so the export may have
        # read it a moment later than this was written. Behind is the fault.
        if have is None:
            differs("database", "sequence " + name, "The sequence is missing.")
        elif (have[0], bool(have[1])) != (last, bool(called)) and not _ahead(have, (last, called)):
            differs("database", "sequence " + name, "The sequence is behind the set's position.")
    if expected["users"] != actual["users"] or expected["identities"] != actual["identities"]:
        differs("accounts", "sign-in accounts", "The accounts are not the same as the set's.")
    want = {tuple(p[:3]): p for p in expected["policies"]}
    have = {tuple(p[:3]): p for p in actual["policies"]}
    for key in sorted(set(want) | set(have)):
        if want.get(key) != have.get(key):
            state = "is missing" if key not in have else "is not in the set" if key not in want else "is different"
            differs("access", "policy %s on %s.%s" % (key[2], key[0], key[1]), "The policy %s." % state)
    want = {r[0] for r in custom_roles(expected)}
    missing = sorted(want - {r[0] for r in actual["roles"]})
    if missing:
        differs("access", "roles", "Missing roles: " + ", ".join(missing))
    want = {e[0]: e for e in expected["extensions"]}
    have = {e[0]: e for e in actual["extensions"]}
    missing = sorted(set(want) - set(have) - migration.CLOUD_ONLY)
    if missing:
        differs("database", "extensions", "Not turned on: " + ", ".join(missing))

    def shape(objects):
        return {(o["bucket"], o["name"]): (o["size"], o["owner"], o["owner_id"]) for o in objects}

    want, have = shape(expected["objects"]), shape(actual["objects"])
    if want != have:
        gone = len(set(want) - set(have))
        extra = len(set(have) - set(want))
        changed = sum(1 for k in set(want) & set(have) if want[k] != have[k])
        differs(
            "files", "stored files",
            "%d missing, %d not in the set, %d with a different size or owner." % (gone, extra, changed),
        )
    return found


# ---- Reading a project ----------------------------------------------------


def administrator(project, config):
    """A session as the database's own administrator, through the project's
    pooler on this computer. It sees every table whoever owns it, which the
    `postgres` role does not."""
    address = migration.destination(project, config)
    return psycopg.connect(**(address | {"user": "supabase_admin." + project["ref"]}))


def images(path):
    """Which image each of the project's services runs, by its tag."""
    try:
        spec = yaml.safe_load((path / "compose.yml").read_text(encoding="utf8"))
        return {name: str(s.get("image", "")) for name, s in sorted(spec["services"].items())}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, yaml.YAMLError) as exc:
        raise BackupIssue("configuration", "The project's service file could not be read.") from exc


def file_service(project, config):
    for needed in ("S3_PROTOCOL_ACCESS_KEY_ID", "S3_PROTOCOL_ACCESS_KEY_SECRET", "REGION"):
        if not config.get(needed):
            raise BackupIssue("configuration", "The project's file service has no keys of its own.")
    return Service(
        url(project) + "/storage/v1/s3", config["REGION"], config["S3_PROTOCOL_ACCESS_KEY_ID"],
        config["S3_PROTOCOL_ACCESS_KEY_SECRET"], "project", signed_for=storage_host(project, config),
    )


def take_file(service, folder, item, tries=3):
    """Read one stored file into the work folder, named by its SHA-256.
    Returns the hash, or the reason it could not be had."""
    if not carriable(item["name"]):
        return None, "has a name that cannot be carried"
    for turn in range(tries):
        draft = folder / (".taking-" + secrets.token_hex(6))
        try:
            answer = service.read(item["bucket"], item["name"])
            sha, md5, length = hashlib.sha256(), hashlib.md5(), 0  # noqa: S324 (the file service's own tag)
            try:
                with open(draft, "wb") as out:
                    for block in answer.raw.stream(BLOCK, decode_content=False):
                        sha.update(block)
                        md5.update(block)
                        length += len(block)
                        out.write(block)
            finally:
                answer.close()
            if length != item["size"]:
                return None, "is not the length the database records"
            tag = (item.get("etag") or "").strip('"')
            if re.fullmatch(r"[0-9a-f]{32}", tag) and tag != md5.hexdigest():
                return None, "does not match the checksum the file service recorded"
            target = folder / sha.hexdigest()
            if target.exists():
                draft.unlink()
            else:
                os.replace(draft, target)
            return sha.hexdigest(), None
        except Answer as said:
            if said.status < 500 and said.status != 429 or turn == tries - 1:
                return None, "could not be read (%s %s)" % (said.status, said.code)
        except (requests.RequestException, OSError) as trouble:
            if turn == tries - 1:
                return None, "could not be read (%s)" % type(trouble).__name__
        finally:
            draft.unlink(missing_ok=True)
        time.sleep(0.5 * 2**turn)
    return None, "could not be read"


def pack(folder, hashes, work):
    """Pack the files into parts, each a plain tar whose members are named by
    their SHA-256. Returns the parts and which part holds which file."""
    parts, where, current, size, out = [], {}, None, 0, None
    for sha in sorted(hashes):
        length = (folder / sha).stat().st_size
        if out is None or (size and size + length > PART):
            if out:
                out.close()
            current = "files-%04d.tar" % (len(parts) + 1)
            parts.append(current)
            out, size = tarfile.open(work / current, "w"), 0
        out.add(folder / sha, arcname=sha, recursive=False)
        where[sha], size = current, size + length
    if out:
        out.close()
    return parts, where


def pack_folder(path, target):
    """The project's own folder: its settings, its service file, its gateway
    files and its functions. Database and file volumes are not in it."""
    functions, skipped = [], []
    with tarfile.open(target, "w") as out:
        for item in sorted(path.rglob("*")):
            relative = item.relative_to(path).as_posix()
            if item.is_symlink() or not item.is_file():
                continue
            if relative.startswith(("volumes/db/data/", "volumes/storage/")) or item.stat().st_size > 8 << 20:
                skipped.append(relative)
                continue
            out.add(item, arcname=relative, recursive=False)
            parts = relative.split("/")
            if parts[:2] == ["volumes", "functions"] and len(parts) > 3 and parts[2] not in functions:
                functions.append(parts[2])
    return sorted(functions), skipped


def members(archive):
    """The files of one of a set's archives, refusing anything that is not a
    plain file inside the archive: a link, a device, or a path that leaves."""
    with tarfile.open(archive, "r:") as bundle:
        found = bundle.getmembers()
    for member in found:
        name = member.name
        if (
            not member.isfile()
            or name.startswith(("/", "\\"))
            or re.match(r"[A-Za-z]:", name)
            or ".." in name.replace("\\", "/").split("/")
        ):
            raise BackupIssue(
                "unsafe_archive", "The recovery set holds a file that points outside it. Nothing was restored.",
                component="configuration",
            )
    return found


# ---- Making a set ---------------------------------------------------------


def preflight(store, project, repo, work, *, run=compose):
    """Everything that can be known to be wrong before any data is read."""
    if project["state"] != "ready":
        raise BackupIssue("not_ready", "Only a Ready project can be backed up.")
    path = directory(store.root, project)
    try:
        config = project_settings(path)
        listed = service_status(store.root, project) or []
    except ProvisionError as exc:
        raise BackupIssue("not_ready", str(exc), transient=True) from exc
    down = [s["label"] for s in listed if s["status"] != "healthy"]
    if down or not listed:
        raise BackupIssue(
            "not_ready",
            "These services are not answering, so a backup would be incomplete: "
            + (", ".join(down[:4]) or "all of them") + ".",
            transient=True,
        )
    # No repository: a copy made on this computer and used at once (a
    # branch). It is never sealed or stored, so it needs no keys.
    if repo is not None and not sealing.ready(store.root):
        raise BackupIssue(
            sealing.KeyIssue.code,
            "This installation has no recovery key yet. Set it up under Backups & Recovery, Overview.",
        )
    if repo is not None:
        try:
            repository.confirm(store.root, repo)
        except repository.Unavailable as exc:
            raise BackupIssue(exc.code, str(exc), transient=not isinstance(exc, repository.Misconfigured)) from exc
    try:
        out = run(
            path, project, PSQL + ["-f", "-"], timeout=40, error="The database did not answer.",
            data=(
                b"SELECT current_setting('server_version_num') || chr(9) || pg_database_size('postgres')"
                b" || chr(9) || (SELECT coalesce(sum((metadata->>'size')::bigint), 0) FROM storage.objects)"
                b" || chr(9) || (SELECT count(*) FROM storage.objects);\n"
            ),
        ).decode("utf8", "replace").strip().split("\t")
        version, database, stored, count = (int(v) for v in out)
        tool = run(
            path, project, ["exec", "-T", "db", "pg_dump", "--version"], timeout=30,
            error="The database's export tool did not answer.",
        ).decode("utf8", "replace")
    except (ProvisionError, ValueError) as exc:
        raise BackupIssue("not_ready", "The project's database did not answer.", transient=True) from exc
    found = re.search(r"\)\s+(\d+)", tool)
    if not found or int(found[1]) != version // 10000:
        raise BackupIssue("tools", "The database's export tool does not match the database.")
    # The export, the packed files and their sealed copies share the work
    # folder for a moment. The database's size on disk bounds its export.
    wanted = 2 * (database + stored) + (64 << 20)
    work.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(work).free < wanted:
        raise BackupIssue(
            "no_space", "This computer has too little free space to prepare the backup (about %d MB is needed)."
            % (wanted >> 20),
        )
    room = repo.free() if repo is not None else None
    if room is not None and room < database + stored + (16 << 20):
        raise BackupIssue("no_space", 'The repository "%s" has too little free space for this backup.' % repo.name)
    return config, {"postgres": version, "databaseBytes": database, "fileBytes": stored, "files": count}


def create(
    store, project, repo, work, reporter=None, *, set_id=None, run=compose, stream=compose_to_file, connect=None
):
    """Back a project up into the repository. Returns the published manifest.

    `work` is this attempt's own folder; nothing outside it and the set's own
    place in the repository is written. The caller holds the project's lock,
    and names the set if it wants to know the name before the set exists.
    """
    reporter = reporter or Quiet()
    set_id = set_id or new_set()
    prefix(project["ref"], set_id)
    got = gather(store, project, repo, work, reporter, run=run, stream=stream, connect=connect)
    return ship(store, project, repo, work, reporter, set_id, got)


def gather(store, project, repo, work, reporter, *, run=compose, stream=compose_to_file, connect=None, files=True):
    """Read the project at one moment into `work`/plain: the database's
    export, its roles, the stored files in parts, the configuration and what
    a restored copy must look like. Returns what the manifest says of it.
    With `files` false the stored files are left where they are (a branch
    that takes the structure only)."""
    connect = connect or administrator
    path = directory(store.root, project)
    plain, sealed = work / "plain", work / "sealed"

    reporter.step("preflight")
    config, sizes = preflight(store, project, repo, work, run=run)
    for folder in (plain, sealed, plain / "files"):
        folder.mkdir(parents=True, exist_ok=True)
    checkpoint(reporter)

    reporter.step("snapshot")
    try:
        db = connect(project, config)
    except psycopg.Error as exc:
        raise BackupIssue("not_ready", "The project's database did not accept a connection.", transient=True) from exc
    try:
        try:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            snapshot = scalar(db, "SELECT pg_export_snapshot()")
            moment = scalar(db, "SELECT to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS\"+00:00\"')")
            position = scalar(db, "SELECT pg_current_wal_lsn()::text")
            expected = describe(db)
        except psycopg.Error as exc:
            raise BackupIssue("snapshot", "The database could not give a consistent snapshot.", transient=True) from exc
        reporter.say(
            "Snapshot taken: %d tables, %d accounts, %d files"
            % (len(expected["tables"]), expected["users"]["count"], len(expected["objects"]))
        )
        checkpoint(reporter)

        reporter.step("database")
        # One export of the whole database, read at the snapshot above.
        try:
            stream(
                path, project,
                ["exec", "-T", "db", "pg_dump", "-U", "supabase_admin", "-d", "postgres", "--format=custom",
                 "--no-password", "--snapshot=" + snapshot, "--lock-wait-timeout=12s"],
                plain / "database.dump", timeout=6 * 3600, error="export",
            )
            roles = run(
                path, project,
                ["exec", "-T", "db", "pg_dumpall", "-U", "supabase_admin", "--roles-only", "--no-role-passwords"],
                timeout=120, error="roles",
            )
        except ProvisionError as exc:
            raise BackupIssue(
                "export", "The database export did not finish. Check the project's database and try again.",
                component="database", transient=True,
            ) from exc
        (plain / "roles.sql").write_bytes(roles)
        reporter.count(databaseBytes=os.path.getsize(plain / "database.dump"))
        checkpoint(reporter)

        if not files:
            expected["objects"] = []
        else:
            reporter.step("files")
        service = file_service(project, config)
        objects, done, size, failed = expected["objects"], 0, 0, []
        reporter.count(files=0, filesTotal=len(objects), fileBytes=0)
        with ThreadPoolExecutor(max_workers=4) as pool:
            for item, (sha, why) in zip(objects, pool.map(lambda o: take_file(service, plain / "files", o), objects)):
                done += 1
                if sha is None:
                    failed.append(why)
                else:
                    item["sha256"] = sha
                    size += item["size"]
                if done % 25 == 0 or done == len(objects):
                    reporter.count(files=done, filesTotal=len(objects), fileBytes=size)
                    if reporter.stop_asked():
                        break
        checkpoint(reporter)
        if failed:
            raise BackupIssue(
                "files_unreadable",
                "%d of %d stored files could not be copied. The first one %s. Nothing was published."
                % (len(failed), len(objects), failed[0]),
                component="files", transient=True,
            )
    finally:
        # The snapshot is held until the export and the listing are both done.
        try:
            db.close()
        except psycopg.Error:
            pass
    # Every file read must still be the version the snapshot named.
    try:
        with connect(project, config) as later:
            current = {
                (bucket, name): version
                for bucket, name, version in later.execute("SELECT bucket_id, name, version FROM storage.objects")
            }
    except psycopg.Error as exc:
        raise BackupIssue("not_ready", "The project's database stopped answering.", transient=True) from exc
    moved = sum(1 for o in objects if current.get((o["bucket"], o["name"])) != o["version"])
    if moved:
        raise BackupIssue(
            "files_changed",
            "%d stored files were replaced or removed while the backup ran, so the files and the "
            "database would not be from the same moment. Nothing was published. Try again." % moved,
            component="files", transient=True,
        )
    parts, held = pack(plain / "files", {o["sha256"] for o in objects}, plain)
    shutil.rmtree(plain / "files", ignore_errors=True)
    expected["parts"] = held
    checkpoint(reporter)

    reporter.step("config")
    functions, skipped = pack_folder(path, plain / "config.tar")
    (plain / "expectations.json").write_bytes(sealing.canonical(expected))
    checkpoint(reporter)
    return {
        "parts": parts, "snapshot": {"time": moment, "position": position}, "postgres": sizes["postgres"],
        "images": images(path), "functions": functions, "leftOut": skipped[:50],
        "counts": {
            "tables": len(expected["tables"]),
            "rows": sum(t["rows"] for t in expected["tables"].values()),
            "accounts": expected["users"]["count"],
            "buckets": len(expected["buckets"]),
            "files": len(objects),
            "fileBytes": sum(o["size"] for o in objects),
        },
    }


def ship(store, project, repo, work, reporter, set_id, got):
    """Seal what was gathered, send it, read it back, and only then publish
    the signed manifest that makes it a recovery set."""
    where = prefix(project["ref"], set_id)
    plain, sealed = work / "plain", work / "sealed"
    parts = got["parts"]
    reporter.step("transfer")
    components = (
        ("database", True, ["database.dump"]),
        ("roles", True, ["roles.sql"]),
        ("files", True, parts),
        ("configuration", True, ["config.tar"]),
        ("expectations", True, ["expectations.json"]),
    )
    artifacts, total = {}, 0
    try:
        for component, _, names in components:
            for name in names:
                plain_sha, plain_size = digest(plain / name)
                key = sealing.seal(store.root, plain / name, sealed / (name + ".age"))
                (plain / name).unlink()
                sha, size = digest(sealed / (name + ".age"))
                artifacts[name + ".age"] = {
                    "component": component, "size": size, "sha256": sha,
                    "plainSize": plain_size, "plainSha256": plain_sha,
                }
                total += size
        sent = 0
        for name in artifacts:
            checkpoint(reporter)
            repo.put(where + name, sealed / name)
            sent += artifacts[name]["size"]
            reporter.count(sentBytes=sent, totalBytes=total)
    except sealing.KeyIssue as exc:
        raise BackupIssue(exc.code, str(exc)) from exc
    except repository.Unavailable as exc:
        raise BackupIssue(exc.code, str(exc), transient=not isinstance(exc, repository.Misconfigured)) from exc

    reporter.step("verify")
    try:
        for name, entry in artifacts.items():
            if repo.digest(where + name) != (entry["sha256"], entry["size"]):
                raise BackupIssue(
                    "stored_mismatch",
                    "A stored part of the set did not read back the same (%s). Nothing was published." % entry["component"],
                    component=entry["component"], transient=True,
                )
    except repository.Unavailable as exc:
        raise BackupIssue(exc.code, str(exc), transient=True) from exc
    checkpoint(reporter)

    reporter.step("publish")
    manifest = {
        "format": FORMAT,
        "kind": "project",
        "set": set_id,
        "project": {"ref": project["ref"], "name": project["name"]},
        "created": now(),
        "snapshot": got["snapshot"],
        "consistency": "one database snapshot; every file checked to be the version that snapshot names",
        "coverage": "full",
        "postgres": got["postgres"],
        "versions": {"images": got["images"], "template": PIN, "gateway": GATEWAY_REVISION},
        "key": key,
        "components": [
            {"name": name, "required": required, "artifacts": [n + ".age" for n in names]}
            for name, required, names in components
        ],
        "artifacts": artifacts,
        "summary": got["counts"] | {"functions": got["functions"], "size": total},
        "notRestored": list(NOT_RESTORED),
        "leftOut": got["leftOut"],
    }
    # The last moment the work can be given up without leaving a trace.
    reporter.publishing()
    publish(store.root, repo, manifest)
    reporter.say("Published recovery set " + set_id)
    return manifest


def discard(repo, ref, set_id):
    """Remove what an unfinished backup left in the repository. A set that
    was published is left exactly as it is. Returns whether anything went."""
    where = prefix(ref, set_id)
    try:
        if repo.read(where + "manifest.json", limit=16) is not None:
            return False
        found = repo.list(where.rstrip("/"))
        for name in found:
            repo.remove(name)
        return bool(found)
    except repository.Unavailable:
        return False


def publish(root, repo, manifest):
    """The manifest and its signature, then the entry that lets the set be
    found. Until both are there the set does not exist."""
    ref, set_id = manifest["project"]["ref"], manifest["set"]
    where = prefix(ref, set_id) if manifest["kind"] == "project" else "catalogue/%s/" % set_id
    body = sealing.canonical(manifest)
    try:
        signature = sealing.sign(root, body)
        repo.write(where + "manifest.json", body)
        repo.write(where + "manifest.sig", signature.encode("ascii"))
        entry = {
            "format": FORMAT, "kind": manifest["kind"], "set": set_id, "project": manifest["project"],
            "created": manifest["created"], "snapshot": manifest.get("snapshot", {}).get("time"),
            "size": manifest["summary"]["size"], "coverage": manifest.get("coverage"),
            "manifest": hashlib.sha256(body).hexdigest(), "key": manifest["key"],
        }
        line = sealing.canonical(entry)
        key = index_key(ref, set_id) if manifest["kind"] == "project" else "index/catalogue/%s.json" % set_id
        repo.write(key, sealing.canonical({"entry": entry, "signature": sealing.sign(root, line)}))
    except sealing.KeyIssue as exc:
        raise BackupIssue(exc.code, str(exc)) from exc
    except repository.Unavailable as exc:
        raise BackupIssue(exc.code, str(exc), transient=True) from exc


# ---- Finding and checking sets --------------------------------------------


def listed(repo, signers, ref=None):
    """The sets a repository holds, read from the repository alone, newest
    first. An entry no trusted key signed is listed as untrusted and can be
    neither checked nor restored."""
    found = []
    start = "index/" + ref if ref else "index"
    for key in sorted(repo.list(start), reverse=True):
        raw = repo.read(key, limit=65536)
        try:
            held = json.loads(raw)
            entry, signature = held["entry"], held["signature"]
            trusted = bool(sealing.signed_by(signers, sealing.canonical(entry), signature))
            if not isinstance(entry.get("set"), str) or not isinstance(entry.get("project"), dict):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            found.append({"set": key.rsplit("/", 1)[-1].removesuffix(".json"), "trusted": False, "unreadable": True})
            continue
        found.append(entry | {"trusted": trusted})
    return found


def manifest_of(repo, signers, ref, set_id, *, kind="project"):
    """A set's manifest, once its signature is known to be a trusted one."""
    if not SET.fullmatch(set_id):
        raise BackupIssue("unknown_set", "That is not the name of a recovery set.")
    where = prefix(ref, set_id) if kind == "project" else "catalogue/%s/" % set_id
    try:
        body, signature = repo.read(where + "manifest.json"), repo.read(where + "manifest.sig", limit=4096)
    except repository.Unavailable as exc:
        raise BackupIssue(exc.code, str(exc), transient=True) from exc
    if body is None or signature is None:
        raise BackupIssue("unknown_set", "That recovery set is not in the repository.", component="manifest")
    if not sealing.signed_by(signers, body, signature.decode("ascii", "replace").strip()):
        raise BackupIssue(
            "untrusted_manifest",
            "The set's manifest was changed, or was not signed by a key this installation trusts.",
            component="manifest",
        )
    try:
        manifest = json.loads(body)
        if manifest["format"] != FORMAT or manifest["set"] != set_id or not isinstance(manifest["artifacts"], dict):
            raise ValueError
        for name in manifest["artifacts"]:
            repository.safe(name)
    except (ValueError, KeyError, TypeError, repository.Unavailable) as exc:
        raise BackupIssue(
            "untrusted_manifest", "The set's manifest is not one this version of Velte can read.",
            component="manifest",
        ) from exc
    return manifest, where


def check(repo, signers, ref, set_id, *, kind="project"):
    """Read every stored part of a set back and compare it with the signed
    manifest. Says which component failed, if one did. Needs no reading key."""
    result = {"set": set_id, "checked": now(), "ok": False, "components": []}
    try:
        manifest, where = manifest_of(repo, signers, ref, set_id, kind=kind)
    except BackupIssue as issue:
        if issue.transient:
            raise
        result["components"].append({"name": "manifest", "ok": False, "problem": str(issue), "code": issue.code})
        return result
    result["components"].append({"name": "manifest", "ok": True})
    for component in manifest["components"]:
        problem = None
        for name in component["artifacts"]:
            entry = manifest["artifacts"].get(name)
            try:
                stored = repo.digest(where + name)
            except repository.Unavailable as exc:
                raise BackupIssue(exc.code, str(exc), transient=True) from exc
            if entry is None or stored is None:
                problem = "A stored part is missing (%s)." % name
            elif stored != (entry["sha256"], entry["size"]):
                problem = "A stored part has been changed (%s)." % name
            if problem:
                break
        result["components"].append(
            {"name": component["name"], "ok": not problem} | ({"problem": problem} if problem else {})
        )
    result["ok"] = all(c["ok"] for c in result["components"])
    result["summary"] = manifest["summary"]
    return result


def fetch(repo, signers, identities, ref, set_id, work, reporter=None, *, kind="project"):
    """Bring a set to this computer and open it: every part checked against
    the manifest as stored and again once opened. Returns the manifest and the
    folder holding the opened parts."""
    reporter = reporter or Quiet()
    manifest, where = manifest_of(repo, signers, ref, set_id, kind=kind)
    sealed, plain = work / "sealed", work / "plain"
    for folder in (sealed, plain):
        folder.mkdir(parents=True, exist_ok=True)
    total, got = sum(a["size"] for a in manifest["artifacts"].values()), 0
    for name, entry in manifest["artifacts"].items():
        checkpoint(reporter)
        try:
            there = repo.get(where + name, sealed / name)
        except repository.Unavailable as exc:
            raise BackupIssue(exc.code, str(exc), transient=True) from exc
        if not there or digest(sealed / name) != (entry["sha256"], entry["size"]):
            raise BackupIssue(
                "stored_mismatch",
                "A stored part of the set is missing or has been changed (%s). Nothing was restored." % entry["component"],
                component=entry["component"],
            )
        target = plain / name.removesuffix(".age")
        try:
            sealing.open_sealed(identities, sealed / name, target)
        except sealing.KeyIssue as exc:
            raise BackupIssue(exc.code, str(exc), component=entry["component"]) from exc
        (sealed / name).unlink()
        if digest(target) != (entry["plainSha256"], entry["plainSize"]):
            raise BackupIssue(
                "stored_mismatch", "A part of the set did not open to what was sealed (%s)." % entry["component"],
                component=entry["component"],
            )
        got += entry["size"]
        reporter.count(fetchedBytes=got, totalBytes=total)
    return manifest, plain


def remove(repo, ref, set_id, *, kind="project"):
    """Take a set out of the repository: its entry first, so it stops being
    offered, then its parts. Only retention calls this."""
    where = prefix(ref, set_id) if kind == "project" else "catalogue/%s/" % set_id
    key = index_key(ref, set_id) if kind == "project" else "index/catalogue/%s.json" % set_id
    repo.remove(key)
    for name in repo.list(where.rstrip("/")):
        repo.remove(name)
