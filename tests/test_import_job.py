"""An import started from the console instead of a terminal. No cloud
connections or real credentials: the database work itself is stood in for."""

import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import psycopg
from sqlalchemy import select

from velte import importing, migration as m
from velte.filecopy import Outcome
from velte.store import Store, events, grants, users
from velte.web import app_for


CLOUD = "abcdefghijklmnopqrst"
POOL = "aws-0-ca-central-1.pooler.supabase.com"
SECRET = "fixture-cloud-password"
PEM = "-----BEGIN CERTIFICATE-----\nZml4dHVyZQ==\n-----END CERTIFICATE-----\n"
CONFIG = dict(
    POSTGRES_PASSWORD="test-local-only",
    REGION="stub",
    S3_PROTOCOL_ACCESS_KEY_ID="local-id",
    S3_PROTOCOL_ACCESS_KEY_SECRET="local-secret",
)


class Base(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name))
        self.addCleanup(self.store.db.dispose)
        self.owner_password = uuid4().hex
        self.store.add_user("owner@example.test", self.owner_password, "Test", "owner")
        with self.store.db.connect() as con:
            self.owner = con.execute(select(users)).mappings().one()
        self.project = self.store.create(self.owner, "Trial", uuid4().hex)
        self.store.transition(self.project["id"], "ready", "Ready")
        self.ref = self.project["ref"]
        self.enterContext(patch.object(m, "project_settings", return_value=CONFIG))
        self.connect = self.enterContext(patch.object(m.psycopg, "connect"))
        self.db = self.connect.return_value.__enter__.return_value
        self.enterContext(patch.object(m, "check_destination"))
        self.enterContext(patch.object(m, "client", return_value="pg_dump"))
        self.enterContext(
            patch.object(
                m,
                "inspect_source",
                return_value=m.Plan(
                    ("public", "finance"),
                    [("public", "things"), ("finance", "bills")],
                    [("public", "things_id_seq")],
                    3,
                    2,
                    45,
                    "snapshot",
                    17,
                ),
            )
        )
        self.restore = self.enterContext(patch.object(m, "restore", return_value=105))

    def history(self):
        with self.store.db.connect() as con:
            return list(con.scalars(select(events.c.message).order_by(events.c.id)))

    def until(self, read, *states):
        """Wait for the job to reach one of the states."""
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            status = read()
            if status and status["state"] in states:
                return status
            time.sleep(0.02)
        self.fail("The import never reached %s: %s" % (states, read()))


