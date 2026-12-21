"""The connection pooler's health checks, in a project's logs.

The pooler is asked whether it is alive every ten seconds and writes two
lines for each answer. They are left out before the newest lines are chosen,
so the other services' lines are not pushed out by them. Docker is stood in
for."""

import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select

from velte import agent
from velte.store import Store, users


def pool(n, request, message):
    return "12:%02d:%02d.029 request_id=%s region=local [info] %s" % (n // 60, n % 60, request, message)


def checks(count, start=0):
    """`count` health checks, oldest first: two lines each."""
    lines = []
    for n in range(start, start + count):
        lines += [pool(n, "chk-%d" % n, "HEAD /api/health"), pool(n, "chk-%d" % n, "Sent 204 in 729µs")]
    return lines


class Recognised(TestCase):
    def test_a_check_is_the_question_and_its_204_answer_together(self):
        found = [(str(i), text) for i, text in enumerate([
            pool(0, "a", "HEAD /api/health"),
            pool(1, "b", "GET /api/tenants"),
            pool(2, "a", "Sent 204 in 1ms"),
            # A 204 for a request that was not a health check stays.
            pool(3, "c", "Sent 204 in 2ms"),
            # A health check that failed is kept: it is worth seeing.
            pool(4, "d", "HEAD /api/health"),
            pool(5, "d", "Sent 503 in 2ms"),
            "ClientHandler: Client connected to tenant",
        ])]
        self.assertEqual(agent.health_checks(found), {0, 2})


class Logs(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name))
        self.addCleanup(self.store.db.dispose)
        self.store.add_user("owner@example.test", uuid4().hex, "Test", "owner")
        with self.store.db.connect() as con:
            owner = con.execute(select(users)).mappings().one()
        self.project = agent.Project(self.store, self.store.create(owner, "Trial", uuid4().hex))
        self.logs = {
            "db": ["LOG:  checkpoint starting: time", "LOG:  checkpoint complete"],
            # Older than the newest 300 checks, so pushed out when they are kept.
            "supavisor": [pool(0, "t-1", "ClientHandler: tenant pool started")] + checks(400, 1),
        }
        self.depths = {}

        def timed_log(container, minutes, tail):
            self.depths[container] = tail
            found = self.logs[container][-tail:]
            # The database wrote first; the pooler's checks follow it.
            offset = 0 if container == "db" else 10
            return [("2026-12-18T11:%02d:%02d.000000000Z" % divmod(offset + i, 60), text)
                    for i, text in enumerate(found)]

        for name, stand_in in (
            ("containers", lambda: {name: name for name in self.logs}),
            ("services", lambda: [{"name": "db", "label": "Database"}, {"name": "supavisor", "label": "Connection pooler"}]),
            ("secrets", lambda: []),
            ("timed_log", timed_log),
        ):
            self.enterContext(patch.object(self.project, name, stand_in))

    def test_checks_are_left_out_and_counted_so_other_services_are_shown(self):
        answer = self.project.recent_logs()
        texts = [line["text"] for line in answer["lines"]]
        self.assertEqual(answer["checksHidden"], 800)
        self.assertFalse([t for t in texts if "/api/health" in t or "Sent 204" in t])
        self.assertIn("LOG:  checkpoint complete", texts)
        self.assertIn(self.logs["supavisor"][0], texts)
        # The pooler was read past its checks to find its other lines.
        self.assertEqual(self.depths["supavisor"], agent.CHECK_DEPTH)
        self.assertEqual(self.depths["db"], 300)

    def test_asked_for_they_are_shown_as_before(self):
        answer = self.project.recent_logs(checks=True)
        self.assertEqual(answer["checksHidden"], 0)
        self.assertEqual(len(answer["lines"]), 300)
        self.assertTrue(all("supavisor" == line["service"] for line in answer["lines"]))
        self.assertTrue(answer["cut"])
        self.assertEqual(self.depths["supavisor"], 300)

    def test_the_pooler_alone_shows_its_other_lines(self):
        answer = self.project.recent_logs(service="supavisor")
        self.assertEqual([line["text"] for line in answer["lines"]], [self.logs["supavisor"][0]])
        self.assertFalse(answer["cut"])

    def test_the_console_passes_the_choice_on(self):
        from velte.web import app_for

        app = app_for(self.store)
        client = app.test_client()
        secret = uuid4().hex
        self.store.add_user("dev@example.test", secret, "Test", "owner")
        self.assertEqual(client.post("/api/login", json=dict(email="dev@example.test", password=secret)).status_code, 200)
        ref = self.project.project["ref"]
        seen = []

        def stand_in(project, **asked):
            seen.append(asked["checks"])
            return {"services": [], "lines": [], "cut": False, "searched": 0, "unread": [], "checksHidden": 0}

        with patch.object(agent.Project, "recent_logs", stand_in):
            self.assertEqual(client.get("/api/projects/%s/logs" % ref).status_code, 200)
            self.assertEqual(client.get("/api/projects/%s/logs?checks=1" % ref).status_code, 200)
            self.assertEqual(client.get("/api/projects/%s/logs?checks=yes" % ref).status_code, 400)
        self.assertEqual(seen, [False, True])
