"""Owners manage the workspace's members from the console. No Docker engine
or existing project is touched."""

import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from velte.store import Store, grants, projects, users
from velte.web import app_for


class Members(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name))
        self.addCleanup(self.store.db.dispose)
        self.secret = uuid4().hex
        self.store.add_user("owner@example.test", self.secret, "Test", "owner")
        self.store.add_user("dev@example.test", self.secret, "Test", "developer")
        self.store.add_user("other@example.test", self.secret, "Elsewhere", "owner")
        self.app = app_for(self.store)

    def member(self, email):
        with self.store.db.connect() as con:
            return con.execute(select(users).where(users.c.email == email)).mappings().first()

    def signed_in(self, email="owner@example.test", password=None):
        client = self.app.test_client()
        answer = client.post("/api/login", json={"email": email, "password": password or self.secret})
        self.assertEqual(answer.status_code, 200, answer.json)
        return client, {"X-CSRF-Token": client.get("/api/session").json["csrf"]}

    def post(self, client, headers, path, **body):
        return client.post("/api/members" + path, json=body, headers=headers)

    def project(self, creator, name, **branch):
        made = self.store.create(self.member(creator), name, uuid4().hex, **branch)
        return made

    def test_an_owner_adds_a_member_who_can_then_sign_in(self):
        client, headers = self.signed_in()
        new_password = uuid4().hex
        added = self.post(client, headers, "", email=" New@Example.test ", role="viewer",
                          newPassword=new_password, password=self.secret)
        self.assertEqual(added.status_code, 201, added.json)
        listed = {m["email"]: m for m in added.json["members"]}
        self.assertEqual(listed["new@example.test"]["role"], "viewer")
        self.assertTrue(listed["owner@example.test"]["you"])
        # Only this workspace's members are listed.
        self.assertNotIn("other@example.test", listed)
        self.signed_in("new@example.test", new_password)

    def test_changes_need_the_owners_own_password(self):
        client, headers = self.signed_in()
        for path, body in (("", dict(email="x@example.test", role="viewer", newPassword=uuid4().hex)),
                           ("/%d/role" % self.member("dev@example.test")["id"], dict(role="owner")),
                           ("/%d/remove" % self.member("dev@example.test")["id"], {})):
            wrong = self.post(client, headers, path, password="not the password", **body)
            self.assertEqual(wrong.status_code, 403, path)
        self.assertIsNone(self.member("x@example.test"))
        self.assertEqual(self.member("dev@example.test")["role"], "developer")

    def test_only_owners_manage_members(self):
        client, headers = self.signed_in("dev@example.test")
        self.assertEqual(client.get("/api/members").status_code, 403)
        made = self.post(client, headers, "", email="x@example.test", role="owner",
                         newPassword=uuid4().hex, password=self.secret)
        self.assertEqual(made.status_code, 403)
        self.assertIsNone(self.member("x@example.test"))

    def test_an_owner_cannot_change_their_own_account_or_another_workspace(self):
        client, headers = self.signed_in()
        me = self.member("owner@example.test")["id"]
        other = self.member("other@example.test")["id"]
        for target, code in ((me, 409), (other, 404)):
            for path, body in (("/role", dict(role="viewer")), ("/remove", {}), ("/password", dict(newPassword=uuid4().hex))):
                answer = self.post(client, headers, "/%d%s" % (target, path), password=self.secret, **body)
                self.assertEqual(answer.status_code, code, (target, path, answer.json))
        self.assertEqual(self.member("owner@example.test")["role"], "owner")
        self.assertIsNotNone(self.member("other@example.test"))

    def test_bad_input_and_taken_addresses_are_refused(self):
        client, headers = self.signed_in()
        for body in (dict(email="no-at-sign", role="viewer", newPassword=uuid4().hex),
                     dict(email="a@example.test", role="admin", newPassword=uuid4().hex),
                     dict(email="a@example.test", role="viewer", newPassword="short")):
            self.assertEqual(self.post(client, headers, "", password=self.secret, **body).status_code, 400, body)
        taken = self.post(client, headers, "", email="other@example.test", role="viewer",
                          newPassword=uuid4().hex, password=self.secret)
        self.assertEqual(taken.status_code, 409)

    def test_a_role_change_applies_at_once(self):
        client, headers = self.signed_in()
        dev, dev_headers = self.signed_in("dev@example.test")
        self.assertEqual(dev.get("/api/members").status_code, 403)
        changed = self.post(client, headers, "/%d/role" % self.member("dev@example.test")["id"],
                            role="owner", password=self.secret)
        self.assertEqual(changed.status_code, 200, changed.json)
        self.assertEqual(dev.get("/api/members").status_code, 200)

    def test_a_reset_password_signs_the_member_out(self):
        client, headers = self.signed_in()
        dev, _ = self.signed_in("dev@example.test")
        new_password = uuid4().hex
        reset = self.post(client, headers, "/%d/password" % self.member("dev@example.test")["id"],
                          newPassword=new_password, password=self.secret)
        self.assertEqual(reset.status_code, 200, reset.json)
        self.assertEqual(dev.get("/api/session").status_code, 401)
        self.signed_in("dev@example.test", new_password)

    def test_access_covers_production_and_its_branches(self):
        client, headers = self.signed_in()
        shop = self.project("owner@example.test", "Shop")
        staging = self.project("owner@example.test", "Shop staging", parent=shop, branch="staging", copy="schema")
        dev_id = self.member("dev@example.test")["id"]
        given = self.post(client, headers, "/%d/access" % dev_id, ref=shop["ref"], allowed=True)
        self.assertEqual(given.status_code, 200, given.json)
        dev = {m["email"]: m for m in given.json["members"]}["dev@example.test"]
        self.assertEqual(dev["projects"], [shop["ref"]])
        self.assertEqual([p["ref"] for p in given.json["projects"]], [shop["ref"]])
        dev_client, _ = self.signed_in("dev@example.test")
        seen = {p["ref"] for p in dev_client.get("/api/projects").json}
        self.assertEqual(seen, {shop["ref"], staging["ref"]})
        # A branch is not granted alone while its production is there.
        self.assertEqual(self.post(client, headers, "/%d/access" % dev_id, ref=staging["ref"], allowed=False).status_code, 409)
        taken = self.post(client, headers, "/%d/access" % dev_id, ref=shop["ref"], allowed=False)
        self.assertEqual(taken.status_code, 200)
        self.assertEqual(dev_client.get("/api/projects").json, [])

    def test_removing_a_member_keeps_their_projects(self):
        client, headers = self.signed_in()
        made = self.project("dev@example.test", "Dev's project")
        dev = self.member("dev@example.test")
        dev_client, _ = self.signed_in("dev@example.test")
        gone = self.post(client, headers, "/%d/remove" % dev["id"], password=self.secret)
        self.assertEqual(gone.status_code, 200, gone.json)
        self.assertIsNone(self.member("dev@example.test"))
        self.assertEqual(dev_client.get("/api/session").status_code, 401)
        with self.store.db.connect() as con:
            kept = con.execute(select(projects).where(projects.c.ref == made["ref"])).mappings().one()
            self.assertEqual(kept["creator"], self.member("owner@example.test")["id"])
            self.assertEqual(con.execute(select(grants).where(grants.c.member == dev["id"])).all(), [])

    def test_turning_off_a_members_authenticator_step(self):
        client, headers = self.signed_in()
        dev = self.member("dev@example.test")
        path = "/%d/second-off" % dev["id"]
        self.assertEqual(self.post(client, headers, path, password=self.secret).status_code, 409)
        with self.store.db.begin() as con:
            con.execute(users.update().where(users.c.id == dev["id"]).values(second="A" * 32, second_on=1))
        self.assertEqual(self.post(client, headers, path, password=self.secret).status_code, 200)
        self.assertEqual(self.member("dev@example.test")["second_on"], 0)


if __name__ == "__main__":
    unittest.main()