class Jobs(Base):
    def setUp(self):
        super().setUp()
        self.imports = importing.Imports(self.store)
        self.addCleanup(self.close)

    def close(self):
        """Leave no check waiting, so the project's lock is let go."""
        self.imports.decide(self.ref, False)
        for job in self.imports.jobs.values():
            job.join(10)

    def start(self, **more):
        return self.imports.database(
            self.project, CLOUD, POOL, SECRET, more.get("certificate")
        )

    def status(self):
        return self.imports.status(self.ref)

    def test_checks_then_waits_for_the_owner_before_writing(self):
        self.start()
        status = self.until(self.status, "review")
        self.assertEqual(status["progress"], {"phase": "review"})
        self.assertIsNone(status["finishedAt"])
        self.assertEqual(
            status["plan"],
            {
                "source": CLOUD,
                "version": 17,
                "schemas": ["public", "finance"],
                "tables": 2,
                "sequences": 1,
                "users": 3,
                "buckets": 2,
                "files": 45,
                "extensions": [],
                "otherBuckets": {},
                "leftOut": [],
            },
        )
        self.restore.assert_not_called()
        self.assertEqual(self.history()[-1], "Ready")

    def test_copies_when_the_owner_says_so_and_records_it(self):
        self.start()
        self.until(self.status, "review")
        self.imports.decide(self.ref, True)
        status = self.until(self.status, "done")
        self.assertEqual(status["progress"]["phase"], "commit")
        self.assertGreaterEqual(status["finishedAt"], status["startedAt"])
        self.restore.assert_called_once()
        self.db.commit.assert_called_once()
        self.assertEqual(
            self.history()[-1],
            f"Database imported from {CLOUD}. Verified 105 application rows and 3 Auth accounts.",
        )
        self.assertIn("Database copy committed.", " ".join(status["lines"]))

    def test_copy_counters_and_failure_keep_the_last_real_phase(self):
        def fail_copy(*args, progress, **kwargs):
            progress("rows", 0, 2, item="public.contacts")
            self.named = self.status()["progress"]
            progress("rows", 1, 2)
            self.during_copy = self.status()
            progress("verify", 1, 4)
            raise m.ImportIssue("Verification failed.")

        self.restore.side_effect = fail_copy
        self.start()
        self.until(self.status, "review")
        self.imports.decide(self.ref, True)
        status = self.until(self.status, "failed")
        # The table in hand is named while it is copied, and not after.
        self.assertEqual(
            self.named, {"phase": "rows", "completed": 0, "total": 2, "item": "public.contacts"}
        )
        self.assertEqual(self.during_copy["state"], "copying")
        self.assertEqual(self.during_copy["progress"], {"phase": "rows", "completed": 1, "total": 2})
        self.assertEqual(status["progress"], {"phase": "verify", "completed": 1, "total": 4})
        self.assertNotIn(SECRET, json.dumps(status))
        self.db.commit.assert_not_called()

    def test_cancelling_writes_nothing(self):
        self.start()
        self.until(self.status, "review")
        self.imports.decide(self.ref, False)
        self.until(self.status, "cancelled")
        self.restore.assert_not_called()
        self.db.commit.assert_not_called()
        self.assertEqual(self.history()[-1], "Ready")

    def test_an_unanswered_check_is_given_up(self):
        with patch.object(importing, "REVIEW_SECONDS", 0.05):
            self.start()
            self.until(self.status, "cancelled")
        self.restore.assert_not_called()

    def test_the_password_is_never_reported_back(self):
        self.start()
        self.until(self.status, "review")
        self.imports.decide(self.ref, True)
        status = self.until(self.status, "done")
        self.assertNotIn(SECRET, json.dumps(status) + str(self.history()))
        used = self.connect.call_args_list[-1].kwargs
        self.assertEqual(used["password"], SECRET)
        self.assertEqual(used["sslmode"], "verify-full")

    def test_one_import_at_a_time(self):
        self.start()
        self.until(self.status, "review")
        with self.assertRaises(importing.Busy):
            self.start()
        self.imports.decide(self.ref, False)
        self.until(self.status, "cancelled")
        self.start()
        self.until(self.status, "review")
        self.imports.decide(self.ref, False)

    def test_an_unverified_connection_asks_for_the_certificate(self):
        self.connect.side_effect = [
            self.connect.return_value,
            psycopg.OperationalError("certificate verify failed"),
        ]
        self.start()
        status = self.until(self.status, "failed")
        self.assertEqual(status["needs"], "certificate")
        self.assertIn("certificate", status["error"])
        self.restore.assert_not_called()

    def test_a_given_certificate_is_used_and_then_removed(self):
        self.start(certificate=PEM)
        self.until(self.status, "review")
        used = self.connect.call_args_list[-1].kwargs
        path = Path(used["sslrootcert"])
        self.assertEqual(used["sslmode"], "verify-full")
        self.assertEqual(path.read_text(encoding="ascii"), PEM)
        self.imports.decide(self.ref, False)
        self.until(self.status, "cancelled")
        deadline = time.monotonic() + 5
        while path.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertFalse(path.exists())

    def test_a_certificate_that_proved_a_connection_is_kept_for_next_time(self):
        self.assertFalse(self.imports.certificate_kept())
        self.start(certificate=PEM)
        self.until(self.status, "review")
        self.imports.decide(self.ref, False)
        self.until(self.status, "cancelled")
        self.assertTrue(self.imports.certificate_kept())
        # The next check is started without one, and is verified with the kept one.
        self.start()
        self.until(self.status, "review")
        used = self.connect.call_args_list[-1].kwargs
        self.assertEqual(used["sslmode"], "verify-full")
        self.assertEqual(Path(used["sslrootcert"]).read_text(encoding="ascii"), PEM)
        self.assertEqual(Path(used["sslrootcert"]).parent, self.store.root)
        self.imports.decide(self.ref, False)
        self.until(self.status, "cancelled")
        self.assertTrue(Path(used["sslrootcert"]).exists())

    def test_a_certificate_that_never_connected_is_not_kept(self):
        self.connect.side_effect = [
            self.connect.return_value,
            psycopg.OperationalError("certificate verify failed"),
        ]
        self.start(certificate=PEM)
        self.until(self.status, "failed")
        self.assertFalse(self.imports.certificate_kept())

    def test_a_newly_chosen_certificate_replaces_the_kept_one(self):
        other = PEM.replace("Zml4dHVyZQ==", "b3RoZXI=")
        for pem in (PEM, other):
            self.start(certificate=pem)
            self.until(self.status, "review")
            self.imports.decide(self.ref, False)
            self.until(self.status, "cancelled")
        self.start()
        self.until(self.status, "review")
        used = self.connect.call_args_list[-1].kwargs
        self.assertEqual(Path(used["sslrootcert"]).read_text(encoding="ascii"), other)
        self.imports.decide(self.ref, False)
        self.until(self.status, "cancelled")

    def test_only_a_certificate_is_taken_as_one(self):
        for bad in ("C:\\Windows\\win.ini", "x" * 9000, "-----BEGIN PRIVATE KEY-----\nAA==\n"):
            with self.subTest(bad=bad[:20]), self.assertRaises(m.ImportIssue):
                self.start(certificate=bad)
        self.assertIsNone(self.status())

    def test_a_wrong_address_never_starts(self):
        with self.assertRaises(m.ImportIssue):
            self.imports.database(self.project, CLOUD, "127.0.0.1", SECRET, None)
        self.assertIsNone(self.status())

    def test_a_database_error_says_nothing_of_the_records(self):
        self.restore.side_effect = psycopg.ProgrammingError("sensitive data here")
        self.start()
        self.until(self.status, "review")
        self.imports.decide(self.ref, True)
        status = self.until(self.status, "failed")
        self.assertNotIn("sensitive", json.dumps(status))
        self.assertNotIn("--ca", status["error"])
        self.db.commit.assert_not_called()

    def test_an_unforeseen_fault_says_where_it_arose_and_not_what_it_said(self):
        self.restore.side_effect = KeyError("sensitive data here")
        self.start()
        self.until(self.status, "review")
        self.imports.decide(self.ref, True)
        status = self.until(self.status, "failed")
        self.assertNotIn("sensitive", json.dumps(status))
        self.assertIn("a fault in Velte itself", status["error"])
        self.assertRegex(status["error"], r"\(KeyError at migration\.py line \d+\)")
        # The path it took is kept for whoever has to find it, without its words.
        kept = (self.store.root / importing.FAULTS).read_text(encoding="utf8")
        self.assertIn("database import: KeyError", kept)
        self.assertRegex(kept, r"migration\.py:\d+ in run_import")
        self.assertNotIn("sensitive", kept)
        self.db.commit.assert_not_called()

    def test_files_are_copied_from_the_page_with_the_keys_typed_there(self):
        self.start()
        self.until(self.status, "review")
        self.imports.decide(self.ref, True)
        self.until(self.status, "done")
        self.db.execute.return_value = [("media",)]
        with (
            patch.object(m, "Service", side_effect=lambda *settings, **more: settings) as service,
            patch.object(m, "copy_bucket", return_value=Outcome(copied=7, size=4096)) as run,
        ):
            self.imports.files(self.project, CLOUD, "ca-central-1", "source-id", "source-secret")
            status = self.until(self.status, "done")
        self.assertEqual(status["kind"], "files")
        self.assertEqual(run.call_count, 1)
        # The keys typed on the page are the ones the cloud is asked with.
        self.assertEqual(service.call_args_list[0].args[1:4], ("ca-central-1", "source-id", "source-secret"))
        self.assertIn("Storage copied and verified", self.history()[-1])
        self.assertIn("Verified 7 files.", self.history()[-1])
        self.assertIn("7 files copied, 0 already there, 0.0 MB read back and compared.", status["lines"])
        said = json.dumps(status) + str(self.history())
        for secret in ("source-id", "source-secret", "local-id", "local-secret"):
            self.assertNotIn(secret, said)


