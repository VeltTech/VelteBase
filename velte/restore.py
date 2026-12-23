"""Restore a recovery set into a fresh project of its own.

A restore never writes into the project the set came from, or into any
project that already holds something. The destination is a new project, made
the ordinary way, with its own reference, ports, volumes, keys and passwords.
What is put into it:

- every application schema with its tables, rows, sequences, functions,
  triggers, policies, grants and owners, and the tables it publishes;
- the accounts people sign in with, and the storage buckets;
- the policies and triggers the project added to the platform's own tables;
- every stored file, byte for byte, with the owner it had;
- the project's functions and the settings that change how it behaves.

The database goes in as one transaction: all of it or none of it. Then the
restored copy is described the way the source was when the set was made and
the two descriptions are compared. A restore that does not match is reported
as not matching; it is never called a success.
"""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import re
import secrets
import shutil
import tarfile
import time

from filelock import FileLock, Timeout
import psycopg
from psycopg import sql
import requests
from sqlalchemy import select

from . import backup, filecopy, migration
from .backup import BackupIssue, Quiet, checkpoint
from .runtime import (
    CONTROL,
    ProvisionError,
    compose,
    directory,
    invalidate_snapshot,
    ports,
    project_settings,
    service_status,
    url,
    write_settings,
)
from .store import now, projects

# The order a restore is done in, and what each stage is called on screen.
STEPS = (
    ("validate", "Validate set and keys"),
    ("reserve", "Reserve isolated destination"),
    ("database", "Restore database"),
    ("files", "Restore files"),
    ("configure", "Configure services"),
    ("checks", "Run application checks"),
    ("reconcile", "Reconcile"),
    ("report", "Publish report"),
)
# Settings that change how a project behaves and name nothing outside it.
# These follow the set. Addresses, mail and provider settings do not.
CARRIED = (
    "PGRST_DB_SCHEMAS", "PGRST_DB_MAX_ROWS", "PGRST_DB_EXTRA_SEARCH_PATH", "JWT_EXPIRY",
    "DISABLE_SIGNUP", "ENABLE_EMAIL_SIGNUP", "ENABLE_EMAIL_AUTOCONFIRM", "ENABLE_ANONYMOUS_USERS",
    "ENABLE_PHONE_SIGNUP", "ENABLE_PHONE_AUTOCONFIRM", "FUNCTIONS_VERIFY_JWT", "IMGPROXY_AUTO_WEBP",
)
# Settings a restored copy keeps its own of, named in the report when the
# source's differ so someone can decide about them.
KEPT_APART = (
    "SITE_URL", "ADDITIONAL_REDIRECT_URLS", "API_EXTERNAL_URL", "SUPABASE_PUBLIC_URL", "SMTP_HOST",
    "SMTP_PORT", "SMTP_USER", "SMTP_ADMIN_EMAIL", "SMTP_SENDER_NAME", "MAILER_URLPATHS_CONFIRMATION",
    "MAILER_URLPATHS_INVITE", "MAILER_URLPATHS_RECOVERY", "MAILER_URLPATHS_EMAIL_CHANGE",
)
FUNCTION = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
# The kinds of entry a database export lists, longest first, so that the
# first one a line starts with is the whole kind.
KINDS = sorted(
    """
    ACCESS METHOD|ACL|AGGREGATE|BLOB|BLOB METADATA|BLOBS|CAST|CHECK CONSTRAINT|COLLATION|COMMENT|
    CONSTRAINT|CONVERSION|DATABASE|DATABASE PROPERTIES|DEFAULT|DEFAULT ACL|DOMAIN|ENCODING|
    EVENT TRIGGER|EXTENSION|FK CONSTRAINT|FOREIGN DATA WRAPPER|FOREIGN TABLE|FUNCTION|INDEX|
    INDEX ATTACH|LARGE OBJECT|MATERIALIZED VIEW|MATERIALIZED VIEW DATA|OPERATOR|OPERATOR CLASS|
    OPERATOR FAMILY|POLICY|PROCEDURAL LANGUAGE|PROCEDURE|PUBLICATION|PUBLICATION TABLE|
    PUBLICATION TABLES IN SCHEMA|ROW SECURITY|RULE|SCHEMA|SEARCHPATH|SECURITY LABEL|SEQUENCE|
    SEQUENCE OWNED BY|SEQUENCE SET|SERVER|SHELL TYPE|STATISTICS|STATISTICS DATA|STDSTRINGS|
    SUBSCRIPTION|SUBSCRIPTION TABLE|TABLE|TABLE ATTACH|TABLE DATA|TEXT SEARCH CONFIGURATION|
    TEXT SEARCH DICTIONARY|TEXT SEARCH PARSER|TEXT SEARCH TEMPLATE|TRANSFORM|TRIGGER|TYPE|
    USER MAPPING|VIEW
    """.replace("\n", "").split("|"),
    key=lambda kind: -len(kind.strip()),
)
KINDS = [kind.strip() for kind in KINDS]
ENTRY = re.compile(r"(\d+); (\d+) (\d+) (.+)")
SERVICE_SCHEMAS = ("auth", "storage", "realtime")


