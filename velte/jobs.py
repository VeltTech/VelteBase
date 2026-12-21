"""Backups, checks and restores as jobs that outlive whoever started them.

A job is a row in the catalog. A worker takes one by writing its own name
and a time on it, the lease, and keeps the lease by renewing it while it
works. A worker that stops renewing loses the job to the next worker, and
from then on nothing it writes is accepted: every change a worker makes to a
job is made only while the job still carries that worker's name. So a
backup asked for twice is one job, two workers never both hold one job, and a
worker that died or stalled cannot publish over the one that replaced it.

A job is in one of seven states: queued, running, waiting_for_dependency,
cancelling, cancelled, failed, succeeded. Everything it did is in its
events, in order, and stays there.
"""

import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import sys
import threading
import time
import uuid

from filelock import FileLock, Timeout
from sqlalchemy import and_, or_, select

from . import backup, branches, repository, restore, sealing
from .backup import BackupIssue
from .store import attempts, audit, checks, job_events, jobs, now, projects, sets, users

OPEN = ("queued", "running", "waiting_for_dependency", "cancelling")
CLOSED = ("cancelled", "failed", "succeeded")
STEPS = {
    "backup": backup.STEPS, "restore": restore.STEPS, "verify": (("verify", "Verify stored set"),),
    "branch": branches.STEPS,
}
# How long a worker may go without renewing before the job is someone else's.
LEASE = float(os.environ.get("VELTE_JOB_LEASE_SECONDS", "90"))
# The first wait before a failed attempt is tried again. It doubles each time.
BACKOFF = float(os.environ.get("VELTE_JOB_BACKOFF_SECONDS", "30"))
LONGEST_WAIT = 900.0
clock = time.time

OFF = (
    "Backups are switched off on this installation (VELTE_BACKUPS=off). Recovery sets already made "
    "can still be listed, and checked and restored with python manage.py recovery."
)
IN_RECOVERY = "This installation is in recovery mode. Finish reconciling it before starting new work."
TAKEN = {
    "backup": "A backup of this project is already under way.",
    "verify": "That recovery set is already being checked.",
    "restore": "That recovery set is already being restored.",
    "branch": "A branch of this project is being made. Wait for it to finish, then make the next.",
}
# What to do about a failure, by its code. Shown beside the failure.
ADVICE = {
    "not_ready": "Start the project and wait until every service is running, then retry.",
    "key_unavailable": "For a backup: set up the recovery key under Backups & Recovery, Overview. "
    "For a restore: start it again from the Restore tab and choose the recovery kit file made for this set's key.",
    "extension_missing": "The copy's database does not have an extension the original used. Nothing was "
    "restored. Update Velte, then retry.",
    "repository_unavailable": "Check that the repository's folder or storage service can be reached, then retry.",
    "repository_misconfigured": "Correct the repository's settings on this computer, then retry.",
    "no_space": "Free some disk space, then retry.",
    "files_changed": "Retry. If files change all the time, back up at a quieter hour.",
    "files_unreadable": "Check the project's Storage service, then retry.",
    "stored_mismatch": "Retry. If it happens again, the repository's storage may be faulty: check it with Verify.",
    "untrusted_manifest": "Do not rely on this set. Restore from another one.",
    "verification_failed": "Do not rely on this set. Make a new backup and check the repository's storage.",
    "destination_taken": "Restore again: a new destination is made each time.",
    "destination_failed": "Delete the half-made destination project, check Docker, then restore again.",
    "not_reconciled": "Open the report to see what differs. The copy is kept for you to look at; delete it when done.",
    "restore_failed": "Read the restore log on this computer (logs folder of Velte's state), then restore again.",
    "incompatible": "Restore into a project running the same PostgreSQL major version.",
    "worker_lost": "Check that a worker is running (python manage.py doctor), then retry.",
    "internal": "Retry. If it happens again, look at the worker's output.",
    "project_gone": "The project was deleted. Its recovery sets can still be restored.",
    "cancelled": "",
    "branch_taken": "Choose another name: a branch with this one was asked for already.",
    "branch_partial": "Delete the half-made branch from its Settings page, then create the branch again.",
}
# Failures that mean something outside the job is not ready yet.
WAITS = ("not_ready", "repository_unavailable", "busy", "destination_failed")


