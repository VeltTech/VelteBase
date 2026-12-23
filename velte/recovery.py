"""The operator's recovery command, and recovery of the installation itself.

    python manage.py recovery keys | setup-keys | rotate-keys | unlock | lock | adopt-keys
    python manage.py recovery repositories
    python manage.py recovery backup REF            make a recovery set now
    python manage.py recovery verify REF SET        check a stored set
    python manage.py recovery sets [REF]            what a repository holds
    python manage.py recovery restore REF SET --owner EMAIL
    python manage.py recovery catalogue-backup
    python manage.py recovery catalogue-restore --kit FILE
    python manage.py recovery reconcile [--apply]
    python manage.py recovery finish
    python manage.py recovery status

`sets` and `catalogue-restore` need nothing but a repository and the recovery
kit: they are how an installation is found again when the computer that ran
it, and the catalog on it, are gone.

After `catalogue-restore` the installation is in recovery mode. Nothing is
provisioned, upgraded, scheduled or backed up until someone has read what
`reconcile` found, applied it, and said `finish`.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import threading
import time

from sqlalchemy import select, text

from . import backup, jobs, repository, sealing
from .backup import BackupIssue
from .health import worker_online
from .runtime import ProvisionError, directory, docker_snapshot, first_port, ports, work_once
from .store import Store, attempts, catalog_changes, now, orgs, projects, schema, sets, users
from .store import jobs as job_rows

MODE = "recovery-mode"
CATALOGUE = {"ref": "catalogue", "name": "Platform catalogue"}
# How many catalogue sets a repository keeps.
KEEP_CATALOGUES = 14


class RecoveryIssue(Exception):
    """Why a recovery step did not go ahead. Safe to show."""


# ---- The catalog as a recovery set ----------------------------------------


def export_rows(engine, target):
    """Every row of the catalog, table by table, read at one moment. Used
    for a catalog kept in PostgreSQL; the result goes back into either kind."""
    with engine.connect() as con, open(target, "w", encoding="utf8") as out:
        if engine.dialect.name == "postgresql":
            con.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        for table in schema.sorted_tables:
            rows = [dict(row) for row in con.execute(select(table)).mappings()]
            out.write(json.dumps({"table": table.name, "rows": rows}) + "\n")


def import_rows(engine, source):
    """Put exported rows into a catalog that has its tables and no rows."""
    tables = {table.name: table for table in schema.sorted_tables}
    with engine.begin() as con, open(source, encoding="utf8") as lines:
        for table in schema.sorted_tables:
            # A new catalog notes the one-time changes it was made with. The
            # restored catalog's own notes replace them, so a catalog from
            # before a change still has it made when Velte next opens it.
            if table is catalog_changes:
                continue
            if con.execute(select(table).limit(1)).first() is not None:
                raise RecoveryIssue("The catalog to restore into already holds data. Use an empty one.")
        con.execute(catalog_changes.delete())
        for line in lines:
            part = json.loads(line)
            table = tables.get(part["table"])
            if table is None or not part["rows"]:
                continue
            known = {column.name for column in table.columns}
            con.execute(table.insert(), [{k: v for k, v in row.items() if k in known} for row in part["rows"]])
        if engine.dialect.name == "postgresql":
            for table in schema.sorted_tables:
                if "id" in table.columns and table.columns["id"].primary_key:
                    con.execute(
                        text(
                            "SELECT setval(pg_get_serial_sequence(:t, 'id'), "
                            "coalesce((SELECT max(id) FROM \"%s\"), 0) + 1, false)" % table.name
                        ),
                        {"t": table.name},
                    )


def inventory(store):
    """What the installation holds, by name: enough to know what to look for
    after a loss. No password, key or address."""
    with store.db.connect() as con:
        names = dict(con.execute(select(orgs.c.id, orgs.c.name)).all())
        rows = con.execute(select(projects).order_by(projects.c.id)).mappings().all()
        members = con.execute(select(users.c.id)).all()
        held = con.execute(select(sets.c.project_ref, sets.c.set_id).where(sets.c.removed.is_(None))).all()
    return {
        "made": now(),
        "engine": store.db.dialect.name,
        "firstPort": first_port(),
        "organizations": sorted(names.values()),
        "members": len(members),
        "projects": [
            {"ref": p["ref"], "name": p["name"], "organization": names.get(p["org"]), "state": p["state"],
             "ports": list(ports(p["id"])), "sets": sum(1 for ref, _ in held if ref == p["ref"])}
            for p in rows
        ],
    }


def catalogue_backup(store, repo):
    """Seal a consistent copy of the catalog into the repository. Returns the
    published manifest."""
    if not sealing.ready(store.root):
        raise BackupIssue(sealing.KeyIssue.code, "Set up recovery keys before backing up the catalog.")
    set_id = backup.new_set()
    work = store.root / "work" / ("catalogue-" + set_id)
    plain, sealed = work / "plain", work / "sealed"
    for folder in (plain, sealed):
        folder.mkdir(parents=True, exist_ok=True)
    try:
        engine = store.db.dialect.name
        if engine == "sqlite":
            # SQLite's own online backup: a whole, consistent copy taken
            # while the console and the workers go on using the catalog.
            # Escape URI delimiters in the folder name (including # on Windows).
            catalogue = (store.root / "console.db").resolve().as_uri()
            source = sqlite3.connect(catalogue + "?mode=ro", uri=True)
            copy = sqlite3.connect(plain / "catalogue.sqlite")
            try:
                source.backup(copy)
                if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise BackupIssue("catalogue", "The copy of the catalog did not pass its integrity check.", transient=True)
            finally:
                copy.close()
                source.close()
            names = ["catalogue.sqlite"]
        else:
            export_rows(store.db, plain / "catalogue.rows")
            names = ["catalogue.rows"]
        found = inventory(store)
        (plain / "inventory.json").write_bytes(sealing.canonical(found))
        names.append("inventory.json")
        repository.confirm(store.root, repo)
        where = "catalogue/%s/" % set_id
        artifacts, total = {}, 0
        for name in names:
            plain_sha, plain_size = backup.digest(plain / name)
            key = sealing.seal(store.root, plain / name, sealed / (name + ".age"))
            sha, size = backup.digest(sealed / (name + ".age"))
            repo.put(where + name + ".age", sealed / (name + ".age"))
            if repo.digest(where + name + ".age") != (sha, size):
                raise BackupIssue("stored_mismatch", "The catalog's copy did not read back the same.", transient=True)
            artifacts[name + ".age"] = {
                "component": "inventory" if name == "inventory.json" else "catalogue", "size": size, "sha256": sha,
                "plainSize": plain_size, "plainSha256": plain_sha,
            }
            total += size
        manifest = {
            "format": backup.FORMAT, "kind": "catalogue", "set": set_id, "project": CATALOGUE, "created": now(),
            "engine": engine, "key": key,
            "components": [
                {"name": "catalogue", "required": True, "artifacts": [names[0] + ".age"]},
                {"name": "inventory", "required": True, "artifacts": ["inventory.json.age"]},
            ],
            "artifacts": artifacts,
            "summary": {"projects": len(found["projects"]), "members": found["members"], "size": total},
        }
        backup.publish(store.root, repo, manifest)
        # Older copies of the catalog go; the newest ones stay.
        if getattr(repo, "may_remove", True):
            kept = sorted(
                (e["set"] for e in backup.listed(repo, sealing.trusted(store.root), "catalogue") if e.get("trusted")),
                reverse=True,
            )
            for old in kept[KEEP_CATALOGUES:]:
                backup.remove(repo, "catalogue", old, kind="catalogue")
        return manifest
    except sealing.KeyIssue as exc:
        raise BackupIssue(exc.code, str(exc)) from exc
    except repository.Unavailable as exc:
        raise BackupIssue(exc.code, str(exc), transient=True) from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)


def discover(repo, signers):
    """What a repository holds, from the repository alone: its recovery sets
    by project, newest first, and its copies of the catalog."""
    found = {"repository": repository.describe(repo), "projects": {}, "catalogue": [], "untrusted": 0}
    for entry in backup.listed(repo, signers):
        if not entry.get("trusted"):
            found["untrusted"] += 1
            continue
        if entry.get("kind") == "catalogue":
            found["catalogue"].append({"set": entry["set"], "created": entry["created"], "size": entry["size"]})
            continue
        project = found["projects"].setdefault(
            entry["project"]["ref"], {"name": entry["project"]["name"], "sets": []}
        )
        project["sets"].append(
            {"set": entry["set"], "created": entry["created"], "snapshot": entry.get("snapshot"),
             "size": entry["size"], "key": entry.get("key")}
        )
    return found


def catalogue_restore(root, repo, signers, readers, *, set_id=None, replace=False, url=None):
    """Rebuild the catalog on this computer from a repository. Leaves the
    installation in recovery mode. Returns the set's inventory."""
    root = Path(root)
    if worker_online(root):
        raise RecoveryIssue("Stop the Velte console and every worker on this computer first.")
    listed = sorted(
        (e for e in backup.listed(repo, signers, "catalogue") if e.get("trusted") and e.get("kind") == "catalogue"),
        key=lambda e: e["set"], reverse=True,
    )
    if set_id:
        listed = [e for e in listed if e["set"] == set_id]
    if not listed:
        raise RecoveryIssue("The repository holds no copy of the catalog signed by a key this kit trusts.")
    chosen = listed[0]["set"]
    work = root / "work" / ("catalogue-restore-" + chosen)
    try:
        manifest, plain = backup.fetch(repo, signers, readers, "catalogue", chosen, work, kind="catalogue")
        found = json.loads((plain / "inventory.json").read_bytes())
        if manifest["engine"] == "sqlite" and not url:
            target = root / "console.db"
            if target.exists():
                if not replace:
                    raise RecoveryIssue(
                        "This computer already has a catalog. Pass --replace to set it aside and restore over it."
                    )
                aside = root / ("console.db.before-recovery-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()))
                os.replace(target, aside)
            source = sqlite3.connect(plain / "catalogue.sqlite")
            copy = sqlite3.connect(target)
            try:
                source.backup(copy)
                if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RecoveryIssue("The restored catalog did not pass its integrity check.")
            finally:
                copy.close()
                source.close()
        else:
            store = Store(root, url)
            if manifest["engine"] == "sqlite":
                # A catalog kept in SQLite going into PostgreSQL: by its rows.
                held = Store(plain, "sqlite:///%s" % (plain / "catalogue.sqlite").as_posix())
                export_rows(held.db, plain / "catalogue.rows")
                held.db.dispose()
            import_rows(store.db, plain / "catalogue.rows")
            store.db.dispose()
        (root / MODE).write_text(
            json.dumps(
                {"started": now(), "set": chosen, "repository": repository.describe(repo), "reconciled": False},
                indent=1,
            ),
            encoding="utf8",
        )
        return found | {"set": chosen}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def mode(root):
    try:
        return json.loads((Path(root) / MODE).read_text(encoding="utf8"))
    except (OSError, ValueError):
        return None


def reconcile(store, *, apply=False):
    """Compare what the catalog says with what is on this computer and in
    the repositories. Without `apply` nothing is changed. With it: sets found
    in a repository are taken into the catalog, sets that are gone are marked
    so, work that was under way when the catalog was copied is closed, and a
    project whose folder is not here is marked as lost. A project's folder,
    containers and volumes are never touched."""
    found = {"projects": [], "strangers": [], "sets": {"adopted": [], "missing": [], "unowned": []},
             "jobs": [], "docker": True, "applied": apply}
    try:
        running = docker_snapshot(force=True)
    except ProvisionError:
        running, found["docker"] = {}, False
    with store.db.connect() as con:
        rows = con.execute(select(projects).order_by(projects.c.id)).mappings().all()
        known = con.execute(select(sets)).mappings().all()
        under_way = con.execute(select(job_rows).where(job_rows.c.state.in_(jobs.OPEN))).mappings().all()
    owners = {p["ref"]: p for p in rows}
    signers = sealing.trusted(store.root)
    in_repo, reached = {}, []
    for name in repository.available(store.root)[0]:
        try:
            repo = repository.named(store.root, name)
            for entry in backup.listed(repo, signers):
                if entry.get("trusted") and entry.get("kind") == "project":
                    in_repo[(entry["project"]["ref"], entry["set"])] = (name, entry)
            reached.append(name)
        except repository.Unavailable:
            found.setdefault("unreachable", []).append(name)
    for p in rows:
        here = directory(store.root, p).is_dir()
        services = running.get(p["ref"], {})
        newest = max((s for (ref, s) in in_repo if ref == p["ref"]), default=None)
        state = "present" if here and services else "stopped" if here else "lost"
        found["projects"].append(
            {"ref": p["ref"], "name": p["name"], "catalog": p["state"], "here": state,
             "services": len(services), "newestSet": newest}
        )
        if state == "lost" and apply and p["state"] != "failed":
            store.transition(
                p["id"], "failed",
                "Lost with the computer it ran on. Restore it from a recovery set: python manage.py recovery restore.",
            )
    folder = store.root / "projects"
    if folder.is_dir():
        found["strangers"] = sorted(d.name for d in folder.iterdir() if d.is_dir() and d.name not in owners)
    have = {(s["project_ref"], s["set_id"]): s for s in known}
    for (ref, set_id), (name, entry) in sorted(in_repo.items()):
        if (ref, set_id) in have:
            continue
        owner = owners.get(ref)
        if owner is None:
            found["sets"]["unowned"].append({"project": ref, "set": set_id, "repository": name})
            continue
        found["sets"]["adopted"].append({"project": ref, "set": set_id, "repository": name})
        if apply:
            with store.db.begin() as con:
                con.execute(
                    store.insert_once(
                        sets,
                        dict(
                            org=owner["org"], project_ref=ref, project_name=entry["project"]["name"][:70],
                            set_id=set_id, repository=name, origin="found", created=entry["created"],
                            snapshot=entry.get("snapshot"), size=entry.get("size") or 0, manifest=entry["manifest"],
                            key=entry.get("key"), summary="{}", stored=entry["created"],
                        ),
                        ["project_ref", "set_id"],
                    )
                )
    for (ref, set_id), row in sorted(have.items()):
        if row["removed"] or row["repository"] not in reached or (ref, set_id) in in_repo:
            continue
        found["sets"]["missing"].append({"project": ref, "set": set_id, "repository": row["repository"]})
        if apply:
            with store.db.begin() as con:
                con.execute(sets.update().where(sets.c.id == row["id"]).values(verify_failed=now()))
    for job in under_way:
        found["jobs"].append({"id": job["id"], "operation": job["operation"], "project": job["project_ref"], "state": job["state"]})
        if apply:
            with store.db.begin() as con:
                con.execute(
                    job_rows.update().where(job_rows.c.id == job["id"], job_rows.c.state.in_(jobs.OPEN)).values(
                        state="failed", finished=now(), slot=None, lease_owner=None, lease_until=None,
                        error_code="interrupted", error="Interrupted when the installation was recovered.",
                    )
                )
                jobs.record(con, job["id"], "error", "Interrupted when the installation was recovered.")
                con.execute(
                    attempts.update().where(attempts.c.job == job["id"], attempts.c.state.in_(("reserved", "restoring")))
                    .values(state="failed", finished=now())
                )
    if apply and mode(store.root):
        (store.root / MODE).write_text(
            json.dumps(mode(store.root) | {"reconciled": True, "reconciledAt": now()}, indent=1), encoding="utf8"
        )
    return found


def finish(root):
    """Leave recovery mode, once the installation has been reconciled."""
    state = mode(root)
    if state is None:
        return False
    if not state.get("reconciled"):
        raise RecoveryIssue("Run python manage.py recovery reconcile --apply first, and read what it reports.")
    (Path(root) / MODE).unlink()
    return True


# ---- The command ------------------------------------------------------------


def say(*words):
    print(*words, flush=True)


def size(count):
    for unit in ("bytes", "KB", "MB", "GB"):
        if count < 1024 or unit == "GB":
            return ("%d %s" if unit == "bytes" else "%.1f %s") % (count, unit)
        count /= 1024


def follow(store, job, *, drive):
    """Work on jobs here until this one ends, saying what happens to it."""
    worker, seen = jobs.worker_name(), 0
    ended = threading.Event()

    def labour():
        while not ended.is_set():
            if not jobs.run_one(store, worker, drive=drive):
                time.sleep(0.5)

    threading.Thread(target=labour, daemon=True).start()
    try:
        while True:
            for event in jobs.events_after(store, job["id"], seen):
                seen = event["id"]
                say("  %s  %-7s %s" % (event["time"][11:19], event["kind"], event["message"]))
            with store.db.connect() as con:
                row = con.execute(select(job_rows).where(job_rows.c.id == job["id"])).mappings().one()
            if row["state"] in jobs.CLOSED:
                for event in jobs.events_after(store, job["id"], seen):
                    say("  %s  %-7s %s" % (event["time"][11:19], event["kind"], event["message"]))
                return row
            time.sleep(0.5)
    finally:
        ended.set()


def parser():
    top = argparse.ArgumentParser(prog="manage.py recovery", description=__doc__.split("\n\n")[0])
    subs = top.add_subparsers(dest="what", required=True)

    def add(name, **kw):
        sub = subs.add_parser(name, **kw)
        return sub

    add("keys")
    for name in ("setup-keys", "rotate-keys"):
        sub = add(name)
        sub.add_argument("--kit-out", required=True, help="Where to write the recovery kit. Keep it off this computer")
        sub.add_argument("--keep-reading-key", action="store_true", help="Also keep the reading key on this computer")
        if name == "rotate-keys":
            sub.add_argument("--previous-kit", help="The kit in use until now, so the new kit opens earlier sets too")
    add("unlock").add_argument("--kit", required=True)
    add("lock")
    add("adopt-keys").add_argument("--kit", required=True)
    add("repositories")
    add("status")
    sub = add("backup")
    sub.add_argument("ref")
    sub = add("verify")
    sub.add_argument("ref")
    sub.add_argument("set")
    sub = add("sets")
    sub.add_argument("ref", nargs="?")
    sub.add_argument("--repository")
    sub.add_argument("--kit", help="Trust the signers this recovery kit names, on a computer that knows none")
    sub.add_argument("--json", action="store_true")
    sub = add("restore")
    sub.add_argument("ref")
    sub.add_argument("set")
    sub.add_argument("--owner", required=True, help="Email of the workspace owner the restored project belongs to")
    sub.add_argument("--kit", help="The recovery kit, when the reading key is not on this computer")
    sub.add_argument("--repository")
    add("catalogue-backup").add_argument("--repository")
    sub = add("catalogue-restore")
    sub.add_argument("--kit", required=True)
    sub.add_argument("--repository")
    sub.add_argument("--set")
    sub.add_argument("--replace", action="store_true")
    add("reconcile").add_argument("--apply", action="store_true")
    for name in ("pitr-status", "pitr-enable", "pitr-disable", "pitr-base", "pitr-ship", "pitr-window", "pitr-rebuild"):
        sub = add(name)
        sub.add_argument("ref")
        if name in ("pitr-enable", "pitr-disable"):
            sub.add_argument("--restart-database", action="store_true",
                             help="Restart this project's database now, so the change takes effect")
        if name in ("pitr-window", "pitr-rebuild"):
            sub.add_argument("--repository")
            sub.add_argument("--kit")
        if name == "pitr-rebuild":
            sub.add_argument("--time", required=True, help="The moment to rebuild, with its zone: 2026-12-18T04:30:00+00:00")
    add("finish")
    return top


def kit_path(text_):
    path = Path(text_).resolve()
    if not path.is_file():
        raise RecoveryIssue("That recovery kit was not found.")
    return path


def kit_target(text_):
    """Where a new recovery kit will go, checked before any key is made. A key
    whose kit could not be written is a key nobody holds."""
    target = Path(text_).resolve()
    if target.exists():
        raise RecoveryIssue("A file is already there. Choose a new name for the recovery kit. Nothing was changed.")
    if not target.parent.is_dir():
        raise RecoveryIssue("There is no folder %s to write the recovery kit in. Nothing was changed." % target.parent)
    probe = target.with_name(target.name + ".probe")
    try:
        probe.write_text("", encoding="utf8")
        probe.unlink()
    except OSError:
        raise RecoveryIssue("The recovery kit cannot be written in %s. Nothing was changed." % target.parent) from None
    return target


def keys_with_kit(root, where, make):
    """Make keys and write their kit as one step: if the kit cannot be written
    after all, the keys are put back exactly as they were."""
    target = kit_target(where)
    folder = root / sealing.FOLDER
    before = {p.name: p.read_text(encoding="utf8") for p in folder.iterdir() if p.is_file()} if folder.is_dir() else {}
    kit = make()
    try:
        sealing.private(target, kit)
    except OSError:
        for path in folder.iterdir():
            if path.is_file():
                path.unlink()
        for name, text_ in before.items():
            sealing.private(folder / name, text_)
        raise RecoveryIssue("The recovery kit could not be written, so the keys were left as they were.") from None
    say("Recovery kit written to", target)
    say("Move it off this computer and away from the backups. Whoever holds it can read every set.")


def main(root, argv, url=None):
    args = parser().parse_args(argv)
    root = Path(root)
    opened = []
    try:
        return run(root, args, url, opened)
    except (RecoveryIssue, BackupIssue, sealing.KeyIssue, repository.Unavailable, jobs.Refused, jobs.Conflict) as issue:
        sys.exit("Stopped: %s" % issue)
    finally:
        for store in opened:
            store.db.dispose()


def point_in_time(store, root, args):
    from . import pitr

    what = args.what
    signers = sealing.kit_signers(kit_path(args.kit)) if getattr(args, "kit", None) and not sealing.trusted(root) else sealing.trusted(root)
    if what in ("pitr-window", "pitr-rebuild"):
        repo = repository.named(root, args.repository)
        if what == "pitr-window":
            for item in pitr.window(repo, signers, args.ref):
                say("base %s  from %s  until %s  %d log files%s" % (
                    item["base"], item["from"] or "-", item["until"] or "-", item["segments"],
                    "  MISSING " + item["missing"] if item["missing"] else ""))
            return
        readers = sealing.readers(root, kit_path(args.kit) if args.kit else None)
        work = root / "work" / ("pitr-rebuild-%d" % os.getpid())
        try:
            report = pitr.rebuild(store, repo, signers, readers, args.ref, args.time, work)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        say(json.dumps(report, indent=1))
        return
    with store.db.connect() as con:
        project = con.execute(select(projects).where(projects.c.ref == args.ref)).mappings().first()
    if not project:
        raise RecoveryIssue("No project has that reference.")
    if what in ("pitr-enable", "pitr-disable"):
        found = (pitr.enable if what == "pitr-enable" else pitr.disable)(store, project)
        if found["restartNeeded"] and args.restart_database:
            say("Database restarted in %s seconds." % pitr.restart_database(store, project))
            found = pitr.status(store, project)
        elif found["restartNeeded"]:
            say("Written. It takes effect when this project's database is next restarted "
                "(run again with --restart-database to do that now; its services reconnect by themselves).")
    elif what == "pitr-base":
        from . import schedule

        repo = repository.named(root, schedule.policy_of(store, args.ref)["repository"])
        work = root / "work" / ("pitr-base-%d" % os.getpid())
        try:
            record = pitr.base_backup(store, project, repo, work)
            pitr.ship(store, project, repo, work)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        say("Base backup %s stored (%s), consistent from %s." % (record["set"], size(record["size"]), record["stop"]["time"]))
        return
    elif what == "pitr-ship":
        from . import schedule

        repo = repository.named(root, schedule.policy_of(store, args.ref)["repository"])
        work = root / "work" / ("pitr-ship-%d" % os.getpid())
        try:
            sent = pitr.ship(store, project, repo, work)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        say("Stored %d log files. Covers changes until %s." % (len(sent["shipped"]), sent["coversUntil"] or "(no newer moment)"))
        return
    else:
        found = pitr.status(store, project)
    say("Handing its log over:", "yes" if found["on"] else "no")
    say("Restart needed:", "yes" if found["restartNeeded"] else "no")
    say("Log files waiting to be stored:", found["waiting"])
    say("Last handed over:", found["lastArchived"] or "-", found["lastArchivedTime"] or "")
    if found["failed"]:
        say("Failed handovers:", found["failed"], "last", found["lastFailed"])


def run(root, args, url, opened):
    what = args.what
    if what == "keys":
        found = sealing.custody(root)
        say("Recovery keys:", "ready" if found["ready"] else "not set up")
        say("Sets are sealed for:", found["key"] or "-")
        say("Reading key on this computer:", "yes" if found["identityHere"] else "no (it is in the recovery kit)")
        say("Trusted signers:", found["signers"])
        return
    if what == "setup-keys":
        keys_with_kit(root, args.kit_out, lambda: sealing.setup(root, keep_identity=args.keep_reading_key))
        return
    if what == "rotate-keys":
        earlier = sealing.lines(kit_path(args.previous_kit), "AGE-SECRET-KEY-") if args.previous_kit else []
        keys_with_kit(root, args.kit_out, lambda: sealing.rotate(root, keep_identity=args.keep_reading_key, earlier=earlier))
        if earlier or args.keep_reading_key:
            say("New sets are sealed for the new key. The new kit also opens the earlier sets.")
        else:
            say("New sets are sealed for the new key. KEEP THE EARLIER KIT: only it opens the earlier sets.")
        return
    if what == "unlock":
        held = sealing.lines(kit_path(args.kit), "AGE-SECRET-KEY-")
        if not held:
            raise RecoveryIssue("That recovery kit holds no reading key.")
        (root / sealing.FOLDER).mkdir(mode=0o700, parents=True, exist_ok=True)
        sealing.private(
            root / sealing.FOLDER / sealing.IDENTITIES,
            "\n".join(dict.fromkeys(held + sealing.identities_here(root))) + "\n",
        )
        # Put here on purpose, to stay: a restore that finishes does not take it off.
        (root / sealing.FOLDER / sealing.LENT).unlink(missing_ok=True)
        say("The reading key is now on this computer. Run `recovery lock` when the restore is done.")
        return
    if what == "lock":
        sealing.forget_identity(root)
        say("The reading key is no longer kept on this computer.")
        return
    if what == "adopt-keys":
        # A computer that has never backed anything up: trust what the kit
        # trusts, seal for what it seals for, and sign with a key of its own.
        kit = kit_path(args.kit)
        signers = sealing.kit_signers(kit)
        recipients = [line.removeprefix("#").strip() for line in sealing.lines_raw(kit) if line.startswith("#   age1")]
        if not signers or not recipients:
            raise RecoveryIssue("That file is not a Velte recovery kit.")
        folder = root / sealing.FOLDER
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        sealing.private(folder / sealing.RECIPIENTS, "\n".join(dict.fromkeys(recipients + sealing.recipients(root))) + "\n")
        sealing.private(folder / sealing.TRUSTED, "\n".join(dict.fromkeys(sealing.trusted(root) + signers)) + "\n")
        if not (folder / sealing.SIGNING).is_file():
            sealing.new_signer(root)
        say("This computer now trusts the kit's signers and seals for the kit's key.")
        return
    if what == "sets":
        signers = sealing.kit_signers(kit_path(args.kit)) if args.kit else sealing.trusted(root)
        if not signers:
            raise RecoveryIssue("This computer trusts no signer yet. Pass --kit with the recovery kit.")
        found = discover(repository.named(root, args.repository), signers)
        if args.ref:
            found["projects"] = {k: v for k, v in found["projects"].items() if k == args.ref}
        if args.json:
            say(json.dumps(found, indent=1))
            return
        where = found["repository"]
        say('Repository "%s" (%s)' % (where["name"], where["distance"]))
        for ref, project in sorted(found["projects"].items()):
            say("%s  %s" % (ref, project["name"]))
            for item in project["sets"]:
                say("    %s  snapshot %s  %s  key %s" % (item["set"], item["snapshot"], size(item["size"]), item["key"]))
        say("Copies of the catalog: %d%s" % (
            len(found["catalogue"]), ", newest " + found["catalogue"][0]["set"] if found["catalogue"] else ""))
        if found["untrusted"]:
            say("%d entries are not signed by a trusted key and were left out." % found["untrusted"])
        return
    if what == "catalogue-restore":
        kit = kit_path(args.kit)
        found = catalogue_restore(
            root, repository.named(root, args.repository), sealing.kit_signers(kit), sealing.readers(None, kit),
            set_id=args.set, replace=args.replace, url=url,
        )
        say("Catalog restored from %s: %d projects, %d members." % (found["set"], len(found["projects"]), found["members"]))
        for p in found["projects"]:
            say("  %s  %-30s %s  %d sets" % (p["ref"], p["name"], p["state"], p["sets"]))
        say("This installation is now in recovery mode. Next: recovery adopt-keys, recovery reconcile, recovery finish.")
        return
    if what == "finish":
        say("Recovery mode ended." if finish(root) else "This installation is not in recovery mode.")
        return

    store = Store(root, url)
    opened.append(store)
    if what == "status":
        state = mode(root)
        say("Recovery mode:", "ON since %s (reconciled: %s)" % (state["started"], state.get("reconciled")) if state else "off")
        say("Backups:", "on" if jobs.switched_on() else "switched off (VELTE_BACKUPS=off)")
        say("Worker:", "online" if worker_online(root) else "not detected")
        return
    if what == "repositories":
        for name in repository.available(root)[0]:
            try:
                repo = repository.named(root, name)
                repo.check()
                found = repository.describe(repo) | {"identity": repository.confirm(root, repo)["id"]}
                say("%-12s %-10s reachable  id %s" % (name, found["distance"], found["identity"]))
            except repository.Unavailable as exc:
                say("%-12s UNREACHABLE: %s" % (name, exc))
        return
    if what == "catalogue-backup":
        manifest = catalogue_backup(store, repository.named(root, args.repository))
        say("Catalog copy %s stored (%s, %d projects)." % (
            manifest["set"], size(manifest["summary"]["size"]), manifest["summary"]["projects"]))
        return
    if what == "reconcile":
        found = reconcile(store, apply=args.apply)
        say("Docker:", "answering" if found["docker"] else "NOT answering: running services could not be read")
        for p in found["projects"]:
            say("  %s  %-30s catalog says %-12s here: %-8s newest set: %s" % (
                p["ref"], p["name"], p["catalog"], p["here"], p["newestSet"] or "none"))
        for name in found["strangers"]:
            say("  folder %s is not in the catalog. It was left alone." % name)
        for kind, words in (("adopted", "in a repository, not in the catalog"), ("missing", "in the catalog, gone from its repository"),
                            ("unowned", "of a project the catalog does not know")):
            for item in found["sets"][kind]:
                say("  set %s of %s: %s" % (item["set"], item["project"], words))
        for job in found["jobs"]:
            say("  job %d (%s of %s) was under way" % (job["id"], job["operation"], job["project"]))
        say("Applied." if args.apply else "Nothing was changed. Run again with --apply to record this.")
        return

    if what.startswith("pitr-"):
        return point_in_time(store, root, args)
    drive = lambda: work_once(store)  # noqa: E731 (this command is its own worker)
    with store.db.connect() as con:
        if what == "restore":
            actor = con.execute(select(users).where(users.c.email == args.owner.strip().lower())).mappings().first()
            if not actor or actor["role"] != "owner":
                raise RecoveryIssue("No workspace owner has that email address.")
            org = actor["org"]
        else:
            actor = None
            p = con.execute(select(projects).where(projects.c.ref == args.ref)).mappings().first()
            if not p:
                raise RecoveryIssue("No project has that reference.")
            org = p["org"]
    key = "cli-" + hashlib.sha256(os.urandom(16)).hexdigest()[:24]
    if what == "backup":
        from . import schedule

        job, _ = jobs.submit(
            store, org=org, operation="backup", project_ref=args.ref, request_key=key, operator=True,
            repository=schedule.policy_of(store, args.ref)["repository"],
        )
    elif what == "verify":
        with store.db.connect() as con:
            row = con.execute(select(sets).where(sets.c.project_ref == args.ref, sets.c.set_id == args.set)).mappings().first()
        job, _ = jobs.submit(
            store, org=org, operation="verify", project_ref=args.ref, set_id=args.set, request_key=key,
            operator=True, repository=row["repository"] if row else None,
        )
    else:
        params = {"kit": str(kit_path(args.kit))} if args.kit else {}
        job, _ = jobs.submit(
            store, org=org, operation="restore", project_ref=args.ref, set_id=args.set, request_key=key,
            actor=actor["id"], operator=True, recovering=True, repository=args.repository, params=params,
        )
    say("Job %d (%s)" % (job["id"], what))
    ended = follow(store, job, drive=drive)
    say("Ended:", ended["state"], "-", ended["error"] or "")
    if ended["error"]:
        say("What to do:", jobs.ADVICE.get(ended["error_code"] or "", ""))
    if what == "restore":
        with store.db.connect() as con:
            tried = con.execute(select(attempts).where(attempts.c.job == job["id"])).mappings().first()
        if tried and tried["report"]:
            reports = root / "reports"
            reports.mkdir(exist_ok=True)
            target = reports / ("restore-%s-%s.json" % (args.set, tried["target_ref"]))
            target.write_text(json.dumps(json.loads(tried["report"]), indent=2) + "\n", encoding="utf8")
            say("Report:", target)
    if ended["state"] != "succeeded":
        sys.exit(1)
