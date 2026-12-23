"""Branches: a copy of a production project to try changes on.

A branch is a project of its own, made the ordinary way, with its own
services, ports and keys, and linked to the production project it came from.
It starts as a copy of production at one moment, made with the same parts a
backup and a restore use:

- structure only (the default): schemas, tables, views, functions,
  triggers, policies, grants, extensions and storage bucket settings. No row
  of any table, no account, no stored file. Nothing a person put into
  production reaches the branch.
- with data: all of that, and every row, account and stored file as well.

The copy never leaves this computer and is never sealed or kept: it is read
into a working folder, loaded into the branch and removed. Production is only
read. A branch does not change production; nothing is merged back.
"""

import copy
import hashlib
import json
import re
import shutil
import time

from filelock import FileLock, Timeout
from flask import abort, g, jsonify, request
import psycopg
from sqlalchemy import select

from . import backup, migration, restore
from .backup import BackupIssue, Quiet, checkpoint
from .runtime import ProvisionError, directory, project_settings
from .store import jobs as job_rows
from .store import projects

STEPS = (
    ("preflight", "Check production is ready"),
    ("snapshot", "Take a consistent snapshot"),
    ("database", "Export production's database"),
    ("files", "Copy stored files"),
    ("config", "Capture functions and settings"),
    ("reserve", "Create the branch project"),
    ("load", "Load into the branch"),
    ("load_files", "Put the files in the branch"),
    ("configure", "Configure services"),
    ("checks", "Run application checks"),
    ("reconcile", "Compare with production"),
    ("report", "Branch ready"),
)
# A name people type and read: letters, digits and . _ - /, as in a git branch.
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,39}")
RESERVED = {"main", "production", "prod", "master"}
COPIES = ("schema", "data")
EMPTY = hashlib.md5(b"").hexdigest()
NOT_COPIED = {
    "schema": [
        "Rows of every table. The tables are there, empty.",
        "Accounts, sessions and refresh tokens. Sign up again on the branch.",
        "Stored files. The buckets are there, empty.",
    ],
    "data": [
        "Signed-in sessions and refresh tokens. People sign in again on the branch.",
    ],
}
SHARED_NOT_COPIED = [
    "Secrets kept in the database vault, scheduled database jobs, message queues and queued outbound requests.",
    "Email, outside sign-in provider and address settings. The branch keeps its own, so it cannot send mail "
    "to production's users.",
]


def check_name(name, taken):
    """The branch's name, or why it cannot be used."""
    if not isinstance(name, str) or not NAME.fullmatch(name.strip()):
        return None, "Name the branch with 1 to 40 letters, digits, dots, dashes, underscores or slashes."
    name = name.strip()
    if name.lower() in RESERVED:
        return None, '"%s" is production\'s own name. Choose another.' % name
    if name.lower() in {t.lower() for t in taken if t}:
        return None, 'There is already a branch called "%s".' % name
    return name, None


def project_name(parent_name, branch):
    """The branch's project name, as the projects list and the logs show it."""
    tail = " (%s)" % branch
    return parent_name[: 70 - len(tail)].rstrip() + tail


def without_data(expected):
    """What a branch that takes the structure only must look like: the same
    tables, each of them empty; no accounts and no files."""
    shaped = copy.deepcopy(expected)
    for name in shaped["tables"]:
        shaped["tables"][name] = {"rows": 0, "hash": EMPTY}
    shaped["sequences"] = {}
    shaped["users"] = {"count": 0, "hash": EMPTY}
    shaped["identities"] = 0
    shaped["objects"] = []
    shaped["parts"] = {}
    return shaped


def reserve(store, member, parent, name, copy_kind, key, reporter=None, *, drive=None, minutes=40):
    """The branch's project: made the ordinary way and linked to production.
    The same key always answers with the same project. Waits until its
    services are up."""
    reporter = reporter or Quiet()
    try:
        target = store.create(
            member, project_name(parent["name"], name), key, parent=parent, branch=name, copy=copy_kind
        )
    except ValueError as exc:
        raise BackupIssue("branch_taken", "That branch was already asked for by someone else.") from exc
    until = time.monotonic() + minutes * 60
    last = None
    while True:
        with store.db.connect() as con:
            row = con.execute(select(projects).where(projects.c.id == target["id"])).mappings().first()
        if row is None:
            raise BackupIssue("branch_partial", "The branch's project was deleted before it was filled.")
        if row["state"] == "ready":
            return row
        if row["state"] in ("failed", "paused", "pausing", "deleting"):
            raise BackupIssue(
                "branch_partial",
                "The branch's project did not start (%s). Delete the branch, then create it again." % row["step"],
            )
        if row["step"] != last:
            last = row["step"]
            reporter.say("Branch project: " + last)
        if time.monotonic() > until:
            raise BackupIssue(
                "destination_failed", "The branch's project did not start in time. Check that a worker is running.",
                transient=True,
            )
        checkpoint(reporter)
        if drive:
            drive()
        time.sleep(2)


