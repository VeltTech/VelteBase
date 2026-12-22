"""The parts of Authentication that are not settings: the applications that
sign people in through a project, and the audit trail.

The sign-in service and the database are stood in for. What matters here is
what Velte asks them, what it refuses before asking, that a secret is handed
over once and never listed, and who may read and change what. The gateway's
open addresses and the menu added to the database tools are checked as text."""

import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select
import yaml

from velte import authdata, runtime
from velte.runtime import ProvisionError
from velte.store import Store, events, users
from velte.web import app_for


class Service:
    """The sign-in service's administration of OAuth applications."""

    def __init__(self):
        self.on, self.apps, self.asked, self.down = True, {}, [], False

    def __call__(self, root, project, method, tail, body=None):
        self.asked.append((method, tail.split("?")[0], body))
        if self.down:
            raise authdata.AuthTrouble("The project's sign-in service did not answer.")
        if not self.on:
            return 404, {"error_code": "feature_disabled", "msg": "OAuth server is disabled"}
        key = tail.split("?")[0].strip("/").split("/")[0]
        if method == "GET" and not key:
            return 200, ({"clients": list(self.apps.values())} if self.apps else {})
        if method == "POST" and not key:
            made = {
                "client_id": "%08x-0000-4000-8000-%012x" % (len(self.apps) + 1, len(self.asked)),
                "client_name": body["client_name"],
                "client_type": body["client_type"],
                "redirect_uris": body["redirect_uris"],
                "registration_type": "manual",
                "created_at": "2026-12-16T10:00:%02dZ" % len(self.apps),
            }
            self.apps[made["client_id"]] = made
            secret = {"client_secret": "first-secret"} if body["client_type"] == "confidential" else {}
            return 201, made | secret
        if key not in self.apps:
            return 404, {"msg": "client not found"}
        if method == "GET":
            return 200, self.apps[key]
        if method == "POST" and tail.endswith("/regenerate_secret"):
            return 200, self.apps[key] | {"client_secret": "second-secret"}
        if method == "DELETE":
            del self.apps[key]
            return 204, {}
        return 405, {}


class Base(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name))
        self.addCleanup(self.store.db.dispose)
        self.password = uuid4().hex
        self.store.add_user("owner@example.test", self.password, "Test", "owner")
        with self.store.db.connect() as con:
            self.owner = con.execute(select(users)).mappings().one()
        self.project = self.store.create(self.owner, "Trial", uuid4().hex)
        self.store.transition(self.project["id"], "ready", "Ready")
        self.project = dict(self.project) | {"state": "ready"}
        self.ref = self.project["ref"]
        self.service = Service()
        self.enterContext(patch.object(authdata, "ask", self.service))

    def add(self, name="Field Reports", uris=("https://app.example.test/cb",), kind="confidential"):
        return authdata.add(self.store.root, self.project, name, list(uris), kind)

    def refused(self, *given, **named):
        with self.assertRaises(authdata.AuthIssue) as caught:
            self.add(*given, **named)
        return str(caught.exception)


