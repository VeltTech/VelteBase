"""What a developer can and cannot reach: the fixes for the security audit's
developer-role findings (f-01, f-03, f-04, f-12, f-13). No Docker engine or
project is used."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import yaml
from sqlalchemy import select

from velte import agent, apikeys, runtime, sealing, signin
from velte.store import Store, catalog_changes, grants, projects, users
from velte.web import app_for


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root)
        self.addCleanup(self.store.db.dispose)
        self.secret = uuid4().hex
        self.store.add_user("owner@example.test", self.secret, "Test", "owner")
        self.store.add_user("dev@example.test", self.secret, "Test", "developer")

    def member(self, email):
        with self.store.db.connect() as con:
            return con.execute(select(users).where(users.c.email == email)).mappings().one()

    def signed_in(self, email):
        client = app_for(self.store).test_client()
        answer = client.post("/api/login", json={"email": email, "password": self.secret})
        self.assertEqual(answer.status_code, 200, answer.json)
        return client, {"X-CSRF-Token": client.get("/api/session").json["csrf"]}


class SecretKeysInLogs(Base):
    """f-01: secret API keys kept beside .env are hidden from shown logs."""

    def test_added_and_rolled_secret_keys_are_hidden(self):
        project = self.store.create(self.member("owner@example.test"), "Shop", uuid4().hex)
        path = runtime.directory(self.root, project)
        path.mkdir(parents=True)
        (path / ".env").write_text("SERVICE_ROLE_KEY=" + "s" * 40 + "\n", encoding="utf8")
        extra = runtime.opaque_key("velte_secret_")
        public = runtime.opaque_key("velte_publishable_")
        apikeys.save(path, [
            {"id": "a1", "kind": "secret", "name": "extra", "key": extra, "created": 0, "ends": None},
            {"id": "a2", "kind": "publishable", "name": "web", "key": public, "created": 0, "ends": None},
        ])
        shown = agent.Project(self.store, project)
        self.assertIn(extra, shown.secrets())
        line = 'GET /realtime/v1/websocket?apikey=%s&vsn=1.0.0 HTTP/1.1 key=%s' % (extra, "s" * 40)
        hidden = shown.hide(line)
        self.assertNotIn(extra, hidden)
        self.assertNotIn("s" * 40, hidden)
        # A secret key no longer in the list, logged earlier, is hidden too.
        gone = runtime.opaque_key("velte_secret_")
        self.assertNotIn(gone, shown.hide("apikey=" + gone))
        self.assertNotIn("sb_secret_abcdefgh123", shown.hide("apikey=sb_secret_abcdefgh123"))
        # The publishable key is not a secret.
        self.assertIn(public, shown.hide("apikey=" + public))

    def test_an_unreadable_key_list_still_hides_by_form(self):
        project = self.store.create(self.member("owner@example.test"), "Shop", uuid4().hex)
        path = runtime.directory(self.root, project)
        path.mkdir(parents=True)
        (path / apikeys.FILE).write_text("{not json", encoding="utf8")
        key = runtime.opaque_key("velte_secret_")
        self.assertNotIn(key, agent.Project(self.store, project).hide("apikey=" + key))


class AccessComesFromGrants(Base):
    """f-03: removing a member's access removes it from projects they made."""

    def test_a_developers_own_project_goes_when_access_is_removed(self):
        dev = self.member("dev@example.test")
        made = self.store.create(dev, "Mine", uuid4().hex)
        with self.store.db.connect() as con:
            self.assertIsNotNone(self.store.access(con, dev, made["ref"]))
        client, headers = self.signed_in("owner@example.test")
        listing = client.get("/api/members").json
        mine = [m for m in listing["members"] if m["email"] == "dev@example.test"][0] if isinstance(listing, dict) else None
        if mine is not None:
            self.assertIn(made["ref"], json.dumps(mine))
        taken = client.post(
            "/api/members/%d/access" % dev["id"], json={"ref": made["ref"], "allowed": False}, headers=headers
        )
        self.assertEqual(taken.status_code, 200, taken.json)
        with self.store.db.connect() as con:
            self.assertIsNone(self.store.access(con, dev, made["ref"]))

    def test_creators_keep_what_they_had_when_the_catalog_is_upgraded(self):
        dev = self.member("dev@example.test")
        made = self.store.create(dev, "Old", uuid4().hex)
        with self.store.db.begin() as con:
            # As a catalog from before this change: no grant, no marker.
            con.execute(grants.delete())
            con.execute(catalog_changes.delete())
        self.store.db.dispose()
        again = Store(self.root)
        self.addCleanup(again.db.dispose)
        with again.db.connect() as con:
            self.assertIsNotNone(again.access(con, dev, made["ref"]))
        # Once only: an owner's later removal stands after the next start.
        with again.db.begin() as con:
            con.execute(grants.delete())
        third = Store(self.root)
        self.addCleanup(third.db.dispose)
        with third.db.connect() as con:
            self.assertIsNone(third.access(con, dev, made["ref"]))

    def test_a_catalog_copy_from_before_this_change_is_brought_up_to_date(self):
        from velte import recovery

        dev = self.member("dev@example.test")
        made = self.store.create(dev, "Old", uuid4().hex)
        with self.store.db.begin() as con:
            con.execute(grants.delete())
            con.execute(catalog_changes.delete())
        rows = self.root.parent / (self.root.name + "-rows.jsonl")
        self.addCleanup(rows.unlink, missing_ok=True)
        recovery.export_rows(self.store.db, rows)
        target = Path(tempfile.mkdtemp())
        # Runs last, once the catalog below is closed.
        self.addCleanup(shutil.rmtree, target, ignore_errors=True)
        fresh = Store(target)
        recovery.import_rows(fresh.db, rows)
        fresh.db.dispose()
        opened = Store(target)
        self.addCleanup(opened.db.dispose)
        with opened.db.connect() as con:
            self.assertIsNotNone(opened.access(con, dev, made["ref"]))

    def test_a_branch_does_not_lead_back_to_production_after_access_ends(self):
        owner, dev = self.member("owner@example.test"), self.member("dev@example.test")
        shop = self.store.create(owner, "Shop", uuid4().hex)
        with self.store.db.begin() as con:
            con.execute(grants.insert().values(project=shop["id"], member=dev["id"]))
            con.execute(projects.update().where(projects.c.id == shop["id"]).values(state="ready"))
        branch = self.store.create(dev, "Shop", uuid4().hex, parent=shop, branch="try", copy="schema")
        client, headers = self.signed_in("owner@example.test")
        self.assertEqual(
            client.post("/api/members/%d/access" % dev["id"], json={"ref": shop["ref"], "allowed": False},
                        headers=headers).status_code,
            200,
        )
        dev_client, dev_headers = self.signed_in("dev@example.test")
        # The branch was production's family: it went with production.
        self.assertEqual(dev_client.get("/api/projects/%s/branches" % branch["ref"]).status_code, 404)
        # Even if they still had the branch, production is not reachable from it.
        with self.store.db.begin() as con:
            con.execute(grants.insert().values(project=branch["id"], member=dev["id"]))
        seen = dev_client.get("/api/projects/%s/branches" % branch["ref"])
        self.assertEqual(seen.status_code, 200)
        self.assertNotEqual(seen.json["production"]["ref"], shop["ref"])
        made = dev_client.post(
            "/api/projects/%s/branches" % branch["ref"], json={"name": "again"},
            headers=dev_headers | {"Idempotency-Key": uuid4().hex},
        )
        self.assertEqual(made.status_code, 400)


