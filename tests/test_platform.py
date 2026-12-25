import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from velte.store import Store, events, grants, projects, users
from velte.web import app_for
from velte.runtime import (
    ProvisionError,
    directory,
    ports,
    project_env,
    refresh,
    scoped_compose,
    work_once,
)


class Platform(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        url = os.environ.get("VELTE_TEST_DATABASE_URL")
        if url:
            # Own a disposable schema rather than modifying an existing catalog.
            schema = "pilot_test_" + uuid4().hex
            admin = create_engine(url)
            with admin.begin() as db:
                db.execute(text("CREATE SCHEMA " + schema))

            def cleanup():
                with admin.begin() as conn:
                    conn.execute(text("DROP SCHEMA " + schema + " CASCADE"))
                admin.dispose()

            cls.addClassCleanup(cleanup)
            url = make_url(url).update_query_dict(
                {"options": "-csearch_path=" + schema}
            )
        cls.store = Store(cls.tmp.name, url)
        cls.addClassCleanup(cls.store.db.dispose)
        cls.app = app_for(cls.store)
        cls.secret = uuid4().hex
        for user, org, role in [
            ("owner", "Velte", "owner"),
            ("dev", "Velte", "developer"),
            ("view", "Velte", "viewer"),
            ("foreign", "Outside", "owner"),
        ]:
            cls.store.add_user(user + "@example.test", cls.secret, org, role)

    def login(self, who):
        client = self.app.test_client()
        self.assertEqual(
            client.post(
                "/api/login",
                json=dict(email=who + "@example.test", password=self.secret),
            ).status_code,
            200,
        )
        headers = {
            "X-CSRF-Token": client.get("/api/session").json["csrf"],
            "Idempotency-Key": uuid4().hex,
        }
        return client, headers

    def test_boundaries_and_assignment(self):
        owner, headers = self.login("owner")
        ref = owner.post(
            "/api/projects", json={"name": "Gallery Demo"}, headers=headers
        ).json["ref"]
        view, vh = self.login("view")
        dev, dh = self.login("dev")
        foreign, fh = self.login("foreign")
        for c, h in ((view, vh), (dev, dh), (foreign, fh)):
            self.assertEqual(c.get("/api/projects/" + ref).status_code, 404)
            self.assertEqual(
                c.post(
                    "/api/projects/" + ref + "/studio", json={}, headers=h
                ).status_code,
                404,
            )
        self.assertEqual(
            foreign.post(
                "/api/projects/" + ref + "/retry", json={}, headers=fh
            ).status_code,
            404,
        )
        self.assertEqual(
            view.post("/api/projects", json={"name": "X"}, headers=vh).status_code, 403
        )
        with self.store.db.begin() as con:
            pid = con.scalar(select(projects.c.id).where(projects.c.ref == ref))
            uid = con.scalar(
                select(users.c.id).where(users.c.email == "view@example.test")
            )
            con.execute(grants.insert().values(project=pid, member=uid))
        self.assertEqual(view.get("/api/projects/" + ref).status_code, 200)
        self.assertEqual(
            view.post(
                "/api/projects/" + ref + "/studio", json={}, headers=vh
            ).status_code,
            403,
        )

    def test_parallel_idempotency(self):
        # Concurrent HTTP requests converge on the same committed project.
        with self.store.db.connect() as con:
            owner = (
                con.execute(select(users).where(users.c.email == "owner@example.test"))
                .mappings()
                .one()
            )
        key = uuid4().hex
        with ThreadPoolExecutor(max_workers=6) as pool:
            result = list(
                pool.map(
                    lambda _: self.store.create(owner, "Fleet Demo", key)["id"],
                    range(12),
                )
            )
        self.assertEqual(len(set(result)), 1)
        with self.assertRaises(ValueError):
            self.store.create(owner, "Different name", key)
        with self.store.db.connect() as con:
            self.assertEqual(
                len(
                    con.execute(
                        select(events).where(events.c.project == result[0])
                    ).all()
                ),
                1,
            )

    def test_login_csrf_validation_and_logout(self):
        owner, h = self.login("owner")
        self.assertEqual(self.app.test_client().get("/api/projects").status_code, 401)
        self.assertEqual(
            owner.post("/api/projects", json={"name": "X"}).status_code, 403
        )
        self.assertEqual(
            owner.post(
                "/api/projects",
                json={"name": "X"},
                headers={**h, "Origin": "https://outside.test"},
            ).status_code,
            403,
        )
        self.assertEqual(
            owner.post("/api/projects", json={"name": ""}, headers=h).status_code, 400
        )
        self.assertEqual(
            owner.post(
                "/api/projects",
                json={"name": "X"},
                headers={**h, "Idempotency-Key": "x"},
            ).status_code,
            400,
        )
        self.assertEqual(owner.post("/api/logout", json={}, headers=h).status_code, 200)
        self.assertEqual(owner.get("/api/session").status_code, 401)

    def test_worker_recovery_and_retry(self):
        c, h = self.login("dev")
        ref = c.post("/api/projects", headers=h, json={"name": "Retry demo"}).json[
            "ref"
        ]

        def unavailable(store, p):
            raise ProvisionError("Runtime unavailable")

        while work_once(self.store, unavailable):
            pass
        self.assertEqual(c.get("/api/projects/" + ref).json["state"], "failed")
        self.assertEqual(
            c.post("/api/projects/" + ref + "/retry", json={}, headers=h).status_code,
            200,
        )
        with self.store.db.begin() as con:
            con.execute(
                projects.update()
                .where(projects.c.ref == ref)
                .values(state="provisioning")
            )
        calls = []
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(
                pool.map(
                    lambda _: work_once(
                        self.store, lambda s, p: calls.append(p["ref"])
                    ),
                    range(2),
                )
            )
        self.assertEqual(calls, [ref])
        with self.store.db.connect() as con:
            self.assertEqual(
                con.scalar(select(projects.c.state).where(projects.c.ref == ref)),
                "ready",
            )

    def test_pause_resume_and_service_health(self):
        c, h = self.login("dev")
        ref = c.post("/api/projects", headers=h, json={"name": "Pause demo"}).json[
            "ref"
        ]
        path = "/api/projects/" + ref

        def post(action, client=c, headers=h):
            return client.post(path + "/" + action, json={}, headers=headers)

        # Nothing has been configured yet, so there are no services to report.
        report = c.get(path + "/services").json
        self.assertEqual(
            (report["available"], report["built"], report["services"]),
            (True, False, []),
        )
        # Only a Ready project can be paused; only a Failed one retried.
        self.assertEqual(post("pause").status_code, 409)

        def built(store, project):
            # Stands in for a real build: just the settings the console reads.
            folder = directory(store.root, project)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / ".env").write_text(project_env("", project) + "ANON_KEY=fixture-client-key\n")
            (folder / "compose.yml").write_text("services: {db: {}, kong: {}, studio: {}}")

        while work_once(self.store, built):
            pass
        snapshot = patch("velte.health.docker_snapshot", return_value={
            ref: dict.fromkeys(("db", "kong", "studio"), "healthy")
        })
        snapshot.start()
        self.addCleanup(snapshot.stop)
        ready = c.get(path).json
        self.assertEqual(ready["state"], "ready")
        self.assertEqual(ready["connection"]["anonKey"], "fixture-client-key")
        self.assertEqual(
            ready["connection"]["transactionPort"], ready["connection"]["poolPort"] + 1
        )
        self.assertEqual(post("retry").status_code, 409)
        self.assertEqual(post("pause").status_code, 200)
        self.assertEqual(c.get(path).json["state"], "pausing")
        # Asking twice is harmless, and nothing else may cut in.
        self.assertEqual(post("pause").status_code, 200)
        self.assertEqual(post("resume").status_code, 409)
        stopped = []
        while work_once(self.store, pauser=lambda s, p: stopped.append(p["ref"])):
            pass
        self.assertEqual(stopped, [ref])
        self.assertEqual(c.get(path).json["state"], "paused")
        self.assertNotIn("connection", c.get(path).json)
        self.assertEqual(post("resume").status_code, 200)
        detail = c.get(path).json
        self.assertEqual((detail["state"], detail["step"]), ("queued", "Start requested"))
        self.assertEqual(post("resume").status_code, 200)

        def broken(store, project):
            raise ProvisionError("Docker could not stop this project's services.")

        while work_once(self.store, built):
            pass
        self.assertEqual(post("pause").status_code, 200)
        while work_once(self.store, pauser=broken):
            pass
        self.assertEqual(c.get(path).json["state"], "failed")
        # Viewers can watch a granted project but never change it.
        view, vh = self.login("view")
        self.assertEqual(view.get(path).status_code, 404)
        self.assertEqual(post("pause", view, vh).status_code, 403)
        with self.store.db.begin() as con:
            pid = con.scalar(select(projects.c.id).where(projects.c.ref == ref))
            uid = con.scalar(
                select(users.c.id).where(users.c.email == "view@example.test")
            )
            con.execute(grants.insert().values(project=pid, member=uid))
        self.assertEqual(view.get(path + "/services").status_code, 200)
        for action in ("pause", "resume", "retry"):
            self.assertEqual(post(action, view, vh).status_code, 403)

    def test_console_pages_and_security_policy(self):
        from velte.web import SITE

        anonymous = self.app.test_client()
        html = {"Accept": "text/html"}
        # The sample app and every API route need a signed-in member.
        self.assertEqual(anonymous.get("/demo?ref=abc").status_code, 401)
        self.assertEqual(anonymous.get("/api/session").status_code, 401)
        self.assertEqual(anonymous.get("/demo/abc").status_code, 302)
        self.assertEqual(anonymous.get("/csp.json").status_code, 404)
        if not (SITE / "index.html").is_file():
            self.assertEqual(anonymous.get("/").status_code, 503)
            self.skipTest("The console interface is not built (ui/out).")
        for route in ("/", "/project?ref=abc", "/guide", "/settings"):
            response = anonymous.get(route, headers=html)
            self.assertEqual(response.status_code, 200, route)
            self.assertIn("text/html", response.content_type)
            policy = response.headers["Content-Security-Policy"]
            self.assertIn("style-src 'self';", policy)
            self.assertIn("script-src 'self' 'sha256-", policy)
            self.assertNotIn("unsafe", policy)
            self.assertNotIn("connect-src", policy)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            # The strict policy only works if the pages carry no inline styles.
            self.assertNotIn(b" style=", response.data)
            self.assertNotIn(b"<style", response.data)
            response.close()
        # Page data is requested with dots where the export uses folders.
        for data in SITE.rglob("__PAGE__.txt"):
            parts = data.relative_to(SITE).parts
            start = next(i for i, part in enumerate(parts) if part.startswith("__next."))
            asked = "/".join(parts[:start] + (".".join(parts[start:]),))
            answer = anonymous.get("/" + asked)
            self.assertEqual(answer.status_code, 200, asked)
            answer.close()
        missing = anonymous.get("/no-such-page", headers=html)
        self.assertEqual(missing.status_code, 404)
        self.assertIn(b"no page at this address", missing.data)
        missing.close()
        self.assertEqual(anonymous.get("/api/nothing").status_code, 401)
        asset = next((SITE / "_next" / "static").rglob("*.js"))
        served = anonymous.get("/" + asset.relative_to(SITE).as_posix())
        self.assertEqual(served.status_code, 200)
        self.assertIn("immutable", served.headers["Cache-Control"])
        served.close()
        # Only the sample app of a Ready project may reach that project.
        owner, h = self.login("owner")
        ref = owner.post("/api/projects", headers=h, json={"name": "Policy"}).json[
            "ref"
        ]
        self.assertEqual(owner.get("/demo?ref=" + ref).status_code, 403)
        while work_once(self.store, lambda s, p: None):
            pass
        page = owner.get("/demo?ref=" + ref)
        self.assertEqual(page.status_code, 200)
        self.assertRegex(
            page.headers["Content-Security-Policy"],
            r"connect-src 'self' http://127\.0\.0\.1:\d+ ws://127\.0\.0\.1:\d+$",
        )
        page.close()

    def test_pilot_verification_gate(self):
        from manage import check_ready_pair

        with self.store.db.connect() as con:
            owner = (
                con.execute(select(users).where(users.c.email == "owner@example.test"))
                .mappings()
                .one()
            )
        pair = [self.store.create(owner, name, uuid4().hex) for name in ("One", "Two")]
        refs = [p["ref"] for p in pair]
        calls = []

        def validate(s, rows):
            calls.append(tuple(p["ref"] for p in rows))

        check_ready_pair(self.store, refs, validate)
        self.assertEqual(calls, [])
        for p in pair:
            self.store.transition(p["id"], "ready", "Fixture available")
        check_ready_pair(self.store, refs, validate)
        check_ready_pair(self.store, refs, validate)
        self.assertEqual(len(calls), 1)
        self.store.transition(pair[0]["id"], "ready", "Fixture reprovisioned")

        def fail(s, rows):
            raise ProvisionError("Isolation not verified")

        # A partner whose services are stopped is no reason to fail a healthy
        # project: the check waits until both are really running.
        check_ready_pair(self.store, refs, fail, running=lambda s, p: False)
        with self.store.db.connect() as con:
            self.assertEqual(
                set(
                    con.scalars(
                        select(projects.c.state).where(projects.c.ref.in_(refs))
                    )
                ),
                {"ready"},
            )
        check_ready_pair(self.store, refs, fail, running=lambda s, p: True)
        with self.store.db.connect() as con:
            steps = list(
                con.scalars(select(projects.c.step).where(projects.c.ref.in_(refs)))
            )
        self.assertTrue(all("Reason: Isolation not verified" in s for s in steps))
        for p in pair:
            self.store.transition(p["id"], "ready", "Fixture reprovisioned")
        check_ready_pair(self.store, refs, fail)
        with self.store.db.connect() as con:
            self.assertEqual(
                list(
                    con.scalars(
                        select(projects.c.state).where(projects.c.ref.in_(refs))
                    )
                ),
                ["failed", "failed"],
            )