class Apps(Base):
    def test_the_list_says_when_the_server_is_off(self):
        self.service.on = False
        self.assertEqual(
            authdata.apps(self.store.root, self.project),
            {"on": False, "apps": [], "most": 200},
        )
        self.assertIn("Turn the OAuth server on first", self.refused())
        self.service.on = True
        self.assertEqual(authdata.apps(self.store.root, self.project)["apps"], [])

    def test_what_cannot_be_registered_is_refused_before_the_service_is_asked(self):
        for wrong, words in (
            ({"name": "  "}, "Give the application a name"),
            ({"name": "x" * 121}, "120 characters"),
            ({"uris": ()}, "at least one redirect address"),
            ({"uris": ("app.example.test/cb",)}, "Write it in full"),
            ({"uris": ("com.example.app:/cb",)}, "Write it in full"),
            ({"uris": ("https://app.example.test/cb#part",)}, "Write it in full"),
            ({"uris": tuple("https://a.example.test/%d" % n for n in range(11))}, "10 redirect"),
            ({"kind": "secretive"}, "can keep a secret"),
        ):
            self.assertIn(words, self.refused(**wrong))
        self.assertEqual([a for a in self.service.asked if a[0] != "GET"], [])

    def test_a_secret_is_handed_over_once_and_never_listed(self):
        app, secret = self.add(uris=("https://app.example.test/cb", " com.example.app://callback "))
        self.assertEqual(secret, "first-secret")
        self.assertEqual(app["redirects"], ["https://app.example.test/cb", "com.example.app://callback"])
        self.assertEqual((app["kind"], app["registered"]), ("confidential", "manual"))
        self.assertNotIn("secret", " ".join(app))
        listing = authdata.apps(self.store.root, self.project)
        self.assertNotIn("first-secret", json.dumps(listing))
        again, fresh = authdata.new_secret(self.store.root, self.project, app["id"])
        self.assertEqual((again["id"], fresh), (app["id"], "second-secret"))
        # One that cannot keep a secret gets none, and cannot be given one.
        phone, none = self.add("Phone App", ("com.example.phone://done",), "public")
        self.assertEqual(none, "")
        with self.assertRaises(authdata.AuthIssue) as caught:
            authdata.new_secret(self.store.root, self.project, phone["id"])
        self.assertIn("no secret", str(caught.exception))
        names = [a["name"] for a in authdata.apps(self.store.root, self.project)["apps"]]
        self.assertEqual(names, ["Phone App", "Field Reports"])  # newest first

    def test_removing_and_what_is_no_longer_there(self):
        app, _ = self.add()
        self.assertEqual(authdata.remove(self.store.root, self.project, app["id"])["name"], "Field Reports")
        self.assertEqual(self.service.apps, {})
        for gone in (app["id"], "../../admin/users", 7, None):
            with self.assertRaises(authdata.AuthIssue) as caught:
                authdata.remove(self.store.root, self.project, gone)
            self.assertIn("no longer in the list", str(caught.exception))
        # Nothing but a well-formed ID ever becomes part of an address.
        self.assertFalse([a for a in self.service.asked if ".." in a[1]])


class Audit(Base):
    def read(self, rows="[]", total="0", **asked):
        seen = {}

        def compose(path, project, args, **more):
            seen["args"], seen["sql"] = args, more["data"].decode("utf8")
            return (rows + "\n" + total + "\n").encode("utf8")

        with patch.object(authdata, "compose", compose):
            return authdata.audit(self.store.root, self.project, **asked), seen

    def test_it_is_read_without_writing_and_with_nothing_of_the_request_in_it(self):
        entry = {"id": "1", "at": "2026-12-16T10:00:00.000Z", "action": "login", "actor": "a@example.test"}
        answer, seen = self.read(json.dumps([entry]), "249", most=50, before=1797415200.5)
        told = entry | {"address": "", "agent": "", "where": ""}
        self.assertEqual(answer, {"entries": [told], "total": 249, "most": 200})
        self.assertIn("PGOPTIONS=-c default_transaction_read_only=on", seen["args"])
        self.assertIn("most=50", seen["args"])
        self.assertIn("before=1797415200.500", seen["args"])
        self.assertEqual(seen["sql"].split("select count")[0], authdata.AUDIT)
        self.assertNotIn("1797415200", seen["sql"])

    def test_what_is_asked_for_is_checked_first(self):
        for wrong in ({"most": 0}, {"most": 201}, {"most": True}, {"before": -1}, {"before": "now"}):
            with self.assertRaises(authdata.AuthIssue):
                self.read(**wrong)

    def test_a_database_that_does_not_answer_is_trouble_not_a_mistake(self):
        def compose(*args, **more):
            raise ProvisionError("no")

        with patch.object(authdata, "compose", compose):
            with self.assertRaises(authdata.AuthTrouble):
                authdata.audit(self.store.root, self.project)
        with self.assertRaises(authdata.AuthTrouble):
            self.read("not json", "x")


