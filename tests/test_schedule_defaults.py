"""A project made in the console starts with a daily backup switched on.

Only projects someone creates get it. A restored copy or a branch is made by
the worker through the same catalogue call and starts with no schedule, and a
retried request never undoes a schedule someone has changed since.
"""

from unittest.mock import patch
from uuid import uuid4

from tests.test_recovery import Base
from velte import schedule, sealing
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

    def make(self, name, key=None):
        answer = self.client.post(
            "/api/projects", json={"name": name},
            headers={"X-CSRF-Token": self.token, "Idempotency-Key": key or uuid4().hex},
        )
        self.assertEqual(answer.status_code, 202, answer.get_data(as_text=True))
        return answer.json["ref"]

    def test_a_new_project_is_backed_up_every_day(self):
        ref = self.make("Shop")
        found = schedule.policy_of(self.store, ref)
        self.assertTrue(found["saved"])
        self.assertEqual(
            (found["enabled"], found["hour"], found["minute"], found["timezone"], found["keep_daily"], found["keep_weekly"]),
            (1, 2, 0, "UTC", 7, 4),
        )
        self.assertIsNone(found["repository"])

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
