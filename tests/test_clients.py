"""Velte's own client packages: what the console serves, what the gateway
does with a key of any name, and how the Python client talks to a project."""

import json
import os
import sys
import tarfile
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from velte import runtime
from velte.store import Store
from velte.web import app_for, client_packages

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "clients" / "python"))

import velte_client  # noqa: E402
from velte_client import VelteError, create_client, load_env  # noqa: E402


class Packages(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name))
        self.addCleanup(self.store.db.dispose)

    def test_the_console_serves_both_packages_without_a_sign_in(self):
        names = client_packages()
        self.assertRegex(names["js"], r"^velte-client-\d+\.\d+\.\d+\.tgz$")
        self.assertRegex(names["python"], r"^velte_client-\d+\.\d+\.\d+-py3-none-any\.whl$")
        client = app_for(self.store).test_client()
        for name in names.values():
            answer = client.get("/sdk/" + name)
            self.assertEqual(answer.status_code, 200, name)
            self.assertIn("attachment", answer.headers["Content-Disposition"])
            self.assertEqual(answer.data, (BASE / "clients" / "dist" / name).read_bytes())
            answer.close()
        # Only those two files, whatever else the folder holds.
        for name in ("nothing.tgz", "..%2Fmanage.py", "velte-client-9.9.9.tgz"):
            self.assertEqual(client.get("/sdk/" + name).status_code, 404, name)

    def test_the_javascript_package_is_complete_in_itself(self):
        with tarfile.open(BASE / "clients" / "dist" / client_packages()["js"]) as pack:
            files = set(pack.getnames())
            about = json.load(pack.extractfile("package/package.json"))
            notices = pack.extractfile("package/LICENSE").read().decode()
            types = pack.extractfile("package/dist/index.d.ts").read().decode()
        self.assertLessEqual(
            {"package/dist/index.mjs", "package/dist/index.cjs", "package/dist/index.d.ts"},
            files,
        )
        self.assertEqual(about["name"], "velte-client")
        # Installing it installs nothing else.
        self.assertFalse(about.get("dependencies"))
        self.assertFalse(about.get("peerDependencies"))
        # The licences of the code inside it travel with it.
        self.assertIn("MIT", notices)
        self.assertIn("declare class VelteClient", types)
        self.assertNotIn(' from "@', types)

    def test_the_python_package_is_complete_in_itself(self):
        with zipfile.ZipFile(BASE / "clients" / "dist" / client_packages()["python"]) as wheel:
            names = wheel.namelist()
            about = wheel.read([n for n in names if n.endswith("METADATA")][0]).decode()
            code = b"".join(wheel.read(n) for n in names if n.endswith(".py")).decode()
        self.assertIn("velte_client/__init__.py", names)
        self.assertIn("Name: velte-client", about)
        self.assertNotIn("Requires-Dist", about)
        self.assertNotIn("upabase", code)
        # The file people install is the code in this folder.
        with zipfile.ZipFile(BASE / "clients" / "dist" / client_packages()["python"]) as wheel:
            for path in (BASE / "clients/python/velte_client").glob("*.py"):
                self.assertEqual(
                    wheel.read("velte_client/" + path.name),
                    path.read_bytes().replace(b"\r\n", b"\n"),
                    path.name + " changed: run clients/python/build.py",
                )