def entries(listing):
    """The entries of a database export, from its table of contents: each
    with its kind, the schema it belongs to and what it names."""
    found = []
    for line in listing.splitlines():
        match = ENTRY.fullmatch(line.rstrip("\r"))
        if not match or line.startswith(";"):
            continue
        rest = match[4]
        kind = next((k for k in KINDS if rest.startswith(k + " ")), None)
        if kind is None:
            raise BackupIssue(
                "unreadable_export", "The database export lists something this version of Velte does not know.",
                component="database",
            )
        schema, _, named = rest[len(kind) + 1:].partition(" ")
        # The last word is the owner. It is empty for what has none.
        name, _, owner = named.rpartition(" ")
        found.append({"line": line.rstrip("\r"), "id": match[1], "kind": kind, "schema": schema, "name": name, "owner": owner})
    return found


# What an export holds that is data rather than structure.
DATA_KINDS = ("TABLE DATA", "SEQUENCE SET", "BLOB", "BLOBS", "BLOB DATA", "LARGE OBJECT")


def chosen(found, schemas, present, *, structure_only=False):
    """Which entries of an export a restore puts back.

    `schemas` are the application's own. `present` is what the destination's
    platform tables already carry: (schema, table, name) for each trigger and
    policy, so the platform's own are never made twice. With
    `structure_only`, no rows: tables, functions, policies and grants, and
    the storage buckets' settings, but no accounts and no row of any table."""
    apps, taken = set(schemas), []
    data = {(schema, table) for schema, table in migration.SERVICE_TABLES}
    if structure_only:
        data = {("storage", "buckets")}
    for entry in found:
        kind, schema, name = entry["kind"], entry["schema"], entry["name"]
        if structure_only and kind in DATA_KINDS and schema in apps:
            keep = False
        elif schema in apps:
            keep = True
        elif schema == "-":
            # A schema itself, and what is granted on it or said about it.
            subject = name.removeprefix("SCHEMA ").strip('"')
            keep = (
                kind == "SCHEMA" and name.strip('"') in apps - {"public"}
                or kind in ("ACL", "COMMENT") and name.startswith("SCHEMA ") and subject in apps - {"public"}
                or kind == "ACL" and name == "SCHEMA public"
            )
        elif kind == "TABLE DATA":
            keep = (schema, name.strip('"')) in data
        elif kind in ("TRIGGER", "POLICY") and schema in SERVICE_SCHEMAS:
            table, _, item = name.partition(" ")
            keep = (schema, table.strip('"'), item.strip('"')) not in present
        else:
            keep = False
        if keep:
            taken.append(entry)
    return taken


def restored_name(manifest):
    """What the restored copy is called. The same set always gives the same
    name, so asking twice for one restore makes one project."""
    stamp = manifest["set"][:13]
    when = "%s-%s-%s %s:%s" % (stamp[0:4], stamp[4:6], stamp[6:8], stamp[9:11], stamp[11:13])
    return ("%s (restored %s)" % (manifest["project"]["name"][:40], when))[:70]


def preview(store, repo, signers, readers, ref, set_id):
    """What restoring a set would do, before anything is done: where it comes
    from, what it holds, what it needs, and what stands in the way."""
    manifest, _ = backup.manifest_of(repo, signers, ref, set_id)
    summary, problems = manifest["summary"], []
    wanted = 2 * summary["size"] + 2 * summary["fileBytes"] + (256 << 20)
    free = shutil.disk_usage(store.root).free
    if free < wanted:
        problems.append("This computer has too little free space to restore the set.")
    # Which key the set was sealed for is public; whether a key at hand is
    # that one can be told without opening anything.
    at_hand = [backup.sealing.key_name(str(reader.to_public())) for reader in readers]
    opens = manifest["key"] in at_hand
    if opens:
        key_note = None
    elif not at_hand:
        key_note = "The key that reads this set is kept away from this computer. Choose the recovery kit file to restore it."
    else:
        key_note = (
            "This set was sealed for key %s. The key at hand (%s) is a different one and cannot open it. "
            "Choose the recovery kit that was made for %s." % (manifest["key"], ", ".join(at_hand[:3]), manifest["key"])
        )
    return {
        "set": set_id,
        "manifest": hashlib.sha256(backup.sealing.canonical(manifest)).hexdigest(),
        "source": manifest["project"],
        "snapshot": manifest["snapshot"]["time"],
        "created": manifest["created"],
        "summary": summary,
        "postgres": manifest["postgres"] // 10000,
        "key": manifest["key"],
        "keyOpens": opens,
        "keyNote": key_note,
        "target": {"name": restored_name(manifest), "fresh": True},
        "space": {"needed": wanted, "free": free},
        "notRestored": manifest.get("notRestored", []),
        "problems": problems,
    }


