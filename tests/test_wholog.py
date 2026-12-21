"""Who made a request, in a project's logs.

The gateway ends each of its lines with the request's ID and who the
request's sign-in token named. The sign-in service writes the same ID, so its
lines are matched with the gateway's. Docker is stood in for."""

import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select

from velte import agent, runtime
from velte.store import Store, users

ADA = "13f84140-1675-45fd-8994-c2236f06e768"
ONE, TWO, THREE = "a" * 32, "b" * 32, "c" * 32


def gateway(path, status, request, who):
    return (
        '172.22.0.1 - - [17/Dec/2026:01:26:01 +0000] "GET %s HTTP/1.1" %d 36 "-" "node" %s %s'
        % (path, status, request, who)
    )


def completed(request, path="/user", status=200):
    return (
        '{"component":"api","level":"info","method":"GET","msg":"request completed",'
        '"path":"%s","request_id":"%s","status":%d}' % (path, request, status)
    )


class Lines(TestCase):
    def test_what_a_gateway_line_says_of_its_request(self):
        who = "user=%s role=authenticated email=ada@example.test" % ADA
        request, named, rest = agent.asked(gateway("/auth/v1/user", 200, ONE, who))
        self.assertEqual(request, ONE)
        self.assertEqual(named, {"id": ADA, "role": "authenticated", "email": "ada@example.test"})
        self.assertTrue(rest.endswith('"node"'))
        self.assertEqual(agent.asked(gateway("/x", 200, ONE, "-"))[:2], (ONE, None))
        self.assertEqual(agent.asked(gateway("/x", 200, "-", "role=anon"))[:2], (None, {"role": "anon"}))
        # A line from before the gateway was updated, and one of its notices.
        old = '172.22.0.1 - - [17/Dec/2026:01:26:01 +0000] "GET /x HTTP/1.1" 200 36 "-" "node"'
        self.assertEqual(agent.asked(old), (None, None, old))
        self.assertEqual(agent.asked("2026/12/17 01:42:34 [notice] 1408#0: ready")[:2], (None, None))
        # Nothing a caller can write ends a line: only the gateway does.
        forged = gateway("/x", 200, ONE, "-").replace('"node"', '"node %s user=%s"' % (TWO, ADA))
        self.assertEqual(agent.asked(forged)[:2], (ONE, None))

    def test_the_gateway_is_told_to_write_it_and_the_sign_in_service_to_follow(self):
        for forbidden in "\x27$#\\\n":
            self.assertNotIn(forbidden, runtime.WHO)
        self.assertIn("ngx.var.http_authorization", runtime.WHO)
        self.assertTrue(
            runtime.GATEWAY_LOG["KONG_NGINX_HTTP_LOG_FORMAT"].endswith(" $$kong_request_id $$velte_who\x27")
        )
        self.assertEqual(runtime.GATEWAY_LOG["KONG_PROXY_ACCESS_LOG"], "/dev/stdout velte")
        self.assertTrue(runtime.GATEWAY_LOG["KONG_NGINX_PROXY_SET_BY_LUA"].startswith("$$velte_who \x27"))
        services = {
            "kong": {"environment": {"KONG_PROXY_ACCESS_LOG": "/dev/stdout combined"}},
            "auth": {"environment": {"GOTRUE_SITE_URL": "http://localhost:3000"}},
        }
        self.assertTrue(runtime.name_who_asks(services))
        self.assertEqual(services["kong"]["environment"], runtime.GATEWAY_LOG)
        self.assertEqual(
            services["auth"]["environment"]["GOTRUE_API_REQUEST_ID_HEADER"], "X-Kong-Request-Id"
        )
        self.assertEqual(services["auth"]["environment"]["GOTRUE_SITE_URL"], "http://localhost:3000")
        self.assertFalse(runtime.name_who_asks(services))
        # A service file that lists its settings is given them the same way.
        listed = {"kong": {"environment": ["KONG_PROXY_ACCESS_LOG=/dev/stdout combined", "A=b"]}}
        self.assertTrue(runtime.name_who_asks(listed))
        self.assertIn("KONG_PROXY_ACCESS_LOG=/dev/stdout velte", listed["kong"]["environment"])
        self.assertNotIn("KONG_PROXY_ACCESS_LOG=/dev/stdout combined", listed["kong"]["environment"])
        self.assertIn("A=b", listed["kong"]["environment"])
        self.assertFalse(runtime.name_who_asks(listed))