class Refused(Exception):
    """New work is not being accepted. The message is safe to show."""


class Conflict(Exception):
    """The same kind of work is already under way; `job` is the one."""

    def __init__(self, message, job=None):
        super().__init__(message)
        self.job = job


class Waiting(Exception):
    """Something this job needs is busy. Try again shortly; not a failure."""


def switched_on():
    return os.environ.get("VELTE_BACKUPS", "on").strip().lower() not in ("off", "0", "false", "no")


def recovery_mode(root):
    return (root / "recovery-mode").is_file()


def worker_name():
    return "%s-%d-%s" % (socket.gethostname()[:20], os.getpid(), secrets.token_hex(3))


def loads(text, default=None):
    try:
        return json.loads(text) if text else ({} if default is None else default)
    except ValueError:
        return {} if default is None else default


def record(con, job, kind, message, *, step=None, attempt=0):
    con.execute(
        job_events.insert().values(
            job=job, time=now(), attempt=attempt, step=step, kind=kind, message=str(message)[:400]
        )
    )


def note(store, *, org, action, outcome, request_id, actor=None, project_ref=None, detail=None):
    """One line of the record of who asked for what. It names the request so
    a job, its events and this line can be read together."""
    with store.db.begin() as con:
        con.execute(
            audit.insert().values(
                time=now(), org=org, project_ref=project_ref, actor=actor, request_id=request_id,
                action=action, outcome=outcome, detail=(detail or "")[:300] or None,
            )
        )


def slot_for(operation, project_ref, set_id):
    if operation == "backup":
        return "backup:%s" % project_ref
    return "%s:%s:%s" % (operation, project_ref, set_id)


def asked_by(con, actor, operator=False):
    if actor is None:
        return "an operator at this computer" if operator else "the schedule"
    return con.scalar(select(users.c.email).where(users.c.id == actor)) or "a former member"


def submit(
    store, *, org, operation, request_key, project_ref, actor=None, set_id=None, repository=None,
    params=None, schedule_key=None, request_id=None, operator=False, recovering=False,
):
    """Ask for a job. Returns the job and whether this call made it.

    Asked again with the same key, or for a schedule's run that is already
    there, it answers with the job that exists. While another job of the same
    kind is under way for the project it raises Conflict naming that job."""
    if operation not in STEPS:
        raise ValueError("Unknown operation.")
    if not operator and not switched_on():
        raise Refused(OFF)
    # Someone at this computer restoring a lost project is what recovery
    # mode is for. Everything else waits until it is over.
    if recovery_mode(store.root) and not recovering:
        raise Refused(IN_RECOVERY)
    values = dict(
        org=org, project_ref=project_ref, actor=actor, request_id=request_id or str(uuid.uuid4()),
        operation=operation, state="queued", request_key=request_key[:80], schedule_key=schedule_key,
        slot=slot_for(operation, project_ref, set_id), set_id=set_id, repository=repository,
        params=json.dumps(params or {}), created=now(),
    )
    mine = and_(jobs.c.org == org, jobs.c.operation == operation, jobs.c.request_key == values["request_key"])
    with store.db.begin() as con:
        found = con.execute(select(jobs).where(mine)).mappings().first()
        if found is None and schedule_key:
            found = con.execute(select(jobs).where(jobs.c.schedule_key == schedule_key)).mappings().first()
        if found is not None:
            return found, False
        made = con.execute(store.insert_once(jobs, values, None))
        found = con.execute(select(jobs).where(mine)).mappings().first()
        if found is None:
            if schedule_key:
                other = con.execute(select(jobs).where(jobs.c.schedule_key == schedule_key)).mappings().first()
                if other is not None:
                    return other, False
            other = con.execute(select(jobs).where(jobs.c.slot == values["slot"])).mappings().first()
            raise Conflict(TAKEN[operation], other)
        if made.rowcount:
            record(con, found["id"], "audit", "Requested by %s" % asked_by(con, actor, operator))
        return found, bool(made.rowcount)


