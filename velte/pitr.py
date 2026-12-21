"""Point-in-time recovery of a project's database.

A recovery set holds a project as it was when the set was made. Between
sets, this keeps the database's write-ahead log: every finished piece of it
is copied out of the database, sealed, and stored beside a physical copy of
the database (a base backup). From a base backup and the log after it the
database can be rebuilt as it was at any moment the log covers.

How it is done here, and why:

- The database image has neither pgBackRest nor wal-g, and its access rules
  refuse replication connections, so pg_basebackup cannot be used. Adding a
  tool means another image or a changed service file for every project.
  This uses what PostgreSQL itself has: `archive_command`, and the low-level
  backup calls (pg_backup_start, pg_backup_stop) around a copy of the data
  folder.
- Switching it on writes one settings file into the project's own
  configuration volume and needs the database restarted once. Nothing else
  about the project changes.
- Finished log files wait in that volume until a worker has stored them in
  the repository and read them back. Only then are they removed.

What it recovers is the database only: accounts, rows, policies, the record
of stored files. Stored files' bytes, functions and settings come from a
recovery set. Checking a recovery builds the database in a throwaway
container with no network, asks it what it holds, and removes it.
"""

from datetime import datetime, timezone
import gzip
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

from filelock import FileLock, Timeout
import psycopg
from sqlalchemy import select

from . import backup, repository, sealing
from .backup import BackupIssue, Quiet, checkpoint
from .runtime import ProvisionError, compose, directory, docker_env, project_settings
from .store import now, policies, projects

FORMAT = 1
DATA = "/var/lib/postgresql/data"
CUSTOM = "/etc/postgresql-custom"
SPOOL = CUSTOM + "/velte-wal"
CONF = CUSTOM + "/conf.d/velte-pitr.conf"
KEYFILE = CUSTOM + "/pgsodium_root.key"
# A log file is closed and handed over at least this often while there are changes.
ARCHIVE_TIMEOUT = 60
# How often a worker stores what is waiting, and how old a base backup may get.
SHIP_EVERY = 60
BASE_EVERY = 7 * 86400
KEEP_BASES = 2
SEGMENT = re.compile(r"[0-9A-F]{24}")
WAITING = re.compile(r"[0-9A-F]{24}(?:\.[0-9A-F]{8}\.backup)?|[0-9A-F]{8}\.history")
SEGMENTS_PER_LOG = 256  # 16 MB files in a 4 GB log
# Left out of the copy: PostgreSQL rebuilds or must not reuse them.
LEFT_OUT = (
    "./pg_wal/*", "./postmaster.pid", "./postmaster.opts", "./pg_replslot/*", "./pg_dynshmem/*",
    "./pg_notify/*", "./pg_serial/*", "./pg_snapshots/*", "./pg_stat_tmp/*", "./pg_subtrans/*",
)
clock = time.time


def where(ref, *more):
    if not backup.REF.fullmatch(ref):
        raise BackupIssue("unknown_set", "That is not a project's reference.")
    return "/".join(("pitr", ref) + more)


def following(segment):
    """The name of the log file after this one, on the same timeline."""
    timeline, log, seg = segment[:8], int(segment[8:16], 16), int(segment[16:], 16)
    seg += 1
    if seg == SEGMENTS_PER_LOG:
        log, seg = log + 1, 0
    return "%s%08X%08X" % (timeline, log, seg)


def moment(text):
    """A time as PostgreSQL or a person writes it, as a UTC datetime."""
    try:
        found = datetime.fromisoformat(str(text).strip().replace(" ", "T", 1))
    except ValueError as exc:
        raise BackupIssue("bad_time", "Give the moment as a date and time, such as 2026-12-18T04:30:00+00:00.") from exc
    if found.tzinfo is None:
        raise BackupIssue("bad_time", "Say which time zone the moment is in, such as +00:00.")
    return found.astimezone(timezone.utc)