def reserve(store, member, manifest, key, reporter=None, *, drive=None, minutes=40):
    """The project a set is restored into: a new one, made the ordinary way.
    The same key always answers with the same project. Waits until its
    services are up; `drive` is called while waiting, for a caller that has no
    worker running beside it."""
    reporter = reporter or Quiet()
    try:
        target = store.create(member, restored_name(manifest), key)
    except ValueError as exc:
        raise BackupIssue("destination_taken", "That restore was already asked for by someone else.") from exc
    until = time.monotonic() + minutes * 60
    last = None
    while True:
        with store.db.connect() as con:
            row = con.execute(select(projects).where(projects.c.id == target["id"])).mappings().first()
        if row is None:
            raise BackupIssue("destination_failed", "The destination project was deleted before the restore began.")
        if row["state"] == "ready":
            return row
        if row["state"] in ("failed", "paused", "pausing", "deleting"):
            raise BackupIssue(
                "destination_failed",
                "The destination project did not start (%s). Delete it, then restore again." % row["step"],
            )
        if row["step"] != last:
            last = row["step"]
            reporter.say("Destination: " + last)
        if time.monotonic() > until:
            raise BackupIssue(
                "destination_failed", "The destination project did not start in time. Check that a worker is running.",
                transient=True,
            )
        checkpoint(reporter)
        if drive:
            drive()
        time.sleep(2)


def unsealed_safely(archive, folder, wanted=None):
    """Unpack one of a set's archives of files named by their SHA-256."""
    found = backup.members(archive)
    for member in found:
        if not re.fullmatch(r"[0-9a-f]{64}", member.name):
            raise BackupIssue(
                "unsafe_archive", "The recovery set's files are not packed the way Velte packs them.",
                component="files",
            )
    with tarfile.open(archive, "r:") as bundle:
        for member in found:
            if wanted is None or member.name in wanted:
                with bundle.extractfile(member) as source, open(folder / member.name, "wb") as out:
                    shutil.copyfileobj(source, out, 1 << 20)