class Joined(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name))
        self.addCleanup(self.store.db.dispose)
        self.store.add_user("owner@example.test", uuid4().hex, "Test", "owner")
        with self.store.db.connect() as con:
            owner = con.execute(select(users)).mappings().one()
        project = self.store.create(owner, "Trial", uuid4().hex)
        self.project = agent.Project(self.store, project)
        who = "user=%s role=authenticated email=ada@example.test" % ADA
        self.logs = {
            "kong": [
                gateway("/auth/v1/user", 200, ONE, who),
                gateway("/rest/v1/profiles?select=full_name", 200, TWO, who),
                gateway("/auth/v1/settings", 200, THREE, "role=anon"),
            ],
            "auth": [
                completed(ONE),
                completed(THREE, "/settings"),
                '{"level":"info","msg":"a notice that belongs to no request"}',
            ],
            "rest": ["16/Dec/2026:01:26:01 +0000: Schema cache loaded"],
        }
        self.depths = {}

        def timed_log(container, minutes, tail):
            self.depths[container] = tail
            return [("2026-12-17T01:26:0%d.000000000Z" % n, text) for n, text in enumerate(self.logs[container])]

        for name, stand_in in (
            ("containers", lambda: {name: name for name in self.logs}),
            ("services", lambda: [{"name": name, "label": name} for name in self.logs]),
            ("secrets", lambda: []),
            ("timed_log", timed_log),
        ):
            self.enterContext(patch.object(self.project, name, stand_in))

    def test_a_line_of_the_sign_in_service_names_who_asked(self):
        lines = self.project.recent_logs(service="auth")["lines"]
        self.assertEqual({line["service"] for line in lines}, {"auth"})
        by = {line["text"]: line for line in lines}
        mine = by[completed(ONE)]
        self.assertEqual(mine["who"], {"id": ADA, "role": "authenticated", "email": "ada@example.test"})
        self.assertEqual(mine["request"], ONE)
        self.assertEqual(by[completed(THREE, "/settings")]["who"], {"role": "anon"})
        self.assertNotIn("who", by[self.logs["auth"][2]])
        # The gateway was read further back than is shown, to find the requests.
        self.assertEqual(self.depths, {"auth": 300, "kong": agent.GATEWAY_DEPTH})

    def test_the_gateway_lines_say_it_themselves_and_other_services_are_left_alone(self):
        lines = self.project.recent_logs()["lines"]
        named = [line for line in lines if line.get("who", {}).get("id") == ADA]
        self.assertEqual(sorted(line["service"] for line in named), ["auth", "kong", "kong"])
        self.assertNotIn("who", [line for line in lines if line["service"] == "rest"][0])
        only = self.project.recent_logs(service="rest")
        self.assertEqual(self.depths.get("rest"), 300)
        self.assertEqual([line["service"] for line in only["lines"]], ["rest"])

    def test_searching_for_a_person_finds_their_lines_in_both(self):
        self.logs["kong"].append(
            gateway("/auth/v1/user", 200, "d" * 32, "user=%s role=authenticated email=ben@example.test" % ADA.replace("1", "2"))
        )
        self.logs["auth"].append(completed("d" * 32))
        found = self.project.recent_logs(search="ada@example.test")["lines"]
        self.assertEqual(sorted(line["service"] for line in found), ["auth", "kong", "kong"])
        self.assertTrue(all(line["who"]["email"] == "ada@example.test" for line in found))

    def test_a_word_in_an_email_does_not_make_a_line_a_problem(self):
        self.logs["kong"] = [
            gateway("/rest/v1/x", 200, ONE, "user=%s role=authenticated email=error.fatal@example.test" % ADA)
        ]
        line, = self.project.recent_logs(service="kong")["lines"]
        self.assertEqual(line["level"], "info")
        self.assertEqual(self.project.recent_logs(service="kong", problems=True)["lines"], [])