class From(Base):
    """Where an audit entry came from. The sign-in service's log and Docker
    are stood in for."""

    OLD, NEW = "0a0a0a0a-0000-4000-8000-00000000000a", "0b0b0b0b-0000-4000-8000-00000000000b"

    def setUp(self):
        super().setUp()
        self.path = runtime.directory(self.store.root, self.project)
        self.path.mkdir(parents=True, exist_ok=True)
        self.log, self.whole, self.read = {}, True, []
        gateway = authdata.ipaddress.ip_address("172.22.0.1")
        net = authdata.ipaddress.ip_network("172.22.0.0/16")

        def said(path, name, since, timeout):
            self.read.append(since)
            return dict(self.log), self.whole

        for name, stand_in in (
            ("said", said),
            ("container", lambda path, project, run: "abcdef012345"),
            ("network", lambda path, project, name: [(gateway, net)]),
        ):
            self.enterContext(patch.object(authdata, name, stand_in))

    def entries(self):
        return [
            {"id": self.NEW, "at": "2026-12-16T10:00:07.500Z", "address": ""},
            {"id": self.OLD, "at": "2026-12-16T09:00:00.000Z", "address": ""},
        ]

    def test_it_is_read_from_the_log_once_and_kept(self):
        self.log = {self.NEW: ["172.22.0.1", "Mozilla/5.0 Chrome/131.0 Safari/537.36"]}
        new, old = authdata.placed(self.path, self.project, self.entries())
        self.assertEqual(
            (new["address"], new["where"], new["agent"][:11]), ("172.22.0.1", "computer", "Mozilla/5.0")
        )
        self.assertEqual((old["address"], old["where"], old["agent"]), ("", "", ""))
        # The log is read from just before the oldest entry that is not known.
        self.assertEqual(self.read, ["2026-12-16T08:59:55Z"])
        # The log starts again with the service. What was read stays, and an
        # entry the whole log did not hold is not looked for again.
        self.log = {}
        new, old = authdata.placed(self.path, self.project, self.entries())
        self.assertEqual((new["address"], new["where"]), ("172.22.0.1", "computer"))
        self.assertEqual(len(self.read), 1)
        self.assertEqual(authdata.remembered(self.path)[self.OLD], None)

    def test_a_log_that_was_not_read_to_its_end_settles_nothing(self):
        self.whole = False
        authdata.placed(self.path, self.project, self.entries())
        self.assertEqual(authdata.remembered(self.path), {})
        authdata.placed(self.path, self.project, self.entries())
        self.assertEqual(len(self.read), 2)

    def test_this_computer_a_service_of_the_project_and_anywhere_else(self):
        found = authdata.network(self.path, self.project, "x")
        for address, wanted in (
            ("172.22.0.1", "computer"),
            ("127.0.0.1", "computer"),
            ("172.22.0.9", "project"),
            ("203.0.113.7", ""),
            ("not an address", ""),
        ):
            self.assertEqual(authdata.where(address, found), wanted, address)

    def test_only_so_many_are_kept_and_a_spoiled_file_is_no_trouble(self):
        seen = {"%032d" % n: ["127.0.0.1", ""] for n in range(authdata.FROM_MOST + 5)}
        authdata.remember(self.path, seen)
        kept = authdata.remembered(self.path)
        self.assertEqual(len(kept), authdata.FROM_MOST)
        self.assertIn("%032d" % (authdata.FROM_MOST + 4), kept)
        (self.path / authdata.FROM_FILE).write_text("{not json", encoding="utf8")
        self.assertEqual(authdata.remembered(self.path), {})

    def test_keeping_before_a_restart_is_never_in_the_way(self):
        def broken(*args, **more):
            raise ProvisionError("no")

        authdata.keep(self.path, self.project, broken)
        authdata.keep(self.path, self.project, lambda *a, **k: b"nonsense")
        self.assertEqual(self.read, [])
        row = {"id": self.NEW, "at": "2026-12-16T10:00:07.500Z", "address": ""}
        self.log = {self.NEW: ["172.22.0.1", "node"]}
        authdata.keep(
            self.path, self.project, lambda *a, **k: (json.dumps([row]) + "\n1\n").encode()
        )
        self.assertEqual(authdata.remembered(self.path)[self.NEW], ["172.22.0.1", "node"])