class Gateway(unittest.TestCase):
    RULE = (
        "export LUA_AUTH_EXPR=\"\\$((headers.authorization ~= nil and "
        "headers.authorization:sub(1, 10) ~= 'Bearer sb_' and headers.authorization) or "
        "(headers.apikey == '$SUPABASE_SECRET_KEY' and 'Bearer $SERVICE_ROLE_KEY_ASYMMETRIC') or "
        "(headers.apikey == '$SUPABASE_PUBLISHABLE_KEY' and 'Bearer $ANON_KEY_ASYMMETRIC') or headers.apikey)\"\n"
    )
    OLDER = (
        "export LUA_AUTH_EXPR=\"\\$((headers.authorization ~= nil and "
        "headers.authorization:sub(1, 10) ~= 'Bearer sb_' and headers.authorization) or headers.apikey)\"\n"
    )

    def test_a_key_is_known_by_its_value_not_by_how_it_starts(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "volumes/api").mkdir(parents=True)
            script = folder / "volumes/api/kong-entrypoint.sh"
            script.write_bytes(("#!/bin/bash\nif x; then\n" + self.RULE + "else\n" + self.OLDER + "fi\n").encode())
            self.assertTrue(runtime.write_key_rule(folder))
            text = script.read_bytes()
            self.assertIn(b"headers.authorization ~= 'Bearer $SUPABASE_PUBLISHABLE_KEY'", text)
            self.assertIn(b"headers.authorization ~= 'Bearer $SUPABASE_SECRET_KEY'", text)
            # A project that still has the older names keeps working.
            self.assertEqual(text.count(b"'Bearer sb_'"), 2)
            # The branch for projects without these keys is left alone.
            self.assertIn(self.OLDER.encode(), text)
            # A shell script keeps its line endings.
            self.assertNotIn(b"\r", text)
            # Done once.
            self.assertFalse(runtime.write_key_rule(folder))
            self.assertEqual(script.read_bytes(), text)
        self.assertFalse(runtime.write_key_rule(Path(temp) / "gone"))

    def test_new_keys_carry_veltes_name(self):
        for kind, (_, start) in runtime.API_KEYS.items():
            self.assertEqual(start, "velte_" + kind + "_")
            self.assertRegex(runtime.opaque_key(start), r"^velte_%s_[\w-]{22}_[\w-]{8}$" % kind)
        claims = runtime.token("s" * 40, "anon").split(".")[1]
        import base64

        told = json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))
        self.assertEqual((told["role"], told["iss"]), ("anon", "velte"))


class Project(BaseHTTPRequestHandler):
    """Stands in for a project: records each request and answers as asked."""

    seen = []
    answers = []

    def log_message(self, *args):
        pass

    def reply(self):
        length = int(self.headers.get("Content-Length") or 0)
        parts = urlsplit(self.path)
        Project.seen.append(
            {
                "method": self.command,
                "path": parts.path,
                "query": parse_qsl(parts.query),
                "headers": {k.lower(): v for k, v in self.headers.items()},
                "body": self.rfile.read(length) if length else b"",
            }
        )
        status, headers, body = Project.answers.pop(0) if Project.answers else (200, {}, b"[]")
        self.send_response(status)
        for name, value in {"Content-Type": "application/json", **headers}.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = reply


