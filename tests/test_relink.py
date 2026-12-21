"""Updating the file links an imported database holds. The database work is
checked against a real Postgres by tools/relink_check.py; these check who may
ask, which cloud project is meant, and what is recorded. No Docker engine or
existing project is touched."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select

from velte import relink, runtime
from velte.migration import ImportIssue
from velte.store import Store, events, grants, users
from velte.web import app_for

SOURCE = "abcdefghijklmnopqrst"


class Links(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root)
        self.addCleanup(self.store.db.dispose)
        self.secret = uuid4().hex
        self.store.add_user("owner@example.test", self.secret, "Test", "owner")
        self.store.add_user("dev@example.test", self.secret, "Test", "developer")
        with self.store.db.connect() as con:
            owner = con.execute(select(users).where(users.c.role == "owner")).mappings().one()
            developer = con.scalar(select(users.c.id).where(users.c.role == "developer"))
        self.app = app_for(self.store)
        self.client, self.headers = self.login("owner@example.test")
        self.p = self.store.create(owner, "Shop Data", uuid4().hex)
        folder = runtime.directory(self.root, self.p)
        folder.mkdir(parents=True)
        (folder / "compose.yml").write_text("services: {db: {}, kong: {}}")
        (folder / ".env").write_text(runtime.project_env("", self.p))
        self.store.transition(self.p["id"], "ready", "All project service checks passed")
        with self.store.db.begin() as con:
            con.execute(grants.insert().values(project=self.p["id"], member=developer))
        self.path = "/api/projects/" + self.p["ref"] + "/import/links"

    def login(self, email):
        client = self.app.test_client()
        answer = client.post("/api/login", json={"email": email, "password": self.secret})
        self.assertEqual(answer.status_code, 200)
        return client, {"X-CSRF-Token": client.get("/api/session").json["csrf"]}

    def imported(self, source=SOURCE):
        with self.store.db.begin() as con:
            self.store.log(con, self.p["id"], f"Database imported from {source}. Verified 3 application rows.")

    def said(self):
        with self.store.db.connect() as con:
            return con.scalar(select(events.c.message).order_by(events.c.id.desc()).limit(1))

    def test_nothing_is_asked_of_the_database_before_an_import(self):
        with patch.object(relink, "report") as report:
            answer = self.client.get(self.path)
        self.assertEqual(answer.status_code, 409)
        report.assert_not_called()

    def test_the_last_imported_cloud_project_is_the_one_meant(self):
        self.imported("bbbbbbbbbbbbbbbbbbbb")
        self.imported()
        places = [{"schema": "public", "table": "products", "column": "image", "rows": 3, "signed": 0}]
        found = {"source": SOURCE, "from": relink.cloud(SOURCE), "to": relink.here(self.p), "places": places, "rows": 3}
        with patch.object(relink, "report", return_value=found) as report:
            answer = self.client.get(self.path)
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(report.call_args.args[2], SOURCE)
        self.assertEqual(answer.json["to"], runtime.url(self.p) + "/storage/v1/")
        self.assertEqual(answer.json["from"], "https://" + SOURCE + ".supabase.co/storage/v1/")

    def test_an_owner_updates_the_links_and_it_is_recorded(self):
        self.imported()
        changed = [
            {"schema": "public", "table": "products", "column": "image", "rows": 1000},
            {"schema": "auth", "table": "users", "column": "raw_user_meta_data", "rows": 24},
        ]
        self.assertEqual(self.client.post(self.path, json={}).status_code, 403)
        with patch.object(relink, "apply", return_value=changed) as apply:
            answer = self.client.post(self.path, json={}, headers=self.headers)
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.json["rows"], 1024)
        self.assertEqual(apply.call_args.args[2], SOURCE)
        self.assertEqual(
            self.said(),
            f"Pointed 1,024 file links in 2 columns at this project's storage, from {SOURCE}.",
        )

    def test_nothing_is_recorded_when_nothing_changed_or_it_was_refused(self):
        self.imported()
        before = self.said()
        with patch.object(relink, "apply", return_value=[]):
            self.assertEqual(self.client.post(self.path, json={}, headers=self.headers).json["rows"], 0)
        with patch.object(relink, "apply", side_effect=ImportIssue("Some links could not be changed. Nothing was written.")):
            refused = self.client.post(self.path, json={}, headers=self.headers)
        self.assertEqual(refused.status_code, 409)
        self.assertIn("Nothing was written", refused.get_data(as_text=True))
        self.assertEqual(self.said(), before)

    def test_only_owners_may_look_or_change(self):
        self.imported()
        developer, headers = self.login("dev@example.test")
        with patch.object(relink, "report") as report, patch.object(relink, "apply") as apply:
            self.assertEqual(developer.get(self.path).status_code, 403)
            self.assertEqual(developer.post(self.path, json={}, headers=headers).status_code, 403)
            self.assertEqual(self.app.test_client().get(self.path).status_code, 401)
        report.assert_not_called()
        apply.assert_not_called()

    def test_a_stopped_project_is_not_asked(self):
        self.imported()
        self.store.transition(self.p["id"], "paused", "Paused")
        with patch.object(relink, "report") as report:
            self.assertEqual(self.client.get(self.path).status_code, 409)
        report.assert_not_called()

    def test_the_cloud_reference_must_be_a_real_one(self):
        for bad in ("", "short", "ABCDEFGHIJKLMNOPQRST", "abcdefghijklmnopqrs.", None):
            with self.assertRaises(ImportIssue):
                relink.cloud(bad)


if __name__ == "__main__":
    unittest.main()
