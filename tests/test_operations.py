"""Operational regressions. No Docker engine or existing project is touched."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select

from manage import check_ready_pair
from velte import runtime
from velte.health import worker_heartbeat, worker_online
from velte.store import Store, users, projects, events
from velte.web import app_for


class Operations(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root)
        self.addCleanup(self.store.db.dispose)
        self.secret = uuid4().hex
        self.store.add_user("test@example.test", self.secret, "Test", "owner")
        with self.store.db.connect() as con:
            self.owner = con.execute(select(users)).mappings().one()
        self.app = app_for(self.store)
        self.client, self.headers = self.login()
        self.p = self.create("Test")
        self.folder = runtime.directory(self.root, self.p)
        self.path = "/api/projects/" + self.p["ref"]
        self.engine = {
            self.p["ref"]: dict.fromkeys(["db", "studio", "kong"], "healthy")
        }
        docker = patch("velte.health.docker_snapshot", return_value=self.engine)
        self.mock = docker.start()
        self.addCleanup(docker.stop)

    def login(self):
        client = self.app.test_client()
        answer = client.post(
            "/api/login", json={"email": self.owner["email"], "password": self.secret}
        )
        self.assertEqual(answer.status_code, 200)
        return client, {"X-CSRF-Token": client.get("/api/session").json["csrf"]}

    def create(self, name):
        return self.store.create(self.owner, name, uuid4().hex)

    def setup_files(self):
        self.folder.mkdir(parents=True)
        (self.folder / "compose.yml").write_text(
            "services: {db: {}, studio: {}, kong: {}}"
        )
        (self.folder / ".env").write_text(runtime.project_env("", self.p))
        self.store.transition(
            self.p["id"], "ready", "All project service checks passed"
        )

    def test_live_outage_degraded_stopped_recovery_and_no_secrets(self):
        self.setup_files()

        def overview():
            response = self.client.get("/api/overview")
            self.assertNotIn(b"anonKey", response.data)
            self.assertNotIn(b"password", response.data)
            self.assertEqual(response.json["projects"][0]["state"], "ready")
            return response.json["projects"][0]["live"]

        self.assertEqual(overview(), "ready")
        self.assertEqual(self.mock.call_count, 1)
        self.mock.side_effect = runtime.ProvisionError("Docker is unavailable.")
        self.assertEqual(overview(), "unknown")
        self.assertNotIn("connection", self.client.get(self.path).json)
        self.assertEqual(
            self.client.post(
                self.path + "/studio", headers=self.headers, json={}
            ).status_code,
            409,
        )
        self.mock.side_effect = None
        self.engine[self.p["ref"]]["db"] = "unhealthy"
        self.assertEqual(overview(), "degraded")
        self.engine.clear()
        self.assertEqual(overview(), "stopped")
        self.engine[self.p["ref"]] = dict.fromkeys(["db", "studio", "kong"], "healthy")
        self.assertIn("connection", self.client.get(self.path).json)

    def test_delayed_dashboard_cannot_grant_studio_access(self):
        self.setup_files()

        def slow(*, background, force):
            if background:
                raise runtime.PendingDocker((0, 1800000000, self.engine))
            raise runtime.ProvisionError(runtime.DOCKER_TIMEOUT)

        self.mock.side_effect = slow
        project = self.client.get(self.path).json
        self.assertEqual(project["host"]["dockerStatus"], "delayed")
        self.assertEqual(project["host"]["lastConfirmed"], 1800000000)
        self.assertEqual(project["services"]["healthy"], 3)
        denied = self.client.post(self.path + "/studio", headers=self.headers, json={})
        self.assertEqual(denied.status_code, 409)
        self.assertNotIn(b"password", denied.data)

    def test_host_resources_only_appear_for_owners(self):
        facts = dict(cpus=2, load=1.25, availableMiB=2048, totalMiB=7936)
        with patch("velte.web.host_resources", return_value=facts) as resources:
            self.assertEqual(self.client.get("/api/overview").json["host"]["resources"], facts)
            self.store.add_user("viewer@example.test", self.secret, "Test", "viewer")
            viewer = self.app.test_client()
            logged = viewer.post(
                "/api/login", json={"email": "viewer@example.test", "password": self.secret}
            )
            self.assertEqual(logged.status_code, 200)
            self.assertNotIn("resources", viewer.get("/api/overview").json["host"])
            resources.assert_called_once()

    def test_bad_manifest_or_missing_secrets_do_not_break_console(self):
        self.setup_files()
        for file in ("compose.yml", ".env"):
            path = self.folder / file
            original = path.read_bytes()
            path.write_text("private: [broken")
            item = self.client.get(self.path)
            self.assertEqual(item.status_code, 200)
            self.assertEqual(item.json["live"], "unknown")
            self.assertNotIn("connection", item.json)
            self.assertNotIn(b"broken", item.data)
            path.write_bytes(original)
        (self.folder / ".env").unlink()
        with self.assertRaises(runtime.ProvisionError):
            runtime.materialize(self.root, self.p)
        self.assertFalse((self.folder / ".env").exists())

    def test_retries_queued_by_request_and_engine_recovery(self):
        self.store.transition(self.p["id"], "failed", "x" * 500)
        other = self.create("Second")
        self.store.transition(self.p["id"], "queued", "Retry requested")
        self.assertEqual(self.client.get(self.path).json["position"], 2)
        seen = []

        def runner(store, p):
            seen.append(p["id"])

        with patch.object(
            runtime, "docker_snapshot", side_effect=runtime.ProvisionError("Offline")
        ):
            self.assertFalse(
                runtime.work_once(self.store, runner, wait_for_engine=True)
            )
        self.assertEqual(seen, [])
        with patch.object(runtime, "docker_snapshot", return_value={}):
            while runtime.work_once(self.store, runner, wait_for_engine=True):
                pass
        self.assertEqual(seen, [other["id"], self.p["id"]])
        with self.store.db.connect() as con:
            self.assertTrue(
                all(len(msg) <= 180 for msg in con.scalars(select(events.c.message)))
            )

    def test_pair_cannot_overwrite_pause(self):
        second = self.create("Second")
        for item in (self.p, second):
            self.store.transition(
                item["id"], "ready", "All project service checks passed"
            )

        def race(store, rows):
            store.transition(self.p["id"], "pausing", "Pause requested")

        check_ready_pair(self.store, [self.p["ref"], second["ref"]], race)
        with self.store.db.connect() as con:
            self.assertEqual(
                con.scalar(
                    select(projects.c.state).where(projects.c.id == self.p["id"])
                ),
                "pausing",
            )

    def test_metric_authorization_and_range(self):
        self.setup_files()
        path = self.path + "/metrics"
        with patch("velte.web.readings", return_value={"end": 12345}) as read:
            self.assertEqual(self.app.test_client().get(path).status_code, 401)
            self.assertEqual(self.client.get(path + "?minutes=12").status_code, 400)
            self.assertEqual(
                self.client.get("/api/projects/unknown/metrics").status_code, 404
            )
            self.store.add_user("else@example.test", self.secret, "Other", "owner")
            foreign = self.app.test_client()
            foreign.post(
                "/api/login",
                json={"email": "else@example.test", "password": self.secret},
            )
            self.assertEqual(foreign.get(path).status_code, 404)
            read.assert_not_called()
            self.assertEqual(self.client.get(path).json["reading"]["end"], 12345)
            read.assert_called_once_with(self.root, self.p["ref"], 60)

    def test_heartbeat_and_snapshot_cache(self):
        self.assertFalse(worker_online(self.root))
        with worker_heartbeat(self.root):
            self.assertTrue(self.client.get("/api/overview").json["host"]["worker"])
        self.assertFalse(worker_online(self.root))
        runtime.invalidate_snapshot()
        self.addCleanup(runtime.invalidate_snapshot)
        with (
            patch.object(runtime, "local_endpoint", return_value="unix:///x"),
            patch.object(
                runtime, "command", side_effect=runtime.ProvisionError("Offline")
            ) as cmd,
        ):
            for _ in range(3):
                with self.assertRaises(runtime.ProvisionError):
                    runtime.docker_snapshot()
            self.assertEqual(cmd.call_count, 1)
        raw = (
            b"velte-ab|db|running|Up (healthy)\nvelte-ab|auth|running|Up (unhealthy)\n"
            b"velte-ab|rest|running|Up (health: starting)\nvelte-cd|db|exited|Exited (1)\n"
            b"unrelated|other|running|Up\n"
        )
        self.assertEqual(
            runtime.parse_containers(raw),
            {
                "ab": {"db": "healthy", "auth": "unhealthy", "rest": "starting"},
                "cd": {"db": "stopped"},
            },
        )

    def test_password_rotation_revokes_other_sessions(self):
        other, headers = self.login()
        data = {"current": self.secret, "new": uuid4().hex}
        self.assertEqual(
            self.client.post("/api/password", headers=headers, json=data).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/password", headers=self.headers, json={**data, "current": "wrong"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/password", headers=self.headers, json=data
            ).status_code,
            200,
        )
        for client in [self.client, other]:
            self.assertEqual(client.get("/api/session").status_code, 401)
        self.secret = data["new"]
        self.login()

    def test_remote_context_refused_before_commands(self):
        with (
            patch.dict(
                runtime.os.environ,
                {"DOCKER_HOST": "tcp://other-host:2376", "DOCKER_CONTEXT": ""},
            ),
            patch.object(runtime, "command") as cmd,
        ):
            with self.assertRaises(runtime.ProvisionError):
                runtime.compose(self.folder, self.p, ["stop"])
            cmd.assert_not_called()