def claim(store, worker):
    """Take the next job that is ready, or one whose worker stopped renewing
    it. Only one caller wins a job: the change is made only if the row is
    still as it was read."""
    moment = clock()
    with store.db.begin() as con:
        ready = con.execute(
            select(jobs)
            .where(
                or_(
                    and_(
                        jobs.c.state.in_(("queued", "waiting_for_dependency")),
                        jobs.c.lease_owner.is_(None),
                        or_(jobs.c.not_before.is_(None), jobs.c.not_before <= moment),
                    ),
                    and_(jobs.c.state.in_(OPEN), jobs.c.lease_owner.is_not(None), jobs.c.lease_until < moment),
                )
            )
            .order_by(jobs.c.id)
            .limit(8)
        ).mappings().all()
        for row in ready:
            orphaned = row["lease_owner"] is not None
            same = [jobs.c.id == row["id"], jobs.c.state == row["state"], jobs.c.attempt == row["attempt"]]
            same.append(jobs.c.lease_owner == row["lease_owner"] if orphaned else jobs.c.lease_owner.is_(None))
            if row["cancel"] and not orphaned:
                # Never started, or waiting between attempts: nothing to undo.
                if con.execute(
                    jobs.update().where(*same).values(state="cancelled", finished=now(), slot=None, not_before=None)
                ).rowcount:
                    record(con, row["id"], "info", "Cancelled before it started.", attempt=row["attempt"])
                continue
            if orphaned and row["attempt"] >= row["max_attempts"]:
                if con.execute(
                    jobs.update().where(*same).values(
                        state="failed", finished=now(), slot=None, lease_owner=None, lease_until=None,
                        error_code="worker_lost",
                        error="The worker running this job stopped answering, %d times." % row["attempt"],
                    )
                ).rowcount:
                    record(con, row["id"], "error", "The worker stopped answering. No more attempts are left.",
                           attempt=row["attempt"])
                continue
            taken = con.execute(
                jobs.update().where(*same).values(
                    state="cancelling" if row["cancel"] else "running", lease_owner=worker,
                    lease_until=moment + LEASE, heartbeat=moment, attempt=row["attempt"] + 1,
                    started=row["started"] or now(), not_before=None, error=None, error_code=None,
                )
            )
            if not taken.rowcount:
                continue
            if orphaned:
                record(
                    con, row["id"], "warning",
                    "The worker that had this job stopped answering. Another worker took it over.",
                    attempt=row["attempt"] + 1,
                )
            return con.execute(select(jobs).where(jobs.c.id == row["id"])).mappings().one()
    return None


def renew(store, job_id, worker):
    """Keep the lease. Answers "lost" when the job is no longer this
    worker's, "cancel" when someone asked for it to stop, or None."""
    moment = clock()
    with store.db.begin() as con:
        kept = con.execute(
            jobs.update()
            .where(jobs.c.id == job_id, jobs.c.lease_owner == worker, jobs.c.state.in_(("running", "cancelling")))
            .values(lease_until=moment + LEASE, heartbeat=moment)
        )
        if not kept.rowcount:
            return "lost"
        return "cancel" if con.scalar(select(jobs.c.cancel).where(jobs.c.id == job_id)) else None


class Reporter(backup.Quiet):
    """Writes a job's progress into the catalog, and only while the job is
    still this worker's. Renews the lease in the background."""

    # How often, at most, a safe point asks the catalog whether to stop.
    ASK_EVERY = 2.0

    def __init__(self, store, job, worker):
        self.store, self.job, self.worker = store, job, worker
        self.labels = dict(STEPS[job["operation"]])
        self.counters, self.key = {}, None
        self.lost, self.cancelled, self.done = threading.Event(), threading.Event(), threading.Event()
        self.wrote = self.asked = 0.0
        self.thread = threading.Thread(target=self.beat, daemon=True)
        self.thread.start()

    def beat(self):
        while not self.done.wait(max(LEASE / 3, 0.05)):
            self.look()

    def close(self):
        self.done.set()
        self.thread.join(timeout=5)

    def look(self):
        try:
            said = renew(self.store, self.job["id"], self.worker)
        except Exception:  # noqa: BLE001 (the catalog may be briefly busy; the next look tries again)
            return
        if said == "lost":
            self.lost.set()
        elif said == "cancel":
            self.cancelled.set()

    def write(self, values, event=None):
        """Change the job, if it is still this worker's. Otherwise stop."""
        with self.store.db.begin() as con:
            changed = con.execute(
                jobs.update()
                .where(jobs.c.id == self.job["id"], jobs.c.lease_owner == self.worker)
                .values(heartbeat=clock(), **values)
            )
            if changed.rowcount and event:
                record(con, self.job["id"], event[0], event[1], step=self.key, attempt=self.job["attempt"])
        if not changed.rowcount:
            self.lost.set()
            raise BackupIssue("stale", "Another worker has taken this job over.")

    def step(self, key):
        self.key = key
        self.write({"step": key, "progress": json.dumps(self.counters)}, ("step", self.labels.get(key, key)))

    def count(self, **counters):
        self.counters.update(counters)
        if time.monotonic() - self.wrote >= 1:
            self.wrote = time.monotonic()
            self.write({"progress": json.dumps(self.counters)})

    def say(self, text):
        self.write({}, ("info", text))

    def warn(self, text):
        self.write({}, ("warning", text))

    def stop_asked(self):
        if time.monotonic() - self.asked >= self.ASK_EVERY:
            self.asked = time.monotonic()
            self.look()
        return "lost" if self.lost.is_set() else "cancel" if self.cancelled.is_set() else False

    def publishing(self):
        self.look()
        if self.lost.is_set():
            raise BackupIssue("stale", "Another worker has taken this job over.")

    def keep(self, checkpoint):
        self.write({"checkpoint": json.dumps(checkpoint)})