def prepare(db, expected):
    """Make the fresh project ready to take the set: remove the sample table,
    bucket and policies every new project starts with (the set brings its own
    if the source kept them), and make the roles and extensions the set's
    objects are owned by, granted to and built on. Returns what to report."""
    notes = {"roles": [], "loginRoles": [], "extensions": [], "extensionsLeftOff": []}
    with db.transaction():
        db.execute("SET LOCAL storage.allow_delete_query = 'true'")
        db.execute("DROP TABLE IF EXISTS public.pilot_jobs")
        db.execute("DELETE FROM storage.objects WHERE bucket_id = 'pilot-files'")
        db.execute("DELETE FROM storage.buckets WHERE id = 'pilot-files'")
        db.execute("DROP POLICY IF EXISTS pilot_files_owner ON storage.objects")
        db.execute("DROP POLICY IF EXISTS pilot_private_channels ON realtime.messages")
        have = {name for (name,) in db.execute("SELECT rolname FROM pg_roles")}
        custom = {role[0]: role for role in backup.custom_roles(expected)}
        for name, (_, can_login, inherit) in sorted(custom.items()):
            if name in have:
                continue
            db.execute(
                sql.SQL("CREATE ROLE {} NOLOGIN " + ("INHERIT" if inherit else "NOINHERIT")).format(sql.Identifier(name))
            )
            notes["roles"].append(name)
            if can_login:
                notes["loginRoles"].append(name)
        already = {
            tuple(row)
            for row in db.execute(
                "SELECT r.rolname, m.rolname FROM pg_auth_members a JOIN pg_roles r ON r.oid = a.roleid"
                " JOIN pg_roles m ON m.oid = a.member"
            )
        }
        for role, member in expected.get("memberships", []):
            if (role in custom or member in custom) and (role, member) not in already:
                db.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(role), sql.Identifier(member)))
        wanted = {name: schema for name, schema, _ in expected["extensions"]}
        available = {name for (name,) in db.execute("SELECT name FROM pg_available_extensions")}
        places = {name for (name,) in db.execute("SELECT nspname FROM pg_namespace")}
        # Some extensions (pgmq, for one) keep themselves in a schema of their
        # own and make it when they are turned on. Its absence from a fresh
        # project is no reason to refuse; asking for it by name would be,
        # because PostgreSQL wants a schema that is named to be there already.
        own = dict(
            db.execute(
                "SELECT v.name, v.schema FROM pg_available_extension_versions v"
                " JOIN pg_available_extensions a ON a.name = v.name AND a.default_version = v.version"
                " WHERE v.schema IS NOT NULL AND NOT v.relocatable"
            )
        )
        made = {schema for name, schema in wanted.items() if own.get(name) == schema}
        enable, blocked = migration.extension_plan(wanted, migration.extensions(db), available, places | made)
        blocked += [name for name, schema in enable if schema not in places and own.get(name) != schema]
        enable = [pair for pair in enable if pair[0] not in blocked]
        # The platform's own extensions (scheduled jobs, GraphQL and the rest)
        # are left alone when a project is brought in from somewhere else. A
        # restore builds the same project on the same platform, so one the
        # original had on is turned on again where this project has it: what
        # the set's own objects are built on is there, and the copy answers
        # the way the original did. Their rows (jobs, queued requests) are
        # not part of a set; the manifest says so.
        on = migration.extensions(db)
        platform = [
            (name, schema) for name, schema in sorted(wanted.items())
            if name in migration.CLOUD_ONLY and name not in on and name in available
            and (schema in places or own.get(name) == schema)
        ]
        if blocked:
            blocked = sorted(blocked)
            raise BackupIssue(
                "extension_missing",
                "The set needs database extensions this project cannot turn on: " + ", ".join(blocked[:8]) + ".",
                component="database",
            )
        for name, schema in enable:
            if own.get(name) == schema:
                db.execute(sql.SQL("CREATE EXTENSION IF NOT EXISTS {}").format(sql.Identifier(name)))
            else:
                db.execute(
                    sql.SQL("CREATE EXTENSION IF NOT EXISTS {} WITH SCHEMA {}").format(
                        sql.Identifier(name), sql.Identifier(schema)
                    )
                )
            notes["extensions"].append(name)
        for name, schema in platform:
            try:
                with db.transaction():
                    if own.get(name) == schema:
                        db.execute(sql.SQL("CREATE EXTENSION IF NOT EXISTS {}").format(sql.Identifier(name)))
                    else:
                        db.execute(
                            sql.SQL("CREATE EXTENSION IF NOT EXISTS {} WITH SCHEMA {}").format(
                                sql.Identifier(name), sql.Identifier(schema)
                            )
                        )
                notes["extensions"].append(name)
            except psycopg.Error:
                # Not a reason to stop: nothing the set carries is in it, and
                # the report names what was left off.
                notes["extensionsLeftOff"].append(name)
    return notes


def present(db):
    """The triggers and policies the destination's platform tables carry."""
    found = {
        tuple(row)
        for row in db.execute(
            "SELECT n.nspname, c.relname, t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid"
            " JOIN pg_namespace n ON n.oid = c.relnamespace WHERE NOT t.tgisinternal AND n.nspname = ANY(%s)",
            (list(SERVICE_SCHEMAS),),
        )
    }
    found |= {
        tuple(row)
        for row in db.execute(
            "SELECT schemaname, tablename, policyname FROM pg_policies WHERE schemaname = ANY(%s)",
            (list(SERVICE_SCHEMAS),),
        )
    }
    return found


def stopped_at(detail):
    """What a failed database restore may say of itself: the object it
    stopped at, which the export's own listing names. Never the statement,
    and never a row."""
    found = re.search(r"from TOC entry \d+; \d+ \d+ ([^\r\n]{1,160})", detail or "")
    return found[1].rsplit(" ", 1)[0] if found else None


