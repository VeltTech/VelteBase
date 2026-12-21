"""Branches: a project made from production to try changes on.

The copy itself (export, load, checks) is the same machinery a backup and a
restore use and is tried on real projects by the lab's end-to-end script.
These tests cover the rules around it: names, who may make what, the link to
production, what the console lists, and what a structure-only copy leaves out.
"""

import json
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select

from tests.test_recovery import Base
from velte import branches, jobs, restore
from velte.backup import BackupIssue
from velte.store import grants, projects
from velte.store import jobs as job_rows
from velte.web import app_for


class Names(TestCase):
    def test_names_people_type_for_branches(self):
        for name in ("staging", "feat/login-2", "release.1", "QA_test"):
            self.assertEqual(branches.check_name(name, []), (name, None))
        self.assertEqual(branches.check_name("  staging ", [])[0], "staging")

    def test_production_names_and_odd_names_are_refused(self):
        for name in ("main", "Production", "prod", "master", "", "-x", "a b", "x" * 41, None, 7):
            got, why = branches.check_name(name, [])
            self.assertIsNone(got, name)
            self.assertTrue(why)

    def test_a_name_is_used_once_whatever_its_case(self):
        got, why = branches.check_name("Staging", ["staging"])
        self.assertIsNone(got)
        self.assertIn("already a branch", why)

    def test_the_branch_project_is_named_after_production_and_fits(self):
        self.assertEqual(branches.project_name("shop", "staging"), "shop (staging)")
        self.assertEqual(len(branches.project_name("x" * 70, "staging")), 70)
        self.assertTrue(branches.project_name("x" * 70, "staging").endswith("(staging)"))


