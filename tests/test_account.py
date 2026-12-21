"""The authenticator app sign-in step, showing a project's secrets and
deleting a project. No Docker engine or existing project is touched."""

import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select

from velte import runtime, second
from velte.store import Store, events, grants, projects, users
from velte.web import app_for


class Account(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root)
        self.addCleanup(self.store.db.dispose)
        self.secret = uuid4().hex
        self.store.add_user("owner@example.test", self.secret, "Test", "owner")
        self.store.add_user("dev@example.test", self.secret, "Test", "developer")
        self.app = app_for(self.store)

    def member(self, email="owner@example.test"):
        with self.store.db.connect() as con:
            return con.execute(select(users).where(users.c.email == email)).mappings().one()

    def login(self, email="owner@example.test", **more):
        client = self.app.test_client()
        answer = client.post(
            "/api/login", json={"email": email, "password": self.secret, **more}
        )
        return client, answer

    def signed_in(self, email="owner@example.test", **more):
        client, answer = self.login(email, **more)
        self.assertEqual(answer.status_code, 200, answer.json)
        return client, {"X-CSRF-Token": client.get("/api/session").json["csrf"]}

    def code(self, offset=0):
        return second.code_at(self.member()["second"], int(time.time() // 30) + offset)

    def turn_on(self, client, headers):
        start = client.post(
            "/api/second/start", json={"password": self.secret}, headers=headers
        )
        self.assertEqual(start.status_code, 200, start.json)
        # Remembered, so a test can try this very code again: asking for the
        # current code later gives a different one once thirty seconds pass.
        self.used = self.code()
        done = client.post(
            "/api/second/confirm", json={"code": self.used}, headers=headers
        )
        self.assertEqual(done.status_code, 200, done.json)
        return start.json, done.json["recovery"]

    def test_codes_follow_the_published_standard(self):
        # RFC 6238, appendix B, for the SHA-1 secret "12345678901234567890".
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        for moment, expected in ((59, "287082"), (1111111109, "081804"), (2000000000, "279037")):
            self.assertEqual(second.code_at(secret, moment // 30), expected)
        now = 1111111109
        step = now // 30
        self.assertEqual(second.matching_step(secret, "081804", now=now), step)
        self.assertEqual(second.matching_step(secret, " 081 804 ", now=now), step)
        self.assertEqual(second.matching_step(secret, "081804", now=now + 30), step)
        self.assertIsNone(second.matching_step(secret, "081804", now=now + 90))
        self.assertIsNone(second.matching_step(secret, "081804", after=step, now=now))
        self.assertIsNone(second.matching_step(secret, "81804", now=now))
        self.assertIsNone(second.matching_step(secret, "abcdef", now=now))

    def test_turning_the_step_on_asks_for_a_code_at_sign_in(self):
        client, headers = self.signed_in()
        self.assertFalse(client.get("/api/session").json["second"])
        refused = client.post("/api/second/start", json={"password": "wrong"}, headers=headers)
        self.assertEqual(refused.status_code, 403)
        other, other_headers = self.signed_in()

        start = client.post("/api/second/start", json={"password": self.secret}, headers=headers)
        self.assertRegex(start.json["secret"], r"^[A-Z2-7]{32}$")
        rows = start.json["picture"]
        self.assertTrue(rows and all(len(r) == len(rows) and set(r) <= {"0", "1"} for r in rows))
        # Not on yet: the password alone still signs in.
        self.assertEqual(self.login()[1].status_code, 200)
        bad = client.post("/api/second/confirm", json={"code": "000000"}, headers=headers)
        if bad.status_code == 200:  # one chance in a few hundred thousand
            self.skipTest("the made-up code happened to be right")
        self.assertEqual(bad.status_code, 400)
        # Kept, to try this very code again below: the current code is a
        # different one once thirty seconds have passed.
        self.used = self.code()
        done = client.post("/api/second/confirm", json={"code": self.used}, headers=headers)
        self.assertEqual(done.status_code, 200)
        recovery = done.json["recovery"]
        self.assertEqual(len(recovery), 8)
        self.assertEqual(len(set(recovery)), 8)
        stored = self.member()
        self.assertEqual(stored["second_on"], 1)
        for item in recovery:
            self.assertNotIn(item, stored["recovery"])  # only hashes are kept

        # This browser stays signed in; the other one is signed out.
        session = client.get("/api/session")
        self.assertEqual(session.status_code, 200)
        self.assertTrue(session.json["second"])
        self.assertEqual(session.json["recoveryCodes"], 8)
        self.assertNotIn("secret", session.json)
        self.assertEqual(other.get("/api/session").status_code, 401)

        # Password alone: asked for the code, and not signed in.
        fresh, asked = self.login()
        self.assertEqual(asked.status_code, 401)
        self.assertTrue(asked.json["second"])
        self.assertEqual(fresh.get("/api/session").status_code, 401)
        # A wrong password says nothing about the second step.
        wrong = self.app.test_client().post(
            "/api/login", json={"email": "owner@example.test", "password": "x" * 14}
        )
        self.assertEqual(wrong.status_code, 401)
        self.assertNotIn("second", wrong.json)
        # The code used to turn it on cannot be used again.
        self.assertEqual(self.login(code=self.used)[1].status_code, 401)
        self.assertEqual(self.login(code="12345")[1].status_code, 401)
        self.assertEqual(self.login(code=12345)[1].status_code, 401)
        # The next code works, once.
        following = self.code(1)
        self.signed_in(code=following)
        self.assertEqual(self.login(code=following)[1].status_code, 401)

        # A recovery code works once, in any spacing or case.
        self.signed_in(code=recovery[0].upper().replace("-", " "))
        self.assertEqual(self.login(code=recovery[0])[1].status_code, 401)
        self.assertEqual(self.member()["second_on"], 1)
        # The other member is not affected.
        self.signed_in("dev@example.test")

    def test_turning_the_step_off_needs_the_password_and_a_code(self):
        client, headers = self.signed_in()
        _, recovery = self.turn_on(client, headers)
        again = client.post("/api/second/start", json={"password": self.secret}, headers=headers)
        self.assertEqual(again.status_code, 409)
        for body in (
            {"password": self.secret},
            {"password": self.secret, "code": "nonsense00"},
            {"password": "wrong", "code": recovery[1]},
        ):
            answer = client.post("/api/second/remove", json=body, headers=headers)
            self.assertEqual(answer.status_code, 403, body.keys())
        self.assertEqual(self.member()["second_on"], 1)
        off = client.post(
            "/api/second/remove",
            json={"password": self.secret, "code": recovery[1]},
            headers=headers,
        )
        self.assertEqual(off.status_code, 200, off.json)
        stored = self.member()
        self.assertEqual((stored["second"], stored["second_on"], stored["recovery"]), (None, 0, None))
        self.assertFalse(client.get("/api/session").json["second"])
        self.signed_in()

    def test_too_many_wrong_codes_are_slowed_down(self):
        client, headers = self.signed_in()
        self.turn_on(client, headers)
        answers = [self.login(code="000000")[1].status_code for _ in range(14)]
        self.assertIn(429, answers)
        self.assertEqual(self.login(code=self.code(1))[1].status_code, 429)

    def test_an_older_catalog_gains_the_new_columns(self):
        folder = self.root / "older"
        folder.mkdir()
        con = sqlite3.connect(folder / "console.db")
        con.executescript(
            "create table organizations (id integer primary key, name varchar(80) not null unique);"
            "create table members (id integer primary key, email varchar(254) not null unique,"
            " password varchar not null, org integer not null references organizations(id),"
            " role varchar(20) not null);"
            "insert into organizations values (1, 'Test');"
            "insert into members values (1, 'old@example.test', 'x', 1, 'owner');"
        )
        con.commit()
        con.close()
        for _ in range(2):  # opening it twice changes nothing the second time
            store = Store(folder)
            with store.db.connect() as db:
                row = db.execute(select(users)).mappings().one()
            store.db.dispose()
            self.assertEqual((row["email"], row["second"], row["second_on"], row["second_step"]),
                             ("old@example.test", None, 0, 0))


class Required(Account):
    """A workspace where everyone has to use the authenticator app."""

    def setUp(self):
        super().setUp()
        self.app = app_for(self.store, second_required=True)

    def test_a_password_alone_opens_nothing_but_the_setup(self):
        client, headers = self.signed_in()
        session = client.get("/api/session").json
        self.assertTrue(session["secondRequired"])
        self.assertFalse(session["second"])
        for path in ("/api/projects", "/api/overview", "/api/projects/abc"):
            refused = client.get(path)
            self.assertEqual(refused.status_code, 403, path)
            self.assertTrue(refused.json["setup"], path)
        for path, sent in (
            ("/api/projects", {"name": "Shop"}),
            ("/api/projects/abc/secrets", {"name": "secret"}),
            ("/api/projects/abc/delete", {"name": "Shop"}),
            ("/api/password", {"current": self.secret, "new": "x" * 14}),
        ):
            refused = client.post(path, json=sent, headers=headers)
            self.assertEqual(refused.status_code, 403, path)
            self.assertTrue(refused.json["setup"], path)
        with self.store.db.connect() as con:
            self.assertEqual(con.execute(select(projects)).all(), [])
        self.assertEqual(self.login()[1].status_code, 200)  # the password was not changed
        sample = client.get("/demo")
        self.assertEqual(sample.status_code, 302)
        self.assertEqual(sample.headers["Location"], "/")

        # Setting it up is allowed, and opens everything the role allows.
        self.turn_on(client, headers)
        self.assertEqual(client.get("/api/projects").status_code, 200)
        self.assertTrue(client.get("/api/session").json["second"])
        made = client.post(
            "/api/projects",
            json={"name": "Shop"},
            headers={**headers, "Idempotency-Key": uuid4().hex},
        )
        self.assertIn(made.status_code, (200, 201, 202), made.json)

        # Signing out is always allowed.
        other, other_headers = self.signed_in("dev@example.test")
        self.assertEqual(other.post("/api/logout", json={}, headers=other_headers).status_code, 200)

    def test_it_cannot_be_left_off(self):
        client, headers = self.signed_in()
        self.turn_on(client, headers)
        self.assertEqual(client.get("/api/projects").status_code, 200)
        # Clearing it, to move to a new phone, closes everything again at once.
        cleared = client.post(
            "/api/second/remove",
            json={"password": self.secret, "code": self.code(1)},
            headers=headers,
        )
        self.assertEqual(cleared.status_code, 200, cleared.json)
        refused = client.get("/api/projects")
        self.assertEqual(refused.status_code, 403)
        self.assertTrue(refused.json["setup"])
        self.turn_on(client, headers)
        self.assertEqual(client.get("/api/projects").status_code, 200)

    def test_a_member_who_has_it_is_still_asked_for_the_code(self):
        client, headers = self.signed_in()
        self.turn_on(client, headers)
        fresh, asked = self.login()
        self.assertEqual(asked.status_code, 401)
        self.assertTrue(asked.json["second"])
        self.assertEqual(fresh.get("/api/session").status_code, 401)
        again, answer = self.login(code=self.code(1))
        self.assertEqual(answer.status_code, 200, answer.json)
        self.assertEqual(again.get("/api/projects").status_code, 200)

    def test_where_it_is_optional_nothing_is_closed(self):
        client = app_for(self.store).test_client()
        answer = client.post(
            "/api/login", json={"email": "owner@example.test", "password": self.secret}
        )
        self.assertEqual(answer.status_code, 200)
        self.assertFalse(client.get("/api/session").json["secondRequired"])
        self.assertEqual(client.get("/api/projects").status_code, 200)


class Project(unittest.TestCase):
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
            self.owner = con.execute(select(users).where(users.c.role == "owner")).mappings().one()
            developer = con.scalar(select(users.c.id).where(users.c.role == "developer"))
        self.app = app_for(self.store)
        self.client, self.headers = self.login("owner@example.test")
        self.p = self.store.create(self.owner, "Shop Data", uuid4().hex)
        self.folder = runtime.directory(self.root, self.p)
        self.path = "/api/projects/" + self.p["ref"]
        self.folder.mkdir(parents=True)
        (self.folder / "compose.yml").write_text("services: {db: {}, studio: {}, kong: {}}")
        (self.folder / ".env").write_text(runtime.project_env("", self.p))
        self.assertTrue(runtime.add_auth_keys(self.folder))
        self.store.transition(self.p["id"], "ready", "All project service checks passed")
        with self.store.db.begin() as con:
            con.execute(grants.insert().values(project=self.p["id"], member=developer))
        engine = {self.p["ref"]: dict.fromkeys(["db", "studio", "kong"], "healthy")}
        docker = patch("velte.health.docker_snapshot", return_value=engine)
        docker.start()
        self.addCleanup(docker.stop)

    def login(self, email):
        client = self.app.test_client()
        answer = client.post("/api/login", json={"email": email, "password": self.secret})
        self.assertEqual(answer.status_code, 200)
        return client, {"X-CSRF-Token": client.get("/api/session").json["csrf"]}

    def state(self):
        with self.store.db.connect() as con:
            return con.scalar(select(projects.c.state).where(projects.c.id == self.p["id"]))

    def test_secrets_are_shown_to_an_owner_who_asks_and_noted(self):
        cfg = runtime.settings(self.folder)
        detail = self.client.get(self.path).json
        text = self.client.get(self.path).get_data(as_text=True)
        for name in ("SUPABASE_SECRET_KEY", "SERVICE_ROLE_KEY", "JWT_SECRET", "POSTGRES_PASSWORD"):
            self.assertNotIn(cfg[name], text, name)
        signing = detail["connection"]["signingKey"]
        self.assertEqual((signing["algorithm"], signing["curve"]), ("ES256", "P-256"))
        self.assertIn(signing["id"], cfg["JWT_JWKS"])
        self.assertEqual(set(signing), {"id", "algorithm", "curve"})
        self.assertEqual(detail["connection"]["sessionSeconds"], int(cfg.get("JWT_EXPIRY", 3600)))

        for name, setting in (("secret", "SUPABASE_SECRET_KEY"), ("service", "SERVICE_ROLE_KEY"), ("jwt", "JWT_SECRET")):
            answer = self.client.post(self.path + "/secrets", json={"name": name}, headers=self.headers)
            self.assertEqual(answer.status_code, 200, name)
            self.assertEqual(answer.json, {"value": cfg[setting]})
        with self.store.db.connect() as con:
            said = [m for (m,) in con.execute(select(events.c.message).order_by(events.c.id))]
        self.assertEqual(said[-3:], ["Showed the secret API key", "Showed the older server key", "Showed the older JWT secret"])

        for body in ({"name": "POSTGRES_PASSWORD"}, {"name": "database"}, {}, []):
            bad = self.client.post(self.path + "/secrets", json=body, headers=self.headers)
            self.assertEqual(bad.status_code, 400, body)
        self.assertEqual(self.client.post(self.path + "/secrets", json={"name": "secret"}).status_code, 403)
        developer, headers = self.login("dev@example.test")
        refused = developer.post(self.path + "/secrets", json={"name": "secret"}, headers=headers)
        self.assertEqual(refused.status_code, 403)
        self.assertNotIn(cfg["SUPABASE_SECRET_KEY"], refused.get_data(as_text=True))
        anonymous = self.app.test_client().post(self.path + "/secrets", json={"name": "secret"})
        self.assertEqual(anonymous.status_code, 401)

    def test_storage_s3_address_and_key_id_are_listed_and_the_secret_shown_on_request(self):
        cfg = runtime.settings(self.folder)
        detail = self.client.get(self.path)
        s3 = detail.json["connection"]["s3"]
        self.assertEqual(s3["endpoint"], runtime.url(self.p) + "/storage/v1/s3")
        self.assertEqual(s3["accessKeyId"], cfg["S3_PROTOCOL_ACCESS_KEY_ID"])
        self.assertTrue(s3["region"])
        self.assertNotIn(cfg["S3_PROTOCOL_ACCESS_KEY_SECRET"], detail.get_data(as_text=True))
        answer = self.client.post(self.path + "/secrets", json={"name": "s3"}, headers=self.headers)
        self.assertEqual(answer.json, {"value": cfg["S3_PROTOCOL_ACCESS_KEY_SECRET"]})
        with self.store.db.connect() as con:
            said = con.scalar(select(events.c.message).order_by(events.c.id.desc()).limit(1))
        self.assertEqual(said, "Showed the S3 secret access key")
        developer, headers = self.login("dev@example.test")
        self.assertIn("s3", developer.get(self.path).json["connection"])
        refused = developer.post(self.path + "/secrets", json={"name": "s3"}, headers=headers)
        self.assertEqual(refused.status_code, 403)
        self.assertNotIn(cfg["S3_PROTOCOL_ACCESS_KEY_SECRET"], refused.get_data(as_text=True))

    def test_deleting_needs_an_owner_and_the_exact_name(self):
        developer, headers = self.login("dev@example.test")
        for client, hdrs, body, expected in (
            (developer, headers, {"name": "Shop Data"}, 403),
            (self.client, self.headers, {}, 400),
            (self.client, self.headers, {"name": "shop data"}, 400),
            (self.client, self.headers, {"name": "Shop Data "}, 400),
            (self.client, {}, {"name": "Shop Data"}, 403),
        ):
            answer = client.post(self.path + "/delete", json=body, headers=hdrs)
            self.assertEqual(answer.status_code, expected, body)
            self.assertEqual(self.state(), "ready")
        self.assertEqual(
            self.client.post("/api/projects/" + "0" * 20 + "/delete", json={"name": "Shop Data"}, headers=self.headers).status_code,
            404,
        )
        # A project in the middle of something else is left alone.
        self.store.transition(self.p["id"], "provisioning", "Starting")
        busy = self.client.post(self.path + "/delete", json={"name": "Shop Data"}, headers=self.headers)
        self.assertEqual(busy.status_code, 409)
        self.assertEqual(self.state(), "provisioning")
        self.store.transition(self.p["id"], "paused", "Paused")
        for _ in range(2):  # asking twice is harmless
            asked = self.client.post(self.path + "/delete", json={"name": "Shop Data"}, headers=self.headers)
            self.assertEqual(asked.status_code, 200)
        self.assertEqual(self.state(), "deleting")
        self.assertEqual(self.client.get(self.path).json["state"], "deleting")
        self.assertNotIn("connection", self.client.get(self.path).json)
        for action in ("pause", "resume", "retry"):
            self.assertEqual(self.client.post(self.path + "/" + action, json={}, headers=self.headers).status_code, 409)

    def test_the_worker_removes_everything_and_only_that_project(self):
        keep = self.store.create(self.owner, "Keep Me", uuid4().hex)
        kept = runtime.directory(self.root, keep)
        kept.mkdir(parents=True)
        (kept / "compose.yml").write_text("services: {}")
        (kept / ".env").write_text(runtime.project_env("", keep))
        self.store.transition(keep["id"], "ready", "All project service checks passed")
        locked = self.folder / "volumes" / "data.bin"
        locked.parent.mkdir()
        locked.write_bytes(b"x")
        locked.chmod(0o444)

        self.client.post(self.path + "/delete", json={"name": "Shop Data"}, headers=self.headers)
        calls = []
        with (
            patch.object(runtime, "compose", side_effect=lambda *a, **k: calls.append(a)),
            patch.object(runtime, "invalidate_snapshot"),
        ):
            self.assertTrue(runtime.work_once(self.store, runner=self.fail, pauser=self.fail))
            self.assertFalse(runtime.work_once(self.store, runner=self.fail, pauser=self.fail))
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], self.folder)
        self.assertEqual(calls[0][2], ["down", "--volumes", "--remove-orphans"])
        self.assertFalse(self.folder.exists())
        self.assertTrue((kept / ".env").is_file())
        with self.store.db.connect() as con:
            self.assertEqual([r.name for r in con.execute(select(projects))], ["Keep Me"])
            self.assertFalse(con.execute(select(events).where(events.c.project == self.p["id"])).all())
            self.assertFalse(con.execute(select(grants).where(grants.c.project == self.p["id"])).all())
        self.assertEqual(self.client.get(self.path).status_code, 404)
        self.assertEqual([p["name"] for p in self.client.get("/api/projects").json], ["Keep Me"])

    def fail(self, *args):
        raise AssertionError("only deleting was asked for")

    def test_a_delete_docker_refuses_leaves_the_project_in_place(self):
        self.client.post(self.path + "/delete", json={"name": "Shop Data"}, headers=self.headers)
        with patch.object(runtime, "compose", side_effect=runtime.ProvisionError("Docker could not remove this project's services.")):
            self.assertTrue(runtime.work_once(self.store, runner=self.fail, pauser=self.fail))
        self.assertEqual(self.state(), "failed")
        self.assertTrue((self.folder / ".env").is_file())
        self.assertIn("could not remove", self.client.get(self.path).json["step"])
        # It can be asked for again from there.
        again = self.client.post(self.path + "/delete", json={"name": "Shop Data"}, headers=self.headers)
        self.assertEqual(again.status_code, 200)
        self.assertEqual(self.state(), "deleting")

    def test_only_a_folder_inside_the_projects_folder_is_ever_removed(self):
        outside = self.root / "precious"
        outside.mkdir()
        (outside / "keep.txt").write_text("keep")
        for ref in ("../precious", "..", "precious/../../x", ""):
            with self.assertRaises(runtime.ProvisionError):
                runtime.remove(self.store, {"id": 99, "ref": ref, "name": "x"})
        self.assertTrue((outside / "keep.txt").is_file())
        self.assertTrue(self.folder.is_dir())


if __name__ == "__main__":
    unittest.main()