class Console(Base):
    """The same, through the console's own addresses."""

    def setUp(self):
        super().setUp()
        self.app = app_for(self.store)
        self.client = self.sign_in("owner@example.test", self.owner_password)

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

    def post(self, path, data, client=None):
        client = client or self.client
        return client.post(
            f"/api/projects/{self.ref}/{path}",
            json=data,
            headers={"X-CSRF-Token": client.csrf, "Origin": "http://localhost"},
        )

    def status(self):
        return self.client.get(f"/api/projects/{self.ref}/import").get_json()["job"]

    def test_the_whole_import_from_the_page(self):
        first = self.client.get(f"/api/projects/{self.ref}/import").get_json()
        # Files are copied by Velte itself, and no certificate is kept yet.
        self.assertEqual((first["fileCopier"], first["certificate"]), (True, False))
        # Before a database has been imported there are no buckets to speak of.
        self.assertIsNone(first["buckets"])
        self.db.execute.return_value.fetchone.return_value = (0,)
        self.assertIsNone(first["job"])
        self.assertIn("fileCopier", first)
        started = self.post("import", {"source": CLOUD, "host": POOL, "password": SECRET})
        self.assertEqual(started.status_code, 202, started.get_data(as_text=True))
        self.assertNotIn(SECRET, started.get_data(as_text=True))
        self.until(self.status, "review")
        self.assertEqual(self.post("import/decision", {"copy": True}).status_code, 200)
        status = self.until(self.status, "done")
        self.assertNotIn(SECRET, json.dumps(status))
        self.assertIn("Database imported from " + CLOUD, self.history()[-1])
        # Afterwards the page is told how many buckets came across.
        after = self.client.get(f"/api/projects/{self.ref}/import").get_json()
        self.assertEqual(after["buckets"], 0)

    def test_review_tracks_receipts_and_is_reset_by_a_new_verified_copy(self):
        pid = self.project["id"]
        path = f"/api/projects/{self.ref}"

        def detail():
            with (patch("velte.web.host_status", return_value=({}, {})),
                  patch("velte.web.report", return_value=dict(live="unknown", healthy=0, total=0, reason=""))):
                return self.client.get(path).get_json()

        def record(message):
            with self.store.db.begin() as con:
                self.store.log(con, pid, message)

        payload = {"name": "auth", "checked": True, "revision": 1}
        self.assertNotIn("importReview", detail())
        self.assertEqual(self.post("import/checks", payload).status_code, 409)
        record(f"Database imported from {CLOUD}. Verified 1,104 application rows and 1 Supabase Auth account.")
        record(f"Storage copied and verified for 2 buckets from {CLOUD}.")
        review = detail()["importReview"]
        self.assertEqual((review["rows"], review["accounts"], review["buckets"]), (1104, 1, 2))
        self.assertIsNone(review["files"])
        payload["revision"] = review["revision"]
        for invalid in ({"name": "invalid"}, {"checked": "true"}, {"revision": True}):
            self.assertEqual(self.post("import/checks", payload | invalid).status_code, 400)
        for name in ("auth", "access", "auth"):
            self.assertEqual(self.post("import/checks", payload | {"name": name}).status_code, 200)
        self.assertEqual(detail()["importReview"]["checked"], ["access", "auth"])
        self.assertEqual(self.post("import/checks", payload | {"checked": False}).status_code, 200)
        self.assertEqual(detail()["importReview"]["checked"], ["access"])
        record(f"Storage copied and verified for 1 bucket from {CLOUD}. Verified 1,003 files.")
        newer = detail()["importReview"]
        self.assertEqual(newer["files"], 1003)
        self.assertEqual(newer["checked"], [])
        self.assertEqual(self.post("import/checks", payload).status_code, 409)
        record(f"Database imported from {CLOUD}. Verified 1 application row and 0 Auth accounts.")
        newest = detail()
        self.assertEqual(len(newest["imports"]), 1)
        self.assertIsNone(newest["importReview"]["buckets"])
        self.assertEqual(newest["importReview"]["accounts"], 0)
        self.store.forget(pid)

    def test_what_is_sent_must_be_complete_and_plain(self):
        for body in (
            {"source": CLOUD, "host": POOL},
            {"source": CLOUD, "host": POOL, "password": ""},
            {"source": CLOUD, "host": POOL, "password": ["a"]},
            {"source": CLOUD, "host": "localhost", "password": SECRET},
            {"source": "short", "host": POOL, "password": SECRET},
            {"source": CLOUD, "host": POOL, "password": SECRET, "certificate": "nope"},
        ):
            with self.subTest(body=sorted(body)):
                answer = self.post("import", body)
                self.assertEqual(answer.status_code, 400)
                self.assertNotIn(SECRET, answer.get_data(as_text=True))
        self.assertIsNone(self.status())

    def test_a_second_start_is_refused_while_one_runs(self):
        body = {"source": CLOUD, "host": POOL, "password": SECRET}
        self.assertEqual(self.post("import", body).status_code, 202)
        self.until(self.status, "review")
        self.assertEqual(self.post("import", body).status_code, 409)
        self.post("import/decision", {"copy": False})
        self.until(self.status, "cancelled")

    def test_a_decision_needs_something_to_decide(self):
        self.assertEqual(self.post("import/decision", {"copy": True}).status_code, 409)

    def test_only_an_owner_of_a_ready_project(self):
        password = uuid4().hex
        self.store.add_user("dev@example.test", password, "Test", "developer")
        with self.store.db.connect() as con:
            developer = con.execute(
                select(users).where(users.c.email == "dev@example.test")
            ).mappings().one()
        with self.store.db.begin() as con:
            con.execute(grants.insert().values(project=self.project["id"], member=developer["id"]))
        other = self.sign_in("dev@example.test", password)
        body = {"source": CLOUD, "host": POOL, "password": SECRET}
        self.assertEqual(self.post("import", body, other).status_code, 403)
        self.assertEqual(self.post("import/checks", {}, other).status_code, 403)
        self.assertEqual(
            other.get(f"/api/projects/{self.ref}/import").status_code, 403
        )
        self.store.transition(self.project["id"], "paused", "Paused")
        self.assertEqual(self.post("import", body).status_code, 409)