class StructureOnly(TestCase):
    EXPORT = [
        {"kind": "TABLE", "schema": "public", "name": "orders"},
        {"kind": "TABLE DATA", "schema": "public", "name": "orders"},
        {"kind": "SEQUENCE SET", "schema": "public", "name": "orders_id_seq"},
        {"kind": "FUNCTION", "schema": "public", "name": "total()"},
        {"kind": "POLICY", "schema": "public", "name": "orders mine"},
        {"kind": "ACL", "schema": "public", "name": "TABLE orders"},
        {"kind": "TABLE DATA", "schema": "auth", "name": "users"},
        {"kind": "TABLE DATA", "schema": "auth", "name": "identities"},
        {"kind": "TABLE DATA", "schema": "storage", "name": "buckets"},
    ]

    def names(self, **kw):
        return [(e["kind"], e["schema"], e["name"]) for e in restore.chosen(self.EXPORT, ["public"], set(), **kw)]

    def test_structure_only_takes_no_row_no_account_and_keeps_the_buckets(self):
        taken = self.names(structure_only=True)
        self.assertIn(("TABLE", "public", "orders"), taken)
        self.assertIn(("FUNCTION", "public", "total()"), taken)
        self.assertIn(("POLICY", "public", "orders mine"), taken)
        self.assertIn(("ACL", "public", "TABLE orders"), taken)
        self.assertIn(("TABLE DATA", "storage", "buckets"), taken)
        for gone in (("TABLE DATA", "public", "orders"), ("SEQUENCE SET", "public", "orders_id_seq"),
                     ("TABLE DATA", "auth", "users"), ("TABLE DATA", "auth", "identities")):
            self.assertNotIn(gone, taken)

    def test_a_whole_copy_takes_everything_a_restore_does(self):
        self.assertEqual(self.names(), self.names(structure_only=False))
        self.assertIn(("TABLE DATA", "auth", "users"), self.names())

    def test_what_a_structure_only_branch_is_checked_against(self):
        expected = {
            "tables": {"public.orders": {"rows": 12, "hash": "abc"}},
            "sequences": {"public.orders_id_seq": [12, True]},
            "users": {"count": 3, "hash": "def"}, "identities": 3,
            "objects": [{"bucket": "b", "name": "n"}], "parts": {"x": "files-0001.tar"},
            "buckets": [["b", "b", False, None, None]],
        }
        shaped = branches.without_data(expected)
        self.assertEqual(shaped["tables"], {"public.orders": {"rows": 0, "hash": branches.EMPTY}})
        self.assertEqual(shaped["users"], {"count": 0, "hash": branches.EMPTY})
        self.assertEqual((shaped["identities"], shaped["objects"], shaped["sequences"]), (0, [], {}))
        self.assertEqual(shaped["buckets"], expected["buckets"])
        self.assertEqual(expected["tables"]["public.orders"]["rows"], 12, "the original is left as it was")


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

    def send(self, client, method, path, body=None, ref=None):
        headers = {"X-CSRF-Token": client.token, "Idempotency-Key": uuid4().hex}
        return client.open(
            "/api/projects/%s%s" % (ref or self.project["ref"], path), method=method, json=body or {}, headers=headers
        )

    def branch_project(self, name, copy="schema"):
        """A branch as the worker leaves it: made, linked and ready."""
        made = self.store.create(self.owner, branches.project_name(self.project["name"], name), uuid4().hex,
                                 parent=self.project, branch=name, copy=copy)
        self.store.transition(made["id"], "provisioning", "Starting project containers")
        self.store.transition(made["id"], "ready", "All project service checks passed")
        return made

    def test_who_may_ask_for_a_branch(self):
        viewer, dev, owner = self.login("view"), self.login("dev"), self.login("owner")
        self.assertEqual(self.send(viewer, "POST", "/branches", {"name": "a"}).status_code, 403)
        self.assertEqual(self.send(dev, "POST", "/branches", {"name": "a", "copy": "data"}).status_code, 403)
        self.assertEqual(self.send(dev, "POST", "/branches", {"name": "staging"}).status_code, 202)
        # One branch is made at a time for a production project.
        answer = self.send(owner, "POST", "/branches", {"name": "qa", "copy": "data"})
        self.assertEqual(answer.status_code, 409, answer.get_data(as_text=True))
        with self.store.db.connect() as con:
            made = con.execute(select(job_rows).where(job_rows.c.operation == "branch")).mappings().all()
        self.assertEqual(len(made), 1)
        self.assertEqual(json.loads(made[0]["params"]), {"name": "staging", "copy": "schema"})
        self.assertEqual(made[0]["project_ref"], self.project["ref"])

    def test_names_are_checked_against_branches_made_and_being_made(self):
        owner = self.login("owner")
        self.branch_project("staging")
        for name in ("main", "Staging", "bad name"):
            self.assertEqual(self.send(owner, "POST", "/branches", {"name": name}).status_code, 400, name)
        self.assertEqual(self.send(owner, "POST", "/branches", {"name": "qa"}).status_code, 202)
        answer = self.send(owner, "POST", "/branches", {"name": "QA"})
        self.assertEqual(answer.status_code, 400)
        self.assertEqual(self.send(owner, "POST", "/branches", {"name": "x", "copy": "all"}).status_code, 400)

    def test_production_must_be_running(self):
        self.store.transition(self.project["id"], "paused", "Paused")
        answer = self.send(self.login("owner"), "POST", "/branches", {"name": "staging"})
        self.assertEqual(answer.status_code, 409)

    def test_production_and_its_branches_are_listed_from_either(self):
        made = self.branch_project("staging")
        other = self.make_project("Unrelated")
        owner = self.login("owner")
        for ref in (self.project["ref"], made["ref"]):
            listed = self.send(owner, "GET", "/branches", ref=ref).json
            self.assertEqual(listed["production"]["ref"], self.project["ref"])
            self.assertEqual(listed["production"]["name"], "main")
            self.assertEqual([b["name"] for b in listed["branches"]], ["staging"])
            self.assertEqual(listed["branches"][0]["ref"], made["ref"])
            self.assertEqual(listed["current"], ref)
            self.assertNotIn(other["ref"], json.dumps(listed))
        listed = self.send(owner, "GET", "").json
        self.assertEqual((listed["parent"], listed["branch"]), (None, None))
        listed = self.send(owner, "GET", "", ref=made["ref"]).json
        self.assertEqual((listed["parent"], listed["branch"]), (self.project["ref"], "staging"))

    def test_members_given_production_are_given_its_branches(self):
        made = self.branch_project("staging")
        with self.store.db.connect() as con:
            given = set(con.execute(select(grants.c.member).where(grants.c.project == made["id"])).scalars())
        # And whoever made the branch, like any project they make.
        self.assertEqual(given, {self.member("dev")["id"], self.member("view")["id"], made["creator"]})
        dev = self.login("dev")
        self.assertEqual(self.send(dev, "GET", "", ref=made["ref"]).status_code, 200)
        self.assertEqual(self.send(self.login("foreign"), "GET", "/branches", ref=made["ref"]).status_code, 404)

    def test_production_is_not_deleted_while_it_has_branches(self):
        self.branch_project("staging")
        owner = self.login("owner")
        answer = self.send(owner, "POST", "/delete", {"name": self.project["name"]})
        self.assertEqual(answer.status_code, 409)
        self.assertIn("staging", answer.json.get("error", "") or answer.get_data(as_text=True))
        with self.store.db.connect() as con:
            state = con.scalar(select(projects.c.state).where(projects.c.id == self.project["id"]))
        self.assertEqual(state, "ready")

    def test_a_branch_job_runs_and_its_report_is_listed_but_not_among_backups(self):
        owner = self.login("owner")
        asked = self.send(owner, "POST", "/branches", {"name": "staging"}).json["job"]

        def make(store, member, parent, name, copy, work, key, reporter, *, drive=None):
            for step, _ in branches.STEPS:
                reporter.step(step)
            target = self.branch_project(name)
            return {"branch": name, "copy": copy, "ok": True, "checks": [], "differences": [],
                    "target": {"ref": target["ref"], "name": target["name"]}}

        with patch.object(branches, "make", make):
            self.assertTrue(jobs.run_one(self.store, "w1"))
        listed = self.send(owner, "GET", "/branches").json
        self.assertEqual(listed["jobs"][0]["id"], asked["id"])
        self.assertEqual(listed["jobs"][0]["state"], "succeeded")
        self.assertEqual(listed["jobs"][0]["report"]["branch"], "staging")
        self.assertEqual([b["name"] for b in listed["branches"]], ["staging"])
        followed = self.send(owner, "GET", "/jobs/%d" % asked["id"]).json["job"]
        self.assertEqual([s["key"] for s in followed["steps"]], [k for k, _ in branches.STEPS])
        backups = self.send(owner, "GET", "/backups").json
        self.assertNotIn(asked["id"], [j["id"] for j in backups["jobs"]])

    def test_a_data_branch_is_not_made_for_someone_no_longer_an_owner(self):
        self.assertEqual(self.send(self.login("owner"), "POST", "/branches", {"name": "s", "copy": "data"}).status_code,
                         202)
        self.store.db.dispose()
        from velte.store import users
        with self.store.db.begin() as con:
            con.execute(users.update().where(users.c.id == self.owner["id"]).values(role="developer"))
        with patch.object(branches, "make", side_effect=AssertionError("must not run")):
            jobs.run_one(self.store, "w1")
        with self.store.db.connect() as con:
            row = con.execute(select(job_rows).where(job_rows.c.operation == "branch")).mappings().one()
        self.assertEqual((row["state"], row["error_code"]), ("failed", "denied"))

    def test_a_branch_never_needs_the_recovery_key(self):
        """A branch's copy is never sealed: gathering it asks for no key and
        no repository."""
        seen = {}

        def gather(store, project, repo, work, reporter, **kw):
            seen.update(repo=repo, files=kw.get("files"))
            raise BackupIssue("stop", "enough")

        with patch.object(branches.backup, "gather", gather), self.assertRaises(BackupIssue):
            branches.make(self.store, self.owner, self.project, "s", "schema", self.root / "w", "k")
        self.assertEqual(seen, {"repo": None, "files": False})
