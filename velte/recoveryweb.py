"""The console's routes for backups and recovery.

Who may do what:
- an owner sets schedules and retention, puts sets on hold, and restores;
- a developer starts backups, checks sets, and follows jobs;
- a viewer sees whether the project is protected, and nothing else.

Nothing a browser sends is ever used as a path, an address or a command.
A restore is asked for in two steps: a preview, which answers with what
would happen and a token, and the restore itself, which is accepted only
from the same member, for the same set as it still is, before the token runs
out, and once.
"""

import hashlib
import json
import re
import secrets
import threading
import uuid

from flask import Response, abort, g, jsonify, request
from sqlalchemy import func, select

from . import backup, jobs, repository, restore, schedule, sealing
from .backup import BackupIssue
from .health import worker_online
from .store import attempts, checks, now, orgs, previews
from .store import jobs as job_rows
from .store import sets

KEY = re.compile(r"[a-zA-Z0-9_-]{12,64}")
PREVIEW_SECONDS = 600
# How long a kit's reading key stays on this computer for a restore that
# stopped and may be tried again. One that finishes takes it off at once.
LEND_SECONDS = 2 * 3600
# How long new keys wait for their kit to be confirmed as saved.
DRAFT_SECONDS = 900


def took(report):
    """How long a whole restore took, from its stored report; None when the report does not say."""
    timings = jobs.loads(report).get("seconds") if report else None
    whole = timings.get("finished") if isinstance(timings, dict) else None
    return whole if isinstance(whole, (int, float)) and not isinstance(whole, bool) else None