class Extensions(TestCase):
    """What the copy does about extensions the source uses."""

    def plan(self, wanted, installed=(), available=("citext", "pg_trgm"), places=("public", "extensions")):
        return m.extension_plan(wanted, set(installed), set(available), set(places))

    def test_one_the_project_has_but_has_not_turned_on_is_turned_on(self):
        self.assertEqual(
            self.plan({"citext": "extensions", "pg_trgm": "public"}),
            ([("citext", "extensions"), ("pg_trgm", "public")], []),
        )

    def test_one_already_on_is_left_alone(self):
        self.assertEqual(self.plan({"citext": "public"}, installed=["citext"]), ([], []))

    def test_the_clouds_own_are_not_asked_for(self):
        self.assertEqual(
            self.plan({"supabase_vault": "vault", "pg_graphql": "graphql", "pg_net": "extensions"}),
            ([], []),
        )

    def test_one_the_project_does_not_have_stops_the_import(self):
        self.assertEqual(self.plan({"timescaledb": "public"}), ([], ["timescaledb"]))

    def test_one_kept_in_a_schema_not_made_yet_stops_the_import(self):
        self.assertEqual(self.plan({"citext": "app_private"}), ([], ["citext"]))

    def test_the_plan_names_what_will_be_turned_on(self):
        plan = m.Plan(("public",), [], [], 0, 0, 0, "snapshot", 17, [("citext", "extensions")])
        job = importing.Job(None, "database", SimpleNamespace(ref="a" * 20, source=CLOUD), {})
        job.review({"name": "Trial"}, CLOUD, plan)
        self.assertEqual(job.status()["plan"]["extensions"], ["citext"])


