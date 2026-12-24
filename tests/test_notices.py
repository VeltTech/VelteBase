"""The bell at the top of every page: what a member is told has happened in
the projects they can open, which of it is new to them, and what Velte notes
by itself when a service stops answering, a user is added or a key ends.

Docker and the project's database are stood in for."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select

from velte import notices
from velte.runtime import ProvisionError
from velte.store import Store, events, users
from velte.web import app_for

UP = {"docker": True, "worker": True, "reason": None, "template": True}


def status(live, down=()):
    services = [
        {"name": name, "label": label, "status": "unhealthy" if name in down else "healthy"}
        for name, label in (("auth", "Auth"), ("rest", "Data API"), ("storage", "Storage"))
    ]
    return {"live": live, "services": services}


class Base(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name))
        self.addCleanup(self.store.db.dispose)
        self.password = uuid4().hex
        self.store.add_user("owner@example.test", self.password, "Test", "owner")
        self.owner = self.member("owner@example.test")
        self.project = dict(self.store.create(self.owner, "Trial", uuid4().hex))
        self.store.transition(self.project["id"], "provisioning", "Starting project containers")
        self.store.transition(self.project["id"], "ready", "All project service checks passed")
        self.live = {}
        self.enterContext(patch.object(notices, "host_status", lambda root, **kwargs: (UP, {})))
        self.enterContext(
            patch.object(
                notices, "report", lambda root, p, host, snap: self.live.get(p["ref"], status("ready"))
            )
        )

    def member(self, email):
        with self.store.db.connect() as con:
            return con.execute(select(users).where(users.c.email == email)).mappings().one()

    def say(self, message, kind=None, project=None):
        with self.store.db.begin() as con:
            self.store.log(con, (project or self.project)["id"], message, kind)

    def told(self, member=None, **asked):
        return notices.listing(self.store, member or self.member("owner@example.test"), **asked)

    def history(self):
        with self.store.db.connect() as con:
            return list(con.execute(select(events.c.message, events.c.kind).order_by(events.c.id)))


class Told(Base):
    def test_what_is_listed_and_what_is_left_to_the_activity_page(self):
        self.say("Pause requested")
        self.say('Added the secret API key "CI", which ends on 1 Jan 2027 at 10:00')
        self.say("Authentication settings changed: sign-ups")
        self.say("Not answering: Auth", "problem")
        self.say("New user: ada@example.test")
        found = self.told()["items"]
        self.assertEqual(
            [(i["message"].split(":")[0][:24], i["kind"], i["area"]) for i in found],
            [
                ("New user", "info", "Authentication"),
                ("Not answering", "problem", "Services"),
                ("Authentication settings ", "info", "Authentication"),
                ('Added the secret API key', "info", "API Keys"),
                ("All project service chec", "done", "Project"),
            ],
        )
        ref = self.project["ref"]
        self.assertEqual(
            [i["path"] for i in found],
            [
                f"/project?ref={ref}&view=auth&page=audit",
                f"/project?ref={ref}#services",
                f"/project?ref={ref}&view=auth&page=signin",
                f"/project?ref={ref}&view=keys",
                f"/project?ref={ref}",
            ],
        )
        self.assertEqual(found[0]["project"], {"ref": ref, "name": "Trial"})

    def test_a_project_that_fails_is_a_problem_whatever_it_says(self):
        self.store.transition(self.project["id"], "failed", "Port 24000 is taken by another program.")
        self.assertEqual(self.history()[-1].kind, "problem")
        first = self.told()["items"][0]
        self.assertEqual((first["kind"], first["area"]), ("problem", "Project"))
        # An event written before kinds were kept is read by its words.
        self.assertEqual(notices.placed("Provisioning interrupted. Check local services.", None)[0], "problem")
        self.assertIsNone(notices.placed("Verifying authentication, SQL, storage", None))

    def test_new_to_a_member_until_they_have_been_shown_it(self):
        self.assertEqual(self.told()["unread"], 1)
        newest = self.told()["newest"]
        self.assertEqual(notices.mark(self.store, self.member("owner@example.test"), newest), newest)
        self.assertEqual(self.told()["unread"], 0)
        self.assertFalse(self.told()["items"][0]["unread"])
        self.say("New user: ada@example.test")
        self.say("Start requested")
        told = self.told()
        self.assertEqual((told["unread"], told["items"][0]["unread"]), (1, True))
        # Never backwards, and never past what there is.
        owner = self.member("owner@example.test")
        self.assertEqual(notices.mark(self.store, owner, 1), newest)
        self.assertEqual(notices.mark(self.store, owner, 10**9), told["newest"])
        self.assertEqual(self.told()["unread"], 0)

    def test_someone_who_joins_is_not_told_what_happened_before(self):
        self.store.add_user("dev@example.test", uuid4().hex, "Test", "developer")
        dev = self.member("dev@example.test")
        # Nothing of a project they were not given.
        self.assertEqual(self.told(dev)["items"], [])
        with self.store.db.begin() as con:
            con.exec_driver_sql(
                "insert into project_grants (project, member) values (?, ?)",
                (self.project["id"], dev["id"]),
            )
        self.assertEqual((self.told(dev)["unread"], len(self.told(dev)["items"])), (0, 1))
        self.say("New user: ada@example.test")
        self.assertEqual(self.told(dev)["unread"], 1)
        self.assertEqual(self.told()["unread"], 2)

    def test_a_viewer_is_led_to_the_project_itself(self):
        self.store.add_user("viewer@example.test", uuid4().hex, "Test", "viewer")
        viewer = self.member("viewer@example.test")
        with self.store.db.begin() as con:
            con.exec_driver_sql(
                "insert into project_grants (project, member) values (?, ?)",
                (self.project["id"], viewer["id"]),
            )
        self.say("Replaced the secret API key")
        self.say("Not answering: Auth", "problem")
        ref = self.project["ref"]
        self.assertEqual(
            [i["path"] for i in self.told(viewer)["items"][:2]],
            [f"/project?ref={ref}#services", f"/project?ref={ref}"],
        )

    def test_earlier_ones_come_a_page_at_a_time(self):
        for n in range(8):
            self.say("New user: user%d@example.test" % n)
            self.say("Start requested")
        first = self.told(most=5)
        self.assertEqual((len(first["items"]), first["more"], first["unread"]), (5, True, 9))
        rest = self.told(most=5, before=first["items"][-1]["id"])
        self.assertEqual((len(rest["items"]), rest["more"]), (4, False))
        self.assertEqual(rest["items"][-1]["message"], "All project service checks passed")
        seen = [i["id"] for i in first["items"] + rest["items"]]
        self.assertEqual(seen, sorted(set(seen), reverse=True))

    def test_a_catalog_from_before_the_bell_starts_with_the_last_day_as_news(self):
        long_ago = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat(timespec="seconds")
        with self.store.db.begin() as con:
            con.execute(events.update().values(time=long_ago))
        self.say("New user: ada@example.test")
        self.store.db.dispose()
        with self.store.db.begin() as con:
            con.exec_driver_sql("alter table members drop column seen_event")
        self.store.db.dispose()
        again = Store(self.store.root)
        self.addCleanup(again.db.dispose)
        with again.db.connect() as con:
            owner = con.execute(select(users)).mappings().one()
        told = notices.listing(again, owner)
        self.assertEqual((told["unread"], [i["unread"] for i in told["items"]]), (1, [True, False]))


class Now(Base):
    def test_what_needs_attention_is_read_at_this_moment(self):
        self.assertEqual(notices.alerts(self.store, [self.project | {"state": "ready"}]), [])
        self.live[self.project["ref"]] = status("degraded", ("auth", "storage"))
        found = notices.alerts(self.store, [self.project | {"state": "ready"}])
        self.assertEqual(
            found,
            [
                {
                    "key": "project:" + self.project["ref"],
                    "message": "Not answering: Auth, Storage",
                    "project": {"ref": self.project["ref"], "name": "Trial"},
                    "path": "/project?ref=" + self.project["ref"] + "#services",
                }
            ],
        )
        self.live[self.project["ref"]] = status("stopped")
        self.assertEqual(
            notices.alerts(self.store, [self.project | {"state": "ready"}])[0]["message"],
            "Its services are stopped",
        )
        failed = self.project | {"state": "failed", "step": "Port 24000 is taken."}
        self.assertEqual(notices.alerts(self.store, [failed])[0]["message"], "Port 24000 is taken.")
        # A paused project is as its owner left it.
        self.assertEqual(notices.alerts(self.store, [self.project | {"state": "paused"}]), [])

    def test_docker_or_the_worker_being_away_is_said_once_for_all(self):
        down = UP | {"docker": False, "reason": "Docker Desktop is not running."}
        with patch.object(notices, "host_status", lambda root, **kwargs: (down, None)):
            found = notices.alerts(self.store, [self.project | {"state": "ready"}])
        self.assertEqual([(a["key"], a["message"]) for a in found], [("docker", "Docker Desktop is not running.")])
        with patch.object(notices, "host_status", lambda root, **kwargs: (UP | {"worker": False}, {})):
            self.assertEqual(notices.alerts(self.store, [])[0]["key"], "worker")

    def test_the_count_as_a_picture(self):
        self.assertNotIn("<text", notices.badge(0, 0))
        self.assertNotIn("<circle", notices.badge(0, 0))
        self.assertIn(">3</text>", notices.badge(3, 0))
        self.assertIn(">9+</text>", notices.badge(40, 0))
        self.assertIn("#e5484d", notices.badge(2, 1))
        self.assertIn("<circle", notices.badge(0, 1))


class Watched(Base):
    def setUp(self):
        super().setUp()
        self.asked, self.users, self.keys = [], ("0", "2026-12-16 10:00:00.5+00", ""), []
        self.enterContext(patch.object(notices.apikeys, "kept", lambda path: self.keys))

    def answer(self, path, project, args, **more):
        self.asked.append((args, more["data"].decode()))
        if self.users is None:
            raise ProvisionError("The project's users could not be counted.")
        return "\t".join(self.users).encode() + b"\n"

    def look(self, now=1000):
        return notices.watch(self.store, now=now, run=self.answer)

    def new(self):
        return [m for m, _ in self.history() if m not in ("Project requested", "Starting project containers", "All project service checks passed")]

    def test_a_service_that_stops_answering_is_told_once_it_stays_down(self):
        ref = self.project["ref"]
        self.assertEqual(self.look(), 0)
        self.live[ref] = status("degraded", ("auth",))
        # A restart of a few seconds is not news.
        self.assertEqual(self.look(), 0)
        self.live[ref] = status("ready")
        self.assertEqual(self.look(), 0)
        self.live[ref] = status("degraded", ("auth",))
        self.look()
        self.assertEqual(self.look(), 1)
        self.assertEqual(self.history()[-1], ("Not answering: Auth", "problem"))
        # Said once, however long it lasts and whatever else joins it.
        self.live[ref] = status("degraded", ("auth", "rest"))
        self.assertEqual((self.look(), self.look()), (0, 0))
        self.live[ref] = status("ready")
        self.assertEqual(self.look(), 1)
        self.assertEqual(self.history()[-1], ("All services are answering again", "done"))
        self.assertEqual(self.look(), 0)

    def test_a_project_someone_paused_is_not_reported_as_down(self):
        ref = self.project["ref"]
        self.live[ref] = status("stopped")
        self.look()
        self.store.transition(self.project["id"], "paused", "Paused. Data, keys and settings are kept.")
        self.assertEqual((self.look(), self.look()), (0, 0))
        self.assertEqual(self.asked[1:], [])
        # Nor is one Docker cannot speak for.
        self.store.transition(self.project["id"], "ready", "All project service checks passed")
        self.live[ref] = status("unknown")
        self.assertEqual((self.look(), self.look()), (0, 0))

    def test_new_users_are_told_from_the_first_look_on(self):
        self.users = ("41", "2026-12-16 10:00:00.5+00", "old@example.test")
        self.assertEqual(self.look(), 0)
        args, sql = self.asked[0]
        self.assertIn("since=", args)
        self.assertIn("default_transaction_read_only=on", " ".join(args))
        self.assertIn("from auth.users", sql)
        self.users = ("1", "2026-12-16 10:05:00+00", "ada@example.test")
        self.assertEqual(self.look(), 1)
        self.assertIn("since=2026-12-16 10:00:00.5+00", self.asked[1][0])
        self.users = ("0", "2026-12-16 10:05:00+00", "")
        self.assertEqual(self.look(), 0)
        self.assertIn("since=2026-12-16 10:05:00+00", self.asked[2][0])
        self.users = ("1", "2026-12-16 10:06:00+00", "")
        self.look()
        self.users = ("2412", "2026-12-16 10:07:00+00", "last@example.test")
        self.look()
        self.assertEqual(
            self.new(),
            ["New user: ada@example.test", "New user: an anonymous visitor", "2,412 new users were added"],
        )
        told = self.told()["items"][0]
        self.assertEqual((told["area"], told["kind"]), ("Authentication", "info"))

    def test_a_database_that_does_not_answer_is_asked_again_next_time(self):
        self.look()
        self.users = None
        self.assertEqual(self.look(), 0)
        self.users = ("garbage", "", "")
        self.assertEqual(self.look(), 0)
        self.users = ("1", "2026-12-16 10:05:00+00", "ada@example.test")
        self.assertEqual(self.look(), 1)
        self.assertIn("since=2026-12-16 10:00:00.5+00", self.asked[-1][0])
        # Users are not counted while the project's services are not all up.
        self.live[self.project["ref"]] = status("degraded", ("rest",))
        before = len(self.asked)
        self.look()
        self.assertEqual(len(self.asked), before)

    def test_a_key_is_told_when_its_time_comes(self):
        self.keys = [
            {"id": "aa", "kind": "secret", "name": "Gone already", "ends": 500},
            {"id": "bb", "kind": "publishable", "name": "For the demo", "ends": 2000},
            {"id": "cc", "kind": "secret", "name": "Kept", "ends": None},
        ]
        self.assertEqual(self.look(now=1000), 0)
        self.assertEqual(self.look(now=1999), 0)
        self.assertEqual(self.look(now=2000), 1)
        self.assertEqual(self.look(now=3000), 0)
        self.assertEqual(self.new(), ['The publishable API key "For the demo" ended'])
        self.assertEqual(self.told()["items"][0]["area"], "API Keys")

    def test_nothing_is_kept_of_a_project_that_is_gone_and_nothing_asked_without_docker(self):
        self.look()
        kept = json.loads((self.store.root / notices.FILE).read_text())
        self.assertEqual(list(kept), [self.project["ref"]])
        self.store.forget(self.project["id"])
        self.look()
        self.assertEqual(json.loads((self.store.root / notices.FILE).read_text()), {})
        asked = len(self.asked)
        down = UP | {"docker": False, "reason": "Docker Desktop is not running."}
        with patch.object(notices, "host_status", lambda root, **kwargs: (down, None)):
            self.assertEqual(self.look(), 0)
        self.assertEqual(len(self.asked), asked)


class Routes(Base):
    def setUp(self):
        super().setUp()
        self.app = app_for(self.store)
        self.client = self.app.test_client()
        answer = self.client.post(
            "/api/login",
            json={"email": "owner@example.test", "password": self.password},
            headers={"Origin": "http://localhost"},
        )
        self.assertEqual(answer.status_code, 200, answer.get_data(as_text=True))
        self.csrf = self.client.get("/api/session").get_json()["csrf"]

    def seen(self, sent, **headers):
        return self.client.post(
            "/api/notifications/seen",
            json=sent,
            headers={"X-CSRF-Token": self.csrf, "Origin": "http://localhost"} | headers,
        )

    def test_only_for_someone_signed_in(self):
        other = self.app.test_client()
        self.assertEqual(other.get("/api/notifications").status_code, 401)
        self.assertEqual(other.get("/api/notifications/badge.svg").status_code, 401)
        self.assertEqual(self.seen({"upTo": 1}, **{"X-CSRF-Token": "wrong"}).status_code, 403)

    def test_the_list_what_is_new_and_marking_it_read(self):
        self.say("New user: ada@example.test")
        self.live[self.project["ref"]] = status("degraded", ("auth",))
        told = self.client.get("/api/notifications").get_json()
        self.assertEqual((told["unread"], len(told["items"]), told["more"]), (2, 2, False))
        self.assertEqual([a["message"] for a in told["alerts"]], ["Not answering: Auth"])
        picture = self.client.get("/api/notifications/badge.svg")
        self.assertEqual(picture.mimetype, "image/svg+xml")
        self.assertIn(">2</text>", picture.get_data(as_text=True))
        for wrong in ({}, {"upTo": "3"}, {"upTo": True}, {"upTo": -1}, [3]):
            self.assertEqual(self.seen(wrong).status_code, 400, wrong)
        self.assertEqual(self.seen({"upTo": told["newest"]}).get_json(), {"ok": True, "seen": told["newest"]})
        again = self.client.get("/api/notifications").get_json()
        self.assertEqual((again["unread"], [i["unread"] for i in again["items"]]), (0, [False, False]))
        # What needs attention stays until it is put right.
        self.assertIn("<circle", self.client.get("/api/notifications/badge.svg").get_data(as_text=True))
        older = self.client.get("/api/notifications?before=%d" % again["items"][-1]["id"]).get_json()
        self.assertEqual(older["items"], [])
        self.assertEqual(self.client.get("/api/notifications?before=x").status_code, 200)
