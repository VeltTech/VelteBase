"""The tool server an AI agent starts for a project, and what the Connect
screen is told. No Docker engine or existing project is touched: the one
function that runs Docker is replaced."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import select

from velte import agent
from velte.runtime import BASE
from velte.store import Store, events, projects
from velte.web import app_for

TABLES = (
    "schema,table,row_security,policies,app_key_may_read,rows_estimate,size,comment\n"
    "public,notes,on,2,yes,10,16 kB,\n"
    "public,drafts,off,0,no,0,8192 bytes,\n"
)


class Fake:
    """Stands in for Docker. Remembers what it was asked."""

    def __init__(self):
        self.calls = []
        self.sql_answer = (0, "answer\n42\n", "")
        self.logs = "INFO started\nERROR could not reach db key-AAAAAAAAAAAAAAAAAAAA\n"
        # What each container wrote, with Docker's own times, on both streams.
        self.timed = {
            "aaaaaaaaaaaa": (
                0,
                "2026-01-02T10:00:01.000000001Z LOG:  checkpoint complete\n"
                "2026-01-02T10:00:05.000000001Z ERROR:  relation \"nope\" does not exist\n",
                "2026-01-02T10:00:03.000000001Z WARNING:  slow key-AAAAAAAAAAAAAAAAAAAA\n"
                "not a stamped line\n",
            ),
            "bbbbbbbbbbbb": (
                0,
                "2026-01-02T10:00:04.000000001Z \x1b[32m200\x1b[0m GET /rest/v1/notes\n",
                "",
            ),
        }

    def __call__(self, args, *, data=None, timeout=30):
        self.calls.append((list(args), data))
        if args[0] == "ps":
            return 0, "aaaaaaaaaaaa|db\nbbbbbbbbbbbb|kong\n", ""
        if args[0] == "logs" and "--timestamps" in args:
            return self.timed.get(args[-1], (0, "", ""))
        if args[0] == "logs":
            return 0, self.logs, ""
        if args[0] == "exec":
            text = (data or b"").decode()
            if "row_security" in text and "string_to_array" in text:
                return 0, TABLES, ""
            return self.sql_answer
        raise AssertionError(args)

    def sql(self):
        return [(a, d.decode()) for a, d in self.calls if a[0] == "exec"]


class Server(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name))
        self.addCleanup(self.store.db.dispose)
        self.secret = uuid4().hex
        self.store.add_user("owner@example.test", self.secret, "Test", "owner")
        self.store.add_user("view@example.test", self.secret, "Test", "viewer")
        with self.store.db.connect() as con:
            member = con.execute(select(agent_users())).mappings().first()
        self.project = dict(self.store.create(dict(member), "Shop Front", uuid4().hex))
        with self.store.db.begin() as con:
            con.execute(projects.update().values(state="ready"))
        self.project["state"] = "ready"
        folder = Path(tmp.name) / "projects" / self.project["ref"]
        folder.mkdir(parents=True)
        (folder / ".env").write_text("SERVICE_ROLE_KEY=key-AAAAAAAAAAAAAAAAAAAA\n")
        self.docker = Fake()
        patcher = patch.object(agent, "docker", self.docker)
        patcher.start()
        self.addCleanup(patcher.stop)

    def talk(self, *messages, read_only=False):
        source = io.BytesIO(
            b"".join(
                (m if isinstance(m, bytes) else json.dumps(m).encode()) + b"\n"
                for m in messages
            )
        )
        sink = io.BytesIO()
        agent.serve(self.store, self.project, read_only=read_only, source=source, sink=sink)
        return [json.loads(line) for line in sink.getvalue().splitlines()]

    def call(self, name, arguments=None, **more):
        (reply,) = self.talk(
            dict(jsonrpc="2.0", id=7, method="tools/call",
                 params=dict(name=name, arguments=arguments or {})),
            **more,
        )
        return reply

    def text(self, name, arguments=None, **more):
        result = self.call(name, arguments, **more)["result"]
        return result["content"][0]["text"], result["isError"]

    def test_it_speaks_the_protocol(self):
        hello, pong, listed, unknown = self.talk(
            dict(jsonrpc="2.0", id=1, method="initialize",
                 params=dict(protocolVersion="2025-03-26", capabilities={},
                             clientInfo=dict(name="t", version="1"))),
            dict(jsonrpc="2.0", method="notifications/initialized"),
            dict(jsonrpc="2.0", id=2, method="ping"),
            b"",
            dict(jsonrpc="2.0", id=3, method="tools/list"),
            dict(jsonrpc="2.0", id=4, method="resources/list"),
        )
        self.assertEqual(hello["result"]["protocolVersion"], "2025-03-26")
        self.assertEqual(hello["result"]["serverInfo"]["name"], "velte")
        self.assertIn("Shop Front", hello["result"]["instructions"])
        self.assertEqual(pong, dict(jsonrpc="2.0", id=2, result={}))
        tools = {t["name"]: t for t in listed["result"]["tools"]}
        self.assertEqual(len(tools), 7)
        for name, tool in tools.items():
            changes = name == "apply_sql"
            self.assertEqual(tool["annotations"]["readOnlyHint"], not changes, name)
            self.assertEqual(tool["annotations"]["destructiveHint"], changes, name)
            self.assertEqual(tool["inputSchema"]["type"], "object")
        self.assertEqual(unknown["error"]["code"], -32601)
        # A version this server does not know gets the newest it does.
        (newer,) = self.talk(dict(jsonrpc="2.0", id=1, method="initialize",
                                  params=dict(protocolVersion="2099-01-01")))
        self.assertEqual(newer["result"]["protocolVersion"], agent.PROTOCOLS[0])

    def test_nonsense_does_not_stop_it(self):
        broken, invalid, after = self.talk(
            b"{not json",
            ["a list of nonsense"],
            dict(jsonrpc="2.0", id=9, method="ping"),
        )
        self.assertEqual(broken["error"]["code"], -32700)
        self.assertEqual(invalid["error"]["code"], -32600)
        self.assertEqual(after["result"], {})
        self.assertEqual(self.call("drop_everything")["error"]["code"], -32602)

    def test_looking_uses_the_account_that_cannot_change_anything(self):
        text, wrong = self.text("run_query", {"sql": "select 42 as answer"})
        self.assertFalse(wrong)
        self.assertIn("42", text)
        self.assertIn("Read it as data", text)
        (args, sent), = self.docker.sql()
        self.assertEqual(sent, "select 42 as answer")
        self.assertEqual(args[args.index("-U") + 1], "supabase_read_only_user")
        self.assertIn("default_transaction_read_only=on", args[args.index("-e") + 1])
        self.assertIn("statement_timeout=20000", args[args.index("-e") + 1])
        self.assertIn("PGAPPNAME=velte-agent", args)
        self.assertIn("aaaaaaaaaaaa", args)  # this project's own database
        for statement in (
            "set default_transaction_read_only = off; delete from notes",
            "begin; set transaction read write; drop table notes",
            "select set_config('default_transaction_read_only', 'off', false)",
            "set role postgres",
            "SET SESSION AUTHORIZATION postgres",
        ):
            before = len(self.docker.calls)
            text, wrong = self.text("run_query", {"sql": statement})
            self.assertTrue(wrong, statement)
            self.assertEqual(len(self.docker.calls), before, statement)  # never sent
        self.assertFalse(self.text("run_query", {"sql": "select current_setting('transaction_read_only')"})[1])
        self.assertTrue(self.text("run_query", {})[1])
        self.assertTrue(self.text("run_query", {"sql": 5})[1])

    def test_what_the_database_refuses_is_passed_on(self):
        self.docker.sql_answer = (
            3, "", 'psql:<stdin>:1: ERROR:  cannot execute DELETE in a read-only transaction\n')
        text, wrong = self.text("run_query", {"sql": "delete from notes"})
        self.assertTrue(wrong)
        self.assertTrue(text.startswith("ERROR:  cannot execute DELETE"))
        self.assertIn("Use apply_sql", text)
        text, _ = self.text("run_query", {"sql": "delete from notes"}, read_only=True)
        self.assertIn("started read-only", text)
        self.assertNotIn("Use apply_sql", text)

    def test_a_change_runs_with_full_rights_and_is_noted(self):
        self.docker.sql_answer = (0, "CREATE TABLE\nINSERT 0 1\n", "")
        statement = "create table t (v text); insert into t values ('a secret; drop table x')"
        text, wrong = self.text("apply_sql", {"sql": statement})
        self.assertFalse(wrong)
        self.assertIn("CREATE TABLE", text)
        (args, sent), = self.docker.sql()
        self.assertEqual(args[args.index("-U") + 1], "postgres")
        self.assertNotIn("read_only", args[args.index("-e") + 1])
        with self.store.db.connect() as con:
            noted = con.execute(select(events.c.message).order_by(events.c.id.desc())).scalars().first()
        self.assertEqual(noted, "An agent changed the database (create table, insert)")
        self.assertNotIn("secret", noted)
        # A change the database refuses is not noted as made.
        self.docker.sql_answer = (3, "", "psql:<stdin>:1: ERROR:  syntax error\n")
        self.assertTrue(self.text("apply_sql", {"sql": "creat table"})[1])
        with self.store.db.connect() as con:
            self.assertEqual(
                con.execute(select(events.c.message).order_by(events.c.id.desc())).scalars().first(), noted)

    def test_started_read_only_there_is_no_way_to_change(self):
        (listed,) = self.talk(dict(jsonrpc="2.0", id=1, method="tools/list"), read_only=True)
        self.assertNotIn("apply_sql", [t["name"] for t in listed["result"]["tools"]])
        self.assertEqual(self.call("apply_sql", {"sql": "select 1"}, read_only=True)["error"]["code"], -32602)
        self.assertEqual(self.docker.sql(), [])

    def test_names_are_values_never_sql(self):
        self.assertTrue(self.text("list_tables", {"schemas": ["public'; drop table x"]})[1])
        self.assertTrue(self.text("list_tables", {"schemas": "public"})[1])
        self.assertEqual(self.docker.sql(), [])
        text, wrong = self.text("list_tables", {"schemas": ["public", "auth"]})
        self.assertFalse(wrong)
        self.assertIn("public,notes,on,2", text)
        (args, _), = self.docker.sql()
        self.assertIn("schemas=public,auth", args)
        self.docker.calls.clear()
        self.text("describe_table", {"table": "x'; drop table notes; --"})
        (args, sent), = self.docker.sql()
        self.assertIn("table=x'; drop table notes; --", args)  # a psql value
        self.assertNotIn("drop table", sent)
        self.assertTrue(self.text("describe_table", {})[1])

    def test_logs_lose_the_projects_secrets(self):
        self.docker.logs += "INFO token eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoiYW5vbiJ9.c2lnbmF0dXJlLWhlcmU\n"
        text, wrong = self.text("read_logs", {"service": "db"})
        self.assertFalse(wrong)
        self.assertIn("ERROR could not reach db [hidden]", text)
        self.assertIn("[hidden token]", text)
        self.assertNotIn("key-AAAA", text)
        only, _ = self.text("read_logs", {"service": "Database", "errors_only": True})
        self.assertIn("ERROR", only)
        self.assertNotIn("INFO started", only)
        text, wrong = self.text("read_logs", {"service": "nothing"})
        self.assertTrue(wrong)
        self.assertIn("db, kong", text)
        for minutes in (0, 5000, "ten", True):
            self.assertTrue(self.text("read_logs", {"service": "db", "minutes": minutes})[1], minutes)

    def test_the_logs_page_gets_every_services_lines_newest_first(self):
        app = app_for(self.store)
        client = app.test_client()
        ref = self.project["ref"]
        self.assertEqual(client.get(f"/api/projects/{ref}/logs").status_code, 401)
        client.post("/api/login", json={"email": "owner@example.test", "password": self.secret})
        answer = client.get(f"/api/projects/{ref}/logs")
        self.assertEqual(answer.status_code, 200, answer.json)
        self.assertEqual([s["name"] for s in answer.json["services"]], ["db", "kong"])
        self.assertEqual(
            [(line["service"], line["level"], line["text"]) for line in answer.json["lines"]],
            [
                ("db", "error", 'ERROR:  relation "nope" does not exist'),
                ("kong", "info", "200 GET /rest/v1/notes"),  # colour codes are gone
                ("db", "warning", "WARNING:  slow [hidden]"),  # and so is the key
                ("db", "info", "LOG:  checkpoint complete"),
            ],
        )
        self.assertFalse(answer.json["cut"])
        self.assertEqual(answer.json["searched"], 0)
        self.assertNotIn("key-AAAA", answer.get_data(as_text=True))
        asked = [a for a, _ in self.docker.calls if a[0] == "logs"]
        self.assertTrue(all(a[1:6] == ["--timestamps", "--since", "60m", "--tail", "300"] for a in asked))

        def lines(query):
            got = client.get(f"/api/projects/{ref}/logs?{query}")
            self.assertEqual(got.status_code, 200, got.json)
            return [line["text"][:8] for line in got.json["lines"]]

        self.assertEqual(lines("service=kong"), ["200 GET "])
        self.assertEqual(lines("level=problems"), ["ERROR:  ", "WARNING:"])
        self.assertEqual(lines("q=CHECKPOINT"), ["LOG:  ch"])
        self.assertEqual(lines("q=key-AAAA"), [])  # a hidden value cannot be searched for
        self.assertEqual(lines("minutes=1440&service=db&level=problems&q=slow"), ["WARNING:"])
        self.assertIn("1440m", [a for a, _ in self.docker.calls if a[0] == "logs"][-1])
        for wrong in ("minutes=7", "minutes=abc", "level=loud", "service=../x", "q=" + "x" * 101):
            self.assertEqual(client.get(f"/api/projects/{ref}/logs?{wrong}").status_code, 400, wrong)
        self.assertEqual(client.get(f"/api/projects/{ref}/logs?service=studio").status_code, 503)
        self.assertEqual(client.get("/api/projects/nope/logs").status_code, 404)
        # One service that cannot be read is named, and the rest still show.
        self.docker.timed["bbbbbbbbbbbb"] = (1, "", "gone")
        answer = client.get(f"/api/projects/{ref}/logs")
        self.assertEqual(answer.json["unread"], ["kong"])
        self.assertEqual(len(answer.json["lines"]), 3)
        # More than fits is cut to the newest, and says so.
        self.docker.timed["aaaaaaaaaaaa"] = (
            0, "".join("2026-01-02T10:%02d:%02d.000000001Z line %d\n" % (n // 60, n % 60, n) for n in range(400)), "")
        answer = client.get(f"/api/projects/{ref}/logs?service=db")
        self.assertTrue(answer.json["cut"])
        self.assertEqual(len(answer.json["lines"]), 300)
        self.assertEqual(answer.json["lines"][0]["text"], "line 399")
        # Narrowing reads further back, and says how far when a service wrote more.
        self.docker.timed["aaaaaaaaaaaa"] = (
            0, "".join("2026-01-02T10:00:00.%09dZ line %d\n" % (n, n) for n in range(4000)), "")
        answer = client.get(f"/api/projects/{ref}/logs?service=db&q=line+39")
        self.assertEqual(len(answer.json["lines"]), 111)
        self.assertFalse(answer.json["cut"])
        self.assertEqual(answer.json["searched"], 4000)
        viewer = app.test_client()
        viewer.post("/api/login", json={"email": "view@example.test", "password": self.secret})
        self.assertIn(viewer.get(f"/api/projects/{ref}/logs").status_code, (403, 404))

    def test_long_answers_are_cut_and_say_so(self):
        self.docker.sql_answer = (0, "n\n" + "\n".join(map(str, range(500))) + "\n", "")
        text, _ = self.text("run_query", {"sql": "select generate_series(1, 500)"})
        self.assertIn("300 more lines were left out", text)
        self.docker.sql_answer = (0, "v\n" + "x" * 50_000 + "\n", "")
        text, _ = self.text("run_query", {"sql": "select repeat('x', 50000)"})
        self.assertLess(len(text), 31_000)
        self.assertIn("cut at 30000 characters", text)

    def test_the_check_reports_by_priority(self):
        def answers(args, *, data=None, timeout=30):
            text = (data or b"").decode()
            if args[0] == "exec" and "'row security is off'" in text:
                return 0, "object,detail\npublic.drafts,row security is off\n", ""
            if args[0] == "exec" and "'no primary key'" in text:
                return 3, "", "psql:<stdin>:1: ERROR:  boom\n"
            if args[0] == "exec":
                return 0, "object,detail\n", ""
            return Fake.__call__(self.docker, args, data=data, timeout=timeout)

        with patch.object(agent, "docker", answers):
            text, wrong = self.text("check_project")
        self.assertFalse(wrong)
        self.assertLess(text.index("## Fix first"), text.index("## Worth a look"))
        self.assertIn("- public.drafts: row security is off", text)
        self.assertIn("What to do: Turn row security on", text)
        self.assertIn("Errors in the last hour of the service logs", text)
        self.assertIn("Could not be checked: no-primary-key: ERROR:  boom", text)
        self.assertNotIn("key-AAAA", text)
        self.assertEqual(len({c["id"] for c in agent.CHECKS}), len(agent.CHECKS))
        self.assertTrue(all(c["level"] in ("fix", "look", "low") for c in agent.CHECKS))

    def test_the_connect_screen_is_told_the_tables_and_the_tools_address(self):
        app = app_for(self.store)
        client = app.test_client()
        ref = self.project["ref"]
        self.assertEqual(client.get(f"/api/projects/{ref}/connect").status_code, 401)
        client.post("/api/login", json={"email": "owner@example.test", "password": self.secret})
        answer = client.get(f"/api/projects/{ref}/connect")
        self.assertEqual(answer.status_code, 200, answer.json)
        self.assertEqual(answer.json["tables"], [
            {"name": "notes", "rowSecurity": True, "policies": 2, "open": True},
            {"name": "drafts", "rowSecurity": False, "policies": 0, "open": False},
        ])
        told = answer.json["agent"]
        self.assertEqual(told["name"], "velte-shop-front")
        # The tools are on this console's own address, and nothing names a
        # path on the computer Velte runs on.
        self.assertEqual(told["url"], "http://localhost/mcp/" + ref)
        self.assertNotIn("script", told)
        self.assertNotIn("python", told)
        # The skill comes from Velte's repository, the same folder as here.
        self.assertEqual(
            told["skill"], "https://github.com/VeltTech/VelteBase/tree/main/agentx/velte-project"
        )
        self.assertTrue((BASE / "agentx/velte-project/SKILL.md").is_file())
        self.assertNotIn("key-AAAA", answer.get_data(as_text=True))
        # Where the console serves Velte's own client packages.
        self.assertRegex(answer.json["clients"]["js"], r"^velte-client-[\d.]+\.tgz$")
        self.assertRegex(answer.json["clients"]["python"], r"^velte_client-[\d.]+-py3-none-any\.whl$")
        self.assertEqual(client.get("/api/projects/nope/connect").status_code, 404)
        # Docker not answering leaves the tables unknown, and the rest stands.
        with patch.object(agent, "docker", side_effect=agent.Refused("no docker")):
            answer = client.get(f"/api/projects/{ref}/connect")
        self.assertIsNone(answer.json["tables"])
        self.assertEqual(answer.json["agent"]["name"], "velte-shop-front")
        viewer = app.test_client()
        viewer.post("/api/login", json={"email": "view@example.test", "password": self.secret})
        self.assertIn(viewer.get(f"/api/projects/{ref}/connect").status_code, (403, 404))


def agent_users():
    from velte.store import users

    return users


if __name__ == "__main__":
    unittest.main()