def restore_database(
    path, target, dump, work, schemas, db, *, run=compose, stream=backup.compose_to_file, log=None, structure_only=False
):
    """Put the chosen entries of the export into the destination, as one
    transaction. Returns how many entries went in. What the database's own
    tool says when it stops is kept in `log`, a file on this computer for
    whoever runs it; it can quote a statement, so it is never shown."""
    try:
        listing = work / "export.list"
        stream(
            path, target, ["exec", "-T", "db", "pg_restore", "--list"], listing, source=dump,
            timeout=900, error="list",
        )
        taken = chosen(
            entries(listing.read_text(encoding="utf8", errors="replace")), schemas, present(db),
            structure_only=structure_only,
        )
        inside = "/tmp/velte-restore-%s.list" % secrets.token_hex(8)
        run(
            path, target, ["exec", "-T", "db", "sh", "-c", "cat > " + inside],
            data=("\n".join(entry["line"] for entry in taken) + "\n").encode("utf8"), timeout=60, error="list",
        )
    except ProvisionError as exc:
        raise BackupIssue(
            "restore_failed", "The database export could not be read by the destination's database.",
            component="database",
        ) from exc
    try:
        stream(
            path, target,
            # The platform's own tables are already there with their links to
            # each other, and an export lists table contents by name, not by
            # which depends on which. So the rows go in the way a replica
            # takes them: without firing triggers. The rows are one snapshot
            # of a database that enforced those links, every link the set's
            # own tables declare is checked when it is made, and the accounts
            # are checked below.
            ["exec", "-T", "-e", "PGOPTIONS=-c session_replication_role=replica", "db", "pg_restore",
             "-U", "supabase_admin", "-d", "postgres", "--no-password",
             "--exit-on-error", "--single-transaction", "--use-list=" + inside],
            work / "restore.out", source=dump, timeout=12 * 3600, error="restore",
        )
    except ProvisionError as exc:
        where = stopped_at(getattr(exc, "detail", ""))
        if log is not None:
            try:
                log.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                log.write_text(getattr(exc, "detail", "") or "The tool said nothing.", encoding="utf8")
            except OSError:
                pass
        raise BackupIssue(
            "restore_failed",
            "The database restore stopped%s. It runs as one transaction, so the destination's "
            "database is as it was before." % (" at " + where if where else ""),
            component="database",
        ) from exc
    finally:
        try:
            run(path, target, ["exec", "-T", "db", "rm", "-f", inside], timeout=30, error="tidy")
        except ProvisionError:
            pass
    loose = backup.scalar(
        db,
        "SELECT (SELECT count(*) FROM auth.identities i WHERE NOT EXISTS (SELECT FROM auth.users u WHERE u.id = i.user_id))"
        " + (SELECT count(*) FROM auth.mfa_factors f WHERE NOT EXISTS (SELECT FROM auth.users u WHERE u.id = f.user_id))",
    )
    if loose:
        raise BackupIssue(
            "restore_failed", "The restored accounts do not fit together. The destination should be deleted.",
            component="accounts",
        )
    return len(taken)


def match_grants(db, wanted, schemas):
    """Take away what the destination grants the API roles beyond what the
    source did. A new project gives those roles every new table by default,
    and an export says what was granted, never what was taken away; without
    this a table the source had closed to visitors would come back open.
    Nothing is ever granted here. Returns how many grants were removed."""
    wanted = {tuple(row) for row in wanted}
    with db.transaction():
        db.execute("SET LOCAL search_path = pg_catalog")
        extra = sorted(migration.api_grants(db, schemas) - wanted)
        # The backup's own column grants, which the revokes below would wipe.
        columns = migration.column_grants(db, schemas)
        for kind, name, role, privilege, grantable in extra:
            option = "GRANT OPTION FOR " if grantable and (kind, name, role, privilege, False) in wanted else ""
            # The names are regclass and regprocedure text from this server,
            # rendered with a fixed search path, as in migration.match_grants.
            db.execute(
                sql.SQL("REVOKE {}{} ON {} {} FROM {}").format(
                    sql.SQL(option), sql.SQL(privilege), sql.SQL(kind), sql.SQL(name),
                    sql.SQL("PUBLIC") if role == "PUBLIC" else sql.Identifier(role),
                )
            )
        migration.keep_column_grants(db, columns, schemas)
    return len(extra)


def match_defaults(db, expected):
    """Give postgres's future objects the default grants the set records,
    as migration.match_default_privileges does for an import. A set made
    before these were recorded leaves them as they are. Returns how many
    changes were made."""
    if "default_privileges" not in expected:
        return 0
    with db.transaction():
        db.execute("SET LOCAL search_path = pg_catalog")
        return migration.match_default_privileges(
            db, expected["default_privileges"], expected["schemas"]
        )