class PythonClient(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Project)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d" % cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Project.seen.clear()
        Project.answers.clear()
        self.velte = create_client(self.url, "the-key")

    def answer(self, body=b"[]", status=200, **headers):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        Project.answers.append((status, headers, body))

    def test_a_query_is_written_as_the_data_api_reads_it(self):
        self.answer([{"id": 7, "title": "a"}], **{"Content-Range": "0-0/12"})
        found = (
            self.velte.table("notes")
            .select("id, title", count="exact")
            .eq("done", False)
            .in_("title", ["a", "b c", "d,e"])
            .is_("owner", None)
            .order("id", desc=True)
            .range(10, 19)
            .execute()
        )
        self.assertEqual((found.data[0].title, found.data[0]["id"], found.count), ("a", 7, 12))
        sent = Project.seen[0]
        self.assertEqual((sent["method"], sent["path"]), ("GET", "/rest/v1/notes"))
        self.assertEqual(
            sent["query"],
            [
                ("select", "id,title"),
                ("order", "id.desc"),
                ("offset", "10"),
                ("limit", "10"),
                ("done", "eq.false"),
                ("title", 'in.(a,"b c","d,e")'),
                ("owner", "is.null"),
            ],
        )
        self.assertEqual(sent["headers"]["apikey"], "the-key")
        self.assertEqual(sent["headers"]["authorization"], "Bearer the-key")
        self.assertEqual(sent["headers"]["prefer"], "count=exact")
        self.assertIn("velte-client-python/", sent["headers"]["x-client-info"])

    def test_rows_of_one_insert_may_name_different_columns(self):
        self.answer([{"id": 1}, {"id": 2}], status=201)
        self.velte.table("notes").insert([{"title": "a"}, {"title": "b", "done": True}]).execute()
        sent = Project.seen[0]
        self.assertEqual(sent["method"], "POST")
        self.assertEqual(sent["query"], [("columns", '"title","done"')])
        self.assertEqual(sent["headers"]["prefer"], "return=representation,missing=default")
        self.assertEqual(json.loads(sent["body"]), [{"title": "a"}, {"title": "b", "done": True}])
        # One row, or rows that agree, need neither.
        self.answer([{"id": 3}], status=201)
        self.velte.table("notes").insert({"title": "c"}).execute()
        self.assertEqual(Project.seen[1]["query"], [])

    def test_a_change_without_a_filter_is_never_sent(self):
        for change in (
            lambda: self.velte.table("notes").delete().execute(),
            lambda: self.velte.table("notes").update({"done": True}).execute(),
        ):
            with self.assertRaises(VelteError) as refused:
                change()
            self.assertIn("filter", str(refused.exception))
        self.assertEqual(Project.seen, [])
        self.answer([], status=200)
        self.velte.table("notes").delete().eq("id", 4).execute()
        self.assertEqual((Project.seen[0]["method"], Project.seen[0]["query"]), ("DELETE", [("id", "eq.4")]))

    def test_a_refusal_keeps_what_the_project_said(self):
        self.answer(
            {"code": "42501", "message": "permission denied for table notes", "hint": "grant it", "details": None},
            status=403,
        )
        with self.assertRaises(VelteError) as refused:
            self.velte.table("notes").select("*").execute()
        error = refused.exception
        self.assertEqual(
            (error.status, error.code, error.hint, str(error)),
            (403, "42501", "grant it", "permission denied for table notes"),
        )
        # Each service words a refusal differently.
        self.answer({"error_code": "invalid_credentials", "msg": "Invalid login credentials"}, status=400)
        with self.assertRaises(VelteError) as refused:
            self.velte.auth.sign_in_with_password(email="a@example.test", password="x")
        self.assertEqual((refused.exception.code, str(refused.exception)), ("invalid_credentials", "Invalid login credentials"))
        self.answer(b"<html>gateway down</html>", status=502, **{"Content-Type": "text/html"})
        with self.assertRaises(VelteError) as refused:
            self.velte.rpc("anything").execute()
        self.assertEqual(refused.exception.status, 502)
        with self.assertRaises(VelteError) as refused:
            create_client("http://127.0.0.1:9", "k", timeout=2).table("t").select("*").execute()
        self.assertEqual(refused.exception.status, 0)
        self.assertIn("Could not reach the project", str(refused.exception))

    def test_one_row_or_none(self):
        self.answer({"id": 1, "title": "a"})
        self.assertEqual(self.velte.table("notes").select("*").eq("id", 1).single().execute().data.title, "a")
        self.assertEqual(Project.seen[0]["headers"]["accept"], "application/vnd.pgrst.object+json")
        self.answer({"code": "PGRST116", "details": "The result contains 0 rows", "message": "none"}, status=406)
        self.assertIsNone(self.velte.table("notes").select("*").eq("id", 2).maybe_single().execute().data)
        self.answer({"code": "PGRST116", "details": "The result contains 3 rows", "message": "many"}, status=406)
        with self.assertRaises(VelteError):
            self.velte.table("notes").select("*").maybe_single().execute()

    def test_after_sign_in_requests_are_made_as_that_person(self):
        self.answer({"access_token": "users-token", "refresh_token": "again", "expires_in": 3600, "user": {"id": "u1", "email": "a@example.test"}})
        signed = self.velte.auth.sign_in_with_password(email="a@example.test", password="long enough")
        self.assertEqual((signed.user.email, signed.session.access_token), ("a@example.test", "users-token"))
        sent = Project.seen[0]
        self.assertEqual((sent["path"], sent["query"]), ("/auth/v1/token", [("grant_type", "password")]))
        self.assertEqual(sent["headers"]["authorization"], "Bearer the-key")
        self.answer([])
        self.velte.table("notes").select("*").execute()
        self.assertEqual(Project.seen[1]["headers"]["authorization"], "Bearer users-token")
        self.assertEqual(Project.seen[1]["headers"]["apikey"], "the-key")
        self.answer(b"", status=204)
        self.velte.auth.sign_out()
        self.assertEqual(Project.seen[2]["path"], "/auth/v1/logout")
        self.assertIsNone(self.velte.auth.get_user())
        self.answer([])
        self.velte.table("notes").select("*").execute()
        self.assertEqual(Project.seen[3]["headers"]["authorization"], "Bearer the-key")
        # A sign-up that waits for a confirmation email has no session yet.
        self.answer({"id": "u2", "email": "b@example.test"})
        waiting = self.velte.auth.sign_up(email="b@example.test", password="long enough")
        self.assertIsNone(waiting.session)
        self.assertEqual(waiting.user.email, "b@example.test")

    def test_files_and_functions(self):
        self.answer({"Key": "docs/a b.txt"})
        self.velte.storage.from_("docs").upload("folder/a b.txt", b"hello", upsert=True)
        sent = Project.seen[0]
        self.assertEqual((sent["method"], sent["path"], sent["body"]), ("POST", "/storage/v1/object/docs/folder/a%20b.txt", b"hello"))
        self.assertEqual((sent["headers"]["content-type"], sent["headers"]["x-upsert"]), ("text/plain", "true"))
        self.answer(b"raw bytes", **{"Content-Type": "application/octet-stream"})
        self.assertEqual(self.velte.storage.from_("docs").download("folder/a b.txt"), b"raw bytes")
        self.answer({"signedURL": "/object/sign/docs/a.txt?token=t"})
        self.assertEqual(
            self.velte.storage.from_("docs").create_signed_url("a.txt", 60),
            self.url + "/storage/v1/object/sign/docs/a.txt?token=t",
        )
        self.answer({"hello": "Ada"})
        self.assertEqual(self.velte.functions.invoke("greet", body={"name": "Ada"}).hello, "Ada")
        self.assertEqual((Project.seen[3]["path"], json.loads(Project.seen[3]["body"])), ("/functions/v1/greet", {"name": "Ada"}))
        self.answer(b"plain words", **{"Content-Type": "text/plain; charset=utf-8"})
        self.assertEqual(self.velte.functions.invoke("greet", body="hi"), "plain words")

    def test_the_address_and_key_come_from_a_settings_file(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / ".env"
            path.write_text('# for the app\nexport VELTE_URL=%s\nVELTE_KEY="from-file"\nNOT A LINE\n' % self.url)
            kept = {name: os.environ.pop(name, None) for name in ("VELTE_URL", "VELTE_KEY")}
            try:
                with self.assertRaises(VelteError) as refused:
                    create_client()
                self.assertIn("Connect screen", str(refused.exception))
                self.assertEqual(load_env(path), ["VELTE_URL", "VELTE_KEY"])
                # What the environment already has wins over the file.
                self.assertEqual(load_env(path), [])
                self.answer([])
                create_client().table("notes").select("*").execute()
                self.assertEqual(Project.seen[0]["headers"]["apikey"], "from-file")
                self.assertEqual(load_env(Path(temp) / "missing"), [])
            finally:
                for name, value in kept.items():
                    os.environ.pop(name, None)
                    if value is not None:
                        os.environ[name] = value
        with self.assertRaises(VelteError):
            velte_client.Client("ftp://somewhere", "k")


if __name__ == "__main__":
    unittest.main()