class RecoveryKeys(Base):
    """f-04: recovery keys belong to the installation."""

    def test_a_kit_made_in_the_console_carries_no_key_kept_here(self):
        sealing.setup(self.root, keep_identity=True)
        kept = sealing.identities_here(self.root)
        self.assertTrue(kept)
        drafted = sealing.draft(self.root)
        carried = sealing.kit_identities(drafted["kit"])
        self.assertEqual(carried, [drafted["identity"]])
        self.assertFalse(set(kept) & set(carried))

    def test_with_two_workspaces_only_this_computer_changes_them(self):
        client, headers = self.signed_in("owner@example.test")
        self.assertNotEqual(
            client.post("/api/recovery/keys/draft", json={}, headers=headers).status_code, 403
        )
        self.store.add_user("other@example.test", self.secret, "Elsewhere", "owner")
        for email in ("owner@example.test", "other@example.test"):
            client, headers = self.signed_in(email)
            for path in ("/draft", "/confirm"):
                answer = client.post("/api/recovery/keys" + path, json={}, headers=headers)
                self.assertEqual(answer.status_code, 403, (email, path))
                self.assertIn("rotate-keys", answer.json["error"])


class SignInDelivery(Base):
    """f-12: where sign-in links go is the owner's to decide."""

    def setUp(self):
        super().setUp()
        self.project = self.store.create(self.member("owner@example.test"), "Shop", uuid4().hex)
        self.path = runtime.directory(self.root, self.project)
        self.path.mkdir(parents=True)
        (self.path / "compose.yml").write_text(
            yaml.safe_dump({"services": {"auth": {"image": "auth"}, "db": {"image": "db"}}}), encoding="utf8"
        )
        (self.path / ".env").write_text(
            "\n".join([
                "ANON_KEY=a", "SERVICE_ROLE_KEY=s", "JWT_SECRET=secret", "POSTGRES_PASSWORD=p",
                "DASHBOARD_USERNAME=velte", "DASHBOARD_PASSWORD=p",
                "API_EXTERNAL_URL=http://127.0.0.1:24000/auth/v1", "SITE_URL=http://127.0.0.1:24000",
                "ADDITIONAL_REDIRECT_URLS=", "ENABLE_EMAIL_AUTOCONFIRM=true", "DISABLE_SIGNUP=false",
                "SMTP_HOST=supabase-mail", "SMTP_PORT=2500", "SMTP_USER=fake_mail_user",
                "SMTP_PASS=fake_mail_password", "SMTP_ADMIN_EMAIL=admin@example.com", "SMTP_SENDER_NAME=fake_sender",
            ]) + "\n",
            encoding="utf8",
        )
        self.enterContext(patch.object(signin, "restart", lambda path, project: None))
        self.enterContext(patch.object(signin, "callable_hooks", lambda *a: None))

    def change(self, owner, **wanted):
        return signin.apply(self.root, self.project, wanted, owner=owner)

    def test_a_developer_cannot_send_sign_in_mail_elsewhere(self):
        for wanted in (
            {"redirectUrls": ["https://evil.example.test/**"]},
            {"siteUrl": "https://evil.example.test"},
            {"mail": True, "mailHost": "smtp.evil.example.test", "mailFrom": "a@evil.example.test"},
            {"hooks": {"sendEmail": {"enabled": True, "uri": "https://evil.example.test/hook",
                                     "secret": "v1,whsec_" + "A" * 32}}},
        ):
            with self.subTest(wanted=list(wanted)), self.assertRaises(signin.SigninIssue) as caught:
                self.change(False, **wanted)
            self.assertIn("workspace owner", str(caught.exception))

    def test_a_developer_can_change_the_rest_even_when_the_form_sends_everything(self):
        now = signin.read(self.root, self.project)["values"]
        answer, labels = self.change(
            False, siteUrl=now["siteUrl"], redirectUrls=now["redirectUrls"], mail=now["mail"], passwordLength=10
        )
        self.assertTrue(labels)
        self.assertEqual(answer["values"]["passwordLength"], 10)

    def test_an_owner_still_can(self):
        _, labels = self.change(True, redirectUrls=["https://app.example.test/**"])
        self.assertTrue(labels)

    def test_the_route_passes_the_role(self):
        with self.store.db.begin() as con:
            con.execute(projects.update().where(projects.c.id == self.project["id"]).values(state="ready"))
            con.execute(grants.insert().values(project=self.project["id"], member=self.member("dev@example.test")["id"]))
        client, headers = self.signed_in("dev@example.test")
        answer = client.post(
            "/api/projects/%s/authentication" % self.project["ref"],
            json={"values": {"siteUrl": "https://evil.example.test"}}, headers=headers,
        )
        self.assertEqual(answer.status_code, 400)
        self.assertIn("workspace owner", answer.json["error"])


class JobKeys(Base):
    """f-13: nobody can take the key a restore or branch job reserves by."""

    def test_job_keys_are_refused_from_the_console(self):
        client, headers = self.signed_in("dev@example.test")
        for key in ("restore-1234", "branch-100001", "Restore-99999"):
            answer = client.post("/api/projects", json={"name": "Squat"}, headers=headers | {"Idempotency-Key": key})
            self.assertEqual(answer.status_code, 400, key)
        fine = client.post("/api/projects", json={"name": "Fine"}, headers=headers | {"Idempotency-Key": uuid4().hex})
        self.assertEqual(fine.status_code, 202)