def make(store, member, parent, name, copy_kind, work, key, reporter=None, *, drive=None, connect=None):
    """Make a branch of `parent` and fill it. Returns the report."""
    reporter = reporter or Quiet()
    connect = connect or backup.administrator
    data = copy_kind == "data"
    began, timings = time.monotonic(), {}

    def stage(step):
        reporter.step(step)
        timings[step] = round(time.monotonic() - began, 1)

    locks = store.root / "locks"
    locks.mkdir(exist_ok=True)
    hold = FileLock(str(locks / (parent["ref"] + ".lock")), timeout=0)
    try:
        hold.acquire()
    except Timeout as exc:
        raise BackupIssue("busy", "Production is busy with another operation.", transient=True) from exc
    try:
        got = backup.gather(store, parent, None, work, reporter, files=data, connect=connect)
    finally:
        hold.release()
    plain = work / "plain"
    expected = json.loads((plain / "expectations.json").read_bytes())
    if not data:
        expected = without_data(expected)
    checkpoint(reporter)

    stage("reserve")
    target = reserve(store, member, parent, name, copy_kind, key, reporter, drive=drive)
    path = directory(store.root, target)
    hold = FileLock(str(locks / (target["ref"] + ".lock")), timeout=0)
    try:
        hold.acquire()
    except Timeout as exc:
        raise BackupIssue("busy", "The branch's project is busy with something else.", transient=True) from exc
    try:
        try:
            config = project_settings(path)
            db = connect(target, config)
            db.autocommit = True
        except (ProvisionError, psycopg.Error) as exc:
            raise BackupIssue(
                "destination_failed", "The branch's database did not answer.", transient=True
            ) from exc
        try:
            try:
                migration.check_destination(db)
            except migration.ImportIssue as exc:
                raise BackupIssue(
                    "branch_partial",
                    "The branch's project already holds what an earlier attempt loaded. "
                    "Delete the branch, then create it again.",
                ) from exc
            checkpoint(reporter)
            stage("load")
            notes = restore.prepare(db, expected)
            notes["entries"] = restore.restore_database(
                path, target, plain / "database.dump", work, expected["schemas"], db,
                log=store.root / "logs" / ("branch-%s.log" % target["ref"]), structure_only=not data,
            )
            notes["grantsRemoved"] = restore.match_grants(db, expected["grants"], expected["schemas"])
            notes["defaultsChanged"] = restore.match_defaults(db, expected)
            db.execute("NOTIFY pgrst, 'reload schema'")
            (store.root / "logs" / ("branch-%s.log" % target["ref"])).unlink(missing_ok=True)
            (plain / "database.dump").unlink(missing_ok=True)
            checkpoint(reporter)
            files, size = 0, 0
            if data:
                stage("load_files")
                files, size = restore.restore_files(target, config, plain, work, expected, db, reporter)
                checkpoint(reporter)
            stage("configure")
            settings = restore.configure(path, target, plain / "config.tar")
            stage("checks")
            checks = restore.application_checks(store, target, project_settings(path), expected)
            stage("reconcile")
            try:
                db.close()
                db = connect(target, project_settings(path))
                with db.transaction():
                    db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    actual = backup.describe(db)
            except psycopg.Error as exc:
                raise BackupIssue(
                    "destination_failed", "The branch's database stopped answering.", transient=True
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
    failed = [c["name"] for c in checks if not c["ok"]]
    return {
        "branch": name,
        "copy": copy_kind,
        "production": {"ref": parent["ref"], "name": parent["name"]},
        "snapshot": got["snapshot"]["time"],
        "target": {"ref": target["ref"], "name": target["name"]},
        "copied": {
            "tables": len(actual["tables"]),
            "rows": sum(t["rows"] for t in actual["tables"].values()),
            "accounts": actual["users"]["count"],
            "files": files, "fileBytes": size, "functions": settings["functions"],
        },
        "extensions": notes.get("extensions", []),
        "extensionsLeftOff": notes.get("extensionsLeftOff", []),
        "settings": {"applied": settings["settings"], "keptApart": settings["keptApart"]},
        "checks": checks,
        "differences": found,
        "ok": not found and not failed,
        "notCopied": NOT_COPIED[copy_kind] + SHARED_NOT_COPIED,
        "seconds": timings,
    }


# ---- The console's routes ---------------------------------------------------


def register(app, store):
    from . import jobs

    def production_of(ref):
        """The production project behind `ref` (itself, or a branch's parent)
        and its branches this member may see."""
        with store.db.connect() as con:
            here = store.access(con, g.member, ref)
            if not here:
                abort(404)
            top = here
            if here["parent_ref"]:
                # Production only as this member may see it.
                top = store.access(con, g.member, here["parent_ref"])
                if top is None:
                    # Production was deleted, or this member may no longer
                    # work on it: the branch stands alone.
                    return here, [], here
            rows = con.execute(
                select(projects).where(projects.c.parent_ref == top["ref"], store.visible(g.member))
                .order_by(projects.c.id)
            ).mappings().all()
        return top, rows, here

    def described(p):
        return {
            "ref": p["ref"], "name": p["branch"] or "main", "project": p["name"], "state": p["state"],
            "step": p["step"], "created": p["created"], "copy": p["branch_copy"],
            "production": not p["parent_ref"],
        }

    @app.get("/api/projects/<ref>/branches")
    def branches_view(ref):
        top, rows, here = production_of(ref)
        with store.db.connect() as con:
            making = con.execute(
                select(job_rows).where(
                    job_rows.c.project_ref == top["ref"], job_rows.c.org == top["org"],
                    job_rows.c.operation == "branch",
                ).order_by(job_rows.c.id.desc()).limit(10)
            ).mappings().all()
        return jsonify(
            production=described(top),
            branches=[described(p) for p in rows],
            current=here["ref"],
            jobs=[
                jobs.view(row) | {
                    "branch": jobs.loads(row["params"]).get("name"),
                    "copy": jobs.loads(row["params"]).get("copy"),
                    "report": jobs.loads(row["checkpoint"]).get("report"),
                }
                for row in making
            ],
            canCreate=g.member["role"] != "viewer" and not top["parent_ref"],
            canCopyData=g.member["role"] == "owner",
            notCopied={kind: NOT_COPIED[kind] + SHARED_NOT_COPIED for kind in COPIES},
        )

    @app.post("/api/projects/<ref>/branches")
    def branches_create(ref):
        top, rows, _ = production_of(ref)
        if g.member["role"] == "viewer":
            abort(403, "Viewers cannot create branches.")
        if top["parent_ref"]:
            abort(
                400,
                "This branch's production project no longer exists, or you no longer "
                "have access to it, so no branch can be made from it.",
            )
        if top["state"] != "ready":
            abort(409, "Production must be running to make a branch of it. Start it first.")
        data = request.get_json(silent=True)
        data = data if isinstance(data, dict) else {}
        copy_kind = data.get("copy", "schema")
        if copy_kind not in COPIES:
            abort(400, "Choose whether the branch gets the structure only or the data too.")
        if copy_kind == "data" and g.member["role"] != "owner":
            abort(403, "Only a workspace owner can copy production's data into a branch.")
        key = request.headers.get("Idempotency-Key", "")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{12,64}", key):
            abort(400, "Supply an Idempotency-Key of 12 to 64 characters.")
        with store.db.connect() as con:
            # Every branch of production, whoever may see it: names are unique.
            taken = [b for (b,) in con.execute(select(projects.c.branch).where(projects.c.parent_ref == top["ref"]))]
            pending = con.execute(
                select(job_rows.c.params).where(
                    job_rows.c.project_ref == top["ref"], job_rows.c.operation == "branch",
                    job_rows.c.state.in_(jobs.OPEN),
                )
            ).scalars().all()
        name, why = check_name(data.get("name"), taken + [jobs.loads(p).get("name") for p in pending])
        if why:
            abort(400, why)
        try:
            job, made = jobs.submit(
                store, org=top["org"], operation="branch", project_ref=top["ref"], actor=g.member["id"],
                request_key=key, params={"name": name, "copy": copy_kind},
            )
        except (jobs.Conflict, jobs.Refused) as exc:
            return jsonify(error=str(exc), job=getattr(exc, "job", None) and exc.job["id"]), 409
        if made:
            jobs.note(
                store, org=top["org"], actor=g.member["id"], project_ref=top["ref"], action="branch.create",
                outcome="accepted", request_id=job["request_id"], detail="%s (%s)" % (name, copy_kind),
            )
        return jsonify(job=jobs.view(job), created=made), 202
