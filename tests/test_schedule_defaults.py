"""A project made in the console starts with a daily backup switched on.

Only projects someone creates get it. A restored copy or a branch is made by
the worker through the same catalogue call and starts with no schedule, and a
retried request never undoes a schedule someone has changed since.
"""

from datetime import datetime
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select

from tests.test_recovery import Base
from velte import schedule, sealing
from velte.store import projects
from velte.web import app_for


class NewProjects(Base):
    def setUp(self):
        super().setUp()
        self.app = app_for(self.store)
        client = self.app.test_client()
        answer = client.post("/api/login", json=dict(email="owner@example.test", password=self.secret))
        self.assertEqual(answer.status_code, 200)
        self.client = client
        self.token = client.get("/api/session").json["csrf"]

    def make(self, name, key=None, timezone=None):
        sent = {"name": name}
        if timezone is not None:
            sent["timezone"] = timezone
        answer = self.client.post(
            "/api/projects", json=sent,
            headers={"X-CSRF-Token": self.token, "Idempotency-Key": key or uuid4().hex},
        )
        self.assertEqual(answer.status_code, 202, answer.get_data(as_text=True))
        return answer.json["ref"]

    def created(self, ref, zone="UTC"):
        with self.store.db.connect() as con:
            made = con.execute(select(projects.c.created).where(projects.c.ref == ref)).scalar_one()
        return datetime.fromisoformat(made).astimezone(ZoneInfo(zone))

    def test_a_new_project_is_backed_up_every_day_at_the_time_it_was_made(self):
        ref = self.make("Shop")
        found = schedule.policy_of(self.store, ref)
        self.assertTrue(found["saved"])
        made = self.created(ref)
        self.assertEqual(
            (found["enabled"], found["hour"], found["minute"], found["timezone"], found["keep_daily"], found["keep_weekly"]),
            (1, made.hour, made.minute, "UTC", 7, 4),
        )
        self.assertIsNone(found["repository"])

    def test_in_the_time_zone_of_the_person_who_made_it(self):
        ref = self.make("Shop", timezone="America/Toronto")
        found = schedule.policy_of(self.store, ref)
        made = self.created(ref, "America/Toronto")
        self.assertEqual((found["timezone"], found["hour"], found["minute"]), ("America/Toronto", made.hour, made.minute))

    def test_a_time_zone_that_is_not_one_is_ignored(self):
        for wrong in ("Not/AZone", "", 7, "x" * 65, "../../etc"):
            found = schedule.policy_of(self.store, self.make("Shop %s" % wrong, timezone=wrong))
            self.assertEqual((found["saved"], found["timezone"]), (True, "UTC"), wrong)

    def test_setting_up_the_key_gives_waiting_projects_their_schedule(self):
        with patch.object(sealing, "ready", return_value=False):
            first = self.make("Shop")
            second = self.make("Blog")
        copy = self.store.create(self.owner, "Shop (restored)", "restore-" + uuid4().hex)
        schedule.save_policy(self.store, {"ref": second, "org": self.owner["org"]}, self.owner, {"enabled": False, "hour": 23})
        self.assertFalse(schedule.policy_of(self.store, first)["saved"])
        given = schedule.start_waiting(self.store, self.owner, "Europe/Paris")
        found = schedule.policy_of(self.store, first)
        made = self.created(first, "Europe/Paris")
        self.assertEqual(
            (found["enabled"], found["timezone"], found["hour"], found["minute"]),
            (1, "Europe/Paris", made.hour, made.minute),
        )
        self.assertEqual((schedule.policy_of(self.store, second)["enabled"], schedule.policy_of(self.store, second)["hour"]), (0, 23))
        self.assertFalse(schedule.policy_of(self.store, copy["ref"])["saved"])
        self.assertGreaterEqual(given, 1)

    def test_it_follows_the_time_zone_of_the_workspace_schedules(self):
        schedule.save_policy(self.store, self.project, self.owner, {"enabled": True, "timezone": "America/Toronto"})
        found = schedule.policy_of(self.store, self.make("Shop"))
        self.assertEqual((found["enabled"], found["timezone"]), (1, "America/Toronto"))

    def test_the_overview_shows_the_next_backup_at_once(self):
        ref = self.make("Shop")
        answer = self.client.get("/api/projects/%s/backup-policy" % ref)
        self.assertEqual(answer.status_code, 200)
        self.assertTrue(answer.json["schedule"]["enabled"])
        self.assertTrue(answer.json["schedule"]["nextUtc"])

    def test_no_schedule_while_the_recovery_key_is_not_set_up(self):
        # Every run would fail and nag; the Overview asks for the key first.
        with patch.object(sealing, "ready", return_value=False):
            ref = self.make("Shop")
        self.assertFalse(schedule.policy_of(self.store, ref)["saved"])

    def test_a_retried_request_keeps_a_schedule_someone_changed(self):
        key = uuid4().hex
        ref = self.make("Shop", key)
        schedule.save_policy(self.store, {"ref": ref, "org": self.owner["org"]}, self.owner, {"enabled": False, "hour": 23})
        self.assertEqual(self.make("Shop", key), ref)
        found = schedule.policy_of(self.store, ref)
        self.assertEqual((found["enabled"], found["hour"]), (0, 23))

    def test_copies_and_branches_start_without_one(self):
        made = self.store.create(self.owner, "Shop (restored)", uuid4().hex)
        self.assertFalse(schedule.policy_of(self.store, made["ref"])["saved"])