def finish(store, job, worker, state, *, code=None, message=None, event=None, also=None, values=None):
    """End a job, if it is still this worker's: in one change, its state,
    its last event and whatever `also` writes with it. Returns whether it was."""
    with store.db.begin() as con:
        ended = con.execute(
            jobs.update()
            .where(jobs.c.id == job["id"], jobs.c.lease_owner == worker)
            .values(
                state=state, finished=now(), lease_owner=None, lease_until=None, slot=None, not_before=None,
                error_code=code, error=(message or "")[:400] or None, **(values or {}),
            )
        )
        if not ended.rowcount:
            return False
        if event:
            record(con, job["id"], event[0], event[1], step=job.get("step"), attempt=job["attempt"])
        if also:
            also(con)
    if job.get("operation") == "restore" and state in ("succeeded", "cancelled"):
        release_key(store, job["id"])
    return True


def release_key(store, job_id=None):
    """Take a reading key that was lent for one restore off this computer:
    when that restore is over, or when its time has run out. With no job
    named, whatever is due is taken back."""
    lent = sealing.lent(store.root)
    if not lent:
        return False
    if job_id is None:
        due = lent["until"] < clock()
        if not due and lent["job"] is not None:
            with store.db.connect() as con:
                state = con.execute(select(jobs.c.state).where(jobs.c.id == lent["job"])).scalar()
            due = state is None or state in ("succeeded", "cancelled")
    else:
        due = lent["job"] == job_id
    if due:
        sealing.take_back(store.root)
    return due


def put_back(store, job, worker, state, wait, message, *, uncounted=False):
    """Give a job back to the queue to be tried again after `wait` seconds."""
    with store.db.begin() as con:
        given = con.execute(
            jobs.update()
            .where(jobs.c.id == job["id"], jobs.c.lease_owner == worker)
            .values(
                state=state, lease_owner=None, lease_until=None, not_before=clock() + wait,
                attempt=job["attempt"] - 1 if uncounted else job["attempt"],
            )
        )
        if given.rowcount and message:
            record(con, job["id"], "warning", message, step=job.get("step"), attempt=job["attempt"])
    return bool(given.rowcount)


def project_of(store, job):
    with store.db.connect() as con:
        return con.execute(
            select(projects).where(projects.c.ref == job["project_ref"], projects.c.org == job["org"])
        ).mappings().first()


def open_repository(store, name):
    try:
        return repository.named(store.root, name)
    except repository.Unavailable as exc:
        raise BackupIssue(exc.code, str(exc), transient=not isinstance(exc, repository.Misconfigured)) from exc


def set_row(job, manifest, repo, origin):
    """What the catalog keeps of a published set."""
    body = sealing.canonical(manifest)
    return dict(
        org=job["org"], project_ref=manifest["project"]["ref"], project_name=manifest["project"]["name"][:70],
        set_id=manifest["set"], repository=repo.name, origin=origin, created=manifest["created"],
        snapshot=manifest["snapshot"]["time"], size=manifest["summary"]["size"],
        manifest=hashlib.sha256(body).hexdigest(), key=manifest.get("key"),
        summary=json.dumps(manifest["summary"]), stored=now(), verified=now(),
    )


