"""Each project's connection pooler limits, read and changed from the console.
The pooler itself is stood in for: what matters here is what Velte sends it,
what it refuses to send, and what it keeps in the project's settings file."""

import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select

from velte import pooling, runtime
from velte.runtime import ProvisionError
from velte.store import Store, events, users
from velte.web import app_for


SECRET = "test-local-only-signing-secret"


class Pooler:
    """Answers the way the pooler's management address does."""

    def __init__(self, size=20, clients=100):
        self.tenant = {"default_pool_size": size, "default_max_clients": clients}
        self.asked, self.down, self.stubborn = [], False, False

    def __call__(self, path, project, args, *, data=None, **kwargs):
        if self.down:
            raise ProvisionError("The connection pooler did not answer.")
        request = data.decode()
        self.asked.append((args, request))
        if 'request = "PUT"' in request:
            line = next(l for l in request.splitlines() if l.startswith("data = "))
            if not self.stubborn:
                self.tenant.update(json.loads(json.loads(line[7:]))["tenant"])
        return json.dumps({"data": self.tenant | {"external_id": project["ref"]}}).encode()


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
        self.path = runtime.directory(self.store.root, self.project)
        self.path.mkdir(parents=True)
        (self.path / "compose.yml").write_text("services: {}\n", encoding="utf8")
        (self.path / ".env").write_text(
            "\n".join(
                [
                    "ANON_KEY=a",
                    "DASHBOARD_USERNAME=velte",
                    "DASHBOARD_PASSWORD=p",
                    "SERVICE_ROLE_KEY=s",
                    "JWT_SECRET=" + SECRET,
                    "POSTGRES_PASSWORD=p",
                    "# Maximum number of PostgreSQL connections",
                    "POOLER_DEFAULT_POOL_SIZE=20",
                    "POOLER_MAX_CLIENT_CONN=100",
                    "POOLER_TENANT_ID=" + self.ref,
                ]
            )
            + "\n",
            encoding="utf8",
        )
        self.pooler = Pooler()
        self.enterContext(patch.object(pooling, "compose", self.pooler))

    def kept(self):
        return runtime.settings(self.path)


class Numbers(TestCase):
    def test_only_whole_numbers_inside_the_limits_are_taken(self):
        self.assertEqual(
            pooling.checked({"poolSize": 25, "maxClients": 300, "other": 1}),
            {"poolSize": 25, "maxClients": 300},
        )
        for wanted, said in (
            ({"poolSize": 4, "maxClients": 100}, "Pool size must be between 5 and 30."),
            ({"poolSize": 31, "maxClients": 100}, "Pool size must be between 5 and 30."),
            ({"poolSize": "20", "maxClients": 100}, "Pool size must be a whole number."),
            ({"poolSize": True, "maxClients": 100}, "Pool size must be a whole number."),
            ({"poolSize": 20.5, "maxClients": 100}, "Pool size must be a whole number."),
            ({"poolSize": 20}, "Client connection limit must be a whole number."),
            (
                {"poolSize": 20, "maxClients": 1001},
                "Client connection limit must be between 20 and 1000.",
            ),
            (
                {"poolSize": 30, "maxClients": 20},
                "The client connection limit cannot be lower than the pool size.",
            ),
            (None, "Pool size must be a whole number."),
        ):
            with self.assertRaises(pooling.PoolingIssue) as refused:
                pooling.checked(wanted)
            self.assertEqual(str(refused.exception), said)

    def test_a_new_project_starts_with_room_for_an_apps_own_pool(self):
        example = "POOLER_DEFAULT_POOL_SIZE=20\nPOOLER_MAX_CLIENT_CONN=100\n"
        made = runtime.project_env(example, {"ref": "r" * 20, "name": "T", "id": 1})
        self.assertIn("POOLER_DEFAULT_POOL_SIZE=20\n", made)
        self.assertIn("POOLER_MAX_CLIENT_CONN=200\n", made)
        self.assertNotIn("POOLER_MAX_CLIENT_CONN=100", made)
        self.assertEqual((pooling.POOL_SIZE, pooling.MAX_CLIENTS), (20, 200))


