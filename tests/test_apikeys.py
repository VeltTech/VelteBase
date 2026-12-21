"""API keys that work beside a project's main keys, each with a time at which
it ends.

Docker and the gateway are stood in for: what matters here is what Velte
writes for the gateway, what it asks Docker to do, what it refuses, that a
secret key's value is not handed out with the list, and that a change the
gateway does not take up leaves every file as it was."""

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import yaml
from sqlalchemy import select

from velte import apikeys, runtime
from velte.runtime import ProvisionError
from velte.store import Store, events, grants, users
from velte.web import app_for

GATEWAY = """\
_format_version: '2.1'
consumers:
  - username: anon
    keyauth_credentials:
      - key: $SUPABASE_PUBLISHABLE_KEY
services:
  - name: auth-v1-open
    url: http://auth:9999/verify
    plugins:
      - name: cors
  ## Protected Dashboard - catch all remaining routes
  - name: dashboard
    url: http://studio:3000/
    routes:
      - name: dashboard-all
        paths:
          - /
    plugins:
      - name: cors
      - name: basic-auth
        config:
          hide_credentials: true
"""


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root)
        self.addCleanup(self.store.db.dispose)
        self.password = uuid4().hex
        for role in ("owner", "developer", "viewer"):
            self.store.add_user(role + "@example.test", self.password, "Test", role)
        with self.store.db.connect() as con:
            self.owner = (
                con.execute(select(users).where(users.c.role == "owner")).mappings().one()
            )
        self.p = self.store.create(self.owner, "Test", uuid4().hex)
        self.folder = runtime.directory(self.root, self.p)
        (self.folder / "volumes/api").mkdir(parents=True)
        (self.folder / "compose.yml").write_text(
            yaml.safe_dump(
                {
                    "services": {
                        "db": {},
                        "kong": {"environment": {"KONG_PLUGINS": "key-auth,post-function"}},
                    }
                }
            ),
            encoding="utf8",
        )
        (self.folder / apikeys.GATEWAY).write_text(GATEWAY, encoding="utf8")
        (self.folder / ".env").write_text(runtime.project_env("", self.p))
        runtime.add_auth_keys(self.folder)
        self.store.transition(self.p["id"], "ready", "All project service checks passed")
        self.p = dict(self.p) | {"state": "ready"}
        with self.store.db.begin() as con:
            for member in con.scalars(select(users.c.id).where(users.c.role != "owner")):
                con.execute(grants.insert().values(project=self.p["id"], member=member))

        self.asked, self.settled, self.failing = [], [], set()

        def compose(path, project, args, **kwargs):
            self.asked.append(args)
            what = "exec" if args[0] == "exec" else "up"
            if what in self.failing:
                raise ProvisionError(kwargs.get("error", "failed"))
            return b""

        def settle(project, revision):
            self.settled.append(revision)
            if "settle" in self.failing:
                raise ProvisionError("The gateway did not take up the change.")

        self.enterContext(patch.object(apikeys, "compose", compose))
        self.enterContext(patch.object(apikeys, "settle", settle))

    def files(self):
        return {
            name: (self.folder / name).read_bytes() if (self.folder / name).exists() else None
            for name in apikeys.FILES
        }

    def gateway(self):
        return (self.folder / apikeys.GATEWAY).read_text(encoding="utf8")

    def step(self):
        """The gateway's step for the other keys, as the gateway would read it."""
        (plugin,) = yaml.safe_load(self.gateway())["plugins"]
        self.assertEqual(plugin["name"], "pre-function")
        (code,) = plugin["config"]["access"]
        return code

    def add(self, kind="publishable", name="Demo", ends="never"):
        said, answer = apikeys.add(self.root, self.p, kind, name, ends)
        return said, answer


