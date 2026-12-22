"""The console behind a domain: the public address setting, the cookie over
HTTPS, signing out on the server, sign-in limits per source address and the
lockout after wrong second-step codes. No Docker engine or project is used."""

import tempfile
import time
import unittest
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from velte import members, second
from velte.public import Public, from_environment
from velte.store import Store, console_sessions, users
from velte.web import app_for

DOMAIN = "console.example.test"
BACKEND = "http://127.0.0.1:7340"


def via_proxy(address="203.0.113.7", proto="https"):
    """What one proxy in front of Velte adds to a browser's request."""
    return {
        "X-Forwarded-For": address,
        "X-Forwarded-Proto": proto,
        "X-Forwarded-Host": DOMAIN,
        "Origin": "%s://%s" % (proto, DOMAIN),
    }


class Setting(unittest.TestCase):
    def test_unset_keeps_the_console_on_this_computer(self):
        self.assertIsNone(from_environment({}))
        self.assertIsNone(from_environment({"VELTE_PUBLIC_URL": "  "}))

    def test_an_https_domain_is_accepted(self):
        self.assertEqual(
            from_environment({"VELTE_PUBLIC_URL": "https://Console.Example.test/"}),
            Public("https://console.example.test", "console.example.test", 1),
        )
        self.assertEqual(
            from_environment(
                {"VELTE_PUBLIC_URL": "https://console.example.test:8443", "VELTE_PROXY_HOPS": "2"}
            ),
            Public("https://console.example.test:8443", "console.example.test", 2),
        )

    def test_anything_else_stops_velte_from_starting(self):
        for value in (
            "http://console.example.test",
            "console.example.test",
            "https://console.example.test/velte",
            "https://console.example.test/?a=1",
            "https://user:pw@console.example.test",
            "https://*.example.test",
            "https://localhost",
            "https://127.0.0.1",
            "https://[::1]",
            "https://console.example.test:99999",
        ):
            with self.assertRaises(ValueError, msg=value):
                from_environment({"VELTE_PUBLIC_URL": value})
        for hops in ("0", "6", "one", "-1"):
            with self.assertRaises(ValueError, msg=hops):
                from_environment(
                    {"VELTE_PUBLIC_URL": "https://console.example.test", "VELTE_PROXY_HOPS": hops}
                )


