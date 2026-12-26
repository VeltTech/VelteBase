"""Backups and recovery without Docker: the job queue, who may ask for what,
schedules and retention, repositories, keys, and recovery of the catalog.

Reading a project (the database export and its files) is stood in for by a
few small files. Everything after that is the real thing: sealing, sending,
reading back, signing, publishing, finding and checking sets.
"""

from datetime import datetime, timedelta, timezone
from collections import namedtuple
import contextlib
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from filelock import FileLock
import psycopg
from sqlalchemy import func, select
from werkzeug.wrappers import Response

from tests.test_file_copy import Double
from velte import backup, filecopy, jobs, recovery, recoveryweb, repository, restore, schedule, sealing
from velte.backup import BackupIssue
from velte.store import Store, attempts, audit, checks, grants, orgs, policies, previews, projects, sets, users
from velte.store import jobs as job_rows
from velte.web import app_for


class Vault(Double):
    """The S3 double, which can also remove a file, and only for the keys
    allowed to; and which can be told to fail."""

    def __init__(self, *args, remover=None, **kw):
        self.remover, self.fail_puts, self.down, self.puts = remover, set(), False, 0
        super().__init__(*args, **kw)

    def app(self, environ, start_response):
        if self.down:
            return Response("", 503)(environ, start_response)
        method = environ["REQUEST_METHOD"]
        if method == "PUT":
            self.puts += 1
            if self.puts in self.fail_puts:
                return self.fail(500, "InternalError")(environ, start_response)
        if method == "DELETE":
            raw = environ.get("RAW_URI") or environ.get("REQUEST_URI")
            path = raw.partition("?")[0]
            given = environ.get("HTTP_AUTHORIZATION", "")
            key_id, secret = self.remover or (self.key_id, self.secret)
            self.seen.append((method, path, ""))
            when = datetime.strptime(environ["HTTP_X_AMZ_DATE"], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            expected = filecopy.signed(
                "DELETE", environ["HTTP_HOST"], path, [], {}, environ["HTTP_X_AMZ_CONTENT_SHA256"], self.region,
                key_id, secret, when,
            )["Authorization"]
            if expected != given:
                return self.fail(403, "AccessDenied")(environ, start_response)
            from urllib.parse import unquote

            bucket, name = unquote(path[len("/storage/v1/s3/"):]).split("/", 1)
            self.buckets[bucket].pop(name, None)
            return Response("", 204)(environ, start_response)
        return Double.app(self, environ, start_response)


class Clock:
    def __init__(self):
        self.shift = 0.0

    def __call__(self):
        import time

        return time.time() + self.shift


class Base(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "state"
        self.root.mkdir()
        self.store = Store(self.root)
        self.addCleanup(self.store.db.dispose)
        self.secret = uuid4().hex
        for who, org, role in (
            ("owner", "Lab", "owner"), ("second", "Lab", "owner"), ("dev", "Lab", "developer"),
            ("view", "Lab", "viewer"), ("foreign", "Outside", "owner"),
        ):
            self.store.add_user(who + "@example.test", self.secret, org, role)
        self.owner = self.member("owner")
        self.project = self.make_project("Trial")
        with self.store.db.begin() as con:
            for who in ("dev", "view"):
                con.execute(grants.insert().values(project=self.project["id"], member=self.member(who)["id"]))
        self.kit = sealing.setup(self.root, keep_identity=True)
        self.clock = Clock()
        self.enterContext(patch.object(jobs, "clock", self.clock))
        self.enterContext(patch.object(schedule, "clock", self.clock))
        self.enterContext(patch.object(jobs, "LEASE", 30.0))
        self.enterContext(patch.object(jobs, "BACKOFF", 10.0))
        self.enterContext(patch.object(jobs.Reporter, "ASK_EVERY", 0.0))
        self.enterContext(patch.dict(os.environ, {"VELTE_BACKUPS": "on"}))
        self.enterContext(patch.object(backup, "gather", self.gather))
        schedule._reach.clear()
        self.at, self.gathered = {}, 0

    def member(self, who):
        with self.store.db.connect() as con:
            return con.execute(select(users).where(users.c.email == who + "@example.test")).mappings().one()

    def make_project(self, name, member=None):
        made = dict(self.store.create(member or self.owner, name, uuid4().hex))
        self.store.transition(made["id"], "provisioning", "Starting project containers")
        self.store.transition(made["id"], "ready", "All project service checks passed")
        with self.store.db.connect() as con:
            return dict(con.execute(select(projects).where(projects.c.id == made["id"])).mappings().one())

    def gather(self, store, project, repo, work, reporter, **kw):
        """Stands in for reading a project. Says its steps and stops at the
        same safe points the real one does."""
        self.gathered += 1
        reporter.step("preflight")
        if project["state"] != "ready":
            raise BackupIssue("not_ready", "Only a Ready project can be backed up.")
        if not sealing.ready(store.root):
            raise BackupIssue(sealing.KeyIssue.code, "This installation has no recovery keys yet.")
        try:
            repository.confirm(store.root, repo)
        except repository.Unavailable as exc:
            raise BackupIssue(exc.code, str(exc), transient=not isinstance(exc, repository.Misconfigured)) from exc
        plain = work / "plain"
        for folder in (plain, work / "sealed"):
            folder.mkdir(parents=True, exist_ok=True)
        backup.checkpoint(reporter)
        for step in ("snapshot", "database", "files", "config"):
            reporter.step(step)
            self.at.get(step, lambda: None)()
            backup.checkpoint(reporter)
        for name, body in (
            ("database.dump", b"PGDMP" + os.urandom(4000)), ("roles.sql", b"CREATE ROLE lab_reader;\n"),
            ("files-0001.tar", os.urandom(9000)), ("config.tar", os.urandom(700)), ("expectations.json", b"{}"),
        ):
            (plain / name).write_bytes(body)
        return {
            "parts": ["files-0001.tar"], "snapshot": {"time": backup.now(), "position": "0/1"}, "postgres": 150008,
            "images": {}, "functions": ["hello"], "leftOut": [],
            "counts": {"tables": 3, "rows": 12, "accounts": 2, "buckets": 1, "files": 4, "fileBytes": 9000},
        }

    def submit(self, key=None, **more):
        values = dict(
            org=self.project["org"], operation="backup", project_ref=self.project["ref"], actor=self.owner["id"],
            request_key=key or uuid4().hex,
        )
        return jobs.submit(self.store, **(values | more))

    def job(self, job_id):
        with self.store.db.connect() as con:
            return con.execute(select(job_rows).where(job_rows.c.id == job_id)).mappings().one()

    def events(self, job_id):
        return [(e["kind"], e["message"]) for e in jobs.events_after(self.store, job_id)]

    def repo(self):
        return repository.named(self.root)

    def published(self, ref=None):
        return [
            e["set"] for e in backup.listed(self.repo(), sealing.trusted(self.root), ref or self.project["ref"])
            if e.get("trusted")
        ]

    def stored_names(self, ref=None):
        return sorted(self.repo().list("sets/" + (ref or self.project["ref"])))

    def sets(self):
        with self.store.db.connect() as con:
            return con.execute(select(sets).order_by(sets.c.id)).mappings().all()

    def backed_up(self):
        job, _ = self.submit()
        self.assertTrue(jobs.run_one(self.store, "w1"))
        done = self.job(job["id"])
        self.assertEqual(done["state"], "succeeded", done["error"])
        return done


class Queue(Base):
    def test_a_backup_job_publishes_one_checked_set_and_tells_its_story(self):
        done = self.backed_up()
        self.assertEqual(self.published(), [done["set_id"]])
        row = self.sets()[0]
        self.assertEqual((row["set_id"], row["origin"], row["repository"]), (done["set_id"], "manual", "default"))
        self.assertTrue(row["stored"] and row["verified"] and not row["drilled"])
        steps = [message for kind, message in self.events(done["id"]) if kind == "step"]
        self.assertEqual(steps, [name for _, name in backup.STEPS])
        self.assertEqual(self.events(done["id"])[0], ("audit", "Requested by owner@example.test"))
        self.assertEqual(self.events(done["id"])[-1][0], "done")
        self.assertTrue(backup.check(self.repo(), sealing.trusted(self.root), self.project["ref"], done["set_id"])["ok"])
        self.assertIsNone(done["slot"])
        self.assertFalse(list((self.root / "work").iterdir()))
        # A backup typed at the computer is not the schedule's.
        typed, _ = self.submit(actor=None, operator=True)
        self.assertEqual(self.events(typed["id"])[0], ("audit", "Requested by an operator at this computer"))

    def test_asking_twice_with_one_key_is_one_job(self):
        first, made = self.submit("k" * 16)
        again, made_again = self.submit("k" * 16)
        self.assertEqual((made, made_again, first["id"]), (True, False, again["id"]))
        with self.store.db.connect() as con:
            self.assertEqual(con.scalar(select(func.count()).select_from(job_rows)), 1)

    def test_a_second_backup_of_a_project_is_refused_while_one_is_under_way(self):
        first, _ = self.submit()
        with self.assertRaises(jobs.Conflict) as refused:
            self.submit()
        self.assertEqual(refused.exception.job["id"], first["id"])
        other = self.make_project("Other")
        made, _ = self.submit(project_ref=other["ref"])
        self.assertNotEqual(made["id"], first["id"])
        jobs.run_one(self.store, "w1")
        jobs.run_one(self.store, "w1")
        later, made = self.submit()
        self.assertTrue(made)

    def test_many_hands_at_once_start_one_job(self):
        barrier, found = threading.Barrier(8), []

        def click():
            barrier.wait()
            try:
                found.append(self.submit()[0]["id"])
            except jobs.Conflict as exc:
                found.append(exc.job["id"])

        threads = [threading.Thread(target=click) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(found), 8)
        self.assertEqual(len(set(found)), 1)

    def test_two_workers_competing_take_a_job_once(self):
        job, _ = self.submit()
        barrier, took = threading.Barrier(6), []

        def reach(name):
            barrier.wait()
            took.append(jobs.claim(self.store, name))

        threads = [threading.Thread(target=reach, args=("w%d" % n,)) for n in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len([t for t in took if t]), 1)
        self.assertEqual(self.job(job["id"])["attempt"], 1)

    def test_two_workers_running_make_one_set(self):
        job, _ = self.submit()
        threads = [threading.Thread(target=jobs.run_one, args=(self.store, "w%d" % n)) for n in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(self.job(job["id"])["state"], "succeeded")
        self.assertEqual((len(self.published()), self.gathered, len(self.sets())), (1, 1, 1))

    def test_a_job_whose_worker_died_is_taken_over_and_finished(self):
        job, _ = self.submit()
        self.assertEqual(jobs.claim(self.store, "dead")["lease_owner"], "dead")
        self.assertFalse(jobs.run_one(self.store, "w2"), "its lease has not run out yet")
        self.clock.shift += 31
        self.assertTrue(jobs.view(self.job(job["id"]))["stale"])
        self.assertTrue(jobs.run_one(self.store, "w2"))
        done = self.job(job["id"])
        self.assertEqual((done["state"], done["attempt"]), ("succeeded", 2))
        self.assertIn(("warning", "The worker that had this job stopped answering. Another worker took it over."),
                      self.events(job["id"]))
        self.assertEqual(len(self.published()), 1)

    def test_a_worker_that_died_after_publishing_does_not_cause_a_second_set(self):
        job, _ = self.submit()
        mine = jobs.claim(self.store, "dead")
        reporter = jobs.Reporter(self.store, mine, "dead")
        set_id = backup.new_set()
        reporter.keep({"set": set_id})
        backup.create(self.store, self.project, self.repo(), self.root / "work" / "dead", reporter, set_id=set_id)
        reporter.close()  # and it dies here, before saying it finished
        self.clock.shift += 31
        self.assertTrue(jobs.run_one(self.store, "w2"))
        done = self.job(job["id"])
        self.assertEqual((done["state"], done["set_id"]), ("succeeded", set_id))
        self.assertEqual((self.published(), self.gathered), ([set_id], 1))
        self.assertTrue(any("already published" in message for _, message in self.events(job["id"])))

    def test_a_worker_that_lost_its_job_cannot_publish(self):
        job, _ = self.submit()
        taken = {}

        def lose_it():
            self.clock.shift += 31
            taken["job"] = jobs.claim(self.store, "w2")

        self.at["config"] = lose_it
        self.assertTrue(jobs.run_one(self.store, "w1"))
        now_ = self.job(job["id"])
        self.assertEqual((now_["state"], now_["lease_owner"]), ("running", "w2"))
        self.assertEqual(self.published(), [])
        self.at.clear()
        # The worker that has the job clears away what the other left and makes the set.
        reporter = jobs.Reporter(self.store, taken["job"], "w2")
        jobs.HANDLERS["backup"](self.store, taken["job"], "w2", reporter, None)
        reporter.close()
        done = self.job(job["id"])
        self.assertEqual(done["state"], "succeeded")
        self.assertEqual(self.published(), [done["set_id"]])
        self.assertEqual({name.split("/")[2] for name in self.stored_names()}, {done["set_id"]})

    def test_the_last_check_before_publishing_stops_a_worker_whose_lease_ran_out(self):
        job, _ = self.submit()
        step = jobs.Reporter.step

        def and_then(reporter, key):
            step(reporter, key)
            if key == "publish" and reporter.worker == "w1":
                self.clock.shift += 31
                self.assertEqual(jobs.claim(self.store, "w2")["lease_owner"], "w2")

        with patch.object(jobs.Reporter, "step", and_then):
            jobs.run_one(self.store, "w1")
        self.assertEqual(self.published(), [])
        self.assertEqual(self.job(job["id"])["lease_owner"], "w2")
        self.assertFalse(self.sets())

    def test_cancelling_before_it_starts_and_while_it_runs(self):
        job, _ = self.submit()
        self.assertEqual(jobs.cancel(self.store, job["id"], job["org"])["state"], "cancelled")
        self.assertFalse(jobs.run_one(self.store, "w1"))
        with self.assertRaises(jobs.Conflict):
            jobs.cancel(self.store, job["id"], job["org"])
        running, _ = self.submit()
        self.at["database"] = lambda: self.assertEqual(
            jobs.cancel(self.store, running["id"], running["org"])["state"], "cancelling"
        )
        jobs.run_one(self.store, "w1")
        done = self.job(running["id"])
        self.assertEqual((done["state"], done["slot"]), ("cancelled", None))
        self.assertEqual((self.published(), self.stored_names(), self.sets()), ([], [], []))
        self.assertEqual(self.events(running["id"])[-1], ("info", "Cancelled. Nothing was published."))
        self.assertIsNone(jobs.cancel(self.store, running["id"], 999))

    def test_a_passing_fault_is_tried_again_after_a_wait_and_a_lasting_one_is_not(self):
        job, _ = self.submit()
        faults = [BackupIssue("export", "The database export did not finish.", transient=True)]

        def fail_once():
            if faults:
                raise faults.pop()

        self.at["database"] = fail_once
        jobs.run_one(self.store, "w1")
        waiting = self.job(job["id"])
        self.assertEqual((waiting["state"], waiting["attempt"], waiting["lease_owner"]), ("queued", 1, None))
        self.assertIn(jobs.view(waiting)["retryIn"], (9, 10))
        self.assertFalse(jobs.run_one(self.store, "w1"), "not before its wait is over")
        self.clock.shift += 11
        self.assertTrue(jobs.run_one(self.store, "w1"))
        self.assertEqual((self.job(job["id"])["state"], self.job(job["id"])["attempt"]), ("succeeded", 2))
        self.assertEqual(len(self.published()), 1)

        lasting, _ = self.submit()
        self.at["database"] = lambda: (_ for _ in ()).throw(BackupIssue("tools", "The export tool does not match."))
        jobs.run_one(self.store, "w1")
        failed = self.job(lasting["id"])
        self.assertEqual((failed["state"], failed["error_code"], failed["slot"]), ("failed", "tools", None))
        self.at.clear()
        again = jobs.retry(self.store, lasting["id"], lasting["org"])
        self.assertEqual((again["state"], again["attempt"]), ("queued", 0))
        jobs.run_one(self.store, "w1")
        self.assertEqual(self.job(lasting["id"])["state"], "succeeded")
        with self.assertRaises(jobs.Conflict):
            jobs.retry(self.store, lasting["id"], lasting["org"])

    def test_a_fault_that_keeps_coming_back_ends_the_job(self):
        job, _ = self.submit()
        self.at["files"] = lambda: (_ for _ in ()).throw(BackupIssue("files_unreadable", "No.", transient=True))
        for _ in range(job["max_attempts"]):
            self.assertTrue(jobs.run_one(self.store, "w1"))
            self.clock.shift += 1000
        done = self.job(job["id"])
        self.assertEqual((done["state"], done["attempt"]), ("failed", done["max_attempts"]))
        self.assertEqual(self.stored_names(), [])

    def test_an_unexpected_fault_ends_the_job_without_quoting_it(self):
        job, _ = self.submit()
        self.at["files"] = lambda: 1 / 0
        with patch("sys.stderr"):
            jobs.run_one(self.store, "w1")
        done = self.job(job["id"])
        self.assertEqual((done["state"], done["error_code"]), ("failed", "internal"))
        self.assertNotIn("division", done["error"])

    def test_a_busy_project_is_waited_for_and_the_wait_is_not_an_attempt(self):
        job, _ = self.submit()
        (self.root / "locks").mkdir(exist_ok=True)
        with FileLock(str(self.root / "locks" / (self.project["ref"] + ".lock"))):
            for _ in range(3):
                jobs.run_one(self.store, "w1")
                self.clock.shift += 6
            waiting = self.job(job["id"])
            self.assertEqual((waiting["state"], waiting["attempt"]), ("waiting_for_dependency", 0))
            said = [m for _, m in self.events(job["id"]) if "busy" in m]
            self.assertEqual(len(said), 1)
        jobs.run_one(self.store, "w1")
        self.assertEqual(self.job(job["id"])["state"], "succeeded")

    def test_checking_a_set_and_finding_one_that_was_changed(self):
        done = self.backed_up()
        check, _ = self.submit(operation="verify", set_id=done["set_id"], repository="default")
        with self.assertRaises(jobs.Conflict):
            self.submit(operation="verify", set_id=done["set_id"], repository="default")
        jobs.run_one(self.store, "w1")
        self.assertEqual(self.job(check["id"])["state"], "succeeded")
        part = self.root / "backups" / "sets" / self.project["ref"] / done["set_id"] / "files-0001.tar.age"
        data = bytearray(part.read_bytes())
        data[100] ^= 1
        part.write_bytes(bytes(data))
        check, _ = self.submit(operation="verify", set_id=done["set_id"], repository="default")
        jobs.run_one(self.store, "w1")
        failed = self.job(check["id"])
        self.assertEqual((failed["state"], failed["error_code"]), ("failed", "verification_failed"))
        self.assertIn("files", failed["error"])
        self.assertTrue(self.sets()[0]["verify_failed"])
        with self.store.db.connect() as con:
            found = con.execute(select(checks).order_by(checks.c.id)).mappings().all()
        self.assertEqual([(c["kind"], c["ok"]) for c in found], [("archive", 1), ("archive", 0)])
        bad = [c for c in json.loads(found[1]["detail"]) if not c["ok"]]
        self.assertEqual([c["name"] for c in bad], ["files"])
        told = schedule.protection(self.store, self.project)
        self.assertEqual(told["status"], "unprotected")
        self.assertIn("There is no good recovery set of this project.", told["reasons"])

    def test_switched_off_no_new_work_is_taken_but_sets_stay_readable(self):
        done = self.backed_up()
        with patch.dict(os.environ, {"VELTE_BACKUPS": "off"}):
            with self.assertRaises(jobs.Refused):
                self.submit()
            self.assertEqual(schedule.tick(self.store, datetime.now(timezone.utc)), [])
            self.assertEqual(self.published(), [done["set_id"]])
            operator, made = self.submit(operation="verify", set_id=done["set_id"], operator=True)
            self.assertTrue(made)
            self.assertFalse(schedule.protection(self.store, self.project)["switchedOn"])

    def test_in_recovery_mode_only_a_restore_by_the_operator_is_accepted(self):
        (self.root / "recovery-mode").write_text("{}")
        with self.assertRaises(jobs.Refused):
            self.submit()
        with self.assertRaises(jobs.Refused):
            self.submit(operator=True)
        job, made = self.submit(operation="restore", set_id="20260101T000000Z-abcdef", operator=True, recovering=True)
        self.assertTrue(made)


class Stores(Base):
    """A repository over S3, stood in for on this computer."""

    def setUp(self):
        super().setUp()
        self.vault = Vault("write-id", "write-secret", remover=("remove-id", "remove-secret"))
        self.addCleanup(self.vault.close)
        self.vault.buckets["sets"] = {}
        self.configure()

    def configure(self, **change):
        entry = {
            "kind": "s3", "endpoint": self.vault.endpoint, "region": self.vault.region, "bucket": "sets",
            "keyId": "write-id", "secret": "write-secret", "removeKeyId": "remove-id", "removeSecret": "remove-secret",
            "prefix": "velte",
        } | change
        (self.root / "repositories.json").write_text(
            json.dumps({"default": "vault", "repositories": {"vault": entry, "shelf": {
                "kind": "folder", "path": str(self.root / "shelf"), "remove": False}}})
        )
        schedule._reach.clear()

    def test_a_set_goes_to_the_bucket_and_reads_back(self):
        done = self.backed_up()
        self.assertEqual(self.published(), [done["set_id"]])
        self.assertEqual(self.sets()[0]["repository"], "vault")
        names = [n for n in self.vault.buckets["sets"] if "/sets/" in n]
        self.assertTrue(all(n.startswith("velte/sets/" + self.project["ref"]) for n in names), names)
        self.assertEqual(len(names), 7)
        described = repository.describe(self.repo())
        self.assertEqual((described["distance"], described["removal"]), ("local", "separate keys"))
        self.assertNotIn("secret", json.dumps(described))

    def test_a_transfer_that_breaks_leaves_nothing_and_the_retry_makes_one_set(self):
        job, _ = self.submit()
        # The identity file is the first write; break the third part sent.
        self.vault.fail_puts = {self.vault.puts + 4}
        jobs.run_one(self.store, "w1")
        waiting = self.job(job["id"])
        self.assertEqual((waiting["state"], waiting["attempt"]), ("waiting_for_dependency", 1))
        self.assertEqual([n for n in self.vault.buckets["sets"] if "/sets/" in n], [])
        self.assertEqual(self.published(), [])
        self.assertTrue(any("Trying again" in m for _, m in self.events(job["id"])))
        told = schedule.protection(self.store, self.project)
        self.assertEqual(told["trouble"]["state"], "waiting")
        self.clock.shift += 11
        jobs.run_one(self.store, "w1")
        done = self.job(job["id"])
        self.assertEqual((done["state"], done["attempt"]), ("succeeded", 2))
        self.assertEqual(self.published(), [done["set_id"]])

    def test_a_part_damaged_on_the_way_is_noticed_before_anything_is_published(self):
        job, _ = self.submit()
        real = self.vault.app

        def spoil(environ, start_response):
            if environ["REQUEST_METHOD"] == "PUT" and "database.dump" in environ.get("RAW_URI", environ.get("REQUEST_URI", "")):
                name = environ.get("RAW_URI", environ.get("REQUEST_URI")).split("/s3/sets/")[1]
                self.vault.spoil.add(name)
            return real(environ, start_response)

        self.vault.server.app = spoil
        self.at["config"] = lambda: None
        with patch.object(jobs, "BACKOFF", 10.0):
            jobs.run_one(self.store, "w1")
        row = self.job(job["id"])
        self.assertEqual(self.published(), [])
        self.assertIn("did not read back the same (database)", self.events(job["id"])[-1][1])
        self.assertEqual(row["state"], "queued")

    def test_storage_that_stops_answering_is_said_and_the_job_waits(self):
        self.backed_up()
        self.vault.down = True
        schedule._reach.clear()
        job, _ = self.submit()
        jobs.run_one(self.store, "w1")
        waiting = self.job(job["id"])
        self.assertEqual(waiting["state"], "waiting_for_dependency")
        told = schedule.protection(self.store, self.project)
        self.assertEqual(told["status"], "attention")
        self.assertFalse(told["repository"]["reachable"])
        self.assertTrue(any("cannot be reached" in r for r in told["reasons"]), told["reasons"])
        self.assertTrue(told["reasons"][0].startswith("A backup is waiting to be tried again"))
        self.vault.down = False
        self.clock.shift += 11
        jobs.run_one(self.store, "w1")
        self.assertEqual(self.job(job["id"])["state"], "succeeded")

    def test_wrong_keys_and_a_missing_bucket_are_told_apart(self):
        self.configure(secret="not-it")
        job, _ = self.submit()
        jobs.run_one(self.store, "w1")
        failed = self.job(job["id"])
        self.assertEqual((failed["state"], failed["error_code"]), ("failed", "repository_misconfigured"))
        self.assertIn("refused its keys", failed["error"])
        self.assertNotIn("not-it", failed["error"])
        self.configure(bucket="nowhere")
        job, _ = self.submit()
        jobs.run_one(self.store, "w1")
        failed = self.job(job["id"])
        self.assertEqual((failed["state"], failed["error_code"]), ("failed", "repository_misconfigured"))

    def test_only_the_removal_keys_remove_and_an_add_only_repository_keeps_everything(self):
        done = self.backed_up()
        deletes = [s for s in self.vault.seen if s[0] == "DELETE"]
        self.assertEqual(deletes, [], "a backup removes nothing")
        writer_only = repository.Bucket(
            "vault", self.vault.endpoint, self.vault.region, "sets", "write-id", "write-secret", "velte"
        )
        with self.assertRaises(repository.Unavailable):
            writer_only.remove("sets/%s/%s/manifest.json" % (self.project["ref"], done["set_id"]))
        self.assertEqual(self.published(), [done["set_id"]])
        backup.remove(self.repo(), self.project["ref"], done["set_id"])
        self.assertEqual(self.published(), [])
        self.assertEqual([n for n in self.vault.buckets["sets"] if "/sets/" in n], [])
        shelf = repository.named(self.root, "shelf")
        self.assertFalse(shelf.may_remove)
        with self.assertRaises(repository.Misconfigured):
            shelf.remove("sets/x")

    def test_an_empty_place_where_the_repository_was_is_not_started_afresh(self):
        self.configure()
        (self.root / "repositories.json").write_text(json.dumps({"repositories": {"shelf": {
            "kind": "folder", "path": str(self.root.parent / "drive" / "sets")}}}))
        done = self.backed_up()
        drive = self.root.parent / "drive"
        drive.rename(self.root.parent / "unplugged")
        schedule._reach.clear()
        job, _ = self.submit()
        jobs.run_one(self.store, "w1")
        waiting = self.job(job["id"])
        self.assertEqual(waiting["state"], "waiting_for_dependency")
        self.assertIn("is there but empty", self.events(job["id"])[-1][1])
        self.assertEqual(self.published(), [], "nothing was started in the empty place")
        told = schedule.protection(self.store, self.project)
        self.assertFalse(told["repository"]["reachable"])
        import shutil

        shutil.rmtree(drive)
        (self.root.parent / "unplugged").rename(drive)
        self.clock.shift += 11
        jobs.run_one(self.store, "w1")
        self.assertEqual(self.job(job["id"])["state"], "succeeded")
        self.assertEqual(len(self.published()), 2)
        # And a different repository under the same name is refused outright.
        (drive / "sets" / "velte-repository.json").write_text(json.dumps({"format": 1, "id": "repo-other"}))
        other, _ = self.submit()
        jobs.run_one(self.store, "w1")
        self.assertEqual(self.job(other["id"])["error_code"], "repository_misconfigured")
        self.assertTrue(done["set_id"])

    def test_a_set_name_cannot_point_outside_the_repository(self):
        for name in ("../x", "a/../../b", "/etc/passwd", "a//b", "sets/", "c:\\x"):
            with self.assertRaises(repository.Misconfigured, msg=name):
                repository.safe(name)
        with self.assertRaises(BackupIssue):
            backup.manifest_of(self.repo(), sealing.trusted(self.root), self.project["ref"], "../../console.db")
        with self.assertRaises(BackupIssue):
            backup.prefix("../other", "20260101T000000Z-abcdef")


class FullDisk(Base):
    """The real readiness check, with the project's services and the free space stood in for."""

    def ready(self, free, repo_free=None):
        def run(path, project, command, **kw):
            if "pg_dump" in command:
                return b"pg_dump (PostgreSQL) 17.6\n"
            return b"170006\t%d\t%d\t4\n" % (300 << 20, 200 << 20)

        repo = self.repo()
        usage = namedtuple("usage", "total used free")
        with (
            patch.object(backup, "service_status", lambda root, project: [{"label": "Database", "status": "healthy"}]),
            patch.object(backup, "project_settings", lambda path: {}),
            patch.object(backup.shutil, "disk_usage", lambda where: usage(10 << 30, 0, free)),
            patch.object(type(repo), "free", lambda self: repo_free),
        ):
            return backup.preflight(self.store, self.project, repo, self.root / "work" / "full", run=run)

    def test_too_little_room_to_prepare_is_refused_before_anything_is_read(self):
        with self.assertRaises(BackupIssue) as refused:
            self.ready(free=900 << 20)      # 2 x (300 + 200) + 64 MB is wanted
        self.assertEqual((refused.exception.code, refused.exception.transient), ("no_space", False))
        self.assertIn("1064 MB", str(refused.exception))
        self.assertEqual(jobs.ADVICE["no_space"], "Free some disk space, then retry.")

    def test_a_full_repository_is_refused_by_name(self):
        with self.assertRaises(BackupIssue) as refused:
            self.ready(free=5 << 30, repo_free=400 << 20)
        self.assertEqual(refused.exception.code, "no_space")
        self.assertIn('"default"', str(refused.exception))

    def test_enough_room_passes_and_a_repository_that_cannot_say_is_not_guessed_at(self):
        config, sizes = self.ready(free=5 << 30, repo_free=None)
        self.assertEqual((sizes["databaseBytes"], sizes["fileBytes"], sizes["files"]), (300 << 20, 200 << 20, 4))

    def test_a_job_that_meets_a_full_disk_fails_once_with_advice_and_publishes_nothing(self):
        def full(*a, **kw):
            raise BackupIssue("no_space", "This computer has too little free space to prepare the backup (about 1064 MB is needed).")

        self.enterContext(patch.object(backup, "gather", full))
        job, _ = self.submit()
        jobs.run_one(self.store, "w1")
        ended = self.job(job["id"])
        self.assertEqual((ended["state"], ended["attempt"], ended["error_code"]), ("failed", 1, "no_space"))
        self.assertEqual(jobs.view(ended)["error"]["advice"], "Free some disk space, then retry.")
        self.assertEqual(self.published(), [])


class Keys(Base):
    def test_no_keys_no_backup_and_it_is_said(self):
        for name in (sealing.RECIPIENTS, sealing.SIGNING):
            (self.root / sealing.FOLDER / name).unlink()
        job, _ = self.submit()
        jobs.run_one(self.store, "w1")
        failed = self.job(job["id"])
        self.assertEqual((failed["state"], failed["error_code"]), ("failed", "key_unavailable"))
        told = schedule.protection(self.store, self.project)
        self.assertEqual(told["status"], "unprotected")
        self.assertIn("Recovery keys have not been set up", " ".join(told["reasons"]))
        self.assertTrue(jobs.ADVICE["key_unavailable"])

    def test_a_kit_that_cannot_be_written_leaves_the_keys_as_they_were(self):
        fresh = Path(self.enterContext(tempfile.TemporaryDirectory()))
        nowhere = fresh / "no-such-folder" / "kit.txt"
        with patch.object(recovery, "say", lambda *words: None):
            # A first setup aimed at a folder that is not there makes no key at all.
            with self.assertRaises(SystemExit) as stopped:
                recovery.main(fresh, ["setup-keys", "--kit-out", str(nowhere)])
            self.assertIn("Nothing was changed", str(stopped.exception))
            self.assertFalse(sealing.recipients(fresh))
            self.assertFalse((fresh / sealing.FOLDER / sealing.SIGNING).exists())
            # So the same command with a place that exists still works.
            recovery.main(fresh, ["setup-keys", "--kit-out", str(fresh / "kit.txt")])
            self.assertTrue(sealing.ready(fresh))
            self.assertTrue(sealing.lines(fresh / "kit.txt", "AGE-SECRET-KEY-"))
            held = {p.name: p.read_text() for p in (fresh / sealing.FOLDER).iterdir()}
            # Rotation refuses the same way, and a kit already there is not written over.
            for where in (nowhere, fresh / "kit.txt"):
                with self.assertRaises(SystemExit):
                    recovery.main(fresh, ["rotate-keys", "--kit-out", str(where)])
            self.assertEqual({p.name: p.read_text() for p in (fresh / sealing.FOLDER).iterdir()}, held)
            # A kit that fails while it is being written puts the keys back.
            with patch.object(recovery.sealing, "private", side_effect=self.only_keys(sealing.private, fresh / "kit2.txt")):
                with self.assertRaises(SystemExit) as stopped:
                    recovery.main(fresh, ["rotate-keys", "--kit-out", str(fresh / "kit2.txt")])
            self.assertIn("left as they were", str(stopped.exception))
            self.assertEqual({p.name: p.read_text() for p in (fresh / sealing.FOLDER).iterdir()}, held)
            self.assertFalse((fresh / "kit2.txt").exists())

    @staticmethod
    def only_keys(real, kit):
        """Writes everything but the kit, as a disk that fills up at the last moment would."""
        def write(path, text):
            if Path(path) == kit:
                raise OSError(28, "No space left on device")
            return real(path, text)
        return write

    def test_after_rotation_new_sets_use_the_new_key_and_old_sets_still_open_with_the_old_kit(self):
        first = self.backed_up()
        sealing.forget_identity(self.root)
        old_kit = self.root.parent / "old-kit.txt"
        old_kit.write_text(self.kit)
        new_kit, whole_kit = self.root.parent / "new-kit.txt", self.root.parent / "whole-kit.txt"
        new_kit.write_text(sealing.rotate(self.root))
        whole_kit.write_text(sealing.kit(self.root, None, sealing.lines(old_kit, "AGE-SECRET-KEY-") + sealing.lines(new_kit, "AGE-SECRET-KEY-")))
        self.clock.shift += 2
        import time

        time.sleep(1.1)
        second = self.backed_up()
        one, two = self.sets()
        self.assertNotEqual(one["key"], two["key"])
        signers = sealing.trusted(self.root)
        for set_id in (first["set_id"], second["set_id"]):
            self.assertTrue(backup.check(self.repo(), signers, self.project["ref"], set_id)["ok"], set_id)

        def opened(set_id, kit):
            work = self.root / "work" / uuid4().hex
            try:
                backup.fetch(self.repo(), signers, sealing.readers(None, kit), self.project["ref"], set_id, work)
                return True
            except BackupIssue as issue:
                return issue.code

        self.assertEqual(opened(first["set_id"], old_kit), True)
        self.assertEqual(opened(second["set_id"], new_kit), True)
        self.assertEqual(opened(second["set_id"], old_kit), "key_unavailable")
        # A kit holds only the keys it was given. Rotating without the earlier
        # kit leaves the earlier sets to the earlier kit; with it, one kit opens both.
        self.assertEqual(opened(first["set_id"], new_kit), "key_unavailable")
        self.assertEqual((opened(first["set_id"], whole_kit), opened(second["set_id"], whole_kit)), (True, True))
        self.assertEqual(sealing.readers(self.root), [], "no reading key is kept on this computer")

    def test_nothing_that_reads_or_signs_is_ever_in_the_repository_or_the_catalog(self):
        self.backed_up()
        secrets_ = [
            line for line in self.kit.splitlines() if line.startswith("AGE-SECRET-KEY-")
        ] + [(self.root / sealing.FOLDER / sealing.SIGNING).read_text().strip()]
        self.assertTrue(secrets_[0])
        for path in list((self.root / "backups").rglob("*")) + [self.root / "console.db"]:
            if path.is_file():
                body = path.read_bytes()
                for secret in secrets_:
                    self.assertNotIn(secret.encode(), body, path.name)


class Timetable(Base):
    """The catalog stamps rows with the real time, so these start from now
    and only move the clock forward. The schedule is set for an hour from now."""

    def setUp(self):
        super().setUp()
        self.begun = datetime.now(timezone.utc).replace(microsecond=0)
        self.due = (self.begun + timedelta(hours=1)).replace(second=0)

    def policy(self, **asked):
        return schedule.save_policy(
            self.store, self.project, self.owner,
            {"enabled": True, "hour": self.due.hour, "minute": self.due.minute} | asked,
        )

    def go(self, moment):
        self.clock.shift = (moment - datetime.now(timezone.utc)).total_seconds()
        return moment

    def test_the_default_is_daily_at_two_utc_keeping_seven_days_and_four_weeks(self):
        found = schedule.policy_of(self.store, self.project["ref"])
        self.assertEqual(
            (found["enabled"], found["hour"], found["minute"], found["timezone"], found["keep_daily"], found["keep_weekly"]),
            (0, 2, 0, "UTC", 7, 4),
        )

    def test_a_schedule_is_a_local_time_in_a_named_zone(self):
        policy = {"hour": 2, "minute": 30, "timezone": "Africa/Johannesburg"}
        moment = datetime(2026, 12, 18, 0, 10, tzinfo=timezone.utc)
        self.assertEqual(schedule.due(policy, moment).isoformat(), "2026-12-17T02:30:00+02:00")
        self.assertEqual(schedule.next_run(policy, moment).isoformat(), "2026-12-18T02:30:00+02:00")
        self.assertEqual(schedule.next_run(policy, moment).astimezone(timezone.utc).hour, 0)
        # Across a clock change the run stays at the same local time, a day of 25 hours apart.
        newyork = {"hour": 2, "minute": 0, "timezone": "America/New_York"}
        before = schedule.next_run(newyork, datetime(2026, 10, 30, 12, tzinfo=timezone.utc))
        after = schedule.next_run(newyork, datetime(2026, 10, 31, 12, tzinfo=timezone.utc))
        self.assertEqual((before.hour, after.hour, before.day, after.day), (2, 2, 31, 1))
        self.assertEqual((after.astimezone(timezone.utc) - before.astimezone(timezone.utc)), timedelta(hours=25))
        # A local time that does not exist on the day clocks go forward still gives one run that day.
        spring = schedule.next_run({"hour": 2, "minute": 30, "timezone": "America/New_York"},
                                   datetime(2026, 3, 8, 5, tzinfo=timezone.utc))
        self.assertEqual(spring.astimezone(timezone.utc).isoformat(), "2026-03-08T07:30:00+00:00")
        self.assertEqual(schedule.run_key("ref", spring), "ref:2026-03-08T02:30")
        for bad in ({"timezone": "Mars/Olympus"}, {"hour": 24}, {"minute": -1}, {"keep_daily": 0}, {"hour": True},
                    {"repository": "elsewhere"}, {"timezone": 5}):
            with self.assertRaises(schedule.PolicyIssue, msg=bad):
                self.policy(**bad)

    def test_a_due_run_starts_once_however_many_workers_notice(self):
        self.policy()
        self.assertEqual(schedule.tick(self.store, self.go(self.due - timedelta(seconds=30))), [], "not before it is due")
        moment = self.go(self.due + timedelta(seconds=20))
        barrier, started = threading.Barrier(5), []

        def notice(n):
            barrier.wait()
            started.extend(schedule.tick(self.store, moment, "w%d" % n))

        threads = [threading.Thread(target=notice, args=(n,)) for n in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(started), 1)
        job = self.job(started[0])
        self.assertEqual(
            (job["schedule_key"], job["actor"]),
            ("%s:%s" % (self.project["ref"], self.due.strftime("%Y-%m-%dT%H:%M")), None),
        )
        self.assertEqual(self.events(job["id"]), [("audit", "Requested by the schedule")])
        jobs.run_one(self.store, "w1")
        self.assertEqual(self.sets()[0]["origin"], "scheduled")
        self.assertEqual(schedule.tick(self.store, self.go(self.due + timedelta(hours=7))), [], "not twice in a day")
        self.assertEqual(len(schedule.tick(self.store, self.go(self.due + timedelta(days=1, seconds=5)))), 1)

    def test_the_page_is_told_whether_a_schedule_was_ever_saved(self):
        self.assertIs(schedule.protection(self.store, self.project)["schedule"]["saved"], False)
        self.policy(enabled=False)
        self.assertIs(schedule.protection(self.store, self.project)["schedule"]["saved"], True)

    def test_a_time_moved_later_on_the_same_day_still_runs(self):
        # A zone where the first run and one an hour later fall on the same
        # local date, so only the time tells the two runs apart.
        later = self.due + timedelta(hours=1)
        place = next(
            name for name in ["UTC"] + ["Etc/GMT%+d" % h for h in range(-12, 13) if h]
            if self.due.astimezone(ZoneInfo(name)).date() == later.astimezone(ZoneInfo(name)).date()
        )
        first = self.due.astimezone(ZoneInfo(place))
        self.policy(timezone=place, hour=first.hour, minute=first.minute)
        self.assertEqual(len(schedule.tick(self.store, self.go(self.due + timedelta(seconds=20)))), 1)
        jobs.run_one(self.store, "w1")
        # Half an hour later the owner moves today's time an hour on.
        self.go(self.due + timedelta(minutes=30))
        moved = later.astimezone(ZoneInfo(place))
        self.policy(timezone=place, hour=moved.hour, minute=moved.minute)
        started = schedule.tick(self.store, self.go(later + timedelta(seconds=20)))
        self.assertEqual(len(started), 1, "the new time runs, though a backup already ran today")
        self.assertEqual(schedule.tick(self.store, self.go(later + timedelta(minutes=5))), [], "and only once")

    def test_nothing_runs_for_a_time_before_the_schedule_was_switched_on(self):
        earlier = self.begun - timedelta(hours=1)
        self.policy(hour=earlier.hour, minute=earlier.minute)
        self.assertEqual(schedule.tick(self.store, self.go(self.begun + timedelta(seconds=30))), [])

    def test_a_run_missed_while_no_worker_was_up_is_made_once_and_called_late(self):
        self.policy()
        # Nothing ran for three days. The worker comes back five hours after a run was due.
        started = schedule.tick(self.store, self.go(self.due + timedelta(days=3, hours=5)))
        self.assertEqual(len(started), 1)
        latest = (self.due + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")
        self.assertEqual(self.job(started[0])["schedule_key"], "%s:%s" % (self.project["ref"], latest))
        late = [m for k, m in self.events(started[0]) if k == "warning"]
        self.assertEqual(len(late), 1)
        self.assertIn("300 minutes late", late[0])
        with self.store.db.connect() as con:
            self.assertEqual(con.scalar(select(func.count()).select_from(job_rows)), 1, "the days before are not replayed")

    def test_a_run_missed_by_most_of_a_day_is_left_to_the_next_one_and_the_project_is_overdue(self):
        self.policy()
        self.backed_up()
        self.assertEqual(schedule.protection(self.store, self.project)["status"], "attention")
        moment = self.go(self.due + timedelta(hours=21))
        self.assertEqual(schedule.tick(self.store, moment), [])
        told = schedule.protection(self.store, self.project)
        self.assertEqual(told["status"], "overdue")
        self.assertIn("The backup due at %s has not been made." % self.due.isoformat(timespec="minutes"), told["reasons"])
        self.assertEqual(told["schedule"]["nextUtc"], (self.due + timedelta(days=1)).isoformat(timespec="minutes"))
        found = schedule.alerts(self.store, [self.project], True)
        self.assertEqual(found[0]["key"], "backup:" + self.project["ref"])
        self.assertTrue(found[0]["message"].startswith("Backups: The backup due at"))

    def test_a_silent_scheduler_is_a_warning_of_its_own(self):
        self.policy()
        self.backed_up()
        told = schedule.protection(self.store, self.project)
        self.assertEqual((told["status"], told["schedule"]["schedulerOnline"]), ("attention", False))
        self.assertTrue(any("No scheduler is running" in r for r in told["reasons"]))
        schedule.tick(self.store, datetime.fromtimestamp(self.clock(), timezone.utc), "w1")
        told = schedule.protection(self.store, self.project)
        self.assertEqual((told["status"], told["schedule"]["schedulerOnline"]), ("protected", True))
        self.clock.shift += 400
        self.assertFalse(schedule.protection(self.store, self.project)["schedule"]["schedulerOnline"])
        self.assertFalse(schedule.protection(self.store, self.project, worker_online=False)["schedule"]["schedulerOnline"])

    def test_a_backup_already_under_way_is_the_run(self):
        self.policy()
        self.submit()
        self.assertEqual(schedule.tick(self.store, self.go(self.due + timedelta(seconds=20))), [])

    def rows(self, *days, **flags):
        found = []
        for n, day in enumerate(days):
            found.append(dict(
                id=n, set_id="s%02d" % n, created=day + "T02:00:00+00:00", stored=day, verify_failed=None, hold=0,
                size=10,
            ) | {k: v.get(n, None if k == "verify_failed" else 0) for k, v in flags.items()})
        return found

    def test_retention_keeps_days_and_weeks_and_never_the_wrong_thing(self):
        days = [(datetime(2026, 12, 17) - timedelta(days=n)).date().isoformat() for n in range(40)]
        policy = dict(schedule.DEFAULTS)
        moment = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
        found = schedule.plan(self.rows(*days), policy, moment)
        kept = {k["set"]: k["why"] for k in found["keep"]}
        self.assertEqual(sum("daily" in why for why in kept.values()), 7)
        self.assertEqual(sum("weekly" in why for why in kept.values()), 4)
        self.assertIn("the latest good set", kept["s00"])
        self.assertEqual(len(found["keep"]) + len(found["expire"]), 40)
        # Seven days, and the newest set of two earlier weeks: the two newest weeks are among the days.
        self.assertEqual(len(found["keep"]), 9)
        # On hold, in use, and the only good one when the newer ones are bad.
        found = schedule.plan(
            self.rows(*days, hold={39: 1}, verify_failed={0: "x", 1: "x"}), policy, moment, in_use={"s30"}
        )
        kept = {k["set"]: k["why"] for k in found["keep"]}
        self.assertEqual(kept["s39"], ["on hold"])
        self.assertEqual(kept["s30"], ["in use"])
        self.assertIn("the latest good set", kept["s02"])
        self.assertNotIn("s01", kept)
        self.assertEqual(kept["s00"], ["made in the last day"])

    def test_expiry_removes_only_what_the_preview_showed(self):
        made = []
        for n in range(4):
            self.clock.shift += 1
            import time

            time.sleep(1.05)
            made.append(self.backed_up()["set_id"])
        with self.store.db.begin() as con:
            for n, set_id in enumerate(made):
                when = (datetime.now(timezone.utc) - timedelta(days=(3 - n) * 40 + 2)).isoformat(timespec="seconds")
                con.execute(sets.update().where(sets.c.set_id == set_id).values(created=when, hold=int(n == 0)))
        # "Daily" is the newest set of each of the last days that have one.
        schedule.save_policy(self.store, self.project, self.owner, {"keep_daily": 2, "keep_weekly": 0})
        shown = schedule.preview(self.store, self.project["ref"])
        self.assertEqual([e["set"] for e in shown["expire"]], [made[1]])
        self.assertEqual({k["set"] for k in shown["keep"]}, {made[0], made[2], made[3]})
        outcome = schedule.expire(self.store, self.project["ref"])
        self.assertEqual(outcome, {"removed": [made[1]], "left": []})
        self.assertEqual(sorted(self.published()), sorted([made[0], made[2], made[3]]))
        self.assertTrue([r for r in self.sets() if r["set_id"] == made[1]][0]["removed"])
        with self.store.db.connect() as con:
            logged = con.execute(select(audit).where(audit.c.action == "set.expire")).mappings().all()
        self.assertEqual([a["detail"] for a in logged], [made[1]])

    def test_a_deleted_project_loses_its_schedule_and_keeps_its_sets(self):
        schedule.save_policy(self.store, self.project, self.owner, {"enabled": True})
        done = self.backed_up()
        self.store.forget(self.project["id"])
        with self.store.db.connect() as con:
            self.assertEqual(con.scalar(select(func.count()).select_from(policies)), 0)
        self.assertEqual(self.published(), [done["set_id"]])


class FreshDatabase:
    """A new project's database as the restore's preparation asks about it:
    what is on, what can be turned on, which schemas exist. It refuses what
    PostgreSQL refuses: an extension asked into a schema that is not there."""

    def __init__(self, on, available, schemas, own=None):
        self.on, self.available, self.schemas = dict(on), set(available), set(schemas)
        self.own = dict(own or {})
        self.said, self.refuses = [], set()

    def transaction(self):
        return contextlib.nullcontext()

    def execute(self, statement, args=None):
        text = statement if isinstance(statement, str) else statement.as_string(None)
        self.said.append(text)
        if text.startswith("CREATE EXTENSION"):
            name = text.split('"')[1]
            if name in self.refuses:
                raise psycopg.errors.FeatureNotSupported("can only create extension in database postgres")
            asked = text.split('"')[3] if " WITH SCHEMA " in text else None
            if asked and asked not in self.schemas:
                raise AssertionError('schema "%s" does not exist' % asked)
            if asked and self.own.get(name, asked) != asked:
                raise AssertionError('extension "%s" must be installed in schema "%s"' % (name, self.own[name]))
            home = self.own.get(name) or asked or "public"
            self.schemas.add(home)
            self.on[name] = home
            return []
        if "pg_available_extension_versions" in text:
            return list(self.own.items())
        if "pg_available_extensions" in text:
            return [(name,) for name in self.available]
        if "FROM pg_catalog.pg_extension" in text:
            return list(self.on.items())
        if "FROM pg_namespace" in text:
            return [(name,) for name in self.schemas]
        return []


class Preparation(TestCase):
    """Making a fresh project ready to take a set."""

    def expected(self, extensions):
        return {"roles": [], "memberships": [], "extensions": [[n, s, "1"] for n, s in extensions]}

    def fresh(self):
        return FreshDatabase(
            on={"plpgsql": "pg_catalog", "pgcrypto": "extensions"},
            available={"plpgsql", "pgcrypto", "pgmq", "citext", "pg_trgm"},
            schemas={"public", "extensions", "pg_catalog"},
            own={"plpgsql": "pg_catalog", "pgmq": "pgmq"},
        )

    def test_an_extension_that_keeps_its_own_schema_is_turned_on_and_makes_it(self):
        # pgmq lives in a schema named pgmq that exists only once pgmq is on.
        db = self.fresh()
        notes = restore.prepare(db, self.expected([("pgmq", "pgmq"), ("citext", "extensions"), ("pgcrypto", "extensions")]))
        self.assertEqual(sorted(notes["extensions"]), ["citext", "pgmq"])
        self.assertEqual((db.on["pgmq"], db.on["citext"]), ("pgmq", "extensions"))
        self.assertIn("pgmq", db.schemas)

    def test_the_platforms_own_that_the_original_had_on_are_turned_on_again(self):
        db = self.fresh()
        db.available |= {"pg_cron", "pg_graphql"}
        db.schemas.add("graphql")
        db.own["pg_graphql"] = "graphql"
        # pg_net is asked for too, and this project does not have it: that stops nothing.
        notes = restore.prepare(
            db, self.expected([("pg_cron", "pg_catalog"), ("pg_graphql", "graphql"), ("pg_net", "extensions")])
        )
        self.assertEqual(sorted(notes["extensions"]), ["pg_cron", "pg_graphql"])
        self.assertEqual(notes["extensionsLeftOff"], [])
        self.assertEqual((db.on["pg_cron"], db.on["pg_graphql"]), ("pg_catalog", "graphql"))

    def test_one_of_the_platforms_own_that_will_not_turn_on_is_named_and_stops_nothing(self):
        db = self.fresh()
        db.available.add("pg_cron")
        db.refuses = {"pg_cron"}
        notes = restore.prepare(db, self.expected([("pg_cron", "pg_catalog"), ("citext", "extensions")]))
        self.assertEqual((notes["extensions"], notes["extensionsLeftOff"]), (["citext"], ["pg_cron"]))

    def test_one_this_project_does_not_have_still_stops_the_restore_by_name(self):
        db = self.fresh()
        with self.assertRaises(BackupIssue) as stopped:
            restore.prepare(db, self.expected([("postgis", "extensions"), ("pgmq", "pgmq")]))
        self.assertEqual(stopped.exception.code, "extension_missing")
        self.assertIn("postgis", str(stopped.exception))
        self.assertNotIn("pgmq", str(stopped.exception))
        self.assertNotIn("pgmq", db.on)

    def test_one_kept_in_a_schema_nothing_makes_still_stops_the_restore(self):
        db = self.fresh()
        with self.assertRaises(BackupIssue) as stopped:
            restore.prepare(db, self.expected([("pg_trgm", "search")]))
        self.assertIn("pg_trgm", str(stopped.exception))


class Console(Base):
    def setUp(self):
        super().setUp()
        self.app = app_for(self.store)

    def login(self, who):
        client = self.app.test_client()
        answer = client.post("/api/login", json=dict(email=who + "@example.test", password=self.secret))
        self.assertEqual(answer.status_code, 200)
        client.token = client.get("/api/session").json["csrf"]
        return client

    def send(self, client, method, path, body=None, key=True):
        headers = {"X-CSRF-Token": client.token}
        if key:
            headers["Idempotency-Key"] = uuid4().hex if key is True else key
        return client.open("/api/projects/%s%s" % (self.project["ref"], path), method=method, json=body or {}, headers=headers)

    ROUTES = (
        ("GET", "/backups"), ("POST", "/backups"), ("POST", "/backups/20260101T000000Z-abcdef/verify"),
        ("POST", "/backups/20260101T000000Z-abcdef/hold"), ("POST", "/restores/preview"), ("POST", "/restores"),
        ("GET", "/restores/1/report"), ("GET", "/jobs/1"), ("POST", "/jobs/1/cancel"), ("POST", "/jobs/1/retry"),
        ("GET", "/backup-policy"), ("PUT", "/backup-policy"),
    )

    def test_nobody_signed_in_and_nobody_from_another_organization_reaches_anything(self):
        self.backed_up()
        anonymous = self.app.test_client()
        foreign = self.login("foreign")
        for method, path in self.ROUTES:
            url = "/api/projects/%s%s" % (self.project["ref"], path)
            answer = anonymous.open(url, method=method, json={})
            self.assertEqual(answer.status_code, 401, (method, path))
            answer = self.send(foreign, method, path)
            self.assertEqual(answer.status_code, 404, (method, path, answer.get_data(as_text=True)))
        with self.store.db.connect() as con:
            self.assertEqual(con.scalar(select(func.count()).select_from(job_rows)), 1)

    def test_a_session_that_has_ended_is_refused(self):
        owner = self.login("owner")
        owner.post("/api/logout", json={}, headers={"X-CSRF-Token": owner.token})
        for method, path in self.ROUTES:
            self.assertEqual(self.send(owner, method, path).status_code, 401, (method, path))

    def test_a_change_without_the_page_token_is_refused(self):
        owner = self.login("owner")
        for method, path in self.ROUTES:
            if method == "GET":
                continue
            url = "/api/projects/%s%s" % (self.project["ref"], path)
            self.assertEqual(owner.open(url, method=method, json={}).status_code, 403, (method, path))

    def test_what_each_role_may_do(self):
        done = self.backed_up()
        job_path = "/jobs/%d" % done["id"]
        verify = "/backups/%s/verify" % done["set_id"]
        hold = "/backups/%s/hold" % done["set_id"]
        wanted = {
            # route: (viewer, developer, owner)
            ("GET", "/backups"): (200, 200, 200),
            ("POST", "/backups"): (403, 202, 409),
            ("POST", verify): (403, 202, 409),
            ("POST", hold): (403, 403, 200),
            ("POST", "/restores/preview"): (403, 403, 200),
            ("POST", "/restores"): (403, 403, 400),
            ("GET", job_path): (403, 200, 200),
            ("POST", job_path + "/cancel"): (403, 409, 409),
            ("POST", job_path + "/retry"): (403, 409, 409),
            ("GET", "/backup-policy"): (403, 200, 200),
            ("PUT", "/backup-policy"): (403, 403, 200),
            ("GET", "/restores/1/report"): (403, 404, 404),
        }
        bodies = {hold: {"hold": True}, "/restores/preview": {"set": done["set_id"]}, "/backup-policy": {"enabled": True}}
        for column, who in enumerate(("view", "dev", "owner")):
            client = self.login(who)
            for (method, path), codes in wanted.items():
                answer = self.send(client, method, path, bodies.get(path))
                self.assertEqual(answer.status_code, codes[column], (who, method, path, answer.get_data(as_text=True)))
        limited = self.send(self.login("view"), "GET", "/backups").json
        self.assertEqual(sorted(limited), ["limited", "protection"])
        self.assertEqual(sorted(limited["protection"]), ["last", "reasons", "schedule", "status"])

    def test_two_clicks_are_one_job_and_a_different_request_is_told_which_job_is_running(self):
        dev = self.login("dev")
        key = uuid4().hex
        first = self.send(dev, "POST", "/backups", key=key)
        again = self.send(dev, "POST", "/backups", key=key)
        self.assertEqual((first.status_code, again.status_code), (202, 202))
        self.assertEqual((first.json["created"], again.json["created"]), (True, False))
        self.assertEqual(first.json["job"]["id"], again.json["job"]["id"])
        other = self.send(self.login("owner"), "POST", "/backups")
        self.assertEqual((other.status_code, other.json["job"]), (409, first.json["job"]["id"]))
        self.assertEqual(self.send(dev, "POST", "/backups", key="short").status_code, 400)
        self.assertEqual(self.send(dev, "POST", "/backups", key=False).status_code, 400)
        with self.store.db.connect() as con:
            said = con.execute(select(audit).order_by(audit.c.id)).mappings().all()
        self.assertEqual([(a["action"], a["outcome"]) for a in said],
                         [("backup.request", "accepted"), ("backup.request", "refused")])
        self.assertEqual(said[0]["request_id"], first.json["job"]["request"])
        self.assertEqual(said[0]["actor"], self.member("dev")["id"])

    def test_a_job_is_followed_from_where_the_page_left_off(self):
        dev = self.login("dev")
        job = self.send(dev, "POST", "/backups").json["job"]
        seen = self.send(dev, "GET", "/jobs/%d" % job["id"]).json
        self.assertEqual((seen["job"]["state"], [e["kind"] for e in seen["events"]]), ("queued", ["audit"]))
        self.assertEqual([s["name"] for s in seen["job"]["steps"]], [name for _, name in backup.STEPS])
        self.at["files"] = lambda: self.midway.update(self.send(dev, "GET", "/jobs/%d?after=%d" % (job["id"], seen["cursor"])).json)
        self.midway = {}
        jobs.run_one(self.store, "w1")
        self.assertEqual((self.midway["job"]["state"], self.midway["job"]["step"]), ("running", "files"))
        self.assertEqual([e["message"] for e in self.midway["events"]],
                         ["Check readiness", "Establish consistent snapshot", "Export database", "Copy files"])
        # A page opened afresh gets the whole story; one that was open gets the rest.
        rest = self.send(dev, "GET", "/jobs/%d?after=%d" % (job["id"], self.midway["cursor"])).json
        whole = self.send(dev, "GET", "/jobs/%d" % job["id"]).json
        self.assertEqual(rest["job"]["state"], "succeeded")
        self.assertEqual(len(whole["events"]), 1 + len(self.midway["events"]) + len(rest["events"]))
        self.assertEqual(whole["events"][-1]["kind"], "done")
        listing = self.send(dev, "GET", "/backups").json
        self.assertEqual([s["id"] for s in listing["sets"]], [rest["job"]["set"]])
        self.assertEqual(listing["sets"][0]["files"], 4)
        self.assertEqual(listing["jobs"][0]["id"], job["id"])

    def test_cancel_and_retry_from_the_console(self):
        dev = self.login("dev")
        job = self.send(dev, "POST", "/backups").json["job"]
        gone = self.send(dev, "POST", "/jobs/%d/cancel" % job["id"])
        self.assertEqual((gone.status_code, gone.json["job"]["state"]), (200, "cancelled"))
        again = self.send(dev, "POST", "/jobs/%d/retry" % job["id"])
        self.assertEqual((again.status_code, again.json["job"]["state"]), (202, "queued"))
        jobs.run_one(self.store, "w1")
        self.assertEqual(self.job(job["id"])["state"], "succeeded")

    def test_no_answer_carries_a_key_a_password_or_a_path(self):
        vault = Vault("write-id", "write-secret-value")
        self.addCleanup(vault.close)
        vault.buckets["sets"] = {}
        (self.root / "repositories.json").write_text(json.dumps({"repositories": {"vault": {
            "kind": "s3", "endpoint": vault.endpoint, "region": vault.region, "bucket": "sets", "keyId": "write-id",
            "secret": "write-secret-value"}}}))
        done = self.backed_up()
        owner = self.login("owner")
        said = "".join(
            self.send(owner, method, path, body).get_data(as_text=True)
            for method, path, body in (
                ("GET", "/backups", None), ("GET", "/backup-policy", None), ("GET", "/jobs/%d" % done["id"], None),
                ("POST", "/restores/preview", {"set": done["set_id"]}), ("PUT", "/backup-policy", {"enabled": True}),
            )
        )
        signing = (self.root / sealing.FOLDER / sealing.SIGNING).read_text().strip()
        for secret in ("write-secret-value", "AGE-SECRET-KEY", signing, str(self.root), vault.endpoint, self.secret):
            self.assertNotIn(secret, said)
        self.assertIn('"distance":"local"', said.replace(" ", ""))

    def test_a_schedule_is_saved_checked_and_shown(self):
        owner = self.login("owner")
        saved = self.send(owner, "PUT", "/backup-policy", {
            "enabled": True, "hour": 23, "minute": 15, "timezone": "Europe/Lisbon", "keepDaily": 3, "keepWeekly": 2})
        self.assertEqual(saved.status_code, 200, saved.get_data(as_text=True))
        shown = self.send(self.login("dev"), "GET", "/backup-policy").json
        self.assertEqual(
            {k: shown["schedule"][k] for k in ("enabled", "hour", "minute", "timezone", "keepDaily", "keepWeekly")},
            {"enabled": True, "hour": 23, "minute": 15, "timezone": "Europe/Lisbon", "keepDaily": 3, "keepWeekly": 2},
        )
        self.assertTrue(shown["schedule"]["next"].endswith("T23:15+00:00") or "T23:15+01:00" in shown["schedule"]["next"])
        self.assertEqual(shown["objectives"]["rpoTargetMinutes"], 15)
        self.assertEqual(shown["objectives"]["rto"], "untested")
        for bad in ({"timezone": "Nowhere/Town"}, {"hour": 99}, {"keepDaily": "many"}, {"repository": "../x"}):
            self.assertEqual(self.send(owner, "PUT", "/backup-policy", bad).status_code, 400, bad)
        self.assertEqual(owner.put("/api/projects/%s/backup-policy" % self.project["ref"], data="x",
                                   headers={"X-CSRF-Token": owner.token}).status_code, 403)

    def restored(self, store, repo, signers, readers, ref, set_id, work, reserve_target, reporter=None, *, done=None, **kw):
        """Stands in for filling a fresh project, which needs Docker."""
        manifest, _ = backup.fetch(repo, signers, readers, ref, set_id, work, reporter)
        reporter.step("reserve")
        target = {"ref": "feedfacefeedfacefeed", "name": "Trial (restored)", "id": 99}
        with patch.object(jobs.restore, "reserve", lambda *a, **k: target):
            reserve_target(manifest)
        for step in ("database", "files", "configure", "checks", "reconcile", "report"):
            reporter.step(step)
            done[step] = True
        return {
            "ok": self.reconciles, "reconciled": self.reconciles, "differences": [] if self.reconciles else ["Table rows"],
            "checks": [{"name": "Sign-in service", "ok": True}], "target": {"ref": target["ref"], "name": target["name"]},
            "source": {"ref": ref}, "set": set_id, "seconds": {"validate": 0.0, "finished": 3.5},
        }

    def test_a_restore_needs_a_fresh_preview_from_the_same_owner_and_the_projects_name(self):
        done = self.backed_up()
        owner, second = self.login("owner"), self.login("second")
        seen = self.send(owner, "POST", "/restores/preview", {"set": done["set_id"]})
        self.assertEqual(seen.status_code, 200, seen.get_data(as_text=True))
        preview = seen.json
        self.assertEqual((preview["confirm"], preview["problems"]), ("Trial", []))
        self.assertTrue(preview["target"]["name"].startswith("Trial (restored "))
        self.assertEqual(preview["expiresIn"], 600)
        ask = lambda client, **body: self.send(client, "POST", "/restores", body)  # noqa: E731
        self.assertEqual(ask(owner, preview=preview["token"], confirm="trial").status_code, 400)
        self.assertEqual(ask(second, preview=preview["token"], confirm="Trial").status_code, 409, "another owner's preview")
        self.assertEqual(ask(owner, preview="x" * 43, confirm="Trial").status_code, 409)
        self.assertEqual(ask(owner, confirm="Trial").status_code, 400)
        # Anything a browser adds beyond the token and the name is ignored: the
        # destination, the repository and the set come from the server's record.
        self.reconciles = True
        started = ask(owner, preview=preview["token"], confirm="Trial", target="c:/elsewhere",
                      repository="http://example.test", set="20200101T000000Z-aaaaaa")
        self.assertEqual(started.status_code, 202, started.get_data(as_text=True))
        job = self.job(started.json["job"]["id"])
        self.assertEqual((job["set_id"], job["repository"], job["actor"]), (done["set_id"], "default", self.owner["id"]))
        self.assertEqual(json.loads(job["params"]), {"preview": job["request_key"][8:24]})
        twice = ask(owner, preview=preview["token"], confirm="Trial")
        self.assertEqual((twice.status_code, twice.json["created"], twice.json["job"]["id"]), (202, False, job["id"]))
        # A second restore of the same set while one is under way: refused, naming it.
        another = self.send(second, "POST", "/restores/preview", {"set": done["set_id"]}).json
        clash = ask(second, preview=another["token"], confirm="Trial")
        self.assertEqual((clash.status_code, clash.json["job"]), (409, job["id"]))

        with patch.object(jobs.restore, "restore_set", self.restored):
            jobs.run_one(self.store, "w1")
        ended = self.job(job["id"])
        self.assertEqual(ended["state"], "succeeded", ended["error"])
        with self.store.db.connect() as con:
            tried = con.execute(select(attempts)).mappings().one()
            drill = con.execute(select(checks).where(checks.c.kind == "drill")).mappings().one()
        self.assertEqual((tried["state"], tried["target_ref"], drill["ok"]), ("reconciled", "feedfacefeedfacefeed", 1))
        self.assertTrue(self.sets()[0]["drilled"])
        listing = self.send(owner, "GET", "/backups").json
        self.assertEqual(listing["restores"][0]["target"]["name"], "Trial (restored)")
        self.assertEqual(listing["restores"][0]["seconds"], 3.5)
        # A report that does not say how long it took is not an error.
        for odd in ('{"seconds": 3}', '{"seconds": {"finished": "soon"}}', "not json", "{}"):
            self.assertIsNone(recoveryweb.took(odd), odd)
        self.assertEqual(listing["protection"]["objectives"]["rto"], "measured")
        report = self.send(self.login("dev"), "GET", "/restores/%d/report?download=1" % tried["id"])
        self.assertEqual(report.status_code, 200)
        self.assertIn("attachment", report.headers["Content-Disposition"])
        self.assertEqual(json.loads(report.get_data())["target"]["ref"], "feedfacefeedfacefeed")

    def test_a_preview_runs_out_and_a_set_that_changed_since_is_not_restored(self):
        done = self.backed_up()
        owner = self.login("owner")
        preview = self.send(owner, "POST", "/restores/preview", {"set": done["set_id"]}).json
        self.clock.shift += 601
        late = self.send(owner, "POST", "/restores", {"preview": preview["token"], "confirm": "Trial"})
        self.assertEqual((late.status_code, "run out" in late.json["error"]), (409, True))
        self.clock.shift -= 601
        with self.store.db.begin() as con:
            con.execute(previews.update().values(manifest="0" * 64))
        stale = self.send(owner, "POST", "/restores", {"preview": preview["token"], "confirm": "Trial"})
        self.assertEqual((stale.status_code, "not as it was" in stale.json["error"]), (409, True))
        with self.store.db.connect() as con:
            self.assertEqual(con.scalar(select(func.count()).select_from(job_rows).where(job_rows.c.operation == "restore")), 0)
            refused = con.execute(select(audit.c.detail).where(audit.c.outcome == "refused")).scalars().all()
        self.assertEqual(refused, ["expired preview", "stale preview"])

    def test_a_restore_that_does_not_match_is_a_failure_and_the_copy_is_kept_to_look_at(self):
        done = self.backed_up()
        owner = self.login("owner")
        preview = self.send(owner, "POST", "/restores/preview", {"set": done["set_id"]}).json
        job = self.send(owner, "POST", "/restores", {"preview": preview["token"], "confirm": "Trial"}).json["job"]
        self.reconciles = False
        with patch.object(jobs.restore, "restore_set", self.restored):
            jobs.run_one(self.store, "w1")
        ended = self.job(job["id"])
        self.assertEqual((ended["state"], ended["error_code"]), ("failed", "not_reconciled"))
        self.assertFalse(self.sets()[0]["drilled"])
        with self.store.db.connect() as con:
            self.assertEqual(con.scalar(select(attempts.c.state)), "differs")

    def other_kit(self):
        """A kit from some other installation: a real one, for the wrong key."""
        elsewhere = Path(self.enterContext(tempfile.TemporaryDirectory()))
        return sealing.setup(elsewhere)

    def restores(self):
        with self.store.db.connect() as con:
            return con.scalar(select(func.count()).select_from(job_rows).where(job_rows.c.operation == "restore"))

    def test_without_the_reading_key_a_restore_asks_for_the_kit_and_makes_nothing(self):
        done = self.backed_up()
        sealing.forget_identity(self.root)
        owner = self.login("owner")
        seen = self.send(owner, "POST", "/restores/preview", {"set": done["set_id"]}).json
        self.assertEqual((seen["problems"], seen["keyOpens"], seen["kitGiven"]), ([], False, False))
        self.assertIn("Choose the recovery kit file", seen["keyNote"])
        refused = self.send(owner, "POST", "/restores", {"preview": seen["token"], "confirm": "Trial"})
        self.assertEqual((refused.status_code, refused.json["code"], refused.json["needsKit"]), (409, "key_unavailable", True))
        self.assertNotIn("manage.py", refused.json["error"])
        # A file that is no kit, and a real kit for some other key.
        # (The console refuses an oversized request before any route reads it.)
        for kit, status in (("hello", 400), ("x" * 70000, 413), (self.other_kit(), 409)):
            answer = self.send(owner, "POST", "/restores", {"preview": seen["token"], "confirm": "Trial", "kit": kit})
            self.assertEqual(answer.status_code, status, answer.get_data(as_text=True))
            self.assertNotIn("AGE-SECRET-KEY", answer.get_data(as_text=True))
        self.assertEqual(self.restores(), 0)
        self.assertFalse(sealing.identities_here(self.root))
        with self.store.db.connect() as con:
            self.assertEqual(con.scalar(select(func.count()).select_from(projects)), 1)

    def test_a_preview_says_whether_the_kit_chosen_opens_the_set(self):
        done = self.backed_up()
        sealing.forget_identity(self.root)
        owner = self.login("owner")
        right = self.send(owner, "POST", "/restores/preview", {"set": done["set_id"], "kit": self.kit}).json
        self.assertEqual((right["keyOpens"], right["keyNote"], right["kitGiven"]), (True, None, True))
        wrong = self.send(owner, "POST", "/restores/preview", {"set": done["set_id"], "kit": self.other_kit()}).json
        self.assertEqual(wrong["keyOpens"], False)
        self.assertIn("was sealed for key " + right["key"], wrong["keyNote"])
        self.assertIn("a different one", wrong["keyNote"])
        nonsense = self.send(owner, "POST", "/restores/preview", {"set": done["set_id"], "kit": "not a kit"})
        self.assertEqual((nonsense.status_code, nonsense.json["code"]), (400, "key_unavailable"))
        # Looking changes nothing: the key is not on this computer afterwards.
        self.assertFalse(sealing.identities_here(self.root))
        for answer in (right, wrong):
            self.assertNotIn("AGE-SECRET-KEY", json.dumps(answer))

    def test_a_kit_handed_over_with_a_restore_is_here_for_that_restore_only(self):
        done = self.backed_up()
        sealing.forget_identity(self.root)
        owner = self.login("owner")
        seen = self.send(owner, "POST", "/restores/preview", {"set": done["set_id"], "kit": self.kit}).json
        started = self.send(owner, "POST", "/restores", {"preview": seen["token"], "confirm": "Trial", "kit": self.kit})
        self.assertEqual(started.status_code, 202, started.get_data(as_text=True))
        job = self.job(started.json["job"]["id"])
        # The kit is in no record: not the job, not its events, not the audit trail.
        with self.store.db.connect() as con:
            written = json.dumps([dict(r) for r in con.execute(select(job_rows)).mappings()], default=str)
            written += json.dumps([dict(r) for r in con.execute(select(audit)).mappings()], default=str)
        self.assertNotIn("AGE-SECRET-KEY", written + started.get_data(as_text=True))
        self.assertEqual(sealing.lent(self.root)["job"], job["id"])
        told = self.send(owner, "GET", "/backups").json["protection"]
        self.assertTrue(told["keys"]["identityHere"])
        self.assertNotIn("kept on this computer", " ".join(told["reasons"]))
        self.reconciles = True
        with patch.object(jobs.restore, "restore_set", self.restored):
            jobs.run_one(self.store, "w1")
        self.assertEqual(self.job(job["id"])["state"], "succeeded", self.job(job["id"])["error"])
        self.assertFalse(sealing.identities_here(self.root))
        self.assertIsNone(sealing.lent(self.root))

    def test_a_restore_that_stopped_keeps_the_key_for_a_retry_and_no_longer(self):
        done = self.backed_up()
        sealing.forget_identity(self.root)
        owner = self.login("owner")
        seen = self.send(owner, "POST", "/restores/preview", {"set": done["set_id"], "kit": self.kit}).json
        job = self.send(owner, "POST", "/restores", {"preview": seen["token"], "confirm": "Trial", "kit": self.kit}).json["job"]

        def stops(*a, **k):
            raise BackupIssue("extension_missing", "The set needs database extensions this project cannot turn on: pgmq.")

        with patch.object(jobs.restore, "restore_set", stops):
            jobs.run_one(self.store, "w1")
        self.assertEqual(self.job(job["id"])["state"], "failed")
        self.assertFalse(jobs.release_key(self.store))
        self.assertTrue(sealing.identities_here(self.root), "still here, so Retry needs no second kit")
        self.assertEqual(self.send(owner, "POST", "/jobs/%d/retry" % job["id"]).status_code, 202)
        self.reconciles = True
        with patch.object(jobs.restore, "restore_set", self.restored):
            jobs.run_one(self.store, "w1")
        self.assertEqual(self.job(job["id"])["state"], "succeeded", self.job(job["id"])["error"])
        self.assertFalse(sealing.identities_here(self.root))

    def test_a_lent_key_is_taken_back_when_its_time_runs_out_or_its_restore_is_cancelled(self):
        done = self.backed_up()
        sealing.forget_identity(self.root)
        owner = self.login("owner")
        for ending in ("time", "cancel"):
            seen = self.send(owner, "POST", "/restores/preview", {"set": done["set_id"], "kit": self.kit}).json
            job = self.send(owner, "POST", "/restores", {"preview": seen["token"], "confirm": "Trial", "kit": self.kit}).json["job"]
            self.assertTrue(sealing.identities_here(self.root))
            if ending == "time":
                with patch.object(jobs.restore, "restore_set", side_effect=BackupIssue("restore_failed", "It stopped.")):
                    jobs.run_one(self.store, "w1")
                self.clock.shift += recoveryweb.LEND_SECONDS - 5
                schedule.tick(self.store, datetime.fromtimestamp(self.clock(), timezone.utc))
                self.assertTrue(sealing.identities_here(self.root))
                self.clock.shift += 10
            else:
                self.assertEqual(self.send(owner, "POST", "/jobs/%d/cancel" % job["id"]).status_code, 200)
            schedule.tick(self.store, datetime.fromtimestamp(self.clock(), timezone.utc))
            self.assertFalse(sealing.identities_here(self.root), ending)
            self.assertIsNone(sealing.lent(self.root), ending)

    def test_a_key_kept_here_on_purpose_is_not_taken_off_by_a_restore(self):
        done = self.backed_up()
        owner = self.login("owner")
        seen = self.send(owner, "POST", "/restores/preview", {"set": done["set_id"]}).json
        self.assertEqual((seen["keyOpens"], seen["keyNote"]), (True, None))
        # Handing the kit over as well changes nothing about that.
        job = self.send(owner, "POST", "/restores", {"preview": seen["token"], "confirm": "Trial", "kit": self.kit}).json["job"]
        self.assertIsNone(sealing.lent(self.root))
        self.reconciles = True
        with patch.object(jobs.restore, "restore_set", self.restored):
            jobs.run_one(self.store, "w1")
        self.assertEqual(self.job(job["id"])["state"], "succeeded")
        self.assertTrue(sealing.identities_here(self.root))

    def one_workspace(self):
        """Recovery keys are changed in the console only while the
        installation has one workspace: take away the other one."""
        with self.store.db.begin() as con:
            gone = con.execute(select(users).where(users.c.email == "foreign@example.test")).mappings().one()
            con.execute(users.delete().where(users.c.id == gone["id"]))
            con.execute(orgs.delete().where(orgs.c.id == gone["org"]))

    def keys(self, client, path, body=None, method="POST"):
        return client.open("/api/recovery/keys" + path, method=method, json=body or {}, headers={"X-CSRF-Token": client.token})

    def test_new_keys_come_into_use_only_when_the_saved_kit_is_handed_back(self):
        first = self.backed_up()
        self.one_workspace()
        owner, second = self.login("owner"), self.login("second")
        before = sealing.custody(self.root)
        files = lambda: {p.name: p.read_text() for p in (self.root / sealing.FOLDER).iterdir()}  # noqa: E731
        held = files()
        # The key kept on this computer never leaves it in a kit: the earlier
        # kit is handed over to be carried.
        made = self.keys(owner, "/draft", {"previousKit": self.kit})
        self.assertEqual(made.status_code, 200, made.get_data(as_text=True))
        draft = made.json
        self.assertEqual((draft["replaces"], draft["notCarried"]), (before["key"], []))
        self.assertTrue(draft["filename"].endswith(draft["key"] + ".txt"))
        self.assertEqual(made.headers["Cache-Control"], "no-store")
        # Making the kit changed nothing on this computer.
        self.assertEqual(files(), held)
        self.assertEqual(sealing.custody(self.root)["key"], before["key"])
        # Not the same file, somebody else's draft, no draft at all.
        self.assertEqual(self.keys(owner, "/confirm", {"token": draft["token"], "kit": self.kit}).status_code, 409)
        self.assertEqual(self.keys(owner, "/confirm", {"token": draft["token"], "kit": "nothing"}).status_code, 400)
        self.assertEqual(self.keys(second, "/confirm", {"token": draft["token"], "kit": draft["kit"]}).status_code, 409)
        self.assertEqual(self.keys(owner, "/confirm", {"token": "x" * 43, "kit": draft["kit"]}).status_code, 409)
        self.assertEqual(files(), held)
        done = self.keys(owner, "/confirm", {"token": draft["token"], "kit": draft["kit"]})
        self.assertEqual(done.status_code, 200, done.get_data(as_text=True))
        self.assertEqual((done.json["key"], done.json["ready"], done.json["signers"]), (draft["key"], True, 2))
        self.assertNotIn("AGE-SECRET-KEY", done.get_data(as_text=True))
        # Once, and no more.
        self.assertEqual(self.keys(owner, "/confirm", {"token": draft["token"], "kit": draft["kit"]}).status_code, 409)
        # A set made now is sealed for the new key, which the new kit opens, as it does the earlier set.
        self.clock.shift += 2
        second_set = self.backed_up()
        seen = self.send(owner, "POST", "/restores/preview", {"set": second_set["set_id"], "kit": draft["kit"]}).json
        self.assertEqual((seen["key"], seen["keyOpens"]), (draft["key"], True))
        earlier = self.send(owner, "POST", "/restores/preview", {"set": first["set_id"], "kit": draft["kit"]}).json
        self.assertEqual((earlier["key"], earlier["keyOpens"]), (before["key"], True))
        # With only the earlier key at hand, the new set says which key it wants.
        alone = self.send(owner, "POST", "/restores/preview", {"set": second_set["set_id"]}).json
        self.assertEqual(alone["keyOpens"], False)
        self.assertIn("sealed for key " + draft["key"], alone["keyNote"])
        with self.store.db.connect() as con:
            noted = [tuple(r) for r in con.execute(select(audit.c.action, audit.c.outcome).where(audit.c.action.like("keys.%")))]
            written = json.dumps([dict(r) for r in con.execute(select(audit)).mappings()], default=str)
        self.assertEqual(noted.count(("keys.adopt", "accepted")), 1)
        self.assertEqual(noted.count(("keys.adopt", "refused")), 5)
        self.assertNotIn("AGE-SECRET-KEY", written)

    def test_a_first_key_is_made_the_same_way_and_a_kit_never_confirmed_is_never_used(self):
        for path in (self.root / sealing.FOLDER).iterdir():
            path.unlink()
        self.one_workspace()
        owner = self.login("owner")
        self.assertEqual(self.keys(owner, "", method="GET").json["ready"], False)
        draft = self.keys(owner, "/draft").json
        self.assertEqual(draft["replaces"], None)
        self.assertEqual(list((self.root / sealing.FOLDER).iterdir()), [])
        # Left unconfirmed, it runs out and nothing was ever sealed for it.
        self.clock.shift += recoveryweb.DRAFT_SECONDS + 1
        self.assertEqual(self.keys(owner, "/confirm", {"token": draft["token"], "kit": draft["kit"]}).status_code, 409)
        self.assertFalse(sealing.ready(self.root))
        again = self.keys(owner, "/draft").json
        self.assertNotEqual(again["key"], draft["key"])
        self.assertEqual(self.keys(owner, "/confirm", {"token": again["token"], "kit": again["kit"]}).status_code, 200)
        self.assertTrue(sealing.ready(self.root))
        self.assertFalse(sealing.identities_here(self.root))
        self.assertEqual(self.backed_up()["state"], "succeeded")

    def test_an_earlier_kit_given_when_replacing_keys_is_carried_in_the_new_kit(self):
        sealing.forget_identity(self.root)
        self.one_workspace()
        owner = self.login("owner")
        before = sealing.custody(self.root)["key"]
        without = self.keys(owner, "/draft").json
        self.assertEqual(without["notCarried"], [before])
        carried = self.keys(owner, "/draft", {"previousKit": self.kit}).json
        self.assertEqual(carried["notCarried"], [])
        self.assertEqual(len(sealing.kit_identities(carried["kit"])), 2)
        self.assertEqual(self.keys(owner, "/draft", {"previousKit": "nothing"}).status_code, 400)
        # A second draft by the same owner replaces the first.
        self.assertEqual(self.keys(owner, "/confirm", {"token": without["token"], "kit": without["kit"]}).status_code, 409)

    def test_only_an_owner_who_is_signed_in_makes_keys(self):
        anonymous = self.app.test_client()
        for method, path in (("GET", ""), ("POST", "/draft"), ("POST", "/confirm")):
            self.assertEqual(anonymous.open("/api/recovery/keys" + path, method=method, json={}).status_code, 401)
        for who, sees, makes in (("view", 403, 403), ("dev", 200, 403)):
            client = self.login(who)
            self.assertEqual(self.keys(client, "", method="GET").status_code, sees, who)
            self.assertEqual(self.keys(client, "/draft").status_code, makes, who)
            self.assertEqual(self.keys(client, "/confirm", {"token": "x", "kit": "y"}).status_code, makes, who)
        owner = self.login("owner")
        for path in ("/draft", "/confirm"):
            self.assertEqual(owner.post("/api/recovery/keys" + path, json={}).status_code, 403, "no page token")
        self.assertNotIn("AGE-SECRET-KEY", self.keys(owner, "", method="GET").get_data(as_text=True))

    def test_a_set_that_was_tampered_with_cannot_be_previewed_for_restore(self):
        done = self.backed_up()
        manifest = self.root / "backups" / "sets" / self.project["ref"] / done["set_id"] / "manifest.json"
        manifest.write_bytes(manifest.read_bytes().replace(b'"accounts":2', b'"accounts":3'))
        answer = self.send(self.login("owner"), "POST", "/restores/preview", {"set": done["set_id"]})
        self.assertEqual(answer.status_code, 409)
        self.assertEqual(answer.json["code"], "untrusted_manifest")

    def test_switched_off_the_console_still_lists_sets_and_refuses_new_work(self):
        done = self.backed_up()
        dev = self.login("dev")
        with patch.dict(os.environ, {"VELTE_BACKUPS": "off"}):
            self.assertEqual(self.send(dev, "POST", "/backups").status_code, 503)
            listing = self.send(dev, "GET", "/backups")
            self.assertEqual([s["id"] for s in listing.json["sets"]], [done["set_id"]])
            self.assertFalse(listing.json["protection"]["switchedOn"])

    def test_the_bell_says_when_a_protected_project_is_overdue(self):
        self.backed_up()
        policy = schedule.save_policy(self.store, self.project, self.owner, {"enabled": True})
        # Five hours after a missed run, regardless of the time the suite starts.
        now = datetime.fromtimestamp(self.clock(), timezone.utc)
        overdue = schedule.next_run(policy, now) + timedelta(days=2, hours=5)
        self.clock.shift += (overdue - now).total_seconds()
        with patch("velte.notices.host_status", lambda root, **kwargs: ({"docker": True, "worker": True, "reason": None}, {})), \
                patch("velte.notices.report", lambda *a: {"live": "ready", "services": []}):
            told = self.login("owner").get("/api/notifications").json["alerts"]
        self.assertEqual([a["key"] for a in told], ["backup:" + self.project["ref"]])
        self.assertTrue(told[0]["message"].startswith("Backups: The backup due at"), told)


class Catalogue(Base):
    def lost(self):
        """A new state folder on 'another computer': nothing but the settings
        that say where the repository is."""
        fresh = self.root.parent / "elsewhere"
        fresh.mkdir()
        (fresh / "repositories.json").write_text(json.dumps({"repositories": {"default": {
            "kind": "folder", "path": str(self.root / "backups")}}}))
        kit = self.root.parent / "kit.txt"
        kit.write_text(self.kit)
        return fresh, kit

    def test_catalogue_backup_escapes_uri_characters_in_the_state_path(self):
        root = self.root / "Lab #1 100%"
        root.mkdir()
        store = Store(root)
        self.addCleanup(store.db.dispose)
        sealing.setup(root, keep_identity=True)
        repo = repository.named(root)
        recovery.catalogue_backup(store, repo)
        found = recovery.discover(repo, sealing.trusted(root))
        self.assertEqual(len(found["catalogue"]), 1)

    def test_every_backup_leaves_a_copy_of_the_catalog_beside_the_sets(self):
        self.backed_up()
        found = recovery.discover(self.repo(), sealing.trusted(self.root))
        self.assertEqual(len(found["catalogue"]), 1)
        self.assertEqual(list(found["projects"]), [self.project["ref"]])
        self.assertEqual(found["projects"][self.project["ref"]]["name"], "Trial")
        check = backup.check(self.repo(), sealing.trusted(self.root), "catalogue", found["catalogue"][0]["set"], kind="catalogue")
        self.assertTrue(check["ok"], check)

    def test_with_the_catalog_and_the_state_gone_the_kit_and_the_repository_bring_the_inventory_back(self):
        other = self.make_project("Second")
        schedule.save_policy(self.store, self.project, self.owner, {"enabled": True, "hour": 4})
        done = self.backed_up()
        fresh, kit = self.lost()
        # Found with nothing but the kit.
        found = recovery.discover(repository.named(fresh), sealing.kit_signers(kit))
        self.assertEqual(found["projects"][self.project["ref"]]["sets"][0]["set"], done["set_id"])
        self.assertEqual(found["untrusted"], 0)
        listed = recovery.catalogue_restore(
            fresh, repository.named(fresh), sealing.kit_signers(kit), sealing.readers(None, kit)
        )
        self.assertEqual({p["name"] for p in listed["projects"]}, {"Trial", "Second"})
        self.assertEqual(listed["members"], 5)
        self.assertTrue(jobs.recovery_mode(fresh))
        back = Store(fresh)
        self.addCleanup(back.db.dispose)
        with back.db.connect() as con:
            self.assertEqual(con.scalar(select(func.count()).select_from(users)), 5)
            self.assertEqual(con.scalar(select(policies.c.hour)), 4)
            names = con.execute(select(projects.c.name, projects.c.state).order_by(projects.c.id)).all()
        self.assertEqual([tuple(n) for n in names], [("Trial", "ready"), ("Second", "ready")])
        # Nothing starts by itself on the recovered catalog.
        with self.assertRaises(jobs.Refused):
            jobs.submit(back, org=1, operation="backup", project_ref=self.project["ref"], request_key=uuid4().hex)
        self.assertEqual(schedule.tick(back, datetime.now(timezone.utc) + timedelta(days=1)), [])
        with self.assertRaises(recovery.RecoveryIssue):
            recovery.finish(fresh)
        with patch.object(recovery, "docker_snapshot", lambda force=False: {}):
            seen = recovery.reconcile(back)
            self.assertEqual({p["here"] for p in seen["projects"]}, {"lost"})
            self.assertFalse(seen["applied"])
            with back.db.connect() as con:
                self.assertEqual(con.scalar(select(projects.c.state).where(projects.c.ref == other["ref"])), "ready")
            applied = recovery.reconcile(back, apply=True)
        self.assertEqual(applied["sets"]["adopted"], [])
        with back.db.connect() as con:
            states = con.execute(select(projects.c.state, projects.c.step)).all()
            held = con.execute(select(sets.c.set_id)).scalars().all()
        self.assertEqual({s[0] for s in states}, {"failed"})
        self.assertIn("recovery restore", states[0][1])
        self.assertEqual(held, [done["set_id"]])
        self.assertTrue(recovery.finish(fresh))
        self.assertFalse(jobs.recovery_mode(fresh))

    def test_the_catalog_is_not_restored_over_one_that_is_there_or_while_a_worker_runs(self):
        self.backed_up()
        fresh, kit = self.lost()
        args = (fresh, repository.named(fresh), sealing.kit_signers(kit), sealing.readers(None, kit))
        (fresh / "worker-1.beat").touch()
        with self.assertRaises(recovery.RecoveryIssue):
            recovery.catalogue_restore(*args)
        (fresh / "worker-1.beat").unlink()
        (fresh / "console.db").write_bytes(b"something already here")
        with self.assertRaises(recovery.RecoveryIssue):
            recovery.catalogue_restore(*args)
        recovery.catalogue_restore(*args, replace=True)
        self.assertEqual(len(list(fresh.glob("console.db.before-recovery-*"))), 1)

    def test_a_kit_that_is_not_this_installations_finds_nothing_it_can_trust(self):
        self.backed_up()
        fresh, _ = self.lost()
        strangers = self.root.parent / "strangers"
        strangers.mkdir()
        other_kit = self.root.parent / "other-kit.txt"
        other_kit.write_text(sealing.setup(strangers))
        found = recovery.discover(repository.named(fresh), sealing.kit_signers(other_kit))
        self.assertEqual((found["projects"], found["catalogue"], found["untrusted"]), ({}, [], 2))
        with self.assertRaises(recovery.RecoveryIssue):
            recovery.catalogue_restore(
                fresh, repository.named(fresh), sealing.kit_signers(other_kit), sealing.readers(None, other_kit)
            )

    def test_sets_the_catalog_never_heard_of_are_adopted_and_ones_that_are_gone_are_marked(self):
        first = self.backed_up()
        # A set published by a worker that then lost the catalog's ear.
        stray = backup.create(self.store, self.project, self.repo(), self.root / "work" / "x")
        with patch.object(recovery, "docker_snapshot", lambda force=False: {}):
            seen = recovery.reconcile(self.store)
            self.assertEqual([s["set"] for s in seen["sets"]["adopted"]], [stray["set"]])
            self.assertEqual(len(self.sets()), 1)
            recovery.reconcile(self.store, apply=True)
            self.assertEqual({s["set_id"]: s["origin"] for s in self.sets()}, {first["set_id"]: "manual", stray["set"]: "found"})
            backup.remove(self.repo(), self.project["ref"], first["set_id"])
            seen = recovery.reconcile(self.store, apply=True)
        self.assertEqual([s["set"] for s in seen["sets"]["missing"]], [first["set_id"]])
        self.assertTrue([s for s in self.sets() if s["set_id"] == first["set_id"]][0]["verify_failed"])

    def test_the_rows_of_a_catalog_go_out_and_come_back_the_same(self):
        self.backed_up()
        schedule.save_policy(self.store, self.project, self.owner, {"enabled": True})
        out = self.root.parent / "rows.jsonl"
        recovery.export_rows(self.store.db, out)
        target = Store(self.root.parent / "second")
        self.addCleanup(target.db.dispose)
        recovery.import_rows(target.db, out)
        again = self.root.parent / "rows2.jsonl"
        recovery.export_rows(target.db, again)
        self.assertEqual(out.read_bytes(), again.read_bytes())
        with self.assertRaises(recovery.RecoveryIssue):
            recovery.import_rows(target.db, out)

    def test_the_operator_command_lists_and_checks_without_a_console(self):
        done = self.backed_up()
        fresh, kit = self.lost()
        said = []
        with patch.object(recovery, "say", lambda *words: said.append(" ".join(str(w) for w in words))):
            recovery.main(fresh, ["sets", "--kit", str(kit)])
            recovery.main(self.root, ["keys"])
            recovery.main(self.root, ["verify", self.project["ref"], done["set_id"]])
            recovery.main(self.root, ["status"])
        text = "\n".join(said)
        self.assertIn(done["set_id"], text)
        self.assertIn("Copies of the catalog: 1", text)
        self.assertIn("Ended: succeeded", text)
        self.assertNotIn("AGE-SECRET-KEY", text)
        with self.assertRaises(SystemExit) as stopped:
            recovery.main(fresh, ["sets"])
        self.assertIn("trusts no signer", str(stopped.exception))


class PointInTime(Base):
    """Which stored log rebuilds the database at a moment, and when to refuse.
    The database itself is stood in for; the exit test uses a real one."""

    def setUp(self):
        super().setUp()
        from velte import pitr

        self.pitr = pitr
        self.ref = self.project["ref"]
        self.repo = repository.Folder("vault", self.root.parent / "vault", self.root)
        repository.identity(self.repo, create=True)
        self.signers = sealing.trusted(self.root)
        self.t0 = datetime(2026, 12, 18, 4, 0, 0, tzinfo=timezone.utc)
        self.work = self.root.parent / "work"
        self.work.mkdir()

    def name(self, n):
        return "00000001000000000000%04X" % n

    def when(self, seconds):
        return (self.t0 + timedelta(seconds=seconds)).isoformat(timespec="microseconds")

    def store_base(self, set_id="20261218T035950Z-aaaaaa", start=3, stop=3, stopped=0):
        record = {
            "format": 1, "kind": "physical", "set": set_id, "project": {"ref": self.ref, "name": "Trial"},
            "image": "postgres:test", "timeline": 1,
            "start": {"lsn": "0/3000028", "segment": self.name(start), "time": self.when(stopped - 2)},
            "stop": {"lsn": "0/3000120", "segment": self.name(stop), "time": self.when(stopped)},
            "artifacts": {},
        }
        self.repo.write(self.pitr.where(self.ref, "index", set_id + ".json"), self.pitr.signed(self.root, record))

    def store_log(self, n, covers=None, body=None):
        plain = self.work / self.name(n)
        plain.write_bytes(body or os.urandom(2000))
        record = self.pitr.stored(self.root, self.repo, self.pitr.where(self.ref, "wal", plain.name + ".gz.age"), plain, self.work)
        record |= {"name": plain.name, "shipped": backup.now()}
        if covers is not None:
            record["coversUntil"] = self.when(covers)
        self.repo.write(self.pitr.where(self.ref, "wal", plain.name + ".json"), self.pitr.signed(self.root, record))

    def chain(self):
        self.store_base()
        for n, covers in ((3, 1), (4, 10), (5, 20)):
            self.store_log(n, covers)

    def refusal(self, seconds):
        with self.assertRaises(BackupIssue) as caught:
            self.pitr.plan(self.repo, self.signers, self.ref, self.t0 + timedelta(seconds=seconds))
        return caught.exception

    def test_the_next_log_file_carries_into_the_next_log(self):
        self.assertEqual(self.pitr.following("000000010000000000000003"), "000000010000000000000004")
        self.assertEqual(self.pitr.following("0000000100000000000000FF"), "000000010000000100000000")
        self.assertEqual(self.pitr.following("00000002000000AB000000FF"), "00000002000000AC00000000")

    def test_a_moment_wants_the_base_and_the_log_up_to_the_file_that_covers_it(self):
        self.chain()
        found = self.pitr.plan(self.repo, self.signers, self.ref, self.t0 + timedelta(seconds=5))
        self.assertEqual(found["segments"], [self.name(3), self.name(4)])
        self.assertEqual(found["coveredUntil"], self.when(10))
        whole = self.pitr.window(self.repo, self.signers, self.ref)[0]
        self.assertEqual((whole["from"], whole["until"], whole["segments"], whole["missing"]), (self.when(0), self.when(20), 3, None))

    def test_a_moment_must_say_its_time_zone(self):
        with self.assertRaises(BackupIssue) as caught:
            self.pitr.moment("2026-12-18 04:00:05")
        self.assertEqual(caught.exception.code, "bad_time")
        self.assertEqual(self.pitr.moment("2026-12-18 06:00:05+02:00"), self.t0 + timedelta(seconds=5))

    def test_a_moment_outside_what_is_stored_is_refused(self):
        self.chain()
        self.assertEqual(self.refusal(-60).code, "before_window")
        late = self.refusal(60)
        self.assertEqual(late.code, "after_window")
        self.assertIn(self.when(20), str(late))

    def test_a_missing_log_file_is_refused_by_name(self):
        self.chain()
        for suffix in (".gz.age", ".json"):
            self.repo.remove(self.pitr.where(self.ref, "wal", self.name(4) + suffix))
        gap = self.refusal(15)
        self.assertEqual(gap.code, "wal_gap")
        self.assertIn(self.name(4), str(gap))
        self.assertIn("Nothing was rebuilt", str(gap))
        whole = self.pitr.window(self.repo, self.signers, self.ref)[0]
        self.assertEqual((whole["segments"], whole["missing"]), (1, self.name(4)))
        # A moment the unbroken part still covers can be rebuilt.
        self.assertEqual(self.pitr.plan(self.repo, self.signers, self.ref, self.t0 + timedelta(seconds=0.5))["segments"], [self.name(3)])

    def test_a_log_file_nobody_trusted_signed_counts_as_missing(self):
        self.chain()
        key = self.pitr.where(self.ref, "wal", self.name(4) + ".json")
        held = json.loads(self.repo.read(key))
        held["entry"]["coversUntil"] = self.when(999)
        self.repo.write(key, json.dumps(held).encode())
        self.assertEqual(self.refusal(15).code, "wal_gap")

    def test_a_base_backup_without_the_log_that_completes_it_is_not_used(self):
        self.store_base(start=3, stop=4)
        self.store_log(3, 1)
        gap = self.refusal(5)
        self.assertEqual(gap.code, "wal_gap")
        self.assertFalse(self.pitr.window(self.repo, self.signers, self.ref)[0]["usable"])

    def test_the_newest_base_backup_before_the_moment_is_the_one_used(self):
        self.chain()
        self.store_base("20261218T040015Z-bbbbbb", start=5, stop=5, stopped=15)
        self.assertEqual(self.pitr.plan(self.repo, self.signers, self.ref, self.t0 + timedelta(seconds=18))["base"]["set"],
                         "20261218T040015Z-bbbbbb")
        self.assertEqual(self.pitr.plan(self.repo, self.signers, self.ref, self.t0 + timedelta(seconds=5))["base"]["set"],
                         "20261218T035950Z-aaaaaa")

    def database(self, waiting, *, archived="", archived_at="", on=True):
        """Stands in for the project's database container: what it answers
        to the few fixed commands point-in-time recovery sends it."""
        removed = []
        command = "test ! -f %s/%%f && cp" % self.pitr.SPOOL

        def run(path, project, args, data=None, timeout=None, error=None):
            if "psql" in args:
                # As psql prints it: tab-separated, and empty at the end when nothing has failed.
                return ("\t".join(["on" if on else "off", command if on else "", "60", archived, archived_at, "0", ""]) + "\n").encode()
            if args[-1] == "-s":
                script = data.decode()
                if "wc -l" in script:
                    return ("%d\nset\n" % len(waiting)).encode()
                return ("\n".join(sorted(waiting)) + "\n").encode()
            if "rm" in args:
                removed.append(args[-1].rsplit("/", 1)[-1])
                waiting.pop(removed[-1], None)
                return b""
            raise AssertionError(args)

        def stream(path, project, args, target, **kw):
            Path(target).write_bytes(waiting[args[-1].rsplit("/", 1)[-1]])

        return run, stream, removed

    def test_waiting_log_is_stored_read_back_and_only_then_removed(self):
        waiting = {self.name(7): os.urandom(3000), self.name(8): os.urandom(3000), ".%s.part" % self.name(9): b"half"}
        run, stream, removed = self.database(waiting, archived=self.name(8), archived_at=self.when(30))
        sent = self.pitr.ship(self.store, self.project, self.repo, self.work / "ship", run=run, stream=stream)
        self.assertEqual(sent["shipped"], [self.name(7), self.name(8)])
        self.assertEqual(sent["coversUntil"], self.when(30))
        self.assertEqual(removed, [self.name(7), self.name(8)])
        held = self.pitr.log_files(self.repo, self.signers, self.ref)
        self.assertEqual(sorted(held), [self.name(7), self.name(8)])
        self.assertNotIn("coversUntil", held[self.name(7)])
        # What is stored is sealed: the log's own bytes are not in the repository.
        sealed = (self.repo.path / self.pitr.where(self.ref, "wal", self.name(7) + ".gz.age")).read_bytes()
        self.assertTrue(sealed.startswith(b"age-encryption.org/"))
        with self.store.db.connect() as con:
            row = con.execute(select(policies).where(policies.c.project_ref == self.ref)).mappings().one()
        self.assertEqual((row["pitr_covers"], row["pitr_problem"]), (self.when(30), None))

    def test_a_log_file_that_does_not_read_back_stays_in_the_database(self):
        waiting = {self.name(7): os.urandom(3000)}
        run, stream, removed = self.database(waiting)
        with patch.object(repository.Folder, "digest", return_value=("0" * 64, 1)):
            with self.assertRaises(BackupIssue) as caught:
                self.pitr.ship(self.store, self.project, self.repo, self.work / "ship", run=run, stream=stream)
        self.assertEqual(caught.exception.code, "stored_mismatch")
        self.assertEqual(removed, [])
        self.assertIn(self.name(7), waiting)

    def test_the_console_is_told_only_what_is_true_of_it(self):
        off = self.pitr.summary(self.store, self.ref, None)
        self.assertEqual(off, {"state": "off"})
        row = {"pitr": 1, "pitr_base": None, "pitr_covers": None, "pitr_shipped": None, "pitr_problem": None}
        self.assertEqual(self.pitr.summary(self.store, self.ref, row)["state"], "attention")
        row |= {"pitr_base": "20261218T035950Z-aaaaaa", "pitr_shipped": backup.now(), "pitr_covers": self.when(20)}
        with patch.object(self.pitr, "clock", self.clock):
            on = self.pitr.summary(self.store, self.ref, row)
            self.assertEqual((on["state"], on["covers"]), ("on", "database only"))
            self.clock.shift += 3600
            self.assertEqual(self.pitr.summary(self.store, self.ref, row)["state"], "behind")
        self.assertEqual(self.pitr.summary(self.store, self.ref, row | {"pitr_problem": "x"})["state"], "attention")

    def test_protection_says_point_in_time_recovery_covers_the_database_only(self):
        told = schedule.protection(self.store, self.project, worker_online=True)
        self.assertEqual((told["pointInTime"], told["objectives"]["pointInTime"]), ({"state": "off"}, "not configured"))
        self.pitr.remember(self.store, self.project, pitr=1, pitr_base="20261218T035950Z-aaaaaa", pitr_shipped=backup.now())
        told = schedule.protection(self.store, self.project, worker_online=True)
        self.assertEqual(told["objectives"]["pointInTime"], "on, database only")

    def test_switching_on_is_refused_a_base_backup_until_the_database_restarted(self):
        run, stream, removed = self.database({}, on=False)
        with self.assertRaises(BackupIssue) as caught:
            self.pitr.base_backup(self.store, self.project, self.repo, self.work / "base", run=run, stream=stream)
        self.assertEqual(caught.exception.code, "pitr_off")