class Routes(Base):
    def setUp(self):
        super().setUp()
        self.app = app_for(self.store)
        self.client = self.sign_in("owner@example.test", self.password)
        self.address = f"/api/projects/{self.ref}/authentication/"

    def sign_in(self, email, password):
        client = self.app.test_client()
        answer = client.post(
            "/api/login",
            json={"email": email, "password": password},
            headers={"Origin": "http://localhost"},
        )
        self.assertEqual(answer.status_code, 200, answer.get_data(as_text=True))
        client.csrf = client.get("/api/session").get_json()["csrf"]
        return client

    def post(self, sent, client=None):
        client = client or self.client
        return client.post(
            self.address + "apps",
            json=sent,
            headers={"X-CSRF-Token": client.csrf, "Origin": "http://localhost"},
        )

    def history(self):
        with self.store.db.connect() as con:
            return list(con.scalars(select(events.c.message).order_by(events.c.id)))

    def member(self, role):
        password = uuid4().hex
        email = role + "@example.test"
        self.store.add_user(email, password, "Test", role)
        with self.store.db.begin() as con:
            member = con.execute(select(users.c.id).where(users.c.email == email)).scalar()
            con.exec_driver_sql(
                "insert into project_grants (project, member) values (?, ?)",
                (self.project["id"], member),
            )
        return self.sign_in(email, password)

    def test_registering_gives_the_secret_once_and_the_activity_none(self):
        self.assertEqual(self.app.test_client().get(self.address + "apps").status_code, 401)
        made = self.post(
            {"action": "add", "name": "Field Reports", "kind": "confidential",
             "redirects": ["https://app.example.test/cb"]}
        )
        self.assertEqual(made.status_code, 200, made.get_data(as_text=True))
        told = made.get_json()
        self.assertEqual(told["made"]["secret"], "first-secret")
        self.assertEqual([a["name"] for a in told["apps"]], ["Field Reports"])
        self.assertNotIn("first-secret", json.dumps(told["apps"]))
        listed = self.client.get(self.address + "apps").get_json()
        self.assertNotIn("secret", json.dumps(listed))
        app = told["made"]["id"]
        fresh = self.post({"action": "secret", "id": app}).get_json()
        self.assertEqual(fresh["made"]["secret"], "second-secret")
        self.assertEqual(self.post({"action": "remove", "id": app}).get_json()["apps"], [])
        said = self.history()[-3:]
        self.assertEqual(
            said,
            [
                'Registered the OAuth application "Field Reports"',
                'Made a new secret for the OAuth application "Field Reports"',
                'Removed the OAuth application "Field Reports"',
            ],
        )
        self.assertNotIn("secret\"", " ".join(self.history()))

    def test_a_refusal_says_why_and_trouble_is_not_blamed_on_the_person(self):
        before = self.history()
        answer = self.post({"action": "add", "name": "X", "kind": "public", "redirects": ["nope"]})
        self.assertEqual(answer.status_code, 400)
        self.assertIn("Write it in full", answer.get_data(as_text=True))
        self.assertEqual(self.post({"action": "rename"}).status_code, 400)
        self.service.on = False
        off = self.post({"action": "add", "name": "X", "kind": "public", "redirects": ["https://x.example.test/"]})
        self.assertEqual(off.status_code, 400)
        self.assertIn("Turn the OAuth server on first", off.get_data(as_text=True))
        self.assertEqual(self.client.get(self.address + "apps").get_json()["on"], False)
        self.service.down = True
        self.assertEqual(self.client.get(self.address + "apps").status_code, 503)
        self.assertEqual(self.history(), before)

    def test_who_may_read_and_change(self):
        viewer, developer = self.member("viewer"), self.member("developer")
        add = {"action": "add", "name": "Theirs", "kind": "public", "redirects": ["https://x.example.test/"]}
        self.assertEqual(viewer.get(self.address + "apps").status_code, 200)
        self.assertEqual(self.post(add, viewer).status_code, 403)
        self.assertEqual(self.service.apps, {})
        self.assertEqual(self.post(add, developer).status_code, 200)
        with patch.object(authdata, "audit", lambda *a: {"entries": [], "total": 0, "most": 200}):
            self.assertEqual(viewer.get(self.address + "audit").status_code, 403)
            self.assertEqual(developer.get(self.address + "audit").status_code, 200)
            self.assertEqual(self.client.get(self.address + "audit?most=many").status_code, 400)
        # Someone with no access to the project is told nothing about it.
        password = uuid4().hex
        self.store.add_user("other@example.test", password, "Test", "developer")
        stranger = self.sign_in("other@example.test", password)
        self.assertEqual(stranger.get(self.address + "apps").status_code, 404)
        self.assertEqual(stranger.get(self.address + "audit").status_code, 404)
        self.store.transition(self.project["id"], "paused", "Paused")
        self.assertEqual(self.client.get(self.address + "apps").status_code, 409)
        self.assertEqual(self.post(add).status_code, 409)
        self.assertEqual(self.client.get(self.address + "audit").status_code, 409)