def do_backup(store, job, worker, reporter, drive):
    project = project_of(store, job)
    if project is None:
        raise BackupIssue("project_gone", "The project no longer exists.")
    repo = open_repository(store, job["repository"])
    signers = sealing.trusted(store.root)
    ref, checkpoint = project["ref"], loads(job["checkpoint"])
    manifest = None
    earlier = checkpoint.get("set")
    if earlier:
        # An earlier attempt may have published before it was interrupted.
        # A whole, signed set is the result; anything less is cleared away.
        if backup.check(repo, signers, ref, earlier)["ok"]:
            manifest = backup.manifest_of(repo, signers, ref, earlier)[0]
            reporter.say("An earlier attempt had already published %s. Nothing was copied twice." % earlier)
        else:
            backup.discard(repo, ref, earlier)
    if manifest is None:
        locks = store.root / "locks"
        locks.mkdir(exist_ok=True)
        hold = FileLock(str(locks / (ref + ".lock")), timeout=0)
        try:
            hold.acquire()
        except Timeout as exc:
            raise Waiting("The project is busy with another operation.") from exc
        work = store.root / "work" / ("job-%d-%d" % (job["id"], job["attempt"]))
        set_id = backup.new_set()
        try:
            reporter.keep({"set": set_id})
            manifest = backup.create(store, project, repo, work, reporter, set_id=set_id)
        except BackupIssue as issue:
            if issue.code != "stale":
                backup.discard(repo, ref, set_id)
            raise
        finally:
            hold.release()
            shutil.rmtree(work, ignore_errors=True)
    row = set_row(job, manifest, repo, "scheduled" if job["schedule_key"] else "manual")

    def also(con):
        con.execute(store.insert_once(sets, row, ["project_ref", "set_id"]))

    if finish(
        store, job, worker, "succeeded", also=also, values={"set_id": manifest["set"], "step": "publish"},
        event=("done", "Recovery set %s is stored and read back the same." % manifest["set"]),
    ):
        tidy_after(store, job, repo)
    # If the job was no longer this worker's, the set is still whole and
    # signed in the repository. It is left there; the worker that has the job
    # finds it by the name kept in the checkpoint and adopts it.


def tidy_after(store, job, repo):
    """After a set is published: let retention remove what it no longer
    keeps, and store a fresh copy of the catalog beside the sets, so the
    repository alone says what this installation holds. Neither can fail
    the backup that has just succeeded."""
    from . import recovery, schedule

    for task in (lambda: schedule.expire(store, job["project_ref"]), lambda: recovery.catalogue_backup(store, repo)):
        try:
            task()
        except Exception as exc:  # noqa: BLE001 (said, never raised)
            print("After backup job %d: %s did not finish." % (job["id"], type(exc).__name__), file=sys.stderr)


def do_verify(store, job, worker, reporter, drive):
    repo = open_repository(store, job["repository"])
    reporter.step("verify")
    result = backup.check(repo, sealing.trusted(store.root), job["project_ref"], job["set_id"])
    failed = [c for c in result["components"] if not c["ok"]]
    moment = now()

    def also(con):
        con.execute(
            checks.insert().values(
                job=job["id"], org=job["org"], project_ref=job["project_ref"], set_id=job["set_id"],
                time=moment, kind="archive", ok=int(result["ok"]), detail=json.dumps(result["components"]),
            )
        )
        con.execute(
            sets.update()
            .where(sets.c.project_ref == job["project_ref"], sets.c.set_id == job["set_id"])
            .values(**({"verified": moment, "verify_failed": None} if result["ok"] else {"verify_failed": moment}))
        )

    if result["ok"]:
        finish(store, job, worker, "succeeded", also=also,
               event=("done", "Every stored part matches the signed manifest."))
    else:
        message = "Verification failed in %s: %s" % (
            ", ".join(c["name"] for c in failed), failed[0].get("problem", "it does not match."),
        )
        finish(store, job, worker, "failed", code="verification_failed", message=message, also=also,
               event=("error", message))