def put_file(service, folder, item, tries=3):
    """Store one file in the destination and read it back. Returns why it
    could not be stored, or None."""
    source = folder / item["sha256"]
    for turn in range(tries):
        try:
            with open(source, "rb") as kept:
                service.write(
                    item["bucket"], item["name"], filecopy.Sized(kept, item["size"]) if item["size"] else b"", item["sha256"],
                    kind=item.get("kind"), cache=item.get("cache"),
                )
            if filecopy.taken(service.read(item["bucket"], item["name"])) != (item["sha256"], item["size"]):
                return "did not read back the same"
            return None
        except filecopy.Answer as said:
            if said.status < 500 and said.status != 429 or turn == tries - 1:
                return "was refused (%s %s)" % (said.status, said.code)
        except (requests.RequestException, OSError) as trouble:
            if turn == tries - 1:
                return "could not be stored (%s)" % type(trouble).__name__
        time.sleep(0.5 * 2**turn)
    return "could not be stored"


def restore_files(target, config, plain, work, expected, db, reporter):
    """Every stored file, to the bucket and name it had, then the owner and
    dates it had, which the file service does not take from an upload."""
    objects = expected["objects"]
    folder = work / "files"
    folder.mkdir(exist_ok=True)
    for part in sorted(set(expected.get("parts", {}).values())):
        unsealed_safely(plain / part, folder)
        (plain / part).unlink()
    missing = [o for o in objects if not (folder / o["sha256"]).is_file()]
    if missing:
        raise BackupIssue(
            "stored_mismatch", "%d files the set lists are not in it. Nothing more was restored." % len(missing),
            component="files",
        )
    service = backup.file_service(target, config)
    done, size, failed = 0, 0, []
    reporter.count(files=0, filesTotal=len(objects), fileBytes=0)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for item, why in zip(objects, pool.map(lambda o: put_file(service, folder, o), objects)):
            done += 1
            size += item["size"]
            if why:
                failed.append(why)
            if done % 25 == 0 or done == len(objects):
                reporter.count(files=done, filesTotal=len(objects), fileBytes=size)
                if reporter.stop_asked():
                    break
    checkpoint(reporter)
    if failed:
        raise BackupIssue(
            "files_unwritable",
            "%d of %d files could not be restored. The first one %s." % (len(failed), len(objects), failed[0]),
            component="files", transient=True,
        )
    with db.transaction():
        # The file service stamps every change with the time it was made.
        # These are the times and owners the files had.
        db.execute("SET LOCAL session_replication_role = replica")
        with db.cursor() as cursor:
            cursor.executemany(
                "UPDATE storage.objects SET owner = %s::uuid, owner_id = %s, user_metadata = %s::jsonb,"
                " created_at = %s::timestamptz, updated_at = %s::timestamptz WHERE bucket_id = %s AND name = %s",
                [
                    (
                        o["owner"], o["owner_id"],
                        None if o["user_metadata"] is None else json.dumps(o["user_metadata"]),
                        o["created"], o["updated"], o["bucket"], o["name"],
                    )
                    for o in objects
                ],
            )
    shutil.rmtree(folder, ignore_errors=True)
    return len(objects), size


def configure(path, target, archive, *, run=compose):
    """The project's functions, and the settings that change how it behaves.
    Keys, passwords, addresses and mail settings stay the destination's own.
    Returns what was done, by name. No value is returned or written down."""
    found = backup.members(archive)
    done = {"functions": [], "settings": [], "keptApart": []}
    changed_functions = False
    theirs = {}
    with tarfile.open(archive, "r:") as bundle:
        for member in found:
            parts = member.name.split("/")
            if member.name == ".env":
                text = bundle.extractfile(member).read(1 << 20).decode("utf8", "replace")
                theirs = dict(
                    line.split("=", 1) for line in text.splitlines() if re.match(r"^[A-Z][A-Z0-9_]*=", line)
                )
            if parts[:2] != ["volumes", "functions"] or len(parts) < 4 or parts[2] == "main":
                continue
            if not FUNCTION.fullmatch(parts[2]):
                continue
            place = path.joinpath(*parts)
            body = bundle.extractfile(member).read()
            if not place.is_file() or place.read_bytes() != body:
                place.parent.mkdir(parents=True, exist_ok=True)
                place.write_bytes(body)
                changed_functions = True
            if parts[2] not in done["functions"]:
                done["functions"].append(parts[2])
    ours = project_settings(path)
    apply = {
        name: theirs[name]
        for name in CARRIED
        if name in theirs and theirs[name] != ours.get(name, "") and not CONTROL.search(theirs[name])
    }
    done["keptApart"] = [name for name in KEPT_APART if name in theirs and theirs[name] != ours.get(name, "")]
    try:
        if apply:
            write_settings(path, apply)
            done["settings"] = sorted(apply)
            # Docker recreates only this project's services whose settings changed.
            run(
                path, target, ["up", "-d", "--wait", "--wait-timeout", "240"], timeout=600,
                error="The destination's services did not restart with the restored settings.",
            )
        elif changed_functions:
            run(path, target, ["restart", "functions"], timeout=180, error="The functions service did not restart.")
    except ProvisionError as exc:
        raise BackupIssue("configure_failed", str(exc), component="configuration", transient=True) from exc
    finally:
        invalidate_snapshot()
    done["functions"].sort()
    return done