class Gateway(TestCase):
    def test_the_oauth_addresses_ask_for_no_key_and_nothing_else_is_opened(self):
        added = yaml.safe_load("services:\n" + runtime.ENTRY_ROUTE)["services"]
        open_ = {s["name"]: s for s in added if s["name"].startswith("velte-oauth-")}
        self.assertEqual(len(open_), len(runtime.OAUTH_OPEN))
        for name, (outer, inner) in runtime.OAUTH_OPEN.items():
            service = open_["velte-oauth-" + name]
            self.assertEqual(service["url"], "http://auth:9999" + inner)
            self.assertEqual(service["routes"][0]["paths"], [outer])
            self.assertTrue(service["routes"][0]["strip_path"])
            self.assertEqual([p["name"] for p in service["plugins"]], ["cors"])
            # Only the standard's own addresses: never the administration.
            self.assertTrue(inner.startswith(("/oauth/", "/.well-known/")), inner)
            self.assertNotIn("admin", outer + inner)
        paths = [o for o, _ in runtime.OAUTH_OPEN.values()]
        self.assertEqual(len(paths), len(set(paths)))

    def test_storage_lists_s3_under_configuration_on_both_sides(self):
        script = (runtime.BASE / "runtime/studio-brand.js").read_text(encoding="utf8")
        page = (runtime.BASE / "ui/src/components/project/storage-settings.tsx").read_text(
            encoding="utf8"
        )
        view = (runtime.BASE / "ui/src/components/project/project-view.tsx").read_text(
            encoding="utf8"
        )
        # Studio's menu gets Configuration > S3, which opens Velte's page, and
        # Studio's own S3 page (it asks Supabase's hosted service) sends there.
        self.assertIn('"&view=storage&page=s3"', script)
        self.assertIn('heading.textContent = "Configuration"', script)
        self.assertIn('name.textContent = "S3"', script)
        self.assertIn('"/project/default/storage/s3"', script)
        self.assertIn("storageMenu();", script)
        # Velte's page: the same menu, and the same two sections.
        self.assertIn('"&view=storage&page=s3"', page)
        for words in ('heading="Manage"', 'heading="Configuration"', "S3 Configuration",
                      '"Connection"', '"Access keys"', '"Endpoint"', '"Region"',
                      "S3 protocol connection"):
            self.assertIn(words, page)
        self.assertIn('view === "storage"', view)
        self.assertNotIn("$", script)

    def test_the_tools_get_the_same_authentication_menu_as_velte(self):
        script = (runtime.BASE / "runtime/studio-brand.js").read_text(encoding="utf8")
        pages = (runtime.BASE / "ui/src/components/project/auth-settings.tsx").read_text(encoding="utf8")
        for name in (
            "OAuth Apps", "Emails", "Sign In / Providers", "Passkeys", "OAuth Server",
            "Sessions", "Rate Limits", "Multi-Factor", "URL Configuration",
            "Attack Protection", "Auth Hooks", "Audit Logs", "Performance",
        ):
            self.assertIn('"' + name + '"', script)
            self.assertIn('"' + name + '"', pages)
        for page in (
            "apps", "emails", "signin", "passkeys", "oauth", "sessions", "limits",
            "mfa", "urls", "protection", "hooks", "audit", "performance",
        ):
            self.assertIn('["' + page + '", ', script)
            self.assertRegex(pages, r'\[\s*"' + page + '",')
        self.assertIn("&view=auth&page=", script)
        # The bell, with its count drawn by the console.
        self.assertIn("data-velte-bell", script)
        self.assertIn('"/api/notifications/badge.svg"', script)
        self.assertIn('"&notifications=open"', script)
        # The gateway gives up on a script holding any of these.
        self.assertNotIn("$", script)
        self.assertTrue(runtime.brand_plugin({"ref": "abc"}))
