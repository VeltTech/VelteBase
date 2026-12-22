"""When backups run by themselves, which sets are kept, and how protected a
project is right now.

A schedule is a time of day in a named time zone. A run is identified by the
project and the local date it was due on, so whichever worker notices it is
due, and however many notice, it happens once. A worker that was down when a
run fell due makes the latest missed run when it comes back, once, and says
it was late; it does not replay every day it was away.

Retention says which sets may go. It never removes the newest good set, a
set on hold, or a set something is using, and it shows what it would remove
before anything is removed.
"""

from datetime import datetime, timedelta, timezone
import json
import os
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select

from . import jobs, repository, sealing
from .store import audit, job_events, now, policies, projects, sets
from .store import jobs as job_rows

DEFAULTS = {
    "enabled": 0, "hour": 2, "minute": 0, "timezone": "UTC", "keep_daily": 7, "keep_weekly": 4, "repository": None,
}
# A run missed by more than this is not made up: the next one is near enough.
CATCH_UP = timedelta(hours=20)
# A run that started this long after it was due is called late.
LATE = timedelta(minutes=10)
# How long past a due run before the project is called overdue.
GRACE = timedelta(hours=2)
# The scheduler says it is alive this often; silence for longer is a warning.
BEAT = "scheduler.json"
SILENT_AFTER = 180
# What the pilot asks for. Stated beside what was measured, never instead of it.
RPO_TARGET_MINUTES = 15
RTO_TARGET_HOURS = 4
clock = time.time


class PolicyIssue(ValueError):
    """Why a schedule was not accepted. Safe to show."""


def zone(name):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise PolicyIssue("Choose a time zone by its name, such as UTC or Africa/Johannesburg.") from exc


def policy_of(store, ref):
    with store.db.connect() as con:
        row = con.execute(select(policies).where(policies.c.project_ref == ref)).mappings().first()
    found = dict(DEFAULTS)
    if row:
        found.update({key: row[key] for key in DEFAULTS})
        found["updated"] = row["updated"]
    for key in ("pitr", "pitr_base", "pitr_shipped", "pitr_covers", "pitr_problem"):
        found[key] = row[key] if row else None
    found["saved"] = bool(row)
    return found


def save_policy(store, project, member, asked):
    """Set a project's schedule and retention. Returns the saved policy."""
    current = policy_of(store, project["ref"])
    values = {key: asked.get(key, current[key]) for key in DEFAULTS}
    try:
        values["enabled"] = int(bool(values["enabled"]))
        for key, low, high in (("hour", 0, 23), ("minute", 0, 59), ("keep_daily", 1, 90), ("keep_weekly", 0, 52)):
            if isinstance(values[key], bool) or not isinstance(values[key], int) or not low <= values[key] <= high:
                raise PolicyIssue("%s must be a whole number from %d to %d." % (key.replace("_", " "), low, high))
    except TypeError as exc:
        raise PolicyIssue("That is not a schedule.") from exc
    if not isinstance(values["timezone"], str) or len(values["timezone"]) > 64:
        raise PolicyIssue("Choose a time zone by its name.")
    zone(values["timezone"])
    if values["repository"] is not None:
        if not isinstance(values["repository"], str) or values["repository"] not in repository.available(store.root)[0]:
            raise PolicyIssue("Choose one of this installation's repositories.")
    values.update(org=project["org"], updated=now(), updated_by=member["id"])
    with store.db.begin() as con:
        con.execute(store.insert_once(policies, dict(project_ref=project["ref"], **values), ["project_ref"]))
        con.execute(policies.update().where(policies.c.project_ref == project["ref"]).values(**values))
    return policy_of(store, project["ref"])