def application_checks(store, target, config, expected):
    """Ask the restored copy the questions someone using it would: is each
    service up, does it answer with its own keys, does it refuse a stranger,
    does a stored file come back the same. Each answer is a line of the report."""
    found = []

    def check(name, ok, detail=""):
        found.append({"name": name, "ok": bool(ok), "detail": detail})

    until = time.monotonic() + 180
    while True:
        try:
            listed = service_status(store.root, target) or []
        except ProvisionError:
            listed = []
        down = [s["label"] for s in listed if s["status"] != "healthy"]
        if listed and not down or time.monotonic() > until:
            break
        invalidate_snapshot()
        time.sleep(3)
    check("Every service is running", listed and not down, ", ".join(down))
    base, anon, admin = url(target), config["ANON_KEY"], config["SERVICE_ROLE_KEY"]
    with requests.Session() as http:
        http.trust_env = False

        def get(where, key, **extra):
            try:
                return http.get(
                    base + where, headers={"apikey": key, "Authorization": "Bearer " + key},
                    timeout=20, allow_redirects=False, **extra,
                )
            except requests.RequestException:
                return None

        answer = get("/auth/v1/health", anon)
        check("Sign-in service answers", answer is not None and answer.status_code == 200)
        answer = get("/rest/v1/", admin)
        check("Data API answers with the project's own key", answer is not None and answer.status_code == 200)
        try:
            bare = http.get(base + "/rest/v1/", timeout=20, allow_redirects=False)
            check("Data API refuses a request with no key", bare.status_code in (401, 403))
        except requests.RequestException:
            check("Data API refuses a request with no key", False)
        answer = get("/auth/v1/admin/users?per_page=1", admin)
        check("Accounts can be listed by the project's administrator", answer is not None and answer.status_code == 200)
        private = {b[0] for b in expected["buckets"] if not b[2]}
        sample = [o for o in expected["objects"] if filecopy.carriable(o["name"])][:5]
        same = 0
        for item in sample:
            where = "/storage/v1/object/%s/%s" % (item["bucket"], requests.utils.quote(item["name"], safe="/"))
            answer = get(where, admin, stream=True)
            if answer is not None and answer.status_code == 200:
                digest = hashlib.sha256()
                for block in answer.iter_content(1 << 20):
                    digest.update(block)
                same += digest.hexdigest() == item["sha256"]
        if sample:
            check("Stored files download the same", same == len(sample), "%d of %d sampled" % (same, len(sample)))
        guarded = next((o for o in sample if o["bucket"] in private), None)
        if guarded:
            where = "/storage/v1/object/%s/%s" % (guarded["bucket"], requests.utils.quote(guarded["name"], safe="/"))
            answer = get(where, anon)
            check("A private file is refused to someone not signed in", answer is not None and answer.status_code >= 400)
    for label, port in (("session", ports(target["id"])[1]), ("transaction", ports(target["id"])[2])):
        try:
            address = migration.destination(target, config) | {"port": port}
            with psycopg.connect(**address) as db:
                ok = db.execute("SELECT 1").fetchone()[0] == 1
        except psycopg.Error:
            ok = False
        check("Database answers through the %s pooler" % label, ok)
    return found


