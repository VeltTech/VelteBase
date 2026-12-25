"""Studio at a project's public address, behind the console's sign-in.

The browser gets a one-use ticket from the console, never Studio's password;
nginx asks the console before every Studio request, with a key only it
holds. Signing out of the console ends Studio. No Docker engine is used."""

import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from sqlalchemy import update

from velte import studiogate
from velte.public import Public
from velte.store import Store, projects
from velte.web import app_for

DOMAIN = "console.example.test"
BACKEND = "http://127.0.0.1:7340"
TEMPLATE = "https://{ref}.database.example.test"


def via_proxy():
    return {
        "X-Forwarded-For": "203.0.113.7",
        "X-Forwarded-Proto": "https",
        "X-Forwarded-Host": DOMAIN,
        "Origin": "https://" + DOMAIN,
    }


class StudioGate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name))
        self.addCleanup(self.store.db.dispose)
        self.secret = uuid4().hex
        self.store.add_user("owner@example.test", self.secret, "Test", "owner")
        self.store.add_user("dev@example.test", self.secret, "Test", "developer")
        for name, value in (
            ("os.environ", {"VELTE_PROJECT_URL": TEMPLATE}),
        ):
            p = patch.dict(name, value)
            p.start()
            self.addCleanup(p.stop)
        for target, value in (
            ("velte.web.report", {"live": "ready", "reason": None}),
            ("velte.web.host_status", (None, None)),
            ("velte.web.project_settings", {"DASHBOARD_USERNAME": "supabase", "DASHBOARD_PASSWORD": "studio-pass"}),
        ):
            p = patch(target, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        self.app = app_for(self.store, public_address=Public("https://" + DOMAIN, DOMAIN, 1))
        made = self.store.create(self.store_member(), "Shop", uuid4().hex)
        self.ref = made["ref"]
        with self.store.db.begin() as con:
            con.execute(update(projects).where(projects.c.ref == self.ref).values(state="ready"))
        self.key = (Path(tmp.name) / studiogate.KEY_FILE).read_text().strip()
        self.nginx = {"X-Velte-Gate": self.key, "X-Velte-Project": self.ref}

    def store_member(self, email="owner@example.test"):
        from sqlalchemy import select
        from velte.store import users

        with self.store.db.connect() as con:
            return con.execute(select(users).where(users.c.email == email)).mappings().one()

    def console(self, email="owner@example.test"):
        client = self.app.test_client()
        answer = client.post(
            "/api/login", json={"email": email, "password": self.secret},
            headers=via_proxy(), base_url=BACKEND,
        )
        self.assertEqual(answer.status_code, 200, answer.json)
        csrf = client.get("/api/session", headers=via_proxy(), base_url=BACKEND).json["csrf"]
        return client, {**via_proxy(), "X-CSRF-Token": csrf}

    def ticket(self, client, headers):
        answer = client.post("/api/projects/%s/studio" % self.ref, json={}, headers=headers, base_url=BACKEND)
        self.assertEqual(answer.status_code, 200, answer.get_data(as_text=True))
        return answer.json

    def enter(self, opened, to="/project/default/editor", headers=None):
        query = parse_qs(urlsplit(opened).query)
        studio = self.app.test_client()
        answer = studio.get(
            "/studio-gate/enter", query_string={"ticket": query["ticket"][0], "to": to},
            headers=self.nginx if headers is None else headers, base_url=BACKEND,
        )
        return studio, answer

    def check(self, studio):
        return studio.get("/studio-gate/check", headers=self.nginx, base_url=BACKEND)

    def test_console_window_allows_only_this_projects_studio_origin(self):
        url = "/studio?ref=" + self.ref
        client = self.app.test_client()
        self.assertEqual(client.get(url, headers=via_proxy(), base_url=BACKEND).status_code, 404)
        with patch("velte.web.project_template", return_value="https://{ref}." + DOMAIN):
            self.app = app_for(self.store, public_address=Public("https://" + DOMAIN, DOMAIN, 1))
        client, headers = self.console()
        def get(path):
            return client.get(path, headers=headers, base_url=BACKEND)
        for path in ("/studio", "/studio?ref=invalid", url + "%3B%20*", "/"):
            response = get(path)
            self.assertNotIn("frame-src", response.headers["Content-Security-Policy"])
            if path != "/":
                self.assertEqual(response.status_code, 404)
            response.close()
        answer = get(url)
        self.assertEqual(answer.status_code, 200)
        policy = answer.headers["Content-Security-Policy"]
        self.assertIn("frame-ancestors 'none'", policy)
        self.assertEqual(policy.split("frame-src ")[1], "https://" + self.ref + "-studio." + DOMAIN)
        self.assertNotIn(b"ticket=", answer.data)
        answer.close()
        self.assertEqual(client.get(url, base_url=BACKEND).status_code, 404)
        with patch("velte.web.report", return_value=dict(live="ready", healthy=11, total=11, reason=None)), \
             patch("velte.web.project_settings", return_value={"ANON_KEY": "demo"}):
            self.assertTrue(get("/api/projects/" + self.ref).json["studioInApp"])

    def test_sidebar_preference_is_host_only_and_requires_a_good_ticket(self):
        client, headers = self.console()
        for mode in ("wide", "compact", "hover", "unknown"):
            opened = self.ticket(client, headers)["open"]
            ticket = parse_qs(urlsplit(opened).query)["ticket"][0]
            studio = self.app.test_client()
            def enter():
                return studio.get("/studio-gate/enter", base_url=BACKEND, headers=self.nginx,
                                  query_string={"ticket": ticket, "rail": mode})
            cookies = enter().headers.getlist("Set-Cookie")
            if mode == "unknown":
                self.assertEqual(len(cookies), 1)
            else:
                self.assertIn("velte_rail=" + mode + ";", cookies[1])
                self.assertIn("Secure", cookies[1])
                self.assertNotIn("Domain=", cookies[1])
            self.assertFalse(enter().headers.getlist("Set-Cookie"))

    def test_the_browser_gets_a_ticket_and_never_the_password(self):
        client, headers = self.console()
        given = self.ticket(client, headers)
        self.assertNotIn("password", given)
        self.assertNotIn("username", given)
        self.assertIsNone(given["entry"])
        self.assertTrue(given["open"].startswith("https://%s-studio.database.example.test/velte-studio/enter?ticket=" % self.ref))

    def test_the_ticket_signs_studio_in_once_and_nginx_gets_the_password(self):
        client, headers = self.console()
        opened = self.ticket(client, headers)["open"]
        studio, answer = self.enter(opened)
        self.assertEqual(answer.status_code, 302)
        policy = answer.headers["Content-Security-Policy"]
        self.assertIn("frame-ancestors https://" + DOMAIN + ";", policy)
        self.assertNotIn("frame-ancestors 'none'", policy)
        self.assertEqual(answer.headers["Location"], "https://%s-studio.database.example.test/project/default/editor" % self.ref)
        cookie = answer.headers["Set-Cookie"]
        for part in ("__Host-velte_studio=", "Secure", "HttpOnly", "Path=/", "SameSite=Lax"):
            self.assertIn(part, cookie)
        self.assertNotIn("Domain=", cookie)
        said = self.check(studio)
        self.assertEqual(said.status_code, 204)
        self.assertEqual(
            said.headers["X-Velte-Authorization"],
            "Basic " + base64.b64encode(b"supabase:studio-pass").decode(),
        )
        # Used once: a second visit with the same ticket goes to the console.
        again, answer = self.enter(opened)
        self.assertEqual(answer.status_code, 302)
        self.assertEqual(answer.headers["Location"], "https://%s/project?ref=%s" % (DOMAIN, self.ref))
        self.assertNotIn("Set-Cookie", answer.headers)

    def test_only_nginx_can_ask(self):
        client, headers = self.console()
        opened = self.ticket(client, headers)["open"]
        for wrong in ({}, {"X-Velte-Project": self.ref}, {"X-Velte-Gate": "x" * 43, "X-Velte-Project": self.ref}):
            studio, answer = self.enter(opened, headers=wrong)
            self.assertEqual(answer.status_code, 404, wrong)
        studio, answer = self.enter(opened)
        self.assertEqual(answer.status_code, 302)
        # Through the console's own domain, with the browser's own headers.
        asked = studio.get("/studio-gate/check", headers=via_proxy(), base_url=BACKEND)
        self.assertEqual(asked.status_code, 404)

    def test_a_ticket_is_for_one_project(self):
        client, headers = self.console()
        opened = self.ticket(client, headers)["open"]
        other = dict(self.nginx, **{"X-Velte-Project": "b" * 20})
        studio, answer = self.enter(opened, headers=other)
        self.assertNotIn("Set-Cookie", answer.headers)
        studio, answer = self.enter(opened)
        self.assertEqual(studio.get("/studio-gate/check", headers=other, base_url=BACKEND).status_code, 401)

    def test_signing_out_of_the_console_ends_studio(self):
        client, headers = self.console()
        studio, _ = self.enter(self.ticket(client, headers)["open"])
        self.assertEqual(self.check(studio).status_code, 204)
        client.post("/api/logout", json={}, headers=headers, base_url=BACKEND)
        # Within 10 seconds the last answer may still be remembered.
        later = studiogate.clock() + studiogate.REMEMBER_SECONDS + 1
        with patch.object(studiogate, "clock", lambda: later):
            self.assertEqual(self.check(studio).status_code, 401)

    def test_no_cookie_no_studio(self):
        self.assertEqual(self.app.test_client().get("/studio-gate/check", headers=self.nginx, base_url=BACKEND).status_code, 401)

    def test_only_studio_pages_on_the_same_address(self):
        for to, expected in (
            ("/project/default/sql/new", "/project/default/sql/new"),
            ("//evil.example/x", "/project/default"),
            ("/\\evil.example", "/project/default"),
            ("https://evil.example/", "/project/default"),
            ("/a b", "/project/default"),
            (None, "/project/default"),
        ):
            self.assertEqual(studiogate.safe_path(to), expected, to)

    def test_on_this_computer_studio_opens_as_before(self):
        client = self.app.test_client()
        client.post("/api/login", json={"email": "owner@example.test", "password": self.secret}, base_url=BACKEND)
        csrf = client.get("/api/session", base_url=BACKEND).json["csrf"]
        given = client.post(
            "/api/projects/%s/studio" % self.ref, json={}, headers={"X-CSRF-Token": csrf}, base_url=BACKEND
        ).json
        self.assertNotIn("open", given)
        self.assertEqual(given["password"], "studio-pass")


if __name__ == "__main__":
    unittest.main()