def stamp(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


# ---- In the project's database ---------------------------------------------


def inside(run, path, project, script, *, user="postgres", timeout=60, error="The database's container did not answer."):
    """Run a fixed script in the database's container. Nothing a person
    typed is ever part of it."""
    return run(
        path, project, ["exec", "-T", "-u", user, "db", "sh", "-s"], data=script.encode("utf8"),
        timeout=timeout, error=error,
    ).decode("utf8", "replace")


def ask(run, path, project, statement, timeout=40):
    return run(
        path, project, backup.PSQL + ["-F", "\t", "-f", "-"], data=statement.encode("utf8"), timeout=timeout,
        error="The database did not answer.",
    ).decode("utf8", "replace").strip("\r\n ")


def status(store, project, *, run=compose):
    """Whether the database is handing its log over, and how that is going."""
    path = directory(store.root, project)
    try:
        row = ask(
            run, path, project,
            "SELECT current_setting('archive_mode'), current_setting('archive_command'), "
            "(SELECT setting FROM pg_settings WHERE name = 'archive_timeout'), coalesce(last_archived_wal, ''), "
            "coalesce(to_char(last_archived_time AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"+00:00\"'), ''), "
            "failed_count, coalesce(last_failed_wal, '') FROM pg_stat_archiver;",
        ).split("\t")
        row += [""] * (7 - len(row))
        waiting = inside(run, path, project, "ls -1 %s 2>/dev/null | wc -l\ntest -f %s && echo set || echo unset\n" % (SPOOL, CONF))
    except ProvisionError as exc:
        raise BackupIssue("not_ready", "The project's database did not answer.", transient=True) from exc
    count, written = waiting.split()[:2]
    return {
        "on": row[0] == "on" and SPOOL in row[1],
        "written": written == "set",
        # Written and not yet in force, or removed and still in force.
        "restartNeeded": (written == "set") != (row[0] == "on" and SPOOL in row[1]),
        "archiveTimeout": int(row[2]), "lastArchived": row[3] or None, "lastArchivedTime": row[4] or None,
        "failed": int(row[5]), "lastFailed": row[6] or None, "waiting": int(count),
    }


def enable(store, project, *, run=compose):
    """Write the settings that make the database hand its log over. They
    take effect when the database is next restarted."""
    path = directory(store.root, project)
    script = """set -e
mkdir -p {spool}
chmod 700 {spool}
cat > {conf}.new <<'VELTE'
# Written by Velte for point-in-time recovery. To turn it off, remove this
# file and restart the database.
archive_mode = on
archive_command = 'test ! -f {spool}/%f && cp %p {spool}/.%f.part && mv {spool}/.%f.part {spool}/%f'
archive_timeout = {timeout}
VELTE
mv {conf}.new {conf}
""".format(spool=SPOOL, conf=CONF, timeout=ARCHIVE_TIMEOUT)
    try:
        inside(run, path, project, script)
    except ProvisionError as exc:
        raise BackupIssue("not_ready", "The settings could not be written into the project's database.", transient=True) from exc
    remember(store, project, pitr=1)
    return status(store, project, run=run)


def disable(store, project, *, run=compose):
    path = directory(store.root, project)
    try:
        inside(run, path, project, "rm -f %s\n" % CONF)
    except ProvisionError as exc:
        raise BackupIssue("not_ready", "The settings could not be removed from the project's database.", transient=True) from exc
    remember(store, project, pitr=0)
    return status(store, project, run=run)


def restart_database(store, project, *, run=compose, wait=180):
    """Restart the project's database, and only that. Its other services
    reconnect by themselves. Returns how long it was away, in seconds."""
    path = directory(store.root, project)
    locks = store.root / "locks"
    locks.mkdir(exist_ok=True)
    try:
        with FileLock(str(locks / (project["ref"] + ".lock")), timeout=0):
            began = time.monotonic()
            try:
                run(path, project, ["restart", "db"], timeout=wait, error="The database did not restart.")
            except ProvisionError as exc:
                raise BackupIssue("not_ready", "The project's database did not restart.") from exc
            until = time.monotonic() + wait
            while time.monotonic() < until:
                try:
                    if ask(run, path, project, "SELECT 1;", timeout=10) == "1":
                        return round(time.monotonic() - began, 1)
                except ProvisionError:
                    pass
                time.sleep(1)
    except Timeout as exc:
        raise BackupIssue("busy", "The project is busy with another operation.", transient=True) from exc
    raise BackupIssue("not_ready", "The project's database did not come back after its restart.")


def remember(store, project, **values):
    with store.db.begin() as con:
        con.execute(
            store.insert_once(
                policies, dict(project_ref=project["ref"], org=project["org"], updated=now()), ["project_ref"]
            )
        )
        con.execute(policies.update().where(policies.c.project_ref == project["ref"]).values(**values))


# ---- Storing -----------------------------------------------------------------


def squeeze(source, target):
    with open(source, "rb") as plain, gzip.open(target, "wb", compresslevel=1) as out:
        shutil.copyfileobj(plain, out, 1 << 20)


def unsqueeze(source, target):
    with gzip.open(source, "rb") as packed, open(target, "wb") as out:
        shutil.copyfileobj(packed, out, 1 << 20)


def stored(root, repo, key, plain, work):
    """Squeeze, seal and store one file, and read it back. Returns what a
    signed record says of it."""
    plain_sha, plain_size = backup.digest(plain)
    packed, sealed = work / (plain.name + ".gz"), work / (plain.name + ".gz.age")
    squeeze(plain, packed)
    name = sealing.seal(root, packed, sealed)
    packed.unlink()
    sha, size = backup.digest(sealed)
    repo.put(key, sealed)
    if repo.digest(key) != (sha, size):
        raise BackupIssue("stored_mismatch", "A stored file did not read back the same.", transient=True)
    sealed.unlink()
    return {"sha256": sha, "size": size, "plainSha256": plain_sha, "plainSize": plain_size, "key": name}


def signed(root, record):
    return sealing.canonical({"entry": record, "signature": sealing.sign(root, sealing.canonical(record))})


def trusted_record(raw, signers):
    """A signed record, if a trusted key signed it. Otherwise None."""
    try:
        held = json.loads(raw)
        if sealing.signed_by(signers, sealing.canonical(held["entry"]), held["signature"]):
            return held["entry"]
    except (ValueError, KeyError, TypeError):
        pass
    return None


def base_backup(store, project, repo, work, reporter=None, *, run=compose, stream=backup.compose_to_file, connect=None):
    """A physical copy of the database, taken while it runs, from which its
    log can be replayed. Returns the published record."""
    reporter = reporter or Quiet()
    connect = connect or backup.administrator
    path, ref = directory(store.root, project), project["ref"]
    if not sealing.ready(store.root):
        raise BackupIssue(sealing.KeyIssue.code, "Set up recovery keys first.")
    found = status(store, project, run=run)
    if not found["on"]:
        raise BackupIssue("pitr_off", "Point-in-time recovery is not switched on for this project's database.")
    try:
        repository.confirm(store.root, repo)
    except repository.Unavailable as exc:
        raise BackupIssue(exc.code, str(exc), transient=not isinstance(exc, repository.Misconfigured)) from exc
    base_id = backup.new_set()
    plain = work / "plain"
    plain.mkdir(parents=True, exist_ok=True)
    try:
        config = project_settings(path)
        db = connect(project, config)
        db.autocommit = True
    except (ProvisionError, psycopg.Error) as exc:
        raise BackupIssue("not_ready", "The project's database did not accept a connection.", transient=True) from exc
    try:
        try:
            version = backup.scalar(db, "SELECT current_setting('server_version_num')::int")
            # The same session must start and stop the backup, so it is held open.
            start = backup.scalar(db, "SELECT pg_backup_start(%s, true)::text", ["velte-" + base_id])
            first = backup.scalar(db, "SELECT pg_walfile_name(%s::pg_lsn)", [start])
            began = backup.scalar(db, "SELECT now()")
        except psycopg.Error as exc:
            raise BackupIssue("snapshot", "The database could not begin a base backup.", transient=True) from exc
        stopped = None
        try:
            excluded = [part for item in LEFT_OUT for part in ("--exclude", item)]
            try:
                stream(
                    path, project, ["exec", "-T", "-u", "postgres", "db", "tar", "-c", "-C", DATA, *excluded, "."],
                    plain / "base.tar", timeout=6 * 3600, error="copy",
                )
            except ProvisionError as exc:
                # A file removed while it was being read is expected of a running
                # database: the log replays over it. Anything else is a failure.
                said = [line for line in getattr(exc, "detail", "").splitlines() if line.strip()]
                if not said or any("No such file" not in line for line in said):
                    raise BackupIssue("export", "The database's files could not be copied.", component="base", transient=True) from exc
            try:
                (plain / "pgsodium_root.key").write_bytes(
                    run(path, project, ["exec", "-T", "-u", "postgres", "db", "cat", KEYFILE], timeout=30, error="key")
                )
            except ProvisionError as exc:
                raise BackupIssue("export", "The database's own encryption key could not be read.", component="base") from exc
            checkpoint(reporter)
        finally:
            try:
                # Waits until the last log file the copy needs has been handed over.
                stopped = db.execute("SELECT lsn::text, labelfile, spcmapfile, now() FROM pg_backup_stop(true)").fetchone()
            except psycopg.Error:
                stopped = None
        if stopped is None:
            raise BackupIssue("snapshot", "The database did not finish the base backup.", transient=True)
        last = backup.scalar(db, "SELECT pg_walfile_name(%s::pg_lsn)", [stopped[0]])
    finally:
        try:
            db.close()
        except psycopg.Error:
            pass
    if (stopped[2] or "").strip():
        raise BackupIssue("unsupported", "This database keeps data outside its data folder, which is not supported.")
    try:
        with tarfile.open(plain / "base.tar") as bundle:
            members = sum(1 for _ in bundle)
    except (tarfile.TarError, OSError) as exc:
        raise BackupIssue("export", "The copy of the database's files is not whole.", component="base", transient=True) from exc
    (plain / "backup_label").write_text(stopped[1], encoding="utf8", newline="\n")
    try:
        artifacts = {
            name + ".gz.age": stored(store.root, repo, where(ref, "base", base_id, name + ".gz.age"), plain / name, work)
            for name in ("base.tar", "backup_label", "pgsodium_root.key")
        }
        for name in ("base.tar", "backup_label", "pgsodium_root.key"):
            (plain / name).unlink()
        record = {
            "format": FORMAT, "kind": "physical", "set": base_id, "project": {"ref": ref, "name": project["name"]},
            "created": now(), "postgres": version, "image": backup.images(path).get("db"),
            "timeline": int(first[:8], 16),
            "start": {"lsn": start, "segment": first, "time": stamp(began)},
            "stop": {"lsn": stopped[0], "segment": last, "time": stamp(stopped[3])},
            "files": members, "artifacts": artifacts, "size": sum(a["size"] for a in artifacts.values()),
            "covers": "database only",
        }
        repo.write(where(ref, "index", base_id + ".json"), signed(store.root, record))
    except sealing.KeyIssue as exc:
        raise BackupIssue(exc.code, str(exc)) from exc
    except repository.Unavailable as exc:
        raise BackupIssue(exc.code, str(exc), transient=True) from exc
    remember(store, project, pitr_base=base_id)
    reporter.say("Base backup %s stored" % base_id)
    return record


def ship(store, project, repo, work, *, run=compose, stream=backup.compose_to_file):
    """Store every finished log file that is waiting, and remove each from
    the database's volume once it has read back the same."""
    path, ref = directory(store.root, project), project["ref"]
    work.mkdir(parents=True, exist_ok=True)
    try:
        before = status(store, project, run=run)
        names = sorted(
            name for name in inside(run, path, project, "ls -1 %s 2>/dev/null || true\n" % SPOOL).split()
            if WAITING.fullmatch(name)
        )
    except ProvisionError as exc:
        raise BackupIssue("not_ready", "The project's database did not answer.", transient=True) from exc
    sent = []
    try:
        for name in names:
            plain = work / name
            try:
                stream(path, project, ["exec", "-T", "-u", "postgres", "db", "cat", "%s/%s" % (SPOOL, name)], plain,
                       timeout=600, error="read")
            except ProvisionError as exc:
                raise BackupIssue("export", "A log file could not be read from the database.", component="wal", transient=True) from exc
            record = stored(store.root, repo, where(ref, "wal", name + ".gz.age"), plain, work)
            plain.unlink()
            record |= {"name": name, "shipped": now()}
            # Everything committed before this moment is in the log files up to this one.
            if name == before["lastArchived"] and before["lastArchivedTime"]:
                record["coversUntil"] = before["lastArchivedTime"]
            repo.write(where(ref, "wal", name + ".json"), signed(store.root, record))
            run(path, project, ["exec", "-T", "-u", "postgres", "db", "rm", "-f", "%s/%s" % (SPOOL, name)], timeout=30,
                error="remove")
            sent.append(record)
    except sealing.KeyIssue as exc:
        raise BackupIssue(exc.code, str(exc)) from exc
    except repository.Unavailable as exc:
        raise BackupIssue(exc.code, str(exc), transient=True) from exc
    except ProvisionError as exc:
        raise BackupIssue("not_ready", "The project's database did not answer.", transient=True) from exc
    covered = [r["coversUntil"] for r in sent if r.get("coversUntil")]
    values = {"pitr_shipped": now(), "pitr_problem": None}
    if covered:
        values["pitr_covers"] = covered[-1]
    if before["failed"] and before["lastFailed"] and before["lastFailed"] > (before["lastArchived"] or ""):
        values["pitr_problem"] = "The database could not hand over its log file %s." % before["lastFailed"]
    remember(store, project, **values)
    return {"shipped": [r["name"] for r in sent], "coversUntil": covered[-1] if covered else None, "waiting": 0}


# ---- Reading back --------------------------------------------------------------


def bases(repo, signers, ref):
    """The base backups a repository holds for a project, newest first."""
    found = []
    for key in sorted(repo.list(where(ref, "index")), reverse=True):
        record = trusted_record(repo.read(key, limit=65536) or b"", signers)
        if record and record.get("kind") == "physical":
            found.append(record)
    return found


def log_files(repo, signers, ref):
    """The stored log files with a trusted record, by name."""
    listing = repo.list(where(ref, "wal"))
    found = {}
    for key in listing:
        if not key.endswith(".json"):
            continue
        name = key.rsplit("/", 1)[-1][:-5]
        if where(ref, "wal", name + ".gz.age") not in listing:
            continue
        record = trusted_record(repo.read(key, limit=8192) or b"", signers)
        if record and record.get("name") == name:
            found[name] = record
    return found


def chain(base, held):
    """The log files after a base backup with none missing between them, in
    order, and the first name that is missing where later ones exist."""
    name, run_ = base["start"]["segment"], []
    while name in held:
        run_.append(name)
        name = following(name)
    later = sorted(n for n in held if SEGMENT.fullmatch(n) and n[:8] == name[:8] and n > name)
    return run_, (name if later else None)


def window(repo, signers, ref):
    """From when to when the database can be rebuilt, for each base backup."""
    held = log_files(repo, signers, ref)
    found = []
    for base in bases(repo, signers, ref):
        run_, gap = chain(base, held)
        until = max((held[n]["coversUntil"] for n in run_ if held[n].get("coversUntil")), default=None)
        whole = base["stop"]["segment"] in run_
        found.append({
            "base": base["set"], "from": base["stop"]["time"] if whole else None,
            "until": until if whole and until and until > base["stop"]["time"] else (base["stop"]["time"] if whole else None),
            "segments": len(run_), "missing": gap, "usable": whole,
        })
    return found


def plan(repo, signers, ref, target):
    """Which base backup and which log files rebuild the database as it was
    at `target`. Refuses, saying why, when the stored log cannot do it."""
    target = moment(target) if not isinstance(target, datetime) else target
    held = log_files(repo, signers, ref)
    found = bases(repo, signers, ref)
    if not found:
        raise BackupIssue("no_base", "There is no base backup of this project's database in the repository.", component="base")
    usable = [b for b in found if moment(b["stop"]["time"]) <= target]
    if not usable:
        raise BackupIssue(
            "before_window",
            "That moment is before the oldest base backup finished (%s). Restore a recovery set instead."
            % found[-1]["stop"]["time"],
            component="base",
        )
    base = usable[0]
    run_, gap = chain(base, held)
    if base["stop"]["segment"] not in run_:
        raise BackupIssue(
            "wal_gap",
            "The log file %s, which the base backup needs to be consistent, is not in the repository. "
            "Nothing was rebuilt." % (gap or following(run_[-1]) if run_ else base["start"]["segment"]),
            component="wal",
        )
    needed, reached = [], None
    for name in run_:
        needed.append(name)
        covers = held[name].get("coversUntil")
        if covers and moment(covers) >= target:
            reached = covers
            break
    if reached is None:
        last = max((held[n]["coversUntil"] for n in run_ if held[n].get("coversUntil")), default=base["stop"]["time"])
        if gap:
            raise BackupIssue(
                "wal_gap",
                "The log file %s is missing from the repository, so the database cannot be rebuilt past %s. "
                "Nothing was rebuilt." % (gap, last),
                component="wal",
            )
        raise BackupIssue(
            "after_window",
            "The stored log reaches %s. That moment is later, so it cannot be rebuilt yet." % last,
            component="wal",
        )
    return {"base": base, "segments": needed, "records": held, "target": target, "coveredUntil": reached}


def fetch(repo, readers, key, record, target, work, component):
    sealed, packed = work / "fetch.age", work / "fetch.gz"
    try:
        there = repo.get(key, sealed)
    except repository.Unavailable as exc:
        raise BackupIssue(exc.code, str(exc), transient=True) from exc
    if not there or backup.digest(sealed) != (record["sha256"], record["size"]):
        raise BackupIssue("stored_mismatch", "A stored file is missing or has been changed (%s). Nothing was rebuilt." % component,
                          component=component)
    try:
        sealing.open_sealed(readers, sealed, packed)
    except sealing.KeyIssue as exc:
        raise BackupIssue(exc.code, str(exc), component=component) from exc
    unsqueeze(packed, target)
    sealed.unlink()
    packed.unlink()
    if backup.digest(target) != (record["plainSha256"], record["plainSize"]):
        raise BackupIssue("stored_mismatch", "A stored file did not open to what was sealed (%s)." % component, component=component)


# ---- Rebuilding, in a throwaway container ---------------------------------------


def docker(*args, timeout=600, data=None, check=True):
    try:
        done = subprocess.run(["docker", *args], input=data, capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BackupIssue("docker", "Docker did not answer while rebuilding the database.", transient=True) from exc
    if check and done.returncode:
        raise BackupIssue("docker", "A step of rebuilding the database failed (docker %s)." % args[0])
    return done


REFUSALS = (
    ("recovery ended before configured recovery target was reached", "target_not_reached"),
    ("could not locate required checkpoint record", "wal_gap"),
    ("WAL ends before end of online backup", "wal_gap"),
    ("invalid checkpoint record", "wal_gap"),
)


def rebuild(store, repo, signers, readers, ref, target, work, *, inspect=None, reporter=None):
    """Rebuild the database as it was at `target` in a container of its own,
    with no network, and say what it holds. The container and its volume are
    removed before this returns. `inspect` may ask the rebuilt database
    questions first."""
    reporter = reporter or Quiet()
    began = time.monotonic()
    found = plan(repo, signers, ref, target)
    base, target = found["base"], found["target"]
    if not base.get("image"):
        raise BackupIssue("incompatible", "The base backup does not say which database image made it.")
    held = work / "held"
    (held / "wal").mkdir(parents=True, exist_ok=True)
    for name in ("base.tar", "backup_label", "pgsodium_root.key"):
        fetch(repo, readers, where(ref, "base", base["set"], name + ".gz.age"), base["artifacts"][name + ".gz.age"],
              held / name, work, "base")
        checkpoint(reporter)
    for name in found["segments"]:
        fetch(repo, readers, where(ref, "wal", name + ".gz.age"), found["records"][name], held / "wal" / name, work, "wal")
        checkpoint(reporter)
    fetched = round(time.monotonic() - began, 1)
    name = "velte-pitr-" + secrets.token_hex(5)
    report = {
        "format": FORMAT, "made": now(), "project": base["project"], "base": base["set"], "target": stamp(target),
        "segments": len(found["segments"]), "coveredUntil": found["coveredUntil"], "covers": "database only",
        "where": "a throwaway container on this computer, with no network",
    }
    docker("volume", "create", "--label", "velte.pitr=1", name)
    try:
        docker("create", "--name", name, "--label", "velte.pitr=1", "--network", "none", "-v", name + ":" + DATA,
               "--entrypoint", "sleep", base["image"], "infinity")
        docker("start", name)
        docker("exec", "-u", "root", name, "sh", "-c", "mkdir -p /pitr/wal && chown postgres %s && chmod 700 %s" % (DATA, DATA))
        for item in ("base.tar", "backup_label", "pgsodium_root.key"):
            docker("cp", str(held / item), "%s:/pitr/%s" % (name, item))
        docker("cp", str(held / "wal") + os.sep + ".", name + ":/pitr/wal/")
        docker("exec", "-u", "root", name, "sh", "-c",
               "cp /pitr/pgsodium_root.key %s && chown postgres %s && chmod 600 %s && rm -f %s && chown -R postgres /pitr"
               % (KEYFILE, KEYFILE, KEYFILE, CONF))
        shutil.rmtree(held, ignore_errors=True)

        said = []

        def start(with_target):
            lines = ["restore_command = 'cp /pitr/wal/%f %p'", "recovery_target_action = 'promote'"]
            if with_target:
                lines += ["recovery_target_time = '%s'" % stamp(target), "recovery_target_inclusive = on"]
            script = (
                "set -e\ncd {data}\nrm -rf ./* ./.[!.]* 2>/dev/null || true\ntar -xf /pitr/base.tar\ncp /pitr/backup_label backup_label\n"
                "mkdir -p pg_wal\nrm -f postmaster.pid postmaster.opts\ntouch recovery.signal\n"
                "cat >> postgresql.auto.conf <<'VELTE'\n{lines}\nVELTE\n"
            ).format(data=DATA, lines="\n".join(lines))
            docker("exec", "-i", "-u", "postgres", name, "sh", "-s", data=script.encode("utf8"))
            docker("exec", "-d", "-u", "postgres", name, "sh", "-c",
                   "postgres -c config_file=/etc/postgresql/postgresql.conf -c listen_addresses= "
                   "-c log_min_messages=warning -c logging_collector=off -c log_destination=stderr > /pitr/server.log 2>&1")
            asked = time.monotonic()
            until = asked + 900
            while time.monotonic() < until:
                up = docker("exec", "-u", "postgres", name, "psql", "-U", "supabase_admin", "-d", "postgres", "-XAtc",
                            "SELECT pg_is_in_recovery()", check=False, timeout=30)
                if up.returncode == 0 and up.stdout.strip() == b"f":
                    return None
                running = docker(
                    "exec", "-u", "postgres", name, "sh", "-c",
                    "kill -0 $(head -1 %s/postmaster.pid 2>/dev/null) 2>/dev/null && echo up || echo down" % DATA,
                    check=False,
                )
                if running.stdout.strip() == b"down" and time.monotonic() - asked < 5:
                    # Not written its process file yet.
                    time.sleep(0.5)
                    continue
                if running.stdout.strip() == b"down":
                    log = docker("exec", name, "cat", "/pitr/server.log", check=False).stdout.decode("utf8", "replace")
                    said.append(log[-6000:])
                    for words, code in REFUSALS:
                        if words in log:
                            return code
                    return "failed"
                time.sleep(1)
            return "timeout"

        def query(statement):
            done = docker("exec", "-i", "-u", "postgres", name, "psql", "-U", "supabase_admin", "-d", "postgres", "-XAtq",
                          "-v", "ON_ERROR_STOP=1", "-f", "-", data=statement.encode("utf8"), check=False, timeout=120)
            if done.returncode:
                raise BackupIssue("rebuilt_query", "The rebuilt database did not answer a question.")
            return done.stdout.decode("utf8", "replace").strip()

        outcome = start(True)
        report["stoppedAt"] = "the moment asked for"
        if outcome == "target_not_reached":
            # Nothing was committed between that moment and the end of the log
            # files fetched, which were chosen to end after it: the end of
            # them is the database as it was at that moment.
            outcome = start(False)
            report["stoppedAt"] = "the end of the stored log, which holds no change after the moment asked for"
        if outcome:
            issue = BackupIssue(
                outcome if outcome == "wal_gap" else "rebuild_failed",
                "PostgreSQL could not rebuild the database from the stored log%s. Nothing was kept."
                % (": a log file it needs is missing or damaged" if outcome == "wal_gap" else ""),
                component="wal",
            )
            # What PostgreSQL said, for the operator's own log. Never shown in the console.
            issue.detail = said[-1] if said else outcome
            raise issue
        report["lastChange"] = query("SELECT coalesce(pg_last_xact_replay_timestamp()::text, '')") or None
        report["tables"] = int(query(
            "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE c.relkind = 'r' AND n.nspname NOT IN ('pg_catalog', 'information_schema')"))
        report["accounts"] = int(query("SELECT count(*) FROM auth.users"))
        report["storedFileRecords"] = int(query("SELECT count(*) FROM storage.objects"))
        if inspect:
            report["inspected"] = inspect(query)
        report["ok"] = True
    finally:
        removed = docker("rm", "-f", name, check=False).returncode == 0
        gone = docker("volume", "rm", "-f", name, check=False).returncode == 0
        shutil.rmtree(held, ignore_errors=True)
        report["removed"] = removed and gone
    report["seconds"] = {"fetch": fetched, "total": round(time.monotonic() - began, 1)}
    return report


# ---- Upkeep -----------------------------------------------------------------------


def prune(store, project, repo, signers):
    """Remove base backups beyond the newest few, and the log before the
    oldest one kept. Nothing is removed from an add-only repository."""
    if not getattr(repo, "may_remove", True):
        return {"bases": 0, "segments": 0}
    ref = project["ref"]
    found = bases(repo, signers, ref)
    keep, drop = found[:KEEP_BASES], found[KEEP_BASES:]
    if not keep:
        return {"bases": 0, "segments": 0}
    oldest = min(b["start"]["segment"] for b in keep)
    gone = 0
    for base in drop:
        repo.remove(where(ref, "index", base["set"] + ".json"))
        for key in repo.list(where(ref, "base", base["set"])):
            repo.remove(key)
    for key in repo.list(where(ref, "wal")):
        name = key.rsplit("/", 1)[-1].split(".")[0]
        if SEGMENT.fullmatch(name) and name[:8] == oldest[:8] and name < oldest:
            repo.remove(key)
            gone += 1
    return {"bases": len(drop), "segments": gone // 2}


_last = {}


def tick(store, *, every=SHIP_EVERY):
    """For every project with point-in-time recovery on: store what is
    waiting, and take a fresh base backup when the newest is old. Called by
    a worker between jobs; safe to call from several."""
    from . import jobs

    if clock() - _last.get(str(store.root), 0) < every:
        return []
    _last[str(store.root)] = clock()
    if not jobs.switched_on() or jobs.recovery_mode(store.root):
        return []
    with store.db.connect() as con:
        rows = con.execute(
            select(projects, policies.c.repository, policies.c.pitr_base)
            .join(policies, policies.c.project_ref == projects.c.ref)
            .where(policies.c.pitr == 1, projects.c.state == "ready")
        ).mappings().all()
    done = []
    locks = store.root / "locks"
    locks.mkdir(exist_ok=True)
    for row in rows:
        work = store.root / "work" / ("pitr-%s-%d" % (row["ref"], os.getpid()))
        try:
            with FileLock(str(locks / ("pitr-" + row["ref"] + ".lock")), timeout=0):
                repo = repository.named(store.root, row["repository"])
                found = status(store, row)
                if not found["on"]:
                    remember(store, row, pitr_problem="Switched on, but the database has not been restarted since.")
                    continue
                newest = row["pitr_base"]
                age = None
                if newest:
                    made = datetime.strptime(newest[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
                    age = clock() - made.timestamp()
                if age is None or age > BASE_EVERY:
                    base_backup(store, row, repo, work)
                    prune(store, row, repo, sealing.trusted(store.root))
                done.append((row["ref"], ship(store, row, repo, work)))
        except Timeout:
            continue
        except (BackupIssue, repository.Unavailable) as issue:
            remember(store, row, pitr_problem=str(issue)[:300])
        finally:
            shutil.rmtree(work, ignore_errors=True)
    return done


def summary(store, ref, policy_row):
    """What the console says about point-in-time recovery for a project,
    from the catalog alone."""
    if not policy_row or not policy_row.get("pitr"):
        return {"state": "off"}
    covers, shipped = policy_row.get("pitr_covers"), policy_row.get("pitr_shipped")
    found = {
        "state": "on", "base": policy_row.get("pitr_base"), "coversUntil": covers, "lastStored": shipped,
        "problem": policy_row.get("pitr_problem"), "covers": "database only",
        # A change waits at most this long before it is in a finished log
        # file, and that long again before a worker has stored it.
        "expectedLagSeconds": ARCHIVE_TIMEOUT + SHIP_EVERY,
    }
    if shipped:
        found["storedAgoSeconds"] = max(0, int(clock() - datetime.fromisoformat(shipped).timestamp()))
        if found["storedAgoSeconds"] > 5 * SHIP_EVERY:
            found["state"] = "behind"
    if policy_row.get("pitr_problem") or not policy_row.get("pitr_base"):
        found["state"] = "attention"
    return found