class Asking(Base):
    def test_a_running_project_is_asked_and_its_answer_is_used(self):
        self.pooler.tenant = {"default_pool_size": 12, "default_max_clients": 60}
        self.assertEqual(
            pooling.read(self.store.root, self.project),
            {"poolSize": 12, "maxClients": 60, "live": True},
        )
        args, request = self.pooler.asked[0]
        self.assertEqual(args[:3], ["exec", "-T", "supavisor"])
        self.assertIn(f'url = "http://127.0.0.1:4000/api/tenants/{self.ref}"', request)
        self.assertIn('request = "GET"', request)
        # The token goes in on standard input, never on the command line.
        self.assertIn('header = "Authorization: Bearer ', request)
        self.assertFalse(any("Bearer" in part or SECRET in part for part in args))
        self.assertNotIn(SECRET, request)

    def test_a_stopped_or_silent_pooler_falls_back_to_what_is_kept(self):
        self.pooler.down = True
        self.assertEqual(
            pooling.read(self.store.root, self.project),
            {"poolSize": 20, "maxClients": 100, "live": False},
        )
        self.pooler.down = False
        paused = self.project | {"state": "paused"}
        self.assertEqual(pooling.read(self.store.root, paused)["live"], False)
        self.assertEqual(self.pooler.asked, [])

    def test_a_change_reaches_the_pooler_and_the_settings_file(self):
        before, after = pooling.apply(
            self.store.root, self.project, {"poolSize": 30, "maxClients": 400}
        )
        self.assertEqual(before, {"poolSize": 20, "maxClients": 100})
        self.assertEqual(after, {"poolSize": 30, "maxClients": 400})
        self.assertEqual(
            self.pooler.tenant, {"default_pool_size": 30, "default_max_clients": 400}
        )
        kept = self.kept()
        self.assertEqual(
            (kept["POOLER_DEFAULT_POOL_SIZE"], kept["POOLER_MAX_CLIENT_CONN"]),
            ("30", "400"),
        )
        # Every other line of the file is as it was.
        self.assertEqual((kept["JWT_SECRET"], kept["POOLER_TENANT_ID"]), (SECRET, self.ref))
        self.assertIn(
            "# Maximum number of PostgreSQL connections",
            (self.path / ".env").read_text(encoding="utf8"),
        )

    def test_nothing_is_kept_when_the_pooler_does_not_take_it(self):
        for fault in ("down", "stubborn"):
            setattr(self.pooler, fault, True)
            with self.assertRaises(pooling.PoolingIssue):
                pooling.apply(
                    self.store.root, self.project, {"poolSize": 30, "maxClients": 400}
                )
            setattr(self.pooler, fault, False)
            self.assertEqual(self.kept()["POOLER_DEFAULT_POOL_SIZE"], "20")

    def test_a_number_outside_the_limits_never_reaches_the_pooler(self):
        with self.assertRaises(pooling.PoolingIssue):
            pooling.apply(self.store.root, self.project, {"poolSize": 500, "maxClients": 600})
        self.assertEqual(self.pooler.asked, [])


class Console(Base):
    def setUp(self):
        super().setUp()
        self.app = app_for(self.store)
        self.client = self.sign_in("owner@example.test", self.password)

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

    def post(self, data, client=None, **headers):
        client = client or self.client
        return client.post(
            f"/api/projects/{self.ref}/pooling",
            json=data,
            headers={"X-CSRF-Token": client.csrf, "Origin": "http://localhost"} | headers,
        )

    def history(self):
        with self.store.db.connect() as con:
            return list(con.scalars(select(events.c.message).order_by(events.c.id)))

    def test_the_page_is_told_the_numbers_the_limits_and_the_ports(self):
        told = self.client.get(f"/api/projects/{self.ref}/pooling").get_json()
        _, session, transaction = runtime.ports(self.project["id"])
        self.assertEqual(
            told,
            {
                "poolSize": 20,
                "maxClients": 100,
                "live": True,
                "limits": {"poolSize": [5, 30], "maxClients": [20, 1000]},
                "sessionPort": session,
                "transactionPort": transaction,
            },
        )

    def test_a_change_is_made_recorded_and_read_back(self):
        answer = self.post({"poolSize": 25, "maxClients": 250})
        self.assertEqual(answer.status_code, 200, answer.get_data(as_text=True))
        self.assertEqual(
            (answer.get_json()["poolSize"], answer.get_json()["maxClients"]), (25, 250)
        )
        self.assertEqual(
            self.history()[-1],
            "Connection pooling changed: pool size 20 to 25, "
            "client connection limit 100 to 250",
        )
        again = self.client.get(f"/api/projects/{self.ref}/pooling").get_json()
        self.assertEqual((again["poolSize"], again["maxClients"]), (25, 250))
        # Saving the same numbers again records nothing new.
        count = len(self.history())
        self.assertEqual(self.post({"poolSize": 25, "maxClients": 250}).status_code, 200)
        self.assertEqual(len(self.history()), count)

    def test_what_is_refused(self):
        refused = self.post({"poolSize": 99, "maxClients": 250})
        self.assertEqual(refused.status_code, 400)
        self.assertIn("between 5 and 30", refused.get_data(as_text=True))
        # No token, no change.
        bare = self.client.post(
            f"/api/projects/{self.ref}/pooling",
            json={"poolSize": 25, "maxClients": 250},
            headers={"Origin": "http://localhost"},
        )
        self.assertIn(bare.status_code, (400, 403))
        # A viewer may look but not change.
        word = uuid4().hex
        self.store.add_user("viewer@example.test", word, "Viewer", "viewer")
        viewer = self.sign_in("viewer@example.test", word)
        self.assertEqual(self.post({"poolSize": 25, "maxClients": 250}, viewer).status_code, 403)
        # A project that is not running has no pooler to tell.
        self.store.transition(self.project["id"], "paused", "Paused")
        self.assertEqual(self.post({"poolSize": 25, "maxClients": 250}).status_code, 409)
        self.assertEqual(self.pooler.tenant["default_pool_size"], 20)
        self.assertEqual(self.kept()["POOLER_DEFAULT_POOL_SIZE"], "20")
        # Someone signed out is told nothing.
        self.assertEqual(
            self.app.test_client().get(f"/api/projects/{self.ref}/pooling").status_code, 401
        )