def starting_policy(store, project, member, timezone=None):
    """A new project starts with a daily backup, so it is protected without
    anyone having to remember to switch it on. It runs at the time of day the
    project was made, in the time zone of the person who made it when their
    browser said, else the workspace's latest saved schedule, else UTC.
    Nothing is set when the recovery key is not set up yet, since every run
    would fail (setting the key up gives waiting projects theirs), nor when
    the project already has a schedule. Returns whether one was set."""
    if not sealing.ready(store.root):
        return False
    with store.db.connect() as con:
        if con.execute(select(policies.c.project_ref).where(policies.c.project_ref == project["ref"])).first():
            return False
        earlier = con.execute(
            select(policies.c.timezone).where(policies.c.org == project["org"]).order_by(policies.c.updated.desc())
        ).first()
    name = "UTC"
    for candidate in (timezone, earlier[0] if earlier else None):
        if isinstance(candidate, str) and 0 < len(candidate) <= 64:
            try:
                zone(candidate)
            except PolicyIssue:
                continue
            name = candidate
            break
    made = made_at(project).astimezone(zone(name))
    values = dict(DEFAULTS, enabled=1, timezone=name, hour=made.hour, minute=made.minute)
    values.update(org=project["org"], updated=now(), updated_by=member["id"])
    with store.db.begin() as con:
        con.execute(store.insert_once(policies, dict(project_ref=project["ref"], **values), ["project_ref"]))
    return True


def made_at(project):
    """When the project was made, or now when that is not known."""
    try:
        moment = datetime.fromisoformat(project.get("created") or "")
    except (TypeError, ValueError):
        return datetime.now(timezone.utc)
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def made_by_someone(project):
    """A project someone created, not a restored copy or a branch Velte made."""
    key = (project.get("request_key") or "").lower()
    return not project.get("parent_ref") and not key.startswith(("restore-", "branch-"))


def start_waiting(store, member, timezone=None):
    """Once the recovery key is set up, every project someone created that has
    no schedule yet gets its starting one. Returns how many did."""
    with store.db.connect() as con:
        waiting = con.execute(
            select(projects)
            .where(projects.c.org == member["org"])
            .where(projects.c.ref.not_in(select(policies.c.project_ref)))
        ).mappings().all()
    return sum(
        starting_policy(store, dict(row), member, timezone)
        for row in waiting
        if made_by_someone(row) and row["state"] not in ("deleting",)
    )


def at(policy, day, tz):
    return datetime(day.year, day.month, day.day, policy["hour"], policy["minute"], tzinfo=tz)


def due(policy, moment):
    """The latest time this schedule should have run, at or before `moment`."""
    tz = zone(policy["timezone"])
    local = moment.astimezone(tz)
    run = at(policy, local.date(), tz)
    if run > local:
        run = at(policy, local.date() - timedelta(days=1), tz)
    return run


def next_run(policy, moment):
    tz = zone(policy["timezone"])
    local = moment.astimezone(tz)
    run = at(policy, local.date(), tz)
    if run <= local:
        run = at(policy, local.date() + timedelta(days=1), tz)
    return run


def run_key(ref, run):
    # The local date and time of the run, so a schedule moved to a later time
    # on a day that already had its backup still runs at the new time.
    return "%s:%s" % (ref, run.strftime("%Y-%m-%dT%H:%M"))


def beat(root, worker):
    try:
        draft = root / (BEAT + ".new")
        draft.write_text(json.dumps({"time": clock(), "worker": worker}), encoding="utf8")
        os.replace(draft, root / BEAT)
    except OSError:
        pass