def restore_set(
    store, repo, signers, readers, ref, set_id, work, reserve_target, reporter=None, *,
    done=None, run=compose, stream=backup.compose_to_file, connect=backup.administrator,
):
    """Restore a set into the project `reserve_target(manifest)` answers
    with. Returns the report. `done` remembers which stages finished, for a
    caller that tries again after an interruption."""
    reporter = reporter or Quiet()
    done = {} if done is None else done
    timings, began = {}, time.monotonic()

    def stage(key):
        reporter.step(key)
        timings[key] = round(time.monotonic() - began, 1)

    stage("validate")
    manifest, plain = backup.fetch(repo, signers, readers, ref, set_id, work, reporter)
    if manifest.get("kind") != "project" or manifest["project"]["ref"] != ref:
        raise BackupIssue("untrusted_manifest", "That set does not belong to this project.", component="manifest")
    try:
        expected = json.loads((plain / "expectations.json").read_bytes())
    except (OSError, ValueError) as exc:
        raise BackupIssue(
            "stored_mismatch", "The set's own description could not be read.", component="expectations"
        ) from exc
    backup.members(plain / "config.tar")
    checkpoint(reporter)

    stage("reserve")
    target = reserve_target(manifest)
    if target["ref"] == ref:
        raise BackupIssue("destination_taken", "A set is never restored over the project it came from.")
    path = directory(store.root, target)
    locks = store.root / "locks"
    locks.mkdir(exist_ok=True)
    try:
        hold = FileLock(str(locks / (target["ref"] + ".lock")), timeout=0)
        hold.acquire()
    except Timeout as exc:
        raise BackupIssue(
            "busy", "The destination project is busy with something else.", transient=True
        ) from exc
    try:
        try:
            config = project_settings(path)
            db = connect(target, config)
            db.autocommit = True
        except (ProvisionError, psycopg.Error) as exc:
            raise BackupIssue(
                "destination_failed", "The destination project's database did not answer.", transient=True
            ) from exc
        try:
            version = backup.scalar(db, "SELECT current_setting('server_version_num')::int")
            if version // 10000 != manifest["postgres"] // 10000:
                raise BackupIssue(
                    "incompatible",
                    "The set was made on PostgreSQL %d and the destination runs PostgreSQL %d. "
                    "Restore into a project on the same major version."
                    % (manifest["postgres"] // 10000, version // 10000),
                )
            versions = backup.images(path)
            drift = sorted(
                name for name, image in manifest["versions"]["images"].items() if versions.get(name) != image
            )
            notes = done.get("notes") or {}
            if not done.get("database"):
                try:
                    migration.check_destination(db)
                except migration.ImportIssue as exc:
                    raise BackupIssue(
                        "destination_taken",
                        "The destination project already holds data. A set is only restored into a fresh project.",
                    ) from exc
                checkpoint(reporter)
                stage("database")
                notes = prepare(db, expected)
                notes["entries"] = restore_database(
                    path, target, plain / "database.dump", work, expected["schemas"], db, run=run, stream=stream,
                    log=store.root / "logs" / ("restore-%s.log" % target["ref"]),
                )
                notes["grantsRemoved"] = match_grants(db, expected["grants"], expected["schemas"])
                notes["defaultsChanged"] = match_defaults(db, expected)
                db.execute("NOTIFY pgrst, 'reload schema'")
                (store.root / "logs" / ("restore-%s.log" % target["ref"])).unlink(missing_ok=True)
                done["database"], done["notes"] = True, notes
            (plain / "database.dump").unlink(missing_ok=True)
            checkpoint(reporter)

            stage("files")
            files, size = restore_files(target, config, plain, work, expected, db, reporter)
            checkpoint(reporter)

            stage("configure")
            settings = configure(path, target, plain / "config.tar", run=run)

            stage("checks")
            checks = application_checks(store, target, project_settings(path), expected)

            stage("reconcile")
            try:
                db.close()
                db = connect(target, project_settings(path))
                with db.transaction():
                    db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    actual = backup.describe(db)
            except psycopg.Error as exc:
                raise BackupIssue(
                    "destination_failed", "The restored copy's database stopped answering.", transient=True
                ) from exc
            found = backup.differences(expected, actual)
        finally:
            try:
                db.close()
            except psycopg.Error:
                pass
    finally:
        hold.release()

    stage("report")
    timings["finished"] = round(time.monotonic() - began, 1)
    failed_checks = [c["name"] for c in checks if not c["ok"]]
    return {
        "format": 1,
        "made": now(),
        "set": set_id,
        "manifest": hashlib.sha256(backup.sealing.canonical(manifest)).hexdigest(),
        "source": manifest["project"],
        "snapshot": manifest["snapshot"]["time"],
        "target": {"ref": target["ref"], "name": target["name"]},
        "repository": {"name": repo.name, "distance": repo.distance},
        "restored": {
            "entries": notes.get("entries"), "tables": len(actual["tables"]),
            "rows": sum(t["rows"] for t in actual["tables"].values()), "accounts": actual["users"]["count"],
            "files": files, "fileBytes": size, "functions": settings["functions"],
        },
        "roles": {"made": notes.get("roles", []), "cannotSignIn": notes.get("loginRoles", [])},
        "extensions": notes.get("extensions", []),
        "extensionsLeftOff": notes.get("extensionsLeftOff", []),
        "grantsRemoved": notes.get("grantsRemoved", 0),
        "settings": {"applied": settings["settings"], "keptApart": settings["keptApart"]},
        "versionsDiffer": drift,
        "checks": checks,
        "differences": found,
        "reconciled": not found,
        "ok": not found and not failed_checks,
        "notRestored": manifest.get("notRestored", []),
        "seconds": timings,
    }