def register(app, store):
    # New keys whose kit has been handed out and not yet confirmed as saved.
    # They live in this process only: unconfirmed, they are never written.
    drafts, drafts_lock = {}, threading.Lock()

    def project(ref):
        with store.db.connect() as con:
            found = store.access(con, g.member, ref)
        if not found:
            abort(404)
        return found

    def at_least(role, message):
        order = ("viewer", "developer", "owner")
        if order.index(g.member["role"]) < order.index(role):
            abort(403, message)

    def installation_owner():
        """Recovery keys belong to the whole installation: every workspace's
        sets and the catalog copy are sealed for them. In the console, only an
        owner of an installation with one workspace may change them; with more,
        they are changed on this computer with manage.py."""
        at_least("owner", "Only a workspace owner can make recovery keys.")
        with store.db.connect() as con:
            workspaces = con.scalar(select(func.count()).select_from(orgs))
        if workspaces != 1:
            abort(
                403,
                "Recovery keys belong to every workspace on this computer, so they "
                "are changed there: python manage.py recovery rotate-keys",
            )

    def request_id():
        given = request.headers.get("X-Request-Id", "")
        try:
            return str(uuid.UUID(given))
        except ValueError:
            return str(uuid.uuid4())

    def idempotency_key():
        key = request.headers.get("Idempotency-Key", "")
        if not KEY.fullmatch(key):
            abort(400, "Supply an Idempotency-Key of 12 to 64 characters.")
        return key

    def noted(p, action, outcome, rid, detail=None):
        jobs.note(
            store, org=g.member["org"], actor=g.member["id"], project_ref=p["ref"], action=action,
            outcome=outcome, request_id=rid, detail=detail,
        )

    def refused(exc, p, action, rid):
        """An answer for work that was not accepted, and a line saying so."""
        noted(p, action, "refused", rid, str(exc))
        if isinstance(exc, jobs.Conflict):
            return jsonify(error=str(exc), job=exc.job["id"] if exc.job else None, request=rid), 409
        if isinstance(exc, jobs.Refused):
            return jsonify(error=str(exc), request=rid), 503
        return jsonify(error=str(exc), code=getattr(exc, "code", None), request=rid), 503 if getattr(exc, "transient", False) else 409

    def stored_set(p, set_id):
        if not backup.SET.fullmatch(set_id):
            abort(404)
        with store.db.connect() as con:
            row = con.execute(
                select(sets).where(sets.c.project_ref == p["ref"], sets.c.org == p["org"], sets.c.set_id == set_id)
            ).mappings().first()
        if not row or row["removed"]:
            abort(404)
        return row

    def job_of(p, job_id):
        with store.db.connect() as con:
            row = con.execute(
                select(job_rows).where(
                    job_rows.c.id == job_id, job_rows.c.org == p["org"], job_rows.c.project_ref == p["ref"]
                )
            ).mappings().first()
        if not row:
            abort(404)
        return row

    def protection(p):
        return schedule.protection(store, p, worker_online=worker_online(store.root))

    @app.get("/api/projects/<ref>/backups")
    def backups(ref):
        p = project(ref)
        found = protection(p)
        if g.member["role"] == "viewer":
            # Enough to know whether to worry, and no more.
            return jsonify(
                protection={
                    "status": found["status"], "reasons": found["reasons"][:3],
                    "last": found["last"] and {"created": found["last"]["created"]},
                    "schedule": {"enabled": found["schedule"]["enabled"], "next": found["schedule"]["next"]},
                },
                limited=True,
            )
        with store.db.connect() as con:
            rows = con.execute(
                select(sets).where(sets.c.project_ref == p["ref"], sets.c.org == p["org"])
                .order_by(sets.c.created.desc()).limit(200)
            ).mappings().all()
            recent = con.execute(
                select(job_rows).where(
                    job_rows.c.project_ref == p["ref"], job_rows.c.org == p["org"], job_rows.c.operation != "branch"
                )
                .order_by(job_rows.c.id.desc()).limit(30)
            ).mappings().all()
            tried = con.execute(
                select(attempts).where(attempts.c.source_ref == p["ref"], attempts.c.org == p["org"])
                .order_by(attempts.c.id.desc()).limit(30)
            ).mappings().all()
            checked = con.execute(
                select(checks).where(checks.c.project_ref == p["ref"], checks.c.org == p["org"])
                .order_by(checks.c.id.desc()).limit(60)
            ).mappings().all()
        return jsonify(
            protection=found,
            sets=[schedule.set_view(row) for row in rows],
            jobs=[jobs.view(row) for row in recent],
            restores=[
                {
                    "id": row["id"], "job": row["job"], "set": row["set_id"], "state": row["state"],
                    "target": {"ref": row["target_ref"], "name": row["target_name"]} if row["target_ref"] else None,
                    "created": row["created"], "finished": row["finished"], "report": bool(row["report"]),
                    # How long the whole restore took, as its report measured it.
                    "seconds": took(row["report"]),
                }
                for row in tried
            ],
            checks=[
                {"id": row["id"], "set": row["set_id"], "time": row["time"], "kind": row["kind"], "ok": bool(row["ok"]),
                 "detail": jobs.loads(row["detail"], [])}
                for row in checked
            ],
        )

    @app.post("/api/projects/<ref>/backups")
    def back_up(ref):
        p = project(ref)
        at_least("developer", "Viewers cannot start a backup.")
        key, rid = idempotency_key(), request_id()
        if p["state"] != "ready":
            abort(409, "Only a Ready project can be backed up.")
        try:
            job, made = jobs.submit(
                store, org=p["org"], operation="backup", project_ref=p["ref"], actor=g.member["id"],
                request_key=key, request_id=rid, repository=schedule.policy_of(store, p["ref"])["repository"],
            )
        except (jobs.Conflict, jobs.Refused) as exc:
            return refused(exc, p, "backup.request", rid)
        if made:
            noted(p, "backup.request", "accepted", job["request_id"], "job %d" % job["id"])
        return jsonify(job=jobs.view(job), created=made), 202

    @app.post("/api/projects/<ref>/backups/<set_id>/verify")
    def verify(ref, set_id):
        p = project(ref)
        at_least("developer", "Viewers cannot check a recovery set.")
        key, rid = idempotency_key(), request_id()
        row = stored_set(p, set_id)
        try:
            job, made = jobs.submit(
                store, org=p["org"], operation="verify", project_ref=p["ref"], actor=g.member["id"],
                request_key=key, request_id=rid, set_id=row["set_id"], repository=row["repository"],
            )
        except (jobs.Conflict, jobs.Refused) as exc:
            return refused(exc, p, "verify.request", rid)
        if made:
            noted(p, "verify.request", "accepted", job["request_id"], "job %d, set %s" % (job["id"], set_id))
        return jsonify(job=jobs.view(job), created=made), 202

    @app.post("/api/projects/<ref>/backups/<set_id>/hold")
    def hold(ref, set_id):
        p = project(ref)
        at_least("owner", "Only a workspace owner can put a recovery set on hold.")
        row, rid = stored_set(p, set_id), request_id()
        data = request.get_json()
        wanted = data.get("hold") if isinstance(data, dict) else None
        if not isinstance(wanted, bool):
            abort(400, "Say whether the set is on hold.")
        with store.db.begin() as con:
            con.execute(sets.update().where(sets.c.id == row["id"]).values(hold=int(wanted)))
        noted(p, "set.hold" if wanted else "set.release", "accepted", rid, set_id)
        return jsonify(ok=True, hold=wanted)

    @app.post("/api/projects/<ref>/restores/preview")
    def restore_preview(ref):
        p = project(ref)
        at_least("owner", "Only a workspace owner can restore a project.")
        rid = request_id()
        data = request.get_json()
        set_id = data.get("set") if isinstance(data, dict) else None
        if not isinstance(set_id, str):
            abort(400, "Choose a recovery set.")
        row = stored_set(p, set_id)
        kit = data.get("kit")
        try:
            # A kit comes as the text of a file the owner picked. It is read
            # here, used for this answer, and kept nowhere.
            offered = sealing.kit_identities(kit) if kit is not None else []
        except sealing.KeyIssue as exc:
            noted(p, "restore.preview", "refused", rid, "not a recovery kit")
            return jsonify(error=str(exc), code=exc.code, request=rid), 400
        try:
            repo = jobs.open_repository(store, row["repository"])
            readers = sealing.readers(store.root) + [sealing.x25519.Identity.from_str(text) for text in offered]
            found = restore.preview(store, repo, sealing.trusted(store.root), readers, p["ref"], set_id)
        except (BackupIssue, sealing.KeyIssue) as exc:
            return refused(exc, p, "restore.preview", rid)
        found["kitGiven"] = bool(offered)
        if row["verify_failed"]:
            found["problems"].append("This set failed its last verification. Choose another.")
        token = secrets.token_urlsafe(32)
        expires = jobs.clock() + PREVIEW_SECONDS
        with store.db.begin() as con:
            con.execute(
                previews.insert().values(
                    token=hashlib.sha256(token.encode()).hexdigest(), org=p["org"], actor=g.member["id"],
                    project_ref=p["ref"], set_id=set_id, manifest=found["manifest"],
                    target_name=found["target"]["name"], expires=expires,
                )
            )
        noted(p, "restore.preview", "accepted", rid, set_id)
        return jsonify(
            found | {"token": token, "expiresIn": PREVIEW_SECONDS, "confirm": p["name"],
                     "repository": repository.describe(repo), "request": rid}
        )

    @app.post("/api/projects/<ref>/restores")
    def restore_start(ref):
        p = project(ref)
        at_least("owner", "Only a workspace owner can restore a project.")
        rid = request_id()
        data = request.get_json()
        token = data.get("preview") if isinstance(data, dict) else None
        confirm = data.get("confirm") if isinstance(data, dict) else None
        if not isinstance(token, str) or not isinstance(confirm, str):
            abort(400, "Preview the restore first.")
        hashed = hashlib.sha256(token.encode()).hexdigest()
        with store.db.connect() as con:
            seen = con.execute(select(previews).where(previews.c.token == hashed)).mappings().first()
        if (
            not seen or seen["actor"] != g.member["id"] or seen["org"] != p["org"]
            or seen["project_ref"] != p["ref"]
        ):
            noted(p, "restore.request", "refused", rid, "unknown preview")
            abort(409, "That preview is not yours or no longer exists. Preview the restore again.")
        if seen["expires"] < jobs.clock():
            noted(p, "restore.request", "refused", rid, "expired preview")
            abort(409, "That preview has run out. Preview the restore again.")
        if confirm != p["name"]:
            abort(400, "Type the project's name exactly as shown to restore it.")
        row = stored_set(p, seen["set_id"])
        try:
            repo = jobs.open_repository(store, row["repository"])
            manifest, _ = backup.manifest_of(repo, sealing.trusted(store.root), p["ref"], seen["set_id"])
        except BackupIssue as exc:
            return refused(exc, p, "restore.request", rid)
        lend = []
        try:
            if not sealing.opens(sealing.identities_here(store.root), manifest["key"]):
                # The reading key is deliberately kept off this computer.
                # Whoever holds the recovery kit lets this one restore happen
                # by handing the kit over with the request.
                if data.get("kit") is None:
                    noted(p, "restore.request", "refused", rid, "reading key not here")
                    return jsonify(
                        error="The key that reads this set is kept away from this computer. "
                        "Choose the recovery kit file, then restore.",
                        code=sealing.KeyIssue.code, needsKit=True, request=rid,
                    ), 409
                lend = [
                    identity for identity in sealing.kit_identities(data.get("kit"))
                    if sealing.identity_name(identity) == manifest["key"]
                ]
                if not lend:
                    noted(p, "restore.request", "refused", rid, "kit does not open the set")
                    return jsonify(
                        error="That recovery kit does not open this set. It was sealed for key %s." % manifest["key"],
                        code=sealing.KeyIssue.code, needsKit=True, request=rid,
                    ), 409
        except sealing.KeyIssue as exc:
            noted(p, "restore.request", "refused", rid, "not a recovery kit")
            return jsonify(error=str(exc), code=exc.code, needsKit=True, request=rid), 400
        if (
            hashlib.sha256(sealing.canonical(manifest)).hexdigest() != seen["manifest"]
            or restore.restored_name(manifest) != seen["target_name"]
        ):
            noted(p, "restore.request", "refused", rid, "stale preview")
            abort(409, "The recovery set is not as it was when previewed. Preview the restore again.")
        # The key is on this computer before the job can be picked up, and
        # off it again if the job is not accepted after all.
        lent = bool(lend) and sealing.lend(store.root, lend, until=jobs.clock() + LEND_SECONDS)
        try:
            job, made = jobs.submit(
                store, org=p["org"], operation="restore", project_ref=p["ref"], actor=g.member["id"],
                request_key="preview-" + hashed[:48], request_id=rid, set_id=seen["set_id"],
                repository=row["repository"], params={"preview": hashed[:16]},
            )
        except (jobs.Conflict, jobs.Refused) as exc:
            if lent:
                sealing.take_back(store.root)
            return refused(exc, p, "restore.request", rid)
        if lent:
            sealing.lent_to(store.root, job["id"])
            noted(p, "keys.lend", "accepted", rid, "key %s for job %d" % (manifest["key"], job["id"]))
        with store.db.begin() as con:
            con.execute(previews.update().where(previews.c.token == hashed).values(used=1))
        if made:
            noted(p, "restore.request", "accepted", job["request_id"], "job %d, set %s" % (job["id"], seen["set_id"]))
        return jsonify(job=jobs.view(job), created=made), 202

    @app.get("/api/projects/<ref>/restores/<int:attempt>/report")
    def restore_report(ref, attempt):
        p = project(ref)
        at_least("developer", "Viewers cannot read restore reports.")
        with store.db.connect() as con:
            row = con.execute(
                select(attempts).where(
                    attempts.c.id == attempt, attempts.c.source_ref == p["ref"], attempts.c.org == p["org"]
                )
            ).mappings().first()
        if not row or not row["report"]:
            abort(404)
        if request.args.get("download"):
            # Counts, names and outcomes. No row, file content, key or address.
            return Response(
                json.dumps(json.loads(row["report"]), indent=2) + "\n", mimetype="application/json",
                headers={"Content-Disposition": 'attachment; filename="restore-report-%s.json"' % row["set_id"]},
            )
        return jsonify(json.loads(row["report"]))

    @app.get("/api/projects/<ref>/jobs/<int:job_id>")
    def job(ref, job_id):
        p = project(ref)
        at_least("developer", "Viewers cannot follow backup jobs.")
        row = job_of(p, job_id)
        cursor = request.args.get("after", default=0, type=int)
        events = jobs.events_after(store, row["id"], max(cursor or 0, 0))
        return jsonify(
            job=jobs.view(row), events=events, cursor=events[-1]["id"] if events else cursor or 0,
            workerOnline=worker_online(store.root), time=now(),
        )

    def may_change(row):
        if row["operation"] == "restore":
            at_least("owner", "Only a workspace owner can change a restore.")
        elif row["operation"] == "branch" and jobs.loads(row["params"]).get("copy") == "data":
            at_least("owner", "Only a workspace owner can change a branch that copies production's data.")
        else:
            at_least("developer", "Viewers cannot change backup jobs.")

    @app.post("/api/projects/<ref>/jobs/<int:job_id>/cancel")
    def job_cancel(ref, job_id):
        p = project(ref)
        row, rid = job_of(p, job_id), request_id()
        may_change(row)
        try:
            found = jobs.cancel(store, row["id"], p["org"])
        except jobs.Conflict as exc:
            return refused(exc, p, "job.cancel", rid)
        noted(p, "job.cancel", "accepted", row["request_id"], "job %d" % row["id"])
        return jsonify(job=jobs.view(found))

    @app.post("/api/projects/<ref>/jobs/<int:job_id>/retry")
    def job_retry(ref, job_id):
        p = project(ref)
        row, rid = job_of(p, job_id), request_id()
        may_change(row)
        try:
            found = jobs.retry(store, row["id"], p["org"])
        except (jobs.Conflict, jobs.Refused) as exc:
            return refused(exc, p, "job.retry", rid)
        noted(p, "job.retry", "accepted", row["request_id"], "job %d" % row["id"])
        return jsonify(job=jobs.view(found)), 202

    def policy_view(p):
        found = protection(p)
        try:
            listed = [repository.describe(repo) for repo in repository.available(store.root)[0].values()]
        except repository.Unavailable:
            listed = []
        return {
            "schedule": found["schedule"], "repository": found["repository"], "keys": found["keys"],
            "repositories": listed, "retention": schedule.preview(store, p["ref"]),
            "objectives": found["objectives"], "switchedOn": found["switchedOn"],
        }

    @app.get("/api/projects/<ref>/backup-policy")
    def policy(ref):
        p = project(ref)
        at_least("developer", "Viewers cannot see backup schedules.")
        return jsonify(policy_view(p))

    @app.put("/api/projects/<ref>/backup-policy")
    def policy_save(ref):
        p = project(ref)
        at_least("owner", "Only a workspace owner can change a backup schedule.")
        rid = request_id()
        data = request.get_json()
        if not isinstance(data, dict):
            abort(400, "That is not a schedule.")
        asked = {
            key: data[name]
            for key, name in (
                ("enabled", "enabled"), ("hour", "hour"), ("minute", "minute"), ("timezone", "timezone"),
                ("keep_daily", "keepDaily"), ("keep_weekly", "keepWeekly"), ("repository", "repository"),
            )
            if name in data
        }
        try:
            schedule.save_policy(store, p, g.member, asked)
        except schedule.PolicyIssue as exc:
            abort(400, str(exc))
        noted(p, "policy.update", "accepted", rid, ", ".join(sorted(asked)))
        return jsonify(policy_view(p))

    # ---- Recovery keys --------------------------------------------------------
    # Keys belong to the installation, not to one project. New keys are made
    # in two steps so that a kit nobody saved can never be the key in use:
    # the first answers with the kit and changes nothing; the second takes
    # the saved kit back, and only then are sets sealed for the new key.

    def keys_note(action, outcome, rid, detail=None):
        jobs.note(store, org=g.member["org"], actor=g.member["id"], action=action, outcome=outcome,
                  request_id=rid, detail=detail)

    @app.get("/api/recovery/keys")
    def keys_view():
        at_least("developer", "Viewers cannot see the recovery keys.")
        return jsonify(sealing.custody(store.root))

    @app.post("/api/recovery/keys/draft")
    def keys_draft():
        installation_owner()
        rid = request_id()
        data = request.get_json(silent=True)
        earlier_kit = data.get("previousKit") if isinstance(data, dict) else None
        try:
            earlier = sealing.kit_identities(earlier_kit) if earlier_kit is not None else []
            drafted = sealing.draft(store.root, earlier)
        except sealing.KeyIssue as exc:
            keys_note("keys.draft", "refused", rid, str(exc))
            return jsonify(error=str(exc), code=exc.code, request=rid), 400
        token = secrets.token_urlsafe(32)
        with drafts_lock:
            for old in [k for k, v in drafts.items() if v["expires"] < jobs.clock() or v["actor"] == g.member["id"]]:
                del drafts[old]
            drafts[token] = {"drafted": drafted, "actor": g.member["id"], "expires": jobs.clock() + DRAFT_SECONDS}
        name = sealing.key_name(drafted["recipient"])
        before = [sealing.key_name(r) for r in drafted["before"]]
        carried = [sealing.identity_name(i) for i in sealing.kit_identities(drafted["kit"])]
        keys_note("keys.draft", "accepted", rid, name)
        return jsonify(
            token=token, kit=drafted["kit"], filename="velte-recovery-kit-%s.txt" % name, key=name,
            replaces=before[0] if before else None,
            # Earlier keys this kit does not carry: their sets need their own kit.
            notCarried=[k for k in before if k not in carried],
            expiresIn=DRAFT_SECONDS, request=rid,
        )

    @app.post("/api/recovery/keys/confirm")
    def keys_confirm():
        installation_owner()
        rid = request_id()
        data = request.get_json(silent=True)
        token = data.get("token") if isinstance(data, dict) else None
        saved = data.get("kit") if isinstance(data, dict) else None
        with drafts_lock:
            held = drafts.get(token) if isinstance(token, str) else None
            if held and (held["expires"] < jobs.clock() or held["actor"] != g.member["id"]):
                held = None
        if not held:
            keys_note("keys.adopt", "refused", rid, "no such draft")
            abort(409, "That kit was made too long ago, or by someone else. Make the recovery kit again.")
        try:
            given = sealing.kit_identities(saved)
        except sealing.KeyIssue as exc:
            keys_note("keys.adopt", "refused", rid, "not a recovery kit")
            return jsonify(error=str(exc), code=exc.code, request=rid), 400
        if held["drafted"]["identity"] not in given:
            keys_note("keys.adopt", "refused", rid, "a different kit")
            return jsonify(
                error="That is not the kit that was just made. Choose the file you just saved.",
                code=sealing.KeyIssue.code, request=rid,
            ), 409
        try:
            sealing.adopt(store.root, held["drafted"])
        except sealing.KeyIssue as exc:
            keys_note("keys.adopt", "refused", rid, str(exc))
            return jsonify(error=str(exc), code=exc.code, request=rid), 409
        with drafts_lock:
            drafts.pop(token, None)
        keys_note("keys.adopt", "accepted", rid, sealing.key_name(held["drafted"]["recipient"]))
        # Projects made before the key existed get their daily backup now.
        schedule.start_waiting(store, g.member, data.get("timezone"))
        return jsonify(sealing.custody(store.root) | {"request": rid})