class Template(unittest.TestCase):
    def test_materialized_projects_retain_independent_secrets_on_retry(self):
        import yaml
        from velte.runtime import PIN, materialize, settings

        names = "kong db auth rest studio storage functions supavisor realtime".split()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template = root / "upstream" / PIN
            (template / "volumes" / "functions").mkdir(parents=True)
            (template / ".verified").write_text(PIN)
            (template / ".env.example").write_text(
                "API_EXTERNAL_URL=http://localhost:8000\n"
            )
            (template / "docker-compose.yml").write_text(
                yaml.safe_dump(
                    {"services": {s: {"image": "example/image:1"} for s in names}}
                )
            )
            a = dict(id=1, ref="a" * 20, name="Shop")
            b = dict(id=2, ref="b" * 20, name="Fleet")
            first = materialize(root, a)
            original = settings(first)
            other = materialize(root, b)
            self.assertEqual(settings(materialize(root, a)), original)
            self.assertNotEqual(
                settings(other)["POSTGRES_PASSWORD"], original["POSTGRES_PASSWORD"]
            )
            self.assertNotEqual(
                yaml.safe_load((first / "compose.yml").read_text())["name"],
                yaml.safe_load((other / "compose.yml").read_text())["name"],
            )
            self.assertTrue(
                (other / "volumes/functions/pilot-status/index.ts").is_file()
            )
            # Studio shows the project by its own name, and a project made
            # before that was the case is brought up to date when it starts,
            # without touching its keys.
            self.assertEqual(original["STUDIO_DEFAULT_PROJECT"], "'Shop'")
            refresh(first, dict(a, name="Bruce's shop"))
            renamed = settings(first)
            self.assertEqual(renamed["STUDIO_DEFAULT_PROJECT"], "'Bruce’s shop'")
            self.assertEqual(
                renamed["POSTGRES_PASSWORD"], original["POSTGRES_PASSWORD"]
            )
            self.assertEqual(len(renamed), len(original))

    def test_studio_opens_from_a_clean_address(self):
        import contextlib
        import yaml
        import velte.runtime as runtime
        from manage import upgrade_running
        from velte.runtime import PIN, materialize, opens_in_place, upgrade

        names = "kong db auth rest studio storage functions supavisor realtime".split()
        secret = uuid4().hex
        gateway = (
            "services:\n  - name: auth-v1\n    url: http://auth:9999/\n"
            "  ## Protected Dashboard - catch all remaining routes\n"
            "  - name: dashboard\n    url: http://studio:3000/\n"
            "    routes:\n      - name: dashboard-all\n        paths:\n          - /\n"
            "    plugins:\n      - name: cors\n      - name: basic-auth\n"
            "        config:\n          hide_credentials: true\n"
        )
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            store = Store(tmp)
            # Closed before the folder is removed, or Windows keeps it locked.
            stack.callback(store.db.dispose)
            store.add_user("o@example.test", secret, "Velte", "owner")
            with store.db.connect() as con:
                member = dict(con.execute(select(users)).mappings().first())
            root = store.root
            template = root / "upstream" / PIN
            (template / "volumes" / "api").mkdir(parents=True)
            (template / "volumes" / "functions").mkdir()
            (template / ".verified").write_text(PIN)
            (template / ".env.example").write_text(
                "API_EXTERNAL_URL=http://x\nOPENAI_API_KEY=sk-proj-xxxxxxxx\n"
            )
            (template / "volumes/api/kong.yml").write_text(gateway)
            (template / "docker-compose.yml").write_text(
                yaml.safe_dump(
                    {"services": {s: {"image": "example/image:1"} for s in names}}
                )
            )
            ref = store.create(member, "Shop", "k1")["ref"]
            with store.db.connect() as con:
                project = dict(
                    con.execute(select(projects).where(projects.c.ref == ref))
                    .mappings()
                    .one()
                )
            # A new project's gateway takes the sign-in on its own route, ahead
            # of the catch-all dashboard route.
            folder = materialize(root, project)
            made = (folder / "volumes/api/kong.yml").read_text()
            # The template's made-up assistant key is never passed on.
            self.assertIn("OPENAI_API_KEY=\n", (folder / ".env").read_text())
            self.assertEqual(made.count("_comment: 'Velte:"), 1)
            self.assertLess(made.index("velte-open"), made.index("name: dashboard"))
            self.assertIn("http://auth:9999/", made)
            kong = yaml.safe_load((folder / "compose.yml").read_text())["services"][
                "kong"
            ]
            self.assertEqual(kong["environment"]["VELTE_GATEWAY_REVISION"], runtime.GATEWAY_REVISION)
            # Studio's own route also carries Velte's script: its mark, the
            # link back to all projects and the guide for documentation.
            loaded = yaml.safe_load(made)
            studio = [s for s in loaded["services"] if s["name"] == "dashboard"][0]
            self.assertEqual(
                [plugin["name"] for plugin in studio["plugins"]],
                ["cors", "basic-auth", "post-function"],
            )
            script = studio["plugins"][2]["config"]["body_filter"][0]
            self.assertIn("All projects", script)
            self.assertIn('var REF = "' + ref + '"', script)
            self.assertIn("/guide#", script)
            # The gateway swaps $NAME for settings, so the script has none.
            self.assertNotIn("$", script)
            # Studio's menu is given the pages and icons of Velte's own menu,
            # and the same wide or narrow choice, so it does not change from
            # one tab to the next.
            for page in ("Logs", "API Keys", "Import data"):
                self.assertIn('"' + page + '"', script)
            for view in ("&view=logs", "&view=keys", "&view=import"):
                self.assertIn(view, script)
            self.assertIn("velte_rail=", script)
            menu = (
                Path(__file__).parents[1] / "ui/src/components/shell.tsx"
            ).read_text(encoding="utf8")
            prefs = (Path(__file__).parents[1] / "ui/src/lib/sidebar.ts").read_text(encoding="utf8")
            self.assertIn("velte_rail=", prefs)
            for label in ("Expanded", "Collapsed", "Expand on hover"):
                self.assertIn(label, menu)
            for name in (
                "Project Overview", "Table Editor", "SQL Editor", "Database",
                "Authentication", "Storage", "Edge Functions", "Realtime",
                "Advisors", "Observability", "Integrations", "Project Settings",
            ):
                self.assertIn(name, script)
                self.assertIn(name, menu)
            entry = [s for s in loaded["services"] if s["name"] == "velte-open"][0]
            self.assertEqual(entry["plugins"][0]["name"], "basic-auth")
            assets, = [s for s in loaded["services"] if s["name"] == "velte-studio-assets"]
            self.assertEqual(assets["routes"][0]["methods"], ["GET", "HEAD"])
            self.assertEqual(assets["routes"][0]["paths"], ["/favicon.ico", "/favicon/manifest.json"])
            self.assertNotIn("studio", assets["url"])
            reply = assets["plugins"][0]["config"]["access"][0]
            self.assertIn((runtime.BASE / "ui/src/app/icon.svg").read_text().strip(), reply)
            self.assertIn('return kong.response.exit(404, "")', reply)
            self.assertIn('application/manifest+json', reply)
            self.assertEqual(runtime.gateway_text(made.replace(runtime.STUDIO_ASSETS, ""), project), made)
            self.assertIn("velte_home=", entry["plugins"][1]["config"]["access"][0])
            # Writing it again changes nothing.
            self.assertFalse(runtime.write_gateway(folder, project))
            # It only counts once the gateway has started with it.
            self.assertFalse(opens_in_place(folder))

            # A project made by an earlier version has neither.
            (folder / "volumes/api/kong.yml").write_text(gateway)
            old = yaml.safe_load((folder / "compose.yml").read_text())
            del old["services"]["kong"]["environment"]["VELTE_GATEWAY_REVISION"]
            (folder / "compose.yml").write_text(yaml.safe_dump(old, sort_keys=False))
            store.transition(
                project["id"], "ready", "All project service checks passed"
            )
            calls = []
            real = runtime.compose
            runtime.compose = lambda path, proj, args, **kw: calls.append(args)
            self.addCleanup(setattr, runtime, "compose", real)

            # Stopped services are left alone; the project updates when started.
            upgrade_running(store, running=lambda s, p: False)
            self.assertEqual(calls, [])
            self.assertFalse(opens_in_place(folder))
            upgrade_running(store, running=lambda s, p: True)
            # First the audit trail is read, to keep where its entries came
            # from: the sign-in service's log starts again with the service.
            self.assertEqual([call[0] for call in calls], ["exec", "up"])
            self.assertIn("default_transaction_read_only=on", " ".join(calls[0]))
            self.assertEqual(calls[1][:2], ["up", "-d"])
            self.assertTrue(opens_in_place(folder))
            again = (folder / "volumes/api/kong.yml").read_text()
            self.assertEqual(again.count("_comment: 'Velte:"), 1)
            with store.db.connect() as con:
                said = [m for (m,) in con.execute(select(events.c.message))]
            self.assertIn(
                "Gateway updated. Studio now shows Velte and links back to all projects.",
                said,
            )
            self.assertEqual(again.count("Velte: begin Studio additions"), 1)
            # Nothing is done twice.
            self.assertFalse(upgrade(store, project))
            upgrade_running(store, running=lambda s, p: True)
            self.assertEqual(len(calls), 2)

            # A project made before the made-up key was dropped loses it on
            # its update, while a real key would be kept.
            env = folder / ".env"
            env.write_text(env.read_text() + "OPENAI_API_KEY=sk-proj-xxxxxxxxxxxx\n")
            runtime.refresh(folder, project)
            self.assertNotIn("sk-proj-x", env.read_text())
            env.write_text(
                env.read_text().replace("OPENAI_API_KEY=\n", "OPENAI_API_KEY=sk-real-1\n")
            )
            runtime.refresh(folder, project)
            self.assertIn("OPENAI_API_KEY=sk-real-1", env.read_text())

            # A gateway started by the previous version still opens tools in
            # this tab while it waits for its update, and then gets it.
            (folder / ".velte-gateway").write_text("2")
            self.assertTrue(opens_in_place(folder))
            upgrade_running(store, running=lambda s, p: True)
            self.assertEqual([call[0] for call in calls], ["exec", "up"] * 2)
            self.assertEqual((folder / ".velte-gateway").read_text(), runtime.GATEWAY_REVISION)
            latest = (folder / "volumes/api/kong.yml").read_text()
            self.assertEqual(latest.count("_comment: 'Velte:"), 1)
            self.assertEqual(latest.count("Velte: begin Studio additions"), 1)

            # The console is told where to send the browser.
            client = app_for(store).test_client()
            client.post(
                "/api/login",
                json={"email": "o@example.test", "password": secret},
            )
            headers = {"X-CSRF-Token": client.get("/api/session").json["csrf"]}
            snapshot = patch("velte.health.docker_snapshot", return_value={
                ref: dict.fromkeys(old["services"], "healthy")
            })
            snapshot.start()
            self.addCleanup(snapshot.stop)
            answer = client.post(
                "/api/projects/" + ref + "/studio", json={}, headers=headers
            ).json
            self.assertEqual(answer["entry"], "/velte-open")
            (folder / ".velte-gateway").unlink()
            answer = client.post(
                "/api/projects/" + ref + "/studio", json={}, headers=headers
            ).json
            self.assertIsNone(answer["entry"])

            # A gateway that will not restart leaves the project Failed, with
            # the reason, instead of pretending to be fine.
            def broken(path, proj, args, **kw):
                raise ProvisionError("The project's gateway did not restart.")

            runtime.compose = broken
            (folder / "volumes/api/kong.yml").write_text(gateway)
            upgrade_running(store, running=lambda s, p: True)
            with store.db.connect() as con:
                state = con.scalar(
                    select(projects.c.state).where(projects.c.ref == ref)
                )
            self.assertEqual(state, "failed")

    def test_separate_keys_and_authentic_signatures(self):
        def env(i):
            return dict(
                v.split("=", 1)
                for v in project_env(
                    "API_EXTERNAL_URL=http://localhost:8000/auth/v1",
                    dict(id=i, ref=str(i), name="Project " + str(i)),
                ).splitlines()
            )

        a, b = env(1), env(2)
        for k in (
            "JWT_SECRET",
            "ANON_KEY",
            "SERVICE_ROLE_KEY",
            "DASHBOARD_PASSWORD",
            "POSTGRES_PASSWORD",
            "VAULT_ENC_KEY",
        ):
            self.assertNotEqual(a[k], b[k])
        message, sig = a["ANON_KEY"].rsplit(".", 1)
        for config, expected in ((a, True), (b, False)):
            actual = (
                base64.urlsafe_b64encode(
                    hmac.digest(
                        config["JWT_SECRET"].encode(), message.encode(), hashlib.sha256
                    )
                )
                .decode()
                .rstrip("=")
            )
            self.assertEqual(hmac.compare_digest(actual, sig), expected)

    def test_networks_ports_and_persistent_volumes(self):
        import yaml

        cfg = {
            "services": {
                n: {"image": "example/image:1", "container_name": "demo-" + n}
                for n in "kong db auth rest studio storage functions supavisor realtime vector analytics".split()
            }
        }
        cfg["services"]["studio"]["depends_on"] = {
            "analytics": {"condition": "service_healthy"}
        }
        cfg["services"]["storage"]["volumes"] = ["./volumes/storage:/var/lib/storage:z"]
        cfg["services"]["db"]["volumes"] = [
            "./volumes/db/data:/var/lib/postgresql/data:Z"
        ]
        cfg = scoped_compose(cfg, dict(id=1, ref="abcd"))
        self.assertNotIn("vector", cfg["services"])
        self.assertEqual(
            cfg["services"]["kong"]["environment"]["KONG_NGINX_WORKER_PROCESSES"], "2"
        )
        self.assertNotIn("analytics", cfg["services"]["studio"]["depends_on"])
        self.assertTrue(
            all("container_name" not in s for s in cfg["services"].values())
        )
        self.assertTrue(
            all(
                port.startswith("127.0.0.1:")
                for s in cfg["services"].values()
                for port in s.get("ports", [])
            )
        )
        self.assertFalse(set(ports(1)) & set(ports(2)))
        self.assertIn("velte-pgdata", cfg["volumes"])
        if __import__("shutil").which("docker"):
            with tempfile.TemporaryDirectory() as d:
                f = Path(d) / "compose.yml"
                f.write_text(yaml.safe_dump(cfg))
                result = subprocess.run(
                    ["docker", "compose", "-f", str(f), "config", "--quiet"],
                    capture_output=True,
                )
                self.assertEqual(
                    result.returncode, 0, result.stderr.decode(errors="replace")
                )