class Console(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name))
        self.addCleanup(self.store.db.dispose)
        self.secret = uuid4().hex
        self.store.add_user("owner@example.test", self.secret, "Test", "owner")
        self.store.add_user("dev@example.test", self.secret, "Test", "developer")
        self.public = Public("https://" + DOMAIN, DOMAIN, 1)
        self.app = app_for(self.store, public_address=self.public)

    def member(self, email="owner@example.test"):
        with self.store.db.connect() as con:
            return con.execute(select(users).where(users.c.email == email)).mappings().one()

    def login(self, client=None, email="owner@example.test", password=None, address="203.0.113.7", **more):
        client = client or self.app.test_client()
        answer = client.post(
            "/api/login",
            json={"email": email, "password": password or self.secret, **more},
            headers=via_proxy(address),
            base_url=BACKEND,
        )
        return client, answer

    def get(self, client, path, **headers):
        return client.get(path, headers={**via_proxy(), **headers}, base_url=BACKEND)

    # ---- the address and the cookie ------------------------------------

    def test_over_https_the_cookie_is_secure_and_locked_to_the_domain(self):
        client, answer = self.login()
        self.assertEqual(answer.status_code, 200, answer.json)
        cookie = answer.headers["Set-Cookie"]
        self.assertTrue(cookie.startswith("__Host-velte_console="), cookie)
        for part in ("Secure", "HttpOnly", "Path=/", "SameSite=Strict"):
            self.assertIn(part, cookie)
        self.assertNotIn("Domain=", cookie)
        self.assertEqual(answer.headers["Strict-Transport-Security"], "max-age=31536000")
        self.assertEqual(self.get(client, "/api/session").status_code, 200)

    def test_plain_http_on_the_domain_is_sent_to_https(self):
        client = self.app.test_client()
        page = client.get("/projects?x=1", headers=via_proxy(proto="http"), base_url=BACKEND)
        self.assertEqual(page.status_code, 308)
        self.assertEqual(page.headers["Location"], "https://%s/projects?x=1" % DOMAIN)
        refused = client.post(
            "/api/login",
            json={"email": "owner@example.test", "password": self.secret},
            headers=via_proxy(proto="http"),
            base_url=BACKEND,
        )
        self.assertEqual(refused.status_code, 403)
        self.assertNotIn("Set-Cookie", refused.headers)

    def test_other_names_are_refused_and_this_computer_still_works(self):
        client = self.app.test_client()
        other = client.get(
            "/api/session", headers={**via_proxy(), "X-Forwarded-Host": "evil.example.test"}, base_url=BACKEND
        )
        self.assertEqual(other.status_code, 400)
        local = client.post(
            "/api/login",
            json={"email": "owner@example.test", "password": self.secret},
            base_url=BACKEND,
        )
        self.assertEqual(local.status_code, 200)
        self.assertTrue(local.headers["Set-Cookie"].startswith("velte_console="))
        self.assertNotIn("Secure", local.headers["Set-Cookie"])

    def test_a_write_from_another_origin_is_refused(self):
        client, answer = self.login()
        csrf = self.get(client, "/api/session").json["csrf"]
        seen = client.post(
            "/api/notifications/seen",
            json={},
            headers={**via_proxy(), "X-CSRF-Token": csrf, "Origin": "https://evil.example.test"},
            base_url=BACKEND,
        )
        self.assertEqual(seen.status_code, 403)
        ok = client.post(
            "/api/notifications/seen",
            json={},
            headers={**via_proxy(), "X-CSRF-Token": csrf},
            base_url=BACKEND,
        )
        self.assertNotEqual(ok.status_code, 403, ok.json)

    def test_without_the_setting_the_domain_is_not_accepted(self):
        local = app_for(self.store).test_client()
        answer = local.post(
            "/api/login",
            json={"email": "owner@example.test", "password": self.secret},
            headers=via_proxy(),
            base_url=BACKEND,
        )
        self.assertIn(answer.status_code, (400, 403))
        self.assertNotIn("Set-Cookie", answer.headers)
        rebound = local.get("/api/session", base_url="http://" + DOMAIN)
        self.assertEqual(rebound.status_code, 400)

    # ---- signing out ---------------------------------------------------

    def test_a_copied_cookie_stops_working_after_sign_out(self):
        client, answer = self.login()
        self.assertEqual(answer.status_code, 200)
        value = client.get_cookie("__Host-velte_console", domain="127.0.0.1").value
        copy = self.app.test_client()
        copy.set_cookie("__Host-velte_console", value, domain="127.0.0.1")
        self.assertEqual(self.get(copy, "/api/session").status_code, 200)
        csrf = self.get(client, "/api/session").json["csrf"]
        out = client.post(
            "/api/logout", json={}, headers={**via_proxy(), "X-CSRF-Token": csrf}, base_url=BACKEND
        )
        self.assertEqual(out.status_code, 200)
        self.assertEqual(self.get(copy, "/api/session").status_code, 401)
        # Each sign-in is its own: the other browser of the same member stays in.
        other, _ = self.login()
        again, _ = self.login()
        csrf = self.get(again, "/api/session").json["csrf"]
        again.post("/api/logout", json={}, headers={**via_proxy(), "X-CSRF-Token": csrf}, base_url=BACKEND)
        self.assertEqual(self.get(other, "/api/session").status_code, 200)

    def test_a_cookie_from_before_this_change_must_sign_in_again(self):
        client, _ = self.login()
        self.assertEqual(self.get(client, "/api/session").status_code, 200)
        with self.store.db.begin() as con:
            con.execute(console_sessions.delete())
        self.assertEqual(self.get(client, "/api/session").status_code, 401)

    def test_removing_a_member_ends_their_sign_ins(self):
        dev, answer = self.login(email="dev@example.test")
        self.assertEqual(answer.status_code, 200)
        dev_id = self.member("dev@example.test")["id"]
        members.remove(self.store, self.member(), dev_id)
        self.assertEqual(self.get(dev, "/api/session").status_code, 401)
        with self.store.db.connect() as con:
            left = con.execute(select(console_sessions.c.member)).scalars().all()
        self.assertNotIn(dev_id, left)

    # ---- limits per source ---------------------------------------------

    def test_one_address_cannot_lock_a_member_out_from_everywhere(self):
        for _ in range(12):
            _, answer = self.login(password="wrong-" + uuid4().hex, address="198.51.100.1")
            self.assertEqual(answer.status_code, 401)
        _, answer = self.login(password="wrong", address="198.51.100.1")
        self.assertEqual(answer.status_code, 429)
        _, answer = self.login(address="198.51.100.1")
        self.assertEqual(answer.status_code, 429)
        _, answer = self.login(address="203.0.113.50")
        self.assertEqual(answer.status_code, 200, answer.json)

    def test_one_address_cannot_use_up_everyone_elses_budget(self):
        for n in range(100):
            _, answer = self.login(email="nobody%d@example.test" % n, password="x", address="198.51.100.2")
            self.assertEqual(answer.status_code, 401)
        _, answer = self.login(email="dev@example.test", address="198.51.100.2")
        self.assertEqual(answer.status_code, 429)
        _, answer = self.login(email="dev@example.test", address="203.0.113.51")
        self.assertEqual(answer.status_code, 200, answer.json)

    def test_many_addresses_together_are_still_limited_per_member(self):
        for n in range(60):
            _, answer = self.login(password="wrong", address="192.0.2.%d" % (n // 10 + 1))
            self.assertEqual(answer.status_code, 401, n)
        _, answer = self.login(password="wrong", address="192.0.2.200")
        self.assertEqual(answer.status_code, 429)


class SecondStepLockout(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name))
        self.addCleanup(self.store.db.dispose)
        self.secret = uuid4().hex
        self.store.add_user("owner@example.test", self.secret, "Test", "owner")
        self.app = app_for(self.store)
        client = self.app.test_client()
        client.post("/api/login", json={"email": "owner@example.test", "password": self.secret})
        headers = {"X-CSRF-Token": client.get("/api/session").json["csrf"]}
        start = client.post("/api/second/start", json={"password": self.secret}, headers=headers)
        self.assertEqual(start.status_code, 200)
        done = client.post("/api/second/confirm", json={"code": self.code()}, headers=headers)
        self.assertEqual(done.status_code, 200)
        self.recovery = done.json["recovery"]

    def member(self):
        with self.store.db.connect() as con:
            return con.execute(select(users)).mappings().one()

    def code(self, offset=0):
        return second.code_at(self.member()["second"], int(time.time() // 30) + offset)

    def login(self, app=None, **more):
        return (app or self.app).test_client().post(
            "/api/login", json={"email": "owner@example.test", "password": self.secret, **more}
        )

    def test_ten_wrong_codes_stop_codes_being_checked_even_after_a_restart(self):
        for n in range(9):
            answer = self.login(code="%06d" % n)
            self.assertEqual(answer.status_code, 401, n)
        tenth = self.login(code="000009")
        self.assertEqual(tenth.status_code, 429)
        self.assertIn("15 minutes", tenth.json["error"])
        stored = self.member()
        self.assertEqual(stored["second_misses"], 10)
        self.assertGreater(stored["second_wait"], time.time() + 14 * 60)
        # The right code and a recovery code are not checked while waiting,
        # and a fresh console (a restart) keeps the wait.
        self.assertEqual(self.login(code=self.code(1)).status_code, 429)
        restarted = app_for(self.store)
        self.assertEqual(self.login(restarted, code=self.code(1)).status_code, 429)
        self.assertEqual(self.login(restarted, code=self.recovery[0]).status_code, 429)
        # Once the wait is over the right code works and the count starts again.
        with self.store.db.begin() as con:
            con.execute(users.update().values(second_wait=int(time.time()) - 1))
        self.assertEqual(self.login(restarted, code=self.code(1)).status_code, 200)
        self.assertEqual((self.member()["second_misses"], self.member()["second_wait"]), (0, 0))

    def test_the_wait_doubles_for_each_further_ten(self):
        with self.store.db.begin() as con:
            con.execute(users.update().values(second_misses=19))
        answer = self.login(code="000000")
        self.assertEqual(answer.status_code, 429)
        self.assertIn("30 minutes", answer.json["error"])

    def test_a_correct_code_resets_the_count(self):
        for n in range(5):
            self.assertEqual(self.login(code="%06d" % n).status_code, 401)
        self.assertEqual(self.member()["second_misses"], 5)
        self.assertEqual(self.login(code=self.code(1)).status_code, 200)
        self.assertEqual(self.member()["second_misses"], 0)


if __name__ == "__main__":
    unittest.main()


# ---- Projects behind a domain ---------------------------------------------------

from unittest.mock import patch  # noqa: E402

import yaml  # noqa: E402

from velte import authdata, runtime, signin  # noqa: E402
from velte.public import project_template  # noqa: E402

PROJECTS = {"VELTE_PROJECT_URL": "https://{ref}.api.example.test"}


class ProjectSetting(unittest.TestCase):
    def test_unset_keeps_projects_on_this_computer(self):
        self.assertIsNone(project_template({}))
        project = {"id": 1, "ref": "a" * 20}
        with patch.dict("os.environ", {"VELTE_PROJECT_URL": ""}):
            self.assertEqual(runtime.public_url(project), runtime.url(project))

    def test_a_template_with_the_reference_is_accepted(self):
        self.assertEqual(
            project_template({"VELTE_PROJECT_URL": "https://{ref}.api.example.test:443/"}),
            "https://{ref}.api.example.test",
        )
        with patch.dict("os.environ", PROJECTS):
            self.assertEqual(
                runtime.public_url({"id": 1, "ref": "abc"}), "https://abc.api.example.test"
            )

    def test_anything_else_is_refused(self):
        for raw in (
            "http://{ref}.api.example.test",
            "https://api.example.test",
            "https://api.example.test/{ref}",
            "https://{ref}.{ref}.example.test",
            "https://{ref}.test",
            "https://u@{ref}.api.example.test",
            "https://{ref}.api.example.test/path",
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                project_template({"VELTE_PROJECT_URL": raw})


class ProjectAddresses(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.project = {"id": 3, "ref": "c" * 20, "name": "Shop"}
        local = runtime.url(self.project)
        self.lines = [
            "SUPABASE_PUBLIC_URL=" + local,
            "SITE_URL=" + local,
            "API_EXTERNAL_URL=" + local + "/auth/v1",
            "OTHER=" + local,
        ]

    def test_new_projects_are_given_the_public_address(self):
        with patch.dict("os.environ", PROJECTS):
            text = runtime.project_env("API_EXTERNAL_URL=http://localhost:8000/auth/v1\n", self.project)
        values = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
        public = "https://" + self.project["ref"] + ".api.example.test"
        self.assertEqual(values["SUPABASE_PUBLIC_URL"], public)
        self.assertEqual(values["SITE_URL"], public)
        self.assertEqual(values["API_EXTERNAL_URL"], public + "/auth/v1")

    def test_existing_projects_follow_the_setting_both_ways(self):
        public = "https://" + self.project["ref"] + ".api.example.test"
        with patch.dict("os.environ", PROJECTS):
            moved = runtime.addressed(self.path, self.project, self.lines)
        self.assertEqual(
            moved[:3],
            ["SUPABASE_PUBLIC_URL=" + public, "SITE_URL=" + public,
             "API_EXTERNAL_URL=" + public + "/auth/v1"],
        )
        self.assertEqual(moved[3], self.lines[3])
        with patch.dict("os.environ", {"VELTE_PROJECT_URL": ""}):
            back = runtime.addressed(self.path, self.project, moved)
        self.assertEqual(back, self.lines)

    def test_a_site_url_set_by_hand_is_kept(self):
        lines = list(self.lines)
        lines[1] = "SITE_URL=https://shop.example.test"
        with patch.dict("os.environ", PROJECTS):
            moved = runtime.addressed(self.path, self.project, lines)
        self.assertEqual(moved[1], "SITE_URL=https://shop.example.test")
        self.assertTrue(moved[0].endswith(".api.example.test"))


class StudioStaysLocal(unittest.TestCase):
    def setUp(self):
        self.plugin = runtime.brand_plugin({"id": 1, "ref": "abc", "name": "x"})
        self.entry = runtime.ENTRY_ROUTE

    def test_studio_answers_nothing_that_came_through_a_proxy(self):
        for text in (self.plugin, self.entry):
            self.assertIn('get_header("x-forwarded-for")', text)
            self.assertIn('get_header("forwarded")', text)
        # The guard comes before anything else Studio's route does.
        access = self.plugin.index("access:")
        self.assertLess(access, self.plugin.index("x-forwarded-for"))
        self.assertLess(self.plugin.index("x-forwarded-for"), self.plugin.index('get_header("accept")'))

    def test_studio_cannot_be_framed_or_changed_from_another_site(self):
        self.assertIn('"X-Frame-Options", "SAMEORIGIN"', self.plugin)
        self.assertIn("frame-ancestors 'self'", self.plugin)
        self.assertIn('kong.request.get_header("origin")', self.plugin)
        self.assertIn("sec-fetch-site", self.plugin)

    def test_the_guard_stays_when_the_brand_script_cannot_be_used(self):
        with patch.object(runtime, "BASE", Path(tempfile.gettempdir()) / uuid4().hex):
            plugin = runtime.brand_plugin({"id": 1, "ref": "abc", "name": "x"})
        self.assertIn("x-forwarded-for", plugin)
        self.assertIn("X-Frame-Options", plugin)
        self.assertNotIn('get_header("accept")', plugin)

    def test_the_entry_sends_the_browser_on_to_this_computer_only_and_remembers_only_a_local_console(self):
        self.assertIn('["Location"] = to,', self.entry)
        # A full address, so the browser drops the sign-in it arrived with,
        # but only ever this computer's own: any other Host keeps the path.
        self.assertIn('host:match("^127%.0%.0%.1:%d+$") or host:match("^localhost:%d+$")', self.entry)
        self.assertIn('to = "http://" .. host .. to', self.entry)
        self.assertIn('home:match("^http://127%.0%.0%.1:%d+") == home', self.entry)
        self.assertNotIn("^https?://[%w%.%-]+", self.entry)
        script = (runtime.BASE / "runtime/studio-brand.js").read_text(encoding="utf8")
        self.assertIn("(127\\.0\\.0\\.1|localhost)", script)
        self.assertNotIn("$", script)

    def test_the_gateway_revision_moved_on(self):
        self.assertEqual(runtime.GATEWAY_REVISION, "19")


class ProjectLimits(unittest.TestCase):
    def services(self):
        return {"db": {}, "kong": {}, "rest": {"mem_limit": "2g"}, "auth": {"logging": {"driver": "local", "options": {"max-size": "1m"}}}}

    def test_every_service_gets_ceilings_and_log_rotation(self):
        services = self.services()
        self.assertTrue(runtime.limit_services(services))
        self.assertEqual(services["db"]["mem_limit"], "4g")
        self.assertEqual(services["db"]["pids_limit"], 4096)
        self.assertEqual(services["kong"]["mem_limit"], "1g")
        self.assertEqual(services["kong"]["logging"], {"driver": "json-file", "options": {"max-size": "10m", "max-file": "3"}})
        # What was set by hand stays.
        self.assertEqual(services["rest"]["mem_limit"], "2g")
        self.assertEqual(services["auth"]["logging"], {"driver": "local", "options": {"max-size": "1m"}})
        self.assertFalse(runtime.limit_services(services))

    def test_they_can_be_left_out(self):
        services = self.services()
        with patch.dict("os.environ", {"VELTE_PROJECT_LIMITS": "off"}):
            self.assertFalse(runtime.limit_services(services))
        self.assertEqual(services, self.services())

    def test_the_gateway_takes_the_address_the_proxy_saw(self):
        kong = {"environment": {"KONG_PLUGINS": "x"}}
        self.assertTrue(runtime.trust_proxy(kong))
        self.assertEqual(kong["environment"]["KONG_REAL_IP_HEADER"], "X-Forwarded-For")
        self.assertEqual(kong["environment"]["KONG_REAL_IP_RECURSIVE"], "off")
        self.assertFalse(runtime.trust_proxy(kong))

    def test_the_sample_bucket_takes_small_files_only(self):
        sql = (runtime.BASE / "runtime/demo.sql").read_text(encoding="utf8")
        self.assertIn("file_size_limit = 5242880", sql)
        self.assertNotIn("CREATE FUNCTION", sql.upper().replace("OR REPLACE ", ""))


class SignInDefaults(unittest.TestCase):
    def test_open_ended_addresses_are_refused(self):
        for bad in ("https://**", "https://*", "https://app.*", "https://*.com",
                    "https://**.example.com", "javascript://x%0aalert(1)", "https://me@evil.test"):
            with self.subTest(bad=bad), self.assertRaises(signin.SigninIssue):
                signin.checked("redirectUrls", [bad])
        for good in ("https://*.example.com/**", "http://localhost:3000/**",
                     "com.example.app://callback", "https://app.example.com"):
            with self.subTest(good=good):
                self.assertEqual(signin.checked("redirectUrls", [good]), [good])
        with self.assertRaises(signin.SigninIssue):
            signin.checked("siteUrl", "https://**")

    def test_an_application_cannot_be_sent_to_a_script_address(self):
        with self.assertRaises(authdata.AuthIssue):
            authdata.redirects(["javascript://x/%0aalert(1)"])
        self.assertEqual(authdata.redirects(["https://app.example.test/cb"]), ["https://app.example.test/cb"])

    def test_limits_by_address_are_turned_on_once_when_projects_go_public(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            self.assertFalse(signin.public_defaults(path))
            with patch.dict("os.environ", PROJECTS):
                self.assertTrue(signin.public_defaults(path))
                self.assertEqual(signin.own(path)["GOTRUE_RATE_LIMIT_HEADER"], signin.ADDRESS_HEADER)
                # Turned off later on the project's page: that choice stays.
                signin.write_own(path, {})
                self.assertFalse(signin.public_defaults(path))
                self.assertEqual(signin.own(path), {})


class BehindTheProxy(unittest.TestCase):
    """The real web server, with a request as the proxy sends it."""

    def answer(self, server, headers):
        import http.client
        import threading

        threading.Thread(target=server.run, daemon=True).start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", server.effective_port, timeout=10)
            conn.request("GET", "/sign-in", headers=headers)
            reply = conn.getresponse()
            status, location = reply.status, reply.getheader("Location")
            conn.close()
            return status, location
        finally:
            server.close()

    def test_an_https_visit_through_the_proxy_is_not_sent_round_again(self):
        from manage import console_server

        root = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, root, True)
        store = Store(root)
        self.addCleanup(store.db.dispose)
        public = Public("https://console.example.test", "console.example.test", 1)
        server = console_server(app_for(store, public_address=public), 0, public)
        status, location = self.answer(server, {
            "Host": "console.example.test",
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "console.example.test",
            "X-Forwarded-For": "203.0.113.9",
        })
        self.assertNotEqual(status, 308, location)

    def test_plain_http_on_the_domain_still_goes_to_https(self):
        from manage import console_server

        root = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, root, True)
        store = Store(root)
        self.addCleanup(store.db.dispose)
        public = Public("https://console.example.test", "console.example.test", 1)
        server = console_server(app_for(store, public_address=public), 0, public)
        status, location = self.answer(server, {
            "Host": "console.example.test",
            "X-Forwarded-Proto": "http",
            "X-Forwarded-Host": "console.example.test",
            "X-Forwarded-For": "203.0.113.9",
        })
        self.assertEqual((status, location), (308, "https://console.example.test/sign-in"))