class Keys(Base):
    def test_the_first_other_key_sets_the_gateway_up_and_restarts_only_it(self):
        before = time.time()
        said, answer = self.add(ends={"in": 3600})
        made = answer["made"]["value"]
        self.assertRegex(made, r"^velte_publishable_[\w-]{22}_[\w-]{8}$")
        spec = yaml.safe_load((self.folder / "compose.yml").read_text(encoding="utf8"))
        self.assertEqual(
            spec["services"]["kong"]["environment"]["KONG_PLUGINS"],
            "key-auth,post-function,pre-function",
        )
        (asked,) = self.asked
        self.assertEqual(asked[0], "up")
        self.assertEqual(asked[-1], "kong")
        self.assertIn("--no-deps", asked)
        (stored,) = apikeys.kept(self.folder)
        self.assertEqual((stored["key"], stored["kind"], stored["name"]), (made, "publishable", "Demo"))
        self.assertTrue(before + 3599 <= stored["ends"] <= time.time() + 3601)
        step = self.step()
        self.assertIn('["%s"] = { "p", %d },' % (made, stored["ends"]), step)
        self.assertIn('main = { p = "$SUPABASE_PUBLISHABLE_KEY", s = "$SUPABASE_SECRET_KEY" }', step)
        # Velte waited for the gateway to serve exactly this list.
        (revision,) = self.settled
        self.assertIn('get_header("x-velte-keys") == "%s"' % revision, step)
        self.assertIn('Added the publishable API key "Demo", which ends on', said)
        self.assertNotIn(made, said)
        # The main keys were not touched.
        self.assertNotEqual(runtime.settings(self.folder)["SUPABASE_PUBLISHABLE_KEY"], made)

    def test_later_keys_reload_the_gateway_without_restarting_it(self):
        self.add()
        self.asked.clear()
        _, answer = self.add("secret", "Ops", "never")
        (asked,) = self.asked
        self.assertEqual(asked[:3], ["exec", "-T", "kong"])
        self.assertIn("kong reload", asked[-1])
        self.assertEqual(self.gateway().count(apikeys.START), 1)
        self.assertIn('["%s"] = { "s", 0 },' % answer["made"]["value"], self.step())
        self.assertEqual(len(self.settled), 2)
        self.assertNotEqual(*self.settled)

    def test_a_gateway_that_will_not_reload_is_started_again(self):
        self.add()
        self.asked.clear()

        def compose(path, project, args, **kwargs):
            self.asked.append(args)
            if args[0] == "exec":
                raise ProvisionError("no")
            return b""

        with patch.object(apikeys, "compose", compose):
            self.add(name="Second")
        self.assertEqual([a[0] for a in self.asked], ["exec", "up"])
        self.assertIn("--force-recreate", self.asked[1])
        self.assertEqual(len(apikeys.kept(self.folder)), 2)

    def test_the_list_shows_publishable_values_and_keeps_secret_ones_back(self):
        _, one = self.add("publishable", "Web", {"in": 600})
        _, two = self.add("secret", "Ops", "never")
        listing = apikeys.listing(self.root, self.p)
        by = {k["name"]: k for k in listing["keys"]}
        self.assertEqual(by["Web"]["value"], one["made"]["value"])
        self.assertNotIn("value", by["Ops"])
        self.assertEqual(by["Ops"]["tail"], two["made"]["value"][-4:])
        self.assertEqual((by["Web"]["start"], by["Ops"]["start"]), ("velte_publishable_", "velte_secret_"))
        self.assertNotIn(two["made"]["value"], json.dumps(listing))
        self.assertEqual((by["Web"]["ended"], by["Ops"]["ends"]), (False, None))
        self.assertEqual(
            apikeys.value(self.root, self.p, by["Ops"]["id"]),
            (two["made"]["value"], "Ops", "secret"),
        )

    def test_ends_that_make_no_sense_are_refused_and_nothing_is_written(self):
        before = self.files()
        for kind, ends, said in (
            ("publishable", {"in": 59}, "at least one minute"),
            ("publishable", {"at": int(time.time()) + 30}, "at least one minute"),
            ("publishable", {"at": int(time.time()) - 5}, "at least one minute"),
            ("secret", {"in": apikeys.LONGEST + 1}, "within a year"),
            ("secret", "now", "Choose when the key ends"),
            ("secret", None, "Choose when the key ends"),
            ("secret", {"in": "3600"}, "Choose when the key ends"),
            ("secret", {"in": 3600.5}, "Choose when the key ends"),
            ("secret", {"in": True}, "Choose when the key ends"),
            ("secret", {"in": 60, "at": 1}, "Choose when the key ends"),
            ("anon", "never", "publishable key or the secret key"),
        ):
            with self.subTest(ends=ends), self.assertRaises(apikeys.KeyIssue) as refused:
                self.add(kind, "x", ends)
            self.assertIn(said, str(refused.exception))
        with self.assertRaises(apikeys.KeyIssue) as refused:
            self.add(name="n" * 61)
        self.assertIn("at most 60", str(refused.exception))
        self.assertEqual(self.files(), before)
        self.assertEqual(self.asked, [])

    def test_a_key_can_be_ended_extended_and_removed(self):
        _, answer = self.add("secret", "Ops", "never")
        key, made = answer["made"]["id"], answer["made"]["value"]
        said, _ = apikeys.end(self.root, self.p, key, "now")
        self.assertEqual(said, 'Ended the secret API key "Ops"')
        (stored,) = apikeys.kept(self.folder)
        self.assertTrue(apikeys.ended(stored, int(time.time())))
        self.assertIn('["%s"] = { "s", %d },' % (made, stored["ends"]), self.step())
        self.assertTrue(apikeys.listing(self.root, self.p)["keys"][0]["ended"])

        said, _ = apikeys.end(self.root, self.p, key, {"in": 7200})
        self.assertIn('Changed the secret API key "Ops": it ends on', said)
        self.assertFalse(apikeys.listing(self.root, self.p)["keys"][0]["ended"])
        said, _ = apikeys.end(self.root, self.p, key, "never")
        self.assertIn("has no end date", said)
        self.assertIn('["%s"] = { "s", 0 },' % made, self.step())

        said, answer = apikeys.remove(self.root, self.p, key)
        self.assertEqual(said, 'Removed the secret API key "Ops"')
        self.assertEqual(answer["keys"], [])
        self.assertNotIn(made, self.gateway())
        for act in (apikeys.remove, lambda *a: apikeys.end(*a, "now")):
            with self.assertRaises(apikeys.KeyIssue) as refused:
                act(self.root, self.p, key)
            self.assertIn("no longer in the list", str(refused.exception))

    def test_a_new_main_key_leaves_the_earlier_one_working_until_the_chosen_time(self):
        before = runtime.settings(self.folder)
        said, _ = apikeys.roll(self.root, self.p, "publishable", {"in": 3600})
        after = runtime.settings(self.folder)
        self.assertEqual(
            [name for name in before if after[name] != before[name]],
            ["SUPABASE_PUBLISHABLE_KEY"],
        )
        (asked,) = self.asked
        self.assertEqual(asked[-3:], ["kong", "functions", "studio"])
        (earlier,) = apikeys.kept(self.folder)
        self.assertEqual(earlier["key"], before["SUPABASE_PUBLISHABLE_KEY"])
        self.assertEqual(earlier["name"], "Earlier main key")
        self.assertTrue(3590 < earlier["ends"] - time.time() < 3610)
        self.assertIn("The earlier one works until", said)
        for value in (before["SUPABASE_PUBLISHABLE_KEY"], after["SUPABASE_PUBLISHABLE_KEY"]):
            self.assertNotIn(value, said)
        # The new main key is not in the step: the gateway knows it already.
        self.assertNotIn(after["SUPABASE_PUBLISHABLE_KEY"], self.gateway())

        said, _ = apikeys.roll(self.root, self.p, "secret", "never")
        self.assertIn("keeps working, with no end date", said)
        self.assertEqual(len(apikeys.kept(self.folder)), 2)

    def test_keys_that_ended_long_ago_are_forgotten_and_the_list_has_a_limit(self):
        now = int(time.time())
        old = [
            apikeys.record("publishable", "Old %d" % n, runtime.opaque_key("velte_publishable_"), now, now - age)
            for n, age in enumerate((apikeys.FORGET + 60, 3600, 60))
        ]
        apikeys.save(self.folder, old)
        self.add(name="New")
        names = [k["name"] for k in apikeys.kept(self.folder)]
        self.assertEqual(names, ["Old 1", "Old 2", "New"])

        live = [
            apikeys.record("secret", "Live %d" % n, runtime.opaque_key("velte_secret_"), now, None)
            for n in range(apikeys.MOST - 1)
        ]
        apikeys.save(self.folder, [old[1], *live])
        self.add(name="Takes the ended key's place")
        names = [k["name"] for k in apikeys.kept(self.folder)]
        self.assertEqual(len(names), apikeys.MOST)
        self.assertNotIn("Old 1", names)
        with self.assertRaises(apikeys.KeyIssue) as refused:
            self.add(name="One too many")
        self.assertIn("Remove one first", str(refused.exception))

    def test_a_change_the_gateway_does_not_take_up_is_undone(self):
        self.add()
        before = self.files()
        for failing in ({"exec", "up"}, {"settle"}):
            self.failing = failing
            with self.subTest(failing=failing), self.assertRaises(apikeys.KeyTrouble) as trouble:
                self.add(name="Never lands")
            self.assertIn("keys are as they were", str(trouble.exception))
            self.assertEqual(self.files(), before)
        # A new main key that does not start is undone too.
        self.failing = {"up"}
        with self.assertRaises(apikeys.KeyTrouble):
            apikeys.roll(self.root, self.p, "secret", "now")
        self.assertEqual(self.files(), before)

    def test_a_first_key_that_fails_leaves_no_trace(self):
        before = self.files()
        self.assertIsNone(before[apikeys.FILE])
        self.failing = {"up"}
        with self.assertRaises(apikeys.KeyTrouble):
            self.add()
        self.assertEqual(self.files(), before)

    def test_the_step_survives_velte_bringing_the_gateway_file_up_to_date(self):
        self.add()
        first = self.gateway()
        step = first[first.index(apikeys.START) :]
        updated = runtime.gateway_text(first, self.p)
        self.assertIsNotNone(updated)
        self.assertTrue(updated.endswith(step))
        self.assertEqual(updated.count(apikeys.START), 1)
        self.assertEqual(runtime.gateway_text(updated, self.p), updated)
        # And the other way round: adding a key leaves Velte's own additions.
        (self.folder / apikeys.GATEWAY).write_text(updated, encoding="utf8")
        self.add(name="After the update")
        again = self.gateway()
        self.assertEqual(again.count(apikeys.START), 1)
        self.assertIn("velte-open", again)
        self.assertEqual(len(yaml.safe_load(again)["plugins"]), 1)

    def test_a_gateway_file_velte_does_not_recognise_is_left_alone(self):
        (self.folder / apikeys.GATEWAY).write_text(
            GATEWAY + "plugins:\n  - name: cors\n", encoding="utf8"
        )
        before = self.files()
        with self.assertRaises(apikeys.KeyIssue) as refused:
            self.add()
        self.assertIn("not laid out as Velte expects", str(refused.exception))
        self.assertEqual(self.files(), before)
        with self.assertRaises(apikeys.KeyIssue):
            apikeys.step([{"key": 'x"] = 1, ["y', "kind": "secret", "ends": None}], "0" * 16)