def scheduler_quiet(root):
    """Seconds since a scheduler last said it was alive, or None if never."""
    try:
        return max(0, clock() - json.loads((root / BEAT).read_text(encoding="utf8"))["time"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


_last_tick = [0.0]


def tick(store, moment=None, worker="worker", *, every=30):
    """Start whatever is due. Safe to call often and from several workers."""
    if moment is None:
        if clock() - _last_tick[0] < every:
            return []
        _last_tick[0] = clock()
        moment = datetime.fromtimestamp(clock(), timezone.utc)
    beat(store.root, worker)
    jobs.release_key(store)
    if not jobs.switched_on() or jobs.recovery_mode(store.root):
        return []
    started = []
    with store.db.connect() as con:
        rows = con.execute(
            select(policies, projects.c.state)
            .join(projects, projects.c.ref == policies.c.project_ref)
            .where(policies.c.enabled == 1)
        ).mappings().all()
    for row in rows:
        try:
            run = due(row, moment)
        except PolicyIssue:
            continue
        late = moment - run
        # Not for a time before the schedule was switched on, and not for a
        # run so old that the next one is the better backup.
        if late > CATCH_UP or run.astimezone(timezone.utc).isoformat(timespec="seconds") < row["updated"]:
            continue
        key = run_key(row["project_ref"], run)
        try:
            job, made = jobs.submit(
                store, org=row["org"], operation="backup", project_ref=row["project_ref"],
                request_key="schedule-" + key, schedule_key=key, repository=row["repository"],
            )
        except (jobs.Conflict, jobs.Refused):
            # A backup is already under way for it. That one is the run.
            continue
        if made:
            started.append(job["id"])
            if late > LATE:
                with store.db.begin() as con:
                    jobs.record(
                        con, job["id"], "warning",
                        "This run was due at %s and started %d minutes late: no scheduler was running then."
                        % (run.isoformat(timespec="minutes"), late.total_seconds() // 60),
                    )
    return started


# ---- Retention ------------------------------------------------------------


def plan(rows, policy, moment, in_use=()):
    """Which sets stay and why, and which may go. `rows` are a project's
    sets that are still stored. Nothing is removed here."""
    tz = zone(policy["timezone"])
    rows = sorted(rows, key=lambda r: r["created"], reverse=True)
    reasons = {r["set_id"]: [] for r in rows}

    def good(row):
        return row["stored"] and not row["verify_failed"]

    def when(row):
        return datetime.fromisoformat(row["created"]).astimezone(tz)

    latest_good = next((r for r in rows if good(r)), None)
    if latest_good:
        reasons[latest_good["set_id"]].append("the latest good set")
    days, weeks = {}, {}
    for row in rows:
        if row["hold"]:
            reasons[row["set_id"]].append("on hold")
        if row["set_id"] in in_use:
            reasons[row["set_id"]].append("in use")
        if moment - when(row) < timedelta(hours=24):
            reasons[row["set_id"]].append("made in the last day")
        if good(row):
            days.setdefault(when(row).date(), row)
            weeks.setdefault(when(row).isocalendar()[:2], row)
    for row in list(days.values())[: policy["keep_daily"]]:
        reasons[row["set_id"]].append("daily")
    for row in list(weeks.values())[: policy["keep_weekly"]]:
        reasons[row["set_id"]].append("weekly")
    return {
        "keep": [{"set": r["set_id"], "created": r["created"], "why": reasons[r["set_id"]]} for r in rows if reasons[r["set_id"]]],
        "expire": [{"set": r["set_id"], "created": r["created"], "size": r["size"]} for r in rows if not reasons[r["set_id"]]],
    }


def stored_sets(store, ref):
    with store.db.connect() as con:
        return con.execute(
            select(sets).where(sets.c.project_ref == ref, sets.c.removed.is_(None)).order_by(sets.c.created.desc())
        ).mappings().all()


def sets_in_use(store, ref):
    with store.db.connect() as con:
        return {
            row[0]
            for row in con.execute(
                select(job_rows.c.set_id).where(
                    job_rows.c.project_ref == ref, job_rows.c.state.in_(jobs.OPEN), job_rows.c.set_id.is_not(None)
                )
            )
        }


def preview(store, ref, moment=None):
    moment = moment or datetime.fromtimestamp(clock(), timezone.utc)
    return plan(stored_sets(store, ref), policy_of(store, ref), moment, sets_in_use(store, ref))


def expire(store, ref, moment=None, *, request_id="retention"):
    """Remove the sets retention no longer keeps. Returns what was removed
    and what could not be: a repository this installation may only add to
    is left alone, and its expired sets are reported instead."""
    from . import backup

    moment = moment or datetime.fromtimestamp(clock(), timezone.utc)
    rows = {r["set_id"]: r for r in stored_sets(store, ref)}
    outcome = {"removed": [], "left": []}
    for item in plan(list(rows.values()), policy_of(store, ref), moment, sets_in_use(store, ref))["expire"]:
        row = rows[item["set"]]
        try:
            repo = repository.named(store.root, row["repository"])
            if not getattr(repo, "may_remove", True):
                outcome["left"].append(item["set"])
                continue
            backup.remove(repo, ref, row["set_id"])
        except (repository.Unavailable, backup.BackupIssue):
            outcome["left"].append(item["set"])
            continue
        with store.db.begin() as con:
            con.execute(sets.update().where(sets.c.id == row["id"]).values(removed=now()))
            con.execute(
                audit.insert().values(
                    time=now(), org=row["org"], project_ref=ref, actor=None, request_id=request_id,
                    action="set.expire", outcome="done", detail=row["set_id"],
                )
            )
        outcome["removed"].append(item["set"])
    return outcome


# ---- How protected a project is --------------------------------------------

_reach = {}


def reachable(store, name, *, every=60):
    """Whether a repository answers, asked at most once a minute."""
    known = _reach.get((str(store.root), name))
    if known and clock() - known[0] < every:
        return known[1], known[2]
    try:
        repo = repository.named(store.root, name)
        repo.check()
        if (store.root / repository.KNOWN).is_file():
            repository.confirm(store.root, repo)
        found = (True, repository.describe(repo))
    except repository.Unavailable as exc:
        found = (False, {"name": name or "default", "problem": str(exc)})
    _reach[(str(store.root), name)] = (clock(), *found)
    return found


def protection(store, project, moment=None, *, worker_online=True):
    """What can honestly be said about a project's backups right now."""
    moment = moment or datetime.fromtimestamp(clock(), timezone.utc)
    ref = project["ref"]
    policy = policy_of(store, ref)
    rows = stored_sets(store, ref)
    good = next((r for r in rows if r["stored"] and not r["verify_failed"]), None)
    failed = [r for r in rows if r["verify_failed"]]
    ok, repo = reachable(store, policy["repository"])
    keys = sealing.custody(store.root)
    quiet = scheduler_quiet(store.root)
    scheduler_on = worker_online and quiet is not None and quiet < SILENT_AFTER
    reasons, status = [], "protected"
    age = None
    if good:
        age = int((moment - datetime.fromisoformat(good["snapshot"] or good["created"])).total_seconds())
    if not jobs.switched_on():
        reasons.append("Backups are switched off on this installation.")
    if not keys["ready"]:
        status = "unprotected"
        reasons.append("Recovery keys have not been set up, so nothing can be backed up yet.")
    if not good:
        status = "unprotected"
        reasons.append("There is no good recovery set of this project.")
    if status != "unprotected":
        if policy["enabled"]:
            last_due = due(policy, moment)
            enabled_at = datetime.fromisoformat(policy["updated"])
            newest = datetime.fromisoformat(good["created"])
            if last_due >= enabled_at and newest < last_due and moment - last_due > GRACE:
                status = "overdue"
                reasons.append(
                    "The backup due at %s has not been made." % last_due.astimezone(timezone.utc).isoformat(timespec="minutes")
                )
            if not scheduler_on:
                status = "overdue" if status == "overdue" else "attention"
                reasons.append("No scheduler is running, so scheduled backups will not start. Start the Velte worker.")
        else:
            status = "attention"
            reasons.append("No schedule is on. Backups happen only when someone starts one.")
        if not ok:
            status = "overdue" if status == "overdue" else "attention"
            reasons.append("The repository cannot be reached: %s" % repo.get("problem", ""))
        if failed and failed[0]["set_id"] == rows[0]["set_id"]:
            status = "attention"
            reasons.append("The newest set failed verification. The latest good set is older.")
    # A backup that did not finish is said, with its reason, until a later
    # one succeeds.
    with store.db.connect() as con:
        last_job = con.execute(
            select(job_rows).where(job_rows.c.project_ref == ref, job_rows.c.operation == "backup")
            .order_by(job_rows.c.id.desc()).limit(1)
        ).mappings().first()
    trouble = None
    if last_job is not None and last_job["state"] == "failed":
        trouble = {"job": last_job["id"], "state": "failed", "message": last_job["error"], "code": last_job["error_code"]}
        reasons.insert(0, "The last backup did not finish: %s" % (last_job["error"] or "it stopped."))
    elif last_job is not None and last_job["state"] == "waiting_for_dependency":
        with store.db.connect() as con:
            said = con.scalar(
                select(job_events.c.message).where(job_events.c.job == last_job["id"], job_events.c.kind == "warning")
                .order_by(job_events.c.id.desc()).limit(1)
            )
        trouble = {"job": last_job["id"], "state": "waiting", "message": said, "code": None}
        reasons.insert(0, "A backup is waiting to be tried again: %s" % (said or "something it needs is not answering."))
    if trouble and status == "protected":
        status = "attention"
    if ok and repo.get("distance") == "same-disk":
        reasons.append(
            "Recovery sets are kept on the same disk as the project. That protects against a mistake or a "
            "damaged project, not against losing this computer."
        )
    if keys["identityHere"] and not keys["lent"]:
        reasons.append("The key that reads recovery sets is kept on this computer, beside what it protects.")
    from . import pitr

    point = pitr.summary(store, ref, policy)
    if point["state"] in ("behind", "attention"):
        reasons.append(
            "Point-in-time recovery: %s" % (point.get("problem") or "the database's log has not been stored lately.")
        )
        if status == "protected":
            status = "attention"
    return {
        "status": status,
        "reasons": reasons,
        "switchedOn": jobs.switched_on(),
        "recoveryMode": jobs.recovery_mode(store.root),
        "keys": keys,
        "repository": repo | {"reachable": ok},
        "schedule": {
            "enabled": bool(policy["enabled"]), "hour": policy["hour"], "minute": policy["minute"],
            "timezone": policy["timezone"], "keepDaily": policy["keep_daily"], "keepWeekly": policy["keep_weekly"],
            "repository": policy["repository"],
            # False until a schedule is first saved for the project.
            "saved": policy["saved"],
            "next": next_run(policy, moment).isoformat(timespec="minutes") if policy["enabled"] else None,
            "nextUtc": next_run(policy, moment).astimezone(timezone.utc).isoformat(timespec="minutes")
            if policy["enabled"] else None,
            "schedulerOnline": scheduler_on,
        },
        "last": None if not good else {
            "set": good["set_id"], "created": good["created"], "snapshot": good["snapshot"], "size": good["size"],
            "verified": good["verified"], "drilled": good["drilled"], "ageSeconds": age,
        },
        "trouble": trouble,
        "pointInTime": point,
        "counts": {"sets": len(rows), "failed": len(failed), "drilled": sum(1 for r in rows if r["drilled"])},
        # Targets are what was asked for. What a set can give is its age:
        # work done since the last set is not in it. Minutes-level recovery
        # needs point-in-time recovery, which is reported separately.
        "objectives": {
            "rpoTargetMinutes": RPO_TARGET_MINUTES,
            "rtoTargetHours": RTO_TARGET_HOURS,
            "rpoBySnapshots": "untested" if not good else "at most the time since the last set",
            "pointInTime": {
                "off": "not configured", "on": "on, database only", "behind": "on, but its log is not being stored",
                "attention": "on, needs attention",
            }[point["state"]],
            "rto": "measured" if any(r["drilled"] for r in rows) else "untested",
        },
    }


def alerts(store, rows, worker_on):
    """What about backups needs someone's attention now, for the bell. Only
    for projects someone has started protecting: one that has never had a
    schedule or a set is not nagged about."""
    found = []
    for p in rows:
        if p["state"] != "ready":
            continue
        policy = policy_of(store, p["ref"])
        if not policy["enabled"] and not stored_sets(store, p["ref"]):
            continue
        told = protection(store, p, worker_online=worker_on)
        if told["status"] in ("overdue", "unprotected") or (
            told["status"] == "attention" and policy["enabled"] and told["reasons"]
        ):
            found.append(
                {
                    "key": "backup:" + p["ref"],
                    "message": "Backups: " + told["reasons"][0],
                    "project": {"ref": p["ref"], "name": p["name"]},
                    "path": "/project?ref=" + p["ref"] + "&view=backups",
                }
            )
    return found


def set_view(row):
    """A recovery set as the console lists it."""
    try:
        summary = json.loads(row["summary"] or "{}")
    except ValueError:
        summary = {}
    return {
        "id": row["set_id"], "created": row["created"], "snapshot": row["snapshot"], "size": row["size"],
        "origin": row["origin"], "repository": row["repository"], "key": row["key"],
        "stored": row["stored"], "verified": row["verified"], "verifyFailed": row["verify_failed"],
        "drilled": row["drilled"], "hold": bool(row["hold"]), "removed": row["removed"],
        "tables": summary.get("tables"), "rows": summary.get("rows"), "accounts": summary.get("accounts"),
        "files": summary.get("files"), "fileBytes": summary.get("fileBytes"),
        "functions": [f for f in summary.get("functions", []) if f != "main"],
    }
