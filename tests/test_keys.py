"""API keys, signing keys and database connection details. No Docker engine
or existing project is touched."""

import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select

from velte import apikeys, runtime
from velte.store import Store, events, grants, users
from velte.web import app_for


def part(token, index):
    piece = token.split(".")[index]
    return json.loads(base64.urlsafe_b64decode(piece + "=" * (-len(piece) % 4)))


class Keys(unittest.TestCase):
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
            self.owner = (
                con.execute(select(users).where(users.c.role == "owner"))
                .mappings()
                .one()
            )
        self.app = app_for(self.store)
        self.client, self.headers = self.login("owner@example.test")
        self.p = self.store.create(self.owner, "Test", uuid4().hex)
        self.folder = runtime.directory(self.root, self.p)
        self.path = "/api/projects/" + self.p["ref"]
        self.folder.mkdir(parents=True)
        (self.folder / "compose.yml").write_text(
            "services: {db: {}, studio: {}, kong: {environment: {KONG_PLUGINS: 'key-auth,post-function'}}}"
        )
        (self.folder / "volumes/api").mkdir(parents=True)
        (self.folder / "volumes/api/kong.yml").write_text("services: []\n")
        (self.folder / ".env").write_text(runtime.project_env("", self.p))
        self.store.transition(self.p["id"], "ready", "All project service checks passed")
        with self.store.db.begin() as con:
            developer = con.scalar(select(users.c.id).where(users.c.role == "developer"))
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

    def test_keys_are_added_once_and_nothing_else_changes(self):
        before = runtime.settings(self.folder)
        self.assertFalse(any(before.get(name) for name in runtime.AUTH_KEYS))
        self.assertTrue(runtime.add_auth_keys(self.folder))
        after = runtime.settings(self.folder)
        for name, value in before.items():
            if name not in runtime.AUTH_KEYS:
                self.assertEqual(after[name], value, name)
        self.assertRegex(after["SUPABASE_PUBLISHABLE_KEY"], r"^velte_publishable_[\w-]{22}_[\w-]{8}$")
        self.assertRegex(after["SUPABASE_SECRET_KEY"], r"^velte_secret_[\w-]{22}_[\w-]{8}$")

        signing = json.loads(after["JWT_KEYS"])
        checking = json.loads(after["JWT_JWKS"])["keys"]
        self.assertEqual([k["kty"] for k in signing], ["EC", "oct"])
        self.assertIn("d", signing[0])
        # What services check tokens with never holds the private part.
        self.assertNotIn("d", checking[0])
        self.assertEqual(checking[0]["kid"], signing[0]["kid"])
        # The existing secret stays in both, so older keys and sessions hold.
        shared = base64.urlsafe_b64decode(checking[1]["k"] + "==").decode()
        self.assertEqual(shared, before["JWT_SECRET"])
        for name, role in (
            ("ANON_KEY_ASYMMETRIC", "anon"),
            ("SERVICE_ROLE_KEY_ASYMMETRIC", "service_role"),
        ):
            self.assertEqual(part(after[name], 0)["alg"], "ES256")
            self.assertEqual(part(after[name], 0)["kid"], signing[0]["kid"])
            self.assertEqual(part(after[name], 1)["role"], role)

        # A second run keeps the keys the project already has.
        self.assertTrue(runtime.add_auth_keys(self.folder))
        self.assertEqual(runtime.settings(self.folder), after)

    def test_partly_set_or_unmakeable_keys_are_left_alone(self):
        def failing(_secret):
            raise runtime.ProvisionError("node is missing")

        original = (self.folder / ".env").read_text()
        self.assertFalse(runtime.add_auth_keys(self.folder, failing))
        self.assertEqual((self.folder / ".env").read_text(), original)
        runtime.write_settings(self.folder, {"SUPABASE_SECRET_KEY": "set-by-hand"})
        by_hand = (self.folder / ".env").read_text()
        self.assertFalse(runtime.add_auth_keys(self.folder))
        self.assertEqual((self.folder / ".env").read_text(), by_hand)

    def test_services_are_told_to_read_the_key_set(self):
        services = {name: {"environment": {}} for name in runtime.AUTH_KEY_SETTINGS}
        services["db"] = {"environment": {}}
        self.assertTrue(runtime.use_auth_keys(services))
        self.assertEqual(services["auth"]["environment"]["GOTRUE_JWT_KEYS"], "${JWT_KEYS:-[]}")
        self.assertIn("JWT_JWKS", services["storage"]["environment"])
        self.assertIn("API_JWT_JWKS", services["realtime"]["environment"])
        self.assertIn("SUPABASE_JWKS", services["functions"]["environment"])
        self.assertEqual(services["db"]["environment"], {})
        self.assertFalse(runtime.use_auth_keys(services))

    def test_functions_get_their_values_under_velte_names_too(self):
        services = {
            "functions": {
                "environment": {
                    "SUPABASE_URL": "http://kong:8000",
                    "SUPABASE_ANON_KEY": "${ANON_KEY}",
                    "SUPABASE_JWKS": '${JWT_JWKS:-{"keys":[]}}',
                    "JWT_SECRET": "${JWT_SECRET}",
                }
            },
            "studio": {"environment": {"SUPABASE_URL": "http://kong:8000"}},
        }
        self.assertTrue(runtime.name_function_settings(services))
        env = services["functions"]["environment"]
        self.assertEqual(env["VELTE_URL"], "http://kong:8000")
        self.assertEqual(env["VELTE_ANON_KEY"], "${ANON_KEY}")
        self.assertEqual(env["VELTE_JWKS"], '${JWT_JWKS:-{"keys":[]}}')
        # The upstream names stay, so existing functions keep working, and
        # only the values functions are documented to receive are renamed.
        self.assertEqual(env["SUPABASE_URL"], "http://kong:8000")
        self.assertEqual(len(env), 7)
        self.assertEqual(services["studio"]["environment"], {"SUPABASE_URL": "http://kong:8000"})
        self.assertFalse(runtime.name_function_settings(services))
        # A value that changed is followed.
        env["SUPABASE_URL"] = "http://kong:8001"
        self.assertTrue(runtime.name_function_settings(services))
        self.assertEqual(env["VELTE_URL"], "http://kong:8001")
        self.assertFalse(runtime.name_function_settings({"db": {"environment": {}}}))

    def test_connection_details_and_database_password(self):
        first = self.client.get(self.path).json["connection"]
        self.assertIsNone(first["publishableKey"])
        self.assertEqual(first["databaseUser"], "postgres." + self.p["ref"])
        runtime.add_auth_keys(self.folder)
        cfg = runtime.settings(self.folder)
        answer = self.client.get(self.path)
        self.assertEqual(answer.json["connection"]["publishableKey"], cfg["SUPABASE_PUBLISHABLE_KEY"])
        # Only the two client keys travel with a project's details.
        for name in ("SUPABASE_SECRET_KEY", "SERVICE_ROLE_KEY", "POSTGRES_PASSWORD", "JWT_SECRET"):
            self.assertNotIn(cfg[name].encode(), answer.data, name)

        path = self.path + "/database"
        self.assertEqual(self.client.post(path, json={}).status_code, 403)  # no CSRF token
        self.assertEqual(
            self.client.post(path, headers=self.headers, json={}).json["password"],
            cfg["POSTGRES_PASSWORD"],
        )
        developer, headers = self.login("dev@example.test")
        self.assertEqual(developer.post(path, headers=headers, json={}).status_code, 403)
        self.assertEqual(self.app.test_client().post(path, json={}).status_code, 401)

    def test_replacing_a_key(self):
        runtime.add_auth_keys(self.folder)
        before = runtime.settings(self.folder)
        path = self.path + "/keys"
        with patch("velte.apikeys.compose") as compose, patch("velte.apikeys.settle"):
            bad = self.client.post(path, headers=self.headers, json={"kind": "anon"})
            self.assertEqual(bad.status_code, 400)
            developer, headers = self.login("dev@example.test")
            refused = developer.post(path, headers=headers, json={"kind": "secret"})
            self.assertEqual(refused.status_code, 403)
            compose.assert_not_called()
            self.assertEqual(runtime.settings(self.folder), before)

            done = self.client.post(path, headers=self.headers, json={"kind": "secret"})
            self.assertEqual(done.status_code, 200)
            restarted = compose.call_args.args[2]
            self.assertEqual(restarted[-3:], ["kong", "functions", "studio"])
        after = runtime.settings(self.folder)
        self.assertNotEqual(after["SUPABASE_SECRET_KEY"], before["SUPABASE_SECRET_KEY"])
        self.assertRegex(after["SUPABASE_SECRET_KEY"], r"^velte_secret_[\w-]{22}_[\w-]{8}$")
        changed = [name for name in before if after[name] != before[name]]
        self.assertEqual(changed, ["SUPABASE_SECRET_KEY"])
        with self.store.db.connect() as con:
            said = [row.message for row in con.execute(select(events.c.message))]
        self.assertIn(
            "Made a new main secret API key. The earlier one stopped working", said
        )
        # The key it took over from is kept as ended, so the gateway can say so.
        (earlier,) = apikeys.kept(self.folder)
        self.assertEqual(earlier["key"], before["SUPABASE_SECRET_KEY"])
        self.assertTrue(apikeys.ended(earlier, earlier["ends"]))
        self.assertNotIn(after["SUPABASE_SECRET_KEY"].encode(), done.data)

    def test_a_project_without_the_newer_keys_is_not_given_half_a_set(self):
        with patch("velte.apikeys.compose") as compose:
            answer = self.client.post(
                self.path + "/keys", headers=self.headers, json={"kind": "publishable"}
            )
            self.assertEqual(answer.status_code, 503)
            compose.assert_not_called()
        self.assertFalse(runtime.settings(self.folder).get("SUPABASE_PUBLISHABLE_KEY"))


if __name__ == "__main__":
    unittest.main()