class Routes(Base):
    def setUp(self):
        super().setUp()
        self.app = app_for(self.store)
        self.path = "/api/projects/" + self.p["ref"] + "/keys"
        self.client = self.sign_in("owner")

    def sign_in(self, role):
        client = self.app.test_client()
        answer = client.post(
            "/api/login",
            json={"email": role + "@example.test", "password": self.password},
            headers={"Origin": "http://localhost"},
        )
        self.assertEqual(answer.status_code, 200, answer.get_data(as_text=True))
        client.csrf = client.get("/api/session").get_json()["csrf"]
        return client

    def post(self, data, client=None):
        client = client or self.client
        return client.post(
            self.path,
            json=data,
            headers={"X-CSRF-Token": client.csrf, "Origin": "http://localhost"},
        )

    def history(self):
        with self.store.db.connect() as con:
            return list(con.scalars(select(events.c.message).order_by(events.c.id)))

    def test_an_owner_adds_shows_ends_and_removes_a_key(self):
        added = self.post({"action": "add", "kind": "secret", "name": "Ops", "ends": {"in": 3600}})
        self.assertEqual(added.status_code, 200, added.get_data(as_text=True))
        made = added.get_json()["made"]
        (listed,) = added.get_json()["keys"]
        self.assertEqual((listed["id"], listed["name"]), (made["id"], "Ops"))
        self.assertNotIn("value", listed)

        seen = self.client.get(self.path)
        self.assertEqual(seen.status_code, 200)
        self.assertNotIn(made["value"], seen.get_data(as_text=True))

        shown = self.post({"action": "show", "id": made["id"]})
        self.assertEqual(shown.get_json()["value"], made["value"])
        ended = self.post({"action": "end", "id": made["id"]})
        self.assertTrue(ended.get_json()["keys"][0]["ended"])
        removed = self.post({"action": "remove", "id": made["id"]})
        self.assertEqual(removed.get_json()["keys"], [])

        said = self.history()[-4:]
        self.assertIn('Added the secret API key "Ops", which ends on', said[0])
        self.assertEqual(
            said[1:],
            [
                'Showed the secret API key "Ops"',
                'Ended the secret API key "Ops"',
                'Removed the secret API key "Ops"',
            ],
        )
        self.assertNotIn(made["value"], " ".join(self.history()))

    def test_refusals(self):
        before = self.history()
        for data, status, said in (
            ({"action": "explode"}, 400, "Choose what to do"),
            ({"action": "add", "kind": "secret", "ends": {"in": 5}}, 400, "at least one minute"),
            ({"action": "add", "kind": "secret"}, 400, "Choose when the key ends"),
            ({"action": "remove", "id": "nope"}, 400, "no longer in the list"),
            ({"action": "show", "id": "nope"}, 400, "no longer in the list"),
        ):
            with self.subTest(data=data):
                answer = self.post(data)
                self.assertEqual(answer.status_code, status)
                self.assertIn(said, answer.get_json()["error"])
        self.assertEqual(self.history(), before)
        self.assertEqual(self.asked, [])

    def test_only_owners_change_keys_and_viewers_do_not_see_them(self):
        self.post({"action": "add", "kind": "publishable", "name": "Web", "ends": "never"})
        developer, viewer = self.sign_in("developer"), self.sign_in("viewer")
        listed = developer.get(self.path)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual([k["name"] for k in listed.get_json()["keys"]], ["Web"])
        self.assertEqual(viewer.get(self.path).status_code, 403)
        self.assertEqual(self.app.test_client().get(self.path).status_code, 401)
        key = listed.get_json()["keys"][0]["id"]
        for data in (
            {"action": "add", "kind": "publishable", "ends": "never"},
            {"action": "remove", "id": key},
            {"action": "end", "id": key},
            {"action": "show", "id": key},
            {"kind": "secret"},
        ):
            for client in (developer, viewer):
                self.assertEqual(self.post(data, client).status_code, 403)
        self.assertEqual(len(apikeys.kept(self.folder)), 1)

    def test_a_project_that_is_not_ready_keeps_its_keys_as_they_are(self):
        self.store.transition(self.p["id"], "paused", "Paused")
        answer = self.post({"action": "add", "kind": "publishable", "ends": "never"})
        self.assertEqual(answer.status_code, 409)
        self.assertEqual(self.asked, [])

    def test_a_change_that_does_not_take_effect_is_reported_as_such(self):
        self.failing = {"up"}
        answer = self.post({"action": "add", "kind": "publishable", "ends": "never"})
        self.assertEqual(answer.status_code, 503)
        self.assertIn("keys are as they were", answer.get_json()["error"])
        self.assertFalse((self.folder / apikeys.FILE).exists())


if __name__ == "__main__":
    unittest.main()
