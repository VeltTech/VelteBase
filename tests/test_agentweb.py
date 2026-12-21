"""Each project's agent tools over the web (velte.agentweb): signing in as an
MCP client does it, keys for scripts, and every refusal. No Docker engine or
project is used: tools that need the database are replaced where called."""

import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from sqlalchemy import delete, select, update

from velte import agent, members
from velte.agentweb import challenge_of, loopback
from velte.store import Store, agent_access, events, grants, users
from velte.web import app_for

BACK = "http://localhost:33418/callback"
HOST = "http://127.0.0.1:7340"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root)
        self.addCleanup(self.store.db.dispose)
        self.secret = uuid4().hex
        for email, role in (
            ("owner@example.test", "owner"),
            ("dev@example.test", "developer"),
            ("viewer@example.test", "viewer"),
        ):
            self.store.add_user(email, self.secret, "Test", role)
        self.app = app_for(self.store)
        self.project = self.store.create(self.member("dev@example.test"), "Shop", uuid4().hex)
        self.ref = self.project["ref"]
        self.url = HOST + "/mcp/" + self.ref

    def member(self, email):
        with self.store.db.connect() as con:
            return con.execute(select(users).where(users.c.email == email)).mappings().one()

    def client(self):
        return self.app.test_client()

    def signed_in(self, email):
        client = self.client()
        answer = client.post(
            "/api/login", json={"email": email, "password": self.secret}, base_url=HOST
        )
        self.assertEqual(answer.status_code, 200, answer.json)
        return client, {"X-CSRF-Token": client.get("/api/session", base_url=HOST).json["csrf"]}

    def register(self, client=None, uris=(BACK,)):
        answer = (client or self.client()).post(
            "/oauth/register",
            json={"client_name": "agentx", "redirect_uris": list(uris), "token_endpoint_auth_method": "none"},
            base_url=HOST,
        )
        return answer

    def start(self, client_id, verifier, *, resource=None, state="s-1"):
        return self.client().get(
            "/oauth/authorize",
            query_string=dict(
                response_type="code",
                client_id=client_id,
                redirect_uri=BACK,
                code_challenge=challenge_of(verifier),
                code_challenge_method="S256",
                state=state,
                resource=resource or self.url,
            ),
            base_url=HOST,
        )

    def sign_in(self, email="dev@example.test", read_only=False):
        """The whole sign-in, as AgentX and its person do it. Returns the
        client id, the verifier and the token answer."""
        client_id = self.register().json["client_id"]
        verifier = secrets.token_urlsafe(48)
        started = self.start(client_id, verifier)
        self.assertEqual(started.status_code, 303)
        request_token = parse_qs(urlsplit(started.headers["Location"]).query)["request"][0]
        browser, csrf = self.signed_in(email)
        shown = browser.get("/api/agent-signin", query_string={"request": request_token}, base_url=HOST)
        self.assertEqual(shown.status_code, 200, shown.json)
        self.assertEqual(shown.json["project"]["ref"], self.ref)
        said = browser.post(
            "/api/agent-signin",
            json={"request": request_token, "allow": True, "readOnly": read_only},
            headers=csrf,
            base_url=HOST,
        )
        self.assertEqual(said.status_code, 200, said.json)
        to = urlsplit(said.json["to"])
        self.assertEqual(to.scheme + "://" + to.netloc + to.path, BACK)
        back = parse_qs(to.query)
        self.assertEqual(back["state"], ["s-1"])
        tokens = self.client().post(
            "/oauth/token",
            data=dict(
                grant_type="authorization_code",
                code=back["code"][0],
                redirect_uri=BACK,
                client_id=client_id,
                code_verifier=verifier,
                resource=self.url,
            ),
            base_url=HOST,
        )
        self.assertEqual(tokens.status_code, 200, tokens.json)
        return client_id, verifier, back["code"][0], tokens.json

    def call(self, token, message, path=None, **headers):
        if token:
            headers["Authorization"] = "Bearer " + token
        return self.client().post(path or "/mcp/" + self.ref, json=message, headers=headers, base_url=HOST)

    def tool_names(self, token):
        answer = self.call(token, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(answer.status_code, 200, answer.json)
        return {tool["name"] for tool in answer.json["result"]["tools"]}


class Discovery(Base):
    def test_without_a_token_the_agent_is_told_where_to_sign_in(self):
        answer = self.call(None, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(answer.status_code, 401)
        challenge = answer.headers["WWW-Authenticate"]
        self.assertIn(
            'resource_metadata="%s/.well-known/oauth-protected-resource/mcp/%s"' % (HOST, self.ref), challenge
        )
        meta = self.client().get(
            "/.well-known/oauth-protected-resource/mcp/" + self.ref, base_url=HOST
        ).json
        self.assertEqual(meta["resource"], self.url)
        self.assertEqual(meta["authorization_servers"], [HOST])
        server = self.client().get("/.well-known/oauth-authorization-server", base_url=HOST).json
        self.assertEqual(server["issuer"], HOST)
        self.assertEqual(server["code_challenge_methods_supported"], ["S256"])
        self.assertEqual(server["token_endpoint"], HOST + "/oauth/token")

    def test_a_wrong_token_is_called_invalid(self):
        answer = self.call("velte_at_nothing", {"jsonrpc": "2.0", "id": 1, "method": "ping"})
        self.assertEqual(answer.status_code, 401)
        self.assertIn('error="invalid_token"', answer.headers["WWW-Authenticate"])

    def test_the_connect_screen_gives_the_web_address_and_no_paths(self):
        browser, _ = self.signed_in("dev@example.test")
        shown = browser.get("/api/projects/%s/connect" % self.ref, base_url=HOST).json["agent"]
        self.assertEqual(shown["url"], self.url)
        self.assertNotIn("python", shown)
        self.assertNotIn("script", shown)


class SigningIn(Base):
    def test_sign_in_gives_the_project_tools_and_refresh_turns_the_tokens(self):
        client_id, _, code, tokens = self.sign_in()
        self.assertEqual(tokens["token_type"], "Bearer")
        access, refresh = tokens["access_token"], tokens["refresh_token"]
        started = self.call(
            access,
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        )
        self.assertEqual(started.status_code, 200)
        self.assertEqual(started.json["result"]["serverInfo"]["name"], "velte")
        self.assertIn("apply_sql", self.tool_names(access))
        # A notification needs no answer.
        quiet = self.call(access, {"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.assertEqual(quiet.status_code, 202)
        # The code works once.
        again = self.client().post(
            "/oauth/token",
            data=dict(grant_type="authorization_code", code=code, redirect_uri=BACK,
                      client_id=client_id, code_verifier="x" * 43),
            base_url=HOST,
        )
        self.assertEqual(again.json["error"], "invalid_grant")
        turned = self.client().post(
            "/oauth/token",
            data=dict(grant_type="refresh_token", refresh_token=refresh, client_id=client_id, resource=self.url),
            base_url=HOST,
        )
        self.assertEqual(turned.status_code, 200, turned.json)
        self.assertEqual(self.call(access, {"jsonrpc": "2.0", "id": 3, "method": "ping"}).status_code, 401)
        self.assertEqual(
            self.call(turned.json["access_token"], {"jsonrpc": "2.0", "id": 3, "method": "ping"}).status_code, 200
        )
        reused = self.client().post(
            "/oauth/token",
            data=dict(grant_type="refresh_token", refresh_token=refresh, client_id=client_id),
            base_url=HOST,
        )
        self.assertEqual(reused.json["error"], "invalid_grant")
        with self.store.db.connect() as con:
            said = [row.message for row in con.execute(select(events.c.message))]
        self.assertIn("agentx signed in to this project's tools for dev@example.test", said)

    def test_looking_only_leaves_out_the_tool_that_changes(self):
        *_, tokens = self.sign_in(read_only=True)
        self.assertNotIn("apply_sql", self.tool_names(tokens["access_token"]))
        refused = self.call(
            tokens["access_token"],
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "apply_sql", "arguments": {"sql": "drop table x"}}},
        )
        self.assertEqual(refused.json["error"]["code"], -32602)

    def test_a_change_is_noted_with_who_the_agent_works_for(self):
        *_, tokens = self.sign_in()
        with patch.object(agent.Project, "sql", return_value=""):
            done = self.call(
                tokens["access_token"],
                {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                 "params": {"name": "apply_sql", "arguments": {"sql": "create table notes (id int)"}}},
            )
        self.assertFalse(done.json["result"]["isError"], done.json)
        with self.store.db.connect() as con:
            said = [row.message for row in con.execute(select(events.c.message))]
        self.assertTrue(any(m.startswith("An agent working for dev@example.test changed") for m in said), said)

    def test_the_code_needs_the_right_verifier_client_and_address(self):
        client_id = self.register().json["client_id"]
        verifier = secrets.token_urlsafe(48)
        started = self.start(client_id, verifier)
        request_token = parse_qs(urlsplit(started.headers["Location"]).query)["request"][0]
        browser, csrf = self.signed_in("dev@example.test")
        said = browser.post("/api/agent-signin", json={"request": request_token, "allow": True},
                            headers=csrf, base_url=HOST)
        code = parse_qs(urlsplit(said.json["to"]).query)["code"][0]
        other = self.register().json["client_id"]
        for wrong in (
            dict(code_verifier=secrets.token_urlsafe(48)),
            dict(client_id=other),
            dict(redirect_uri="http://localhost:9/callback"),
            dict(resource=HOST + "/mcp/" + "ab" * 10),
        ):
            data = dict(grant_type="authorization_code", code=code, redirect_uri=BACK,
                        client_id=client_id, code_verifier=verifier)
            data.update(wrong)
            answer = self.client().post("/oauth/token", data=data, base_url=HOST)
            self.assertEqual(answer.status_code, 400, wrong)
            self.assertIn(answer.json["error"], ("invalid_grant", "invalid_target"), wrong)
        # Refusals did not spend the code.
        good = self.client().post(
            "/oauth/token",
            data=dict(grant_type="authorization_code", code=code, redirect_uri=BACK,
                      client_id=client_id, code_verifier=verifier),
            base_url=HOST,
        )
        self.assertEqual(good.status_code, 200, good.json)

    def test_saying_no_sends_access_denied_and_no_code(self):
        client_id = self.register().json["client_id"]
        started = self.start(client_id, secrets.token_urlsafe(48))
        request_token = parse_qs(urlsplit(started.headers["Location"]).query)["request"][0]
        browser, csrf = self.signed_in("dev@example.test")
        said = browser.post("/api/agent-signin", json={"request": request_token, "allow": False},
                            headers=csrf, base_url=HOST)
        back = parse_qs(urlsplit(said.json["to"]).query)
        self.assertEqual(back["error"], ["access_denied"])
        self.assertNotIn("code", back)
        again = browser.get("/api/agent-signin", query_string={"request": request_token}, base_url=HOST)
        self.assertEqual(again.status_code, 404)

    def test_a_request_is_answered_once(self):
        client_id = self.register().json["client_id"]
        started = self.start(client_id, secrets.token_urlsafe(48))
        request_token = parse_qs(urlsplit(started.headers["Location"]).query)["request"][0]
        browser, csrf = self.signed_in("dev@example.test")
        first = browser.post("/api/agent-signin", json={"request": request_token, "allow": True},
                             headers=csrf, base_url=HOST)
        self.assertEqual(first.status_code, 200)
        second = browser.post("/api/agent-signin", json={"request": request_token, "allow": True},
                              headers=csrf, base_url=HOST)
        self.assertEqual(second.status_code, 404)

    def test_viewers_and_members_without_the_project_cannot_say_yes(self):
        self.store.add_user("other@example.test", self.secret, "Test", "developer")
        client_id = self.register().json["client_id"]
        for email, status in (("viewer@example.test", 403), ("other@example.test", 404)):
            started = self.start(client_id, secrets.token_urlsafe(48))
            request_token = parse_qs(urlsplit(started.headers["Location"]).query)["request"][0]
            browser, csrf = self.signed_in(email)
            shown = browser.get("/api/agent-signin", query_string={"request": request_token}, base_url=HOST)
            self.assertEqual(shown.status_code, status, email)
            said = browser.post("/api/agent-signin", json={"request": request_token, "allow": True},
                                headers=csrf, base_url=HOST)
            self.assertEqual(said.status_code, status, email)

    def test_the_answer_page_needs_the_console_sign_in(self):
        answer = self.client().get("/api/agent-signin", query_string={"request": "x" * 40}, base_url=HOST)
        self.assertEqual(answer.status_code, 401)


class Registering(Base):
    def test_only_this_computer_may_receive_a_sign_in(self):
        for uri in (
            "https://evil.example/callback",
            "http://evil.example/callback",
            "http://localhost@evil.example/callback",
            "http://localhost:33418/callback#x",
            "javascript:alert(1)",
            "http://127.0.0.1.evil.example/cb",
        ):
            self.assertFalse(loopback(uri), uri)
            self.assertEqual(self.register(uris=[uri]).status_code, 400, uri)
        for uri in (BACK, "http://127.0.0.1:5000/cb", "http://[::1]:8080/cb"):
            self.assertTrue(loopback(uri), uri)

    def test_only_public_clients_register(self):
        answer = self.client().post(
            "/oauth/register",
            json={"redirect_uris": [BACK], "token_endpoint_auth_method": "client_secret_basic"},
            base_url=HOST,
        )
        self.assertEqual(answer.status_code, 400)

    def test_an_unregistered_return_address_gets_no_redirect(self):
        client_id = self.register().json["client_id"]
        answer = self.client().get(
            "/oauth/authorize",
            query_string=dict(response_type="code", client_id=client_id,
                              redirect_uri="http://localhost:1/other", code_challenge="a" * 43,
                              code_challenge_method="S256", resource=self.url),
            base_url=HOST,
        )
        self.assertEqual(answer.status_code, 400)
        self.assertNotIn("Location", answer.headers)

    def test_bad_requests_go_back_with_an_error(self):
        client_id = self.register().json["client_id"]
        answer = self.client().get(
            "/oauth/authorize",
            query_string=dict(response_type="code", client_id=client_id, redirect_uri=BACK,
                              code_challenge_method="plain", code_challenge="a" * 43,
                              state="z", resource=self.url),
            base_url=HOST,
        )
        self.assertEqual(answer.status_code, 303)
        back = parse_qs(urlsplit(answer.headers["Location"]).query)
        self.assertEqual(back["error"], ["invalid_request"])
        self.assertEqual(back["state"], ["z"])
        nowhere = self.start(client_id, secrets.token_urlsafe(48), resource="https://elsewhere.example/mcp/x")
        self.assertEqual(parse_qs(urlsplit(nowhere.headers["Location"]).query)["error"], ["invalid_target"])

    def test_registration_is_limited_per_source(self):
        client = self.client()
        answers = [self.register(client).status_code for _ in range(12)]
        self.assertEqual(answers[:10], [201] * 10)
        self.assertEqual(answers[10:], [429, 429])


class Keys(Base):
    def make_key(self, email, read_only=True):
        browser, csrf = self.signed_in(email)
        made = browser.post("/api/projects/%s/agents" % self.ref, json={"label": "script", "readOnly": read_only},
                            headers=csrf, base_url=HOST)
        self.assertEqual(made.status_code, 200, made.json)
        return browser, csrf, made.json["key"]

    def test_a_key_works_until_it_is_ended(self):
        browser, csrf, key = self.make_key("dev@example.test", read_only=False)
        self.assertIn("apply_sql", self.tool_names(key))
        listed = browser.get("/api/projects/%s/agents" % self.ref, base_url=HOST).json["agents"]
        self.assertEqual([(a["kind"], a["label"], a["mine"]) for a in listed], [("key", "script", True)])
        self.assertNotIn("key", listed[0])
        ended = browser.post("/api/projects/%s/agents/%d/end" % (self.ref, listed[0]["id"]),
                             json={}, headers=csrf, base_url=HOST)
        self.assertEqual(ended.status_code, 200)
        self.assertEqual(self.call(key, {"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code, 401)

    def test_a_developer_cannot_end_someone_elses_key_but_an_owner_can(self):
        _, _, key = self.make_key("owner@example.test")
        browser, csrf = self.signed_in("dev@example.test")
        self.assertEqual(browser.get("/api/projects/%s/agents" % self.ref, base_url=HOST).json["agents"], [])
        with self.store.db.connect() as con:
            owners = con.scalar(select(agent_access.c.id))
        refused = browser.post("/api/projects/%s/agents/%d/end" % (self.ref, owners), json={},
                               headers=csrf, base_url=HOST)
        self.assertEqual(refused.status_code, 404)
        _, _, dev_key = self.make_key("dev@example.test")
        owner, owner_csrf = self.signed_in("owner@example.test")
        listed = owner.get("/api/projects/%s/agents" % self.ref, base_url=HOST).json["agents"]
        self.assertEqual(len(listed), 2)
        theirs = next(a for a in listed if not a["mine"])
        self.assertEqual(theirs["email"], "dev@example.test")
        ended = owner.post("/api/projects/%s/agents/%d/end" % (self.ref, theirs["id"]), json={},
                           headers=owner_csrf, base_url=HOST)
        self.assertEqual(ended.status_code, 200)
        self.assertEqual(self.call(dev_key, {"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code, 401)

    def test_viewers_cannot_make_keys(self):
        browser, csrf = self.signed_in("viewer@example.test")
        answer = browser.post("/api/projects/%s/agents" % self.ref, json={}, headers=csrf, base_url=HOST)
        self.assertIn(answer.status_code, (403, 404))

    def test_a_key_stops_when_its_member_loses_the_project(self):
        _, _, key = self.make_key("dev@example.test")
        dev = self.member("dev@example.test")
        with self.store.db.begin() as con:
            con.execute(delete(grants).where(grants.c.member == dev["id"]))
        self.assertEqual(self.call(key, {"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code, 401)

    def test_a_key_stops_when_its_member_becomes_a_viewer(self):
        _, _, key = self.make_key("dev@example.test")
        with self.store.db.begin() as con:
            con.execute(update(users).where(users.c.email == "dev@example.test").values(role="viewer"))
        self.assertEqual(self.call(key, {"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code, 401)

    def test_removing_a_member_removes_their_access(self):
        _, _, key = self.make_key("dev@example.test")
        members.remove(self.store, self.member("owner@example.test"), self.member("dev@example.test")["id"])
        with self.store.db.connect() as con:
            self.assertEqual(con.execute(select(agent_access)).all(), [])
        self.assertEqual(self.call(key, {"jsonrpc": "2.0", "id": 1, "method": "ping"}).status_code, 401)

    def test_a_key_is_for_its_own_project_only(self):
        _, _, key = self.make_key("dev@example.test")
        other = self.store.create(self.member("dev@example.test"), "Other", uuid4().hex)
        answer = self.call(key, {"jsonrpc": "2.0", "id": 1, "method": "ping"}, path="/mcp/" + other["ref"])
        self.assertEqual(answer.status_code, 401)

    def test_deleting_the_project_takes_its_agent_access(self):
        self.make_key("dev@example.test")
        self.store.forget(self.project["id"])
        with self.store.db.connect() as con:
            self.assertEqual(con.execute(select(agent_access)).all(), [])


class TheEndpoint(Base):
    def setUp(self):
        super().setUp()
        browser, csrf = self.signed_in("dev@example.test")
        self.key = browser.post("/api/projects/%s/agents" % self.ref, json={}, headers=csrf,
                                base_url=HOST).json["key"]

    def test_a_web_page_cannot_drive_the_tools(self):
        answer = self.call(self.key, {"jsonrpc": "2.0", "id": 1, "method": "ping"},
                           Origin="https://evil.example")
        self.assertEqual(answer.status_code, 403)

    def test_get_and_delete_are_not_offered(self):
        for method in ("get", "delete"):
            answer = getattr(self.client(), method)(
                "/mcp/" + self.ref, headers={"Authorization": "Bearer " + self.key}, base_url=HOST
            )
            self.assertEqual(answer.status_code, 405)
            self.assertEqual(answer.headers["Allow"], "POST")

    def test_a_large_message_is_accepted_here_but_not_by_the_console(self):
        big = {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"pad": "x" * 100_000}}
        self.assertEqual(self.call(self.key, big).status_code, 200)
        browser, csrf = self.signed_in("dev@example.test")
        refused = browser.post("/api/projects/%s/agents" % self.ref, json={"label": "x" * 100_000},
                               headers=csrf, base_url=HOST)
        self.assertEqual(refused.status_code, 413)

    def test_a_batch_gets_a_list_of_answers(self):
        answer = self.call(self.key, [
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
        ])
        self.assertEqual([item["id"] for item in answer.json], [1])

    def test_console_writes_still_need_json_from_the_console(self):
        browser, csrf = self.signed_in("dev@example.test")
        refused = browser.post("/api/projects/%s/agents" % self.ref, data="label=x",
                               headers=csrf, base_url=HOST)
        self.assertEqual(refused.status_code, 403)


if __name__ == "__main__":
    unittest.main()