class Definitions(TestCase):
    """What is taken out of the definitions read from a cloud project."""

    DUMP = (
        "--\n-- Name: contacts; Type: TABLE; Schema: public; Owner: postgres\n--\n\n"
        'CREATE TABLE "public"."contacts" ("id" integer);\n\n\n'
        "--\n-- Name: DEFAULT PRIVILEGES FOR TABLES; Type: DEFAULT ACL; Schema: public; Owner: postgres\n--\n\n"
        'ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT ALL ON TABLES TO "anon";\n\n\n'
        "--\n-- Name: DEFAULT PRIVILEGES FOR TABLES; Type: DEFAULT ACL; Schema: public; Owner: supabase_admin\n--\n\n"
        'ALTER DEFAULT PRIVILEGES FOR ROLE "supabase_admin" IN SCHEMA "public" GRANT ALL ON TABLES TO "postgres";\n'
        'ALTER DEFAULT PRIVILEGES FOR ROLE "supabase_admin" IN SCHEMA "public" GRANT ALL ON TABLES TO "anon";\n\n\n'
        "--\n-- Name: note(); Type: FUNCTION; Schema: public; Owner: postgres\n--\n\n"
        'CREATE FUNCTION "public"."note"() RETURNS "text" LANGUAGE "sql" AS $$\n'
        "SELECT 'ALTER DEFAULT PRIVILEGES FOR ROLE \"supabase_admin\" is the platform''s';\n$$;\n"
    )

    def test_the_platforms_own_defaults_are_left_to_the_platform(self):
        kept = m.own_definitions(self.DUMP)
        self.assertNotIn('ALTER DEFAULT PRIVILEGES FOR ROLE "supabase_admin" IN SCHEMA', kept)
        self.assertNotIn("Owner: supabase_admin", kept)

    def test_everything_else_is_kept_as_it_was(self):
        kept = m.own_definitions(self.DUMP)
        self.assertIn('ALTER DEFAULT PRIVILEGES FOR ROLE "postgres" IN SCHEMA "public" GRANT ALL ON TABLES TO "anon";', kept)
        self.assertIn('CREATE TABLE "public"."contacts" ("id" integer);', kept)
        # The same words inside a function are part of that function.
        self.assertIn("SELECT 'ALTER DEFAULT PRIVILEGES FOR ROLE \"supabase_admin\" is the platform''s';", kept)

    def test_a_refusal_names_what_was_refused_without_echoing_data(self):
        class Refused(m.psycopg.Error):
            sqlstate = "42501"
            diag = SimpleNamespace(message_primary="permission denied for schema vault", message_detail="row (secret) ...")

        self.assertEqual(m.refusal(Refused()), ' The database said: "permission denied for schema vault".')

        class Clash(m.psycopg.Error):
            sqlstate = "23505"
            diag = SimpleNamespace(message_primary='duplicate key value violates unique constraint "x"', message_detail="Key (email)=(a@b.c)")

        self.assertEqual(m.refusal(Clash()), "")