class Kept(dict):
    """A restore's finished stages, written to the catalog as each is set."""

    def __init__(self, found, save):
        super().__init__(found)
        self.save = save

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        self.save()


def do_restore(store, job, worker, reporter, drive):
    with store.db.connect() as con:
        member = con.execute(
            select(users).where(users.c.id == job["actor"], users.c.org == job["org"])
        ).mappings().first()
    if member is None or member["role"] != "owner":
        raise BackupIssue("denied", "The member who asked for this restore is no longer an owner here.")
    repo = open_repository(store, job["repository"])
    signers = sealing.trusted(store.root)
    try:
        # A kit is only ever named by whoever runs the command on this
        # computer. The console never passes one.
        kit = loads(job["params"]).get("kit")
        readers = sealing.readers(store.root, Path(kit) if kit else None)
    except sealing.KeyIssue as exc:
        raise BackupIssue(exc.code, str(exc)) from exc
    checkpoint = loads(job["checkpoint"])
    done = Kept(checkpoint.get("done") or {}, lambda: reporter.keep({"target": checkpoint.get("target"), "done": dict(done)}))

    def reserve_target(manifest):
        target = restore.reserve(store, member, manifest, "restore-%d" % job["id"], reporter, drive=drive)
        if checkpoint.get("target") != target["ref"]:
            # A different destination than an earlier attempt filled: start it over.
            dict.clear(done)
            checkpoint["target"] = target["ref"]
        with store.db.begin() as con:
            con.execute(
                store.insert_once(
                    attempts,
                    dict(job=job["id"], org=job["org"], source_ref=job["project_ref"], set_id=job["set_id"],
                         state="reserved", created=now()),
                    ["job"],
                )
            )
            con.execute(
                attempts.update().where(attempts.c.job == job["id"])
                .values(target_ref=target["ref"], target_name=target["name"], state="restoring")
            )
        reporter.keep({"target": target["ref"], "done": dict(done)})
        return target

    work = store.root / "work" / ("job-%d-%d" % (job["id"], job["attempt"]))
    try:
        report = restore.restore_set(
            store, repo, signers, readers, job["project_ref"], job["set_id"], work, reserve_target, reporter, done=done
        )
    finally:
        shutil.rmtree(work, ignore_errors=True)
    moment = now()

    def also(con):
        con.execute(
            attempts.update().where(attempts.c.job == job["id"]).values(
                state="reconciled" if report["ok"] else "differs", report=json.dumps(report), finished=moment
            )
        )
        con.execute(
            checks.insert().values(
                job=job["id"], org=job["org"], project_ref=job["project_ref"], set_id=job["set_id"], time=moment,
                kind="drill", ok=int(report["ok"]),
                detail=json.dumps({"differences": report["differences"], "checks": report["checks"]}),
            )
        )
        if report["ok"]:
            con.execute(
                sets.update()
                .where(sets.c.project_ref == job["project_ref"], sets.c.set_id == job["set_id"])
                .values(drilled=moment)
            )

    if report["ok"]:
        finish(
            store, job, worker, "succeeded", also=also, values={"step": "report"},
            event=("done", "Restored into %s. The copy matches the set." % report["target"]["name"]),
        )
    else:
        failed = [c["name"] for c in report["checks"] if not c["ok"]]
        message = "The restored copy does not match the set: %d differences, %d failed checks. It is kept as %s." % (
            len(report["differences"]), len(failed), report["target"]["name"],
        )
        finish(store, job, worker, "failed", code="not_reconciled", message=message, also=also,
               event=("error", message), values={"step": "report"})


def do_branch(store, job, worker, reporter, drive):
    with store.db.connect() as con:
        member = con.execute(
            select(users).where(users.c.id == job["actor"], users.c.org == job["org"])
        ).mappings().first()
    params = loads(job["params"])
    if member is None or member["role"] == "viewer" or params.get("copy") == "data" and member["role"] != "owner":
        raise BackupIssue("denied", "The member who asked for this branch may no longer make it.")
    parent = project_of(store, job)
    if parent is None:
        raise BackupIssue("project_gone", "Production was deleted before the branch was made.")
    with store.db.connect() as con:
        if not store.access(con, member, parent["ref"]):
            raise BackupIssue("denied", "The member who asked for this branch no longer has access to production.")
    work = store.root / "work" / ("job-%d-%d" % (job["id"], job["attempt"]))
    try:
        report = branches.make(
            store, member, parent, params["name"], params["copy"], work, "branch-%d" % job["id"], reporter,
            drive=drive,
        )
    finally:
        shutil.rmtree(work, ignore_errors=True)
    kept = json.dumps(loads(job["checkpoint"]) | {"report": report})
    if report["ok"]:
        finish(
            store, job, worker, "succeeded", values={"step": "report", "checkpoint": kept},
            event=("done", "Branch %s is ready as %s." % (report["branch"], report["target"]["name"])),
        )
    else:
        failed = [c["name"] for c in report["checks"] if not c["ok"]]
        message = "The branch does not match production: %d differences, %d failed checks. It is kept as %s." % (
            len(report["differences"]), len(failed), report["target"]["name"],
        )
        finish(store, job, worker, "failed", code="branch_partial", message=message, event=("error", message),
               values={"step": "report", "checkpoint": kept})


HANDLERS = {"backup": do_backup, "verify": do_verify, "restore": do_restore, "branch": do_branch}


def run_one(store, worker, *, drive=None):
    """Take one job and work on it until it ends or is given back. Returns
    whether there was a job."""
    job = claim(store, worker)
    if job is None:
        return False
    reporter = Reporter(store, job, worker)
    try:
        HANDLERS[job["operation"]](store, job, worker, reporter, drive)
    except Waiting as wait:
        put_back(store, job, worker, "waiting_for_dependency", 5, None, uncounted=True)
        first = loads(job["checkpoint"]).get("waited") is None
        if first:
            with store.db.begin() as con:
                record(con, job["id"], "info", "%s Waiting for it to finish." % wait, attempt=job["attempt"])
                merged = loads(job["checkpoint"]) | {"waited": True}
                con.execute(jobs.update().where(jobs.c.id == job["id"]).values(checkpoint=json.dumps(merged)))
    except BackupIssue as issue:
        settle(store, job, worker, issue)
    except Exception as exc:  # noqa: BLE001 (a job must end in a state whatever went wrong)
        # The kind of fault only: its text can quote a statement or a path.
        print("Recovery job %d stopped (%s)." % (job["id"], type(exc).__name__), file=sys.stderr)
        message = "The job stopped unexpectedly (%s). Nothing was published." % type(exc).__name__
        finish(store, job, worker, "failed", code="internal", message=message, event=("error", message))
    finally:
        reporter.close()
    return True


def settle(store, job, worker, issue):
    """What becomes of a job whose work stopped for a reason."""
    if issue.code == "stale":
        # Not this worker's any more. The worker that has it writes its story.
        return
    if issue.code == "cancelled":
        finish(store, job, worker, "cancelled", event=("info", "Cancelled. Nothing was published."))
        return
    if issue.transient and job["attempt"] < job["max_attempts"]:
        wait = min(BACKOFF * 2 ** (job["attempt"] - 1), LONGEST_WAIT)
        put_back(
            store, job, worker, "waiting_for_dependency" if issue.code in WAITS else "queued", wait,
            "%s Trying again in %d seconds (attempt %d of %d)." % (issue, wait, job["attempt"], job["max_attempts"]),
        )
        return
    finish(store, job, worker, "failed", code=issue.code, message=str(issue), event=("error", str(issue)))


def cancel(store, job_id, org):
    """Ask for a job to stop. One not yet started stops at once; one under
    way stops at its next safe point, before anything is published."""
    with store.db.begin() as con:
        row = con.execute(select(jobs).where(jobs.c.id == job_id, jobs.c.org == org)).mappings().first()
        if row is None:
            return None
        if row["state"] in CLOSED:
            raise Conflict("That job has already finished.", row)
        if row["lease_owner"] is None:
            con.execute(
                jobs.update().where(jobs.c.id == job_id, jobs.c.lease_owner.is_(None), jobs.c.state.in_(OPEN))
                .values(state="cancelled", cancel=1, finished=now(), slot=None, not_before=None)
            )
            record(con, job_id, "info", "Cancelled before it started.", attempt=row["attempt"])
        else:
            con.execute(jobs.update().where(jobs.c.id == job_id, jobs.c.state.in_(OPEN)).values(cancel=1, state="cancelling"))
            record(con, job_id, "info", "Cancelling at the next safe point.", attempt=row["attempt"])
        return con.execute(select(jobs).where(jobs.c.id == job_id)).mappings().one()