class Buckets(TestCase):
    """What the check says about files it will not copy."""

    def test_the_plan_says_which_other_kinds_of_bucket_the_source_has(self):
        plan = m.Plan(("public",), [], [], 0, 0, 0, "snapshot", 17, [], {"analytics": 2, "vector": 0})
        job = importing.Job(None, "database", SimpleNamespace(ref="a" * 20, source=CLOUD), {})
        job.review({"name": "Trial"}, CLOUD, plan)
        self.assertEqual(job.status()["plan"]["otherBuckets"], {"analytics": 2})

    def test_a_bucket_setting_velte_cannot_keep_is_said_before_the_copy(self):
        plan = m.Plan(("public",), [], [], 0, 3, 0, "snapshot", 17, [], {},
                      [("versioning_status", 1), ("lifecycle_configuration", 2),
                       ("lifecycle_configuration_generation", 3), ("something_new", 1)])
        job = importing.Job(None, "database", SimpleNamespace(ref="a" * 20, source=CLOUD), {})
        job.review({"name": "Trial"}, CLOUD, plan)
        self.assertEqual(job.status()["plan"]["leftOut"], [
            "1 bucket uses file versioning in the cloud. Velte's Storage does not offer "
            "that yet, so the bucket is copied without it.",
            # Two columns of one setting are said once, with the larger count.
            "3 buckets use lifecycle rules in the cloud. Velte's Storage does not offer "
            "that yet, so they are copied without it.",
            "1 bucket uses the cloud Storage setting 'something_new' in the cloud. Velte's "
            "Storage does not offer that yet, so the bucket is copied without it.",
        ])

    def test_nothing_is_said_when_every_setting_can_be_kept(self):
        plan = m.Plan(("public",), [], [], 0, 3, 0, "snapshot", 17)
        job = importing.Job(None, "database", SimpleNamespace(ref="a" * 20, source=CLOUD), {})
        job.review({"name": "Trial"}, CLOUD, plan)
        self.assertEqual(job.status()["plan"]["leftOut"], [])

    def test_sign_in_data_with_nowhere_to_go_names_the_column(self):
        said = str(m.unknown_issue(("auth", "users"), "is_new", 12))
        self.assertIn("auth.users", said)
        self.assertIn("'is_new', used by 12 rows", said)
        self.assertIn("Nothing was copied", said)

    def test_other_kinds_are_counted_only_where_the_source_has_them(self):
        class Source:
            """A source with analytics buckets, one of them deleted, and no vector buckets."""

            def execute(self, statement, args=None):
                text = statement if isinstance(statement, str) else statement.as_string(None)
                if "pg_attribute" in text:
                    return [("id",), ("deleted_at",)] if args == ("storage", "buckets_analytics") else []
                if "buckets_analytics" in text:
                    assert "deleted_at" in text
                    return SimpleNamespace(fetchone=lambda: (2,))
                raise AssertionError(text)

        self.assertEqual(m.other_buckets(Source()), {"analytics": 2})