def retry(store, job_id, org):
    """Queue a failed or cancelled job again. It starts from a fresh check of
    readiness and keeps what earlier attempts verifiably finished."""
    if not switched_on():
        raise Refused(OFF)
    if recovery_mode(store.root):
        raise Refused(IN_RECOVERY)
    with store.db.begin() as con:
        row = con.execute(select(jobs).where(jobs.c.id == job_id, jobs.c.org == org)).mappings().first()
        if row is None:
            return None
        if row["state"] not in ("failed", "cancelled"):
            raise Conflict("Only a failed or cancelled job can be retried.", row)
        slot = slot_for(row["operation"], row["project_ref"], row["set_id"])
        other = con.execute(select(jobs).where(jobs.c.slot == slot)).mappings().first()
        if other is not None:
            raise Conflict(TAKEN[row["operation"]], other)
        checkpoint = loads(row["checkpoint"])
        checkpoint.pop("waited", None)
        again = con.execute(
            jobs.update().where(jobs.c.id == job_id, jobs.c.state == row["state"]).values(
                state="queued", cancel=0, attempt=0, error=None, error_code=None, finished=None, slot=slot,
                not_before=None, lease_owner=None, lease_until=None, checkpoint=json.dumps(checkpoint),
            )
        )
        if again.rowcount:
            record(con, job_id, "audit", "Retry requested.")
        return con.execute(select(jobs).where(jobs.c.id == job_id)).mappings().one()


def view(row, *, moment=None):
    """A job as the console shows it. Nothing here is a secret."""
    moment = clock() if moment is None else moment
    is_open = row["state"] in OPEN
    quiet = None
    if is_open and row["heartbeat"] is not None and row["lease_owner"] is not None:
        quiet = max(0, int(moment - row["heartbeat"]))
    wait = None
    if is_open and row["lease_owner"] is None and row["not_before"]:
        wait = max(0, int(row["not_before"] - moment))
    return {
        "id": row["id"], "operation": row["operation"], "state": row["state"], "step": row["step"],
        "steps": [{"key": key, "name": name} for key, name in STEPS[row["operation"]]],
        "attempt": row["attempt"], "attempts": row["max_attempts"], "progress": loads(row["progress"]),
        "set": row["set_id"], "project": row["project_ref"], "request": row["request_id"],
        "scheduled": bool(row["schedule_key"]), "created": row["created"], "started": row["started"],
        "finished": row["finished"], "cancelRequested": bool(row["cancel"]),
        # Seconds since the worker last said it was alive. It says so three
        # times in a lease; two misses mean the screen may be showing an old
        # picture, a little before another worker is allowed to take over.
        "quietFor": quiet, "stale": quiet is not None and quiet > LEASE * 2 / 3, "retryIn": wait,
        "error": None if not row["error"] else {
            "code": row["error_code"], "message": row["error"], "advice": ADVICE.get(row["error_code"] or "", ""),
        },
    }


def events_after(store, job_id, cursor=0, limit=200):
    with store.db.connect() as con:
        rows = con.execute(
            select(job_events).where(job_events.c.job == job_id, job_events.c.id > cursor)
            .order_by(job_events.c.id).limit(limit)
        ).mappings().all()
    return [
        {"id": r["id"], "time": r["time"], "attempt": r["attempt"], "step": r["step"], "kind": r["kind"],
         "message": r["message"]}
        for r in rows
    ]


def keep_running(store, worker=None, *, idle=1.0, until=None, beside=None):
    """A worker's loop for recovery jobs: one at a time, for as long as the
    process lives. `beside` is called between jobs, for the schedule."""
    worker = worker or worker_name()
    while until is None or not until.is_set():
        try:
            if recovery_mode(store.root):
                time.sleep(idle * 5)
                continue
            if beside:
                beside(store)
            if not run_one(store, worker):
                time.sleep(idle)
        except Exception as exc:  # noqa: BLE001 (the loop outlives any one fault)
            print("Recovery worker error (%s). Retrying in five seconds." % type(exc).__name__, file=sys.stderr)
            time.sleep(5)
