"""Safety checks for the operator-only importer. No cloud connections or credentials."""

from contextlib import redirect_stdout
import io
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import psycopg
from sqlalchemy import select

from velte import migration as m
from velte.filecopy import Outcome, Refused
from velte.store import Store, events, users


CLOUD = "abcdefghijklmnopqrst"
POOL = "aws-0-ca-central-1.pooler.supabase.com"
DIRECT = f"db.{CLOUD}.supabase.co"
CONFIG = dict(
    POSTGRES_PASSWORD="test-local-only",
    REGION="stub",
    S3_PROTOCOL_ACCESS_KEY_ID="local-id",
    S3_PROTOCOL_ACCESS_KEY_SECRET="local-secret",
)


class Connections(TestCase):
    def test_supported_sources_and_verified_ssl(self):
        for host, login in [(POOL, "postgres." + CLOUD), (DIRECT, "postgres")]:
            opts = m.source_address(CLOUD, host)
            self.assertEqual((opts["port"], opts["user"]), (5432, login))
            self.assertEqual(
                (opts["sslmode"], opts["sslrootcert"]), ("verify-full", "system")
            )
        for host in [
            POOL + ".invalid",
            "localhost",
            POOL + ":6543",
            "db." + ("z" * 20) + ".supabase.co",
            DIRECT + "/postgres",
            "127.0.0.1",
            "aws-0-x.pooler.supabase.com",
            POOL + "\n",
        ]:
            with self.subTest(host=host), self.assertRaises(m.ImportIssue):
                m.source_address(CLOUD, host)
        with self.assertRaises(m.ImportIssue):
            m.source_address(CLOUD + "0", POOL)

    def test_local_session_port_and_tenant(self):
        project = {"id": 3, "ref": "9" * 20}
        opts = m.destination(project, CONFIG)
        self.assertEqual(
            (opts["host"], opts["hostaddr"], opts["port"]),
            ("127.0.0.1", "127.0.0.1", 24007),
        )
        self.assertEqual(opts["user"], "postgres." + project["ref"])
        with self.assertRaises(m.ImportIssue):
            m.destination(project, dict(CONFIG, POOLER_TENANT_ID="other"))

    def test_certificate_retry_never_downgrades_tls(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "fixture.crt"
            path.touch()
            address = m.source_address(CLOUD, DIRECT)
            with (
                patch.object(
                    m.psycopg,
                    "connect",
                    side_effect=[
                        psycopg.OperationalError("certificate verify failed"),
                        "ok",
                    ],
                ) as connect,
                patch("builtins.input", return_value=str(path)),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(m.cloud_connection(address), "ok")
                self.assertEqual(connect.call_count, 2)
                self.assertTrue(
                    all(
                        c.kwargs["sslmode"] == "verify-full"
                        for c in connect.call_args_list
                    )
                )
                self.assertEqual(address["sslrootcert"], str(path.resolve()))

    def test_dump_scoped_and_only_header_commands_removed(self):
        address = dict(m.source_address(CLOUD, POOL), password="test-db-only")
        body = b'-- PostgreSQL database dump\n\n\\restrict abc123\n\nSET idle_in_transaction_session_timeout = 0;\nSET transaction_timeout = 0;\n-- Name: public; Type: SCHEMA; Schema: -; Owner: postgres\n--\n\nCREATE SCHEMA "public";\nCREATE FUNCTION t() RETURNS text AS $$\nCREATE SCHEMA "public";\nSET transaction_timeout = 0;\n\\restrict def\n$$ LANGUAGE sql;\n\\unrestrict abc123\n'
        with (
            patch.dict(
                os.environ, PGHOSTADDR="unsafe", PGSERVICE="unsafe", PGOPTIONS="unsafe"
            ),
            patch.object(
                m.subprocess,
                "run",
                return_value=SimpleNamespace(returncode=0, stdout=body),
            ) as run,
        ):
            ddl = m.schema_dump(
                address, "exported", ("public", 'odd"name'), "pre-data", "pg_dump"
            )
            args, env = run.call_args.args[0], run.call_args.kwargs["env"]
            self.assertIn('--schema="odd""name"', args)
            self.assertIn("--schema-only", args)
            self.assertIn("--snapshot=exported", args)
            self.assertFalse(set(env) & {"PGOPTIONS", "PGHOSTADDR", "PGSERVICE"})
            self.assertEqual(
                (env["PGPASSWORD"], env["PGSSLMODE"]), ("test-db-only", "verify-full")
            )
            self.assertNotIn("test-db-only", str(args))
            self.assertNotIn("abc123", ddl)
            self.assertIn("\\restrict def", ddl)
            self.assertEqual(ddl.count('CREATE SCHEMA "public";'), 1)
            self.assertEqual(ddl.count("SET transaction_timeout = 0;"), 1)

    def test_cloud_errors_are_redacted(self):
        with patch.object(
            m.subprocess,
            "run",
            return_value=SimpleNamespace(returncode=1, stderr="private"),
        ):
            with self.assertRaises(m.ImportIssue) as error:
                m.schema_dump(
                    m.source_address(CLOUD, POOL),
                    "x",
                    ("public",),
                    "post-data",
                    "pg_dump",
                )
            self.assertNotIn("private", str(error.exception))


class Workflow(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name))
        self.addCleanup(self.store.db.dispose)
        self.store.add_user("owner@example.test", uuid4().hex, "Test", "owner")
        with self.store.db.connect() as conn:
            owner = conn.execute(select(users)).mappings().one()
        self.project = self.store.create(owner, "Trial", uuid4().hex)
        self.store.transition(self.project["id"], "ready", "Ready")
        self.args = SimpleNamespace(
            ref=self.project["ref"],
            source=CLOUD,
            region="ca-central-1",
            action="import-database",
            host=POOL,
            preview=False,
            ca=None,
        )
        self.output = io.StringIO()
        self.enterContext(redirect_stdout(self.output))
        self.enterContext(patch.dict(os.environ, PGOPTIONS="do-not-use"))
        self.enterContext(patch.object(m.sys, "stdin", isatty=lambda: True))
        self.enterContext(patch.object(m, "project_settings", return_value=CONFIG))
        self.password = self.enterContext(
            patch.object(m, "getpass", return_value="test-db-only")
        )
        self.answer = self.enterContext(
            patch("builtins.input", return_value=self.args.ref)
        )
        self.connect = self.enterContext(patch.object(m.psycopg, "connect"))
        self.db = self.connect.return_value.__enter__.return_value
        self.empty = self.enterContext(patch.object(m, "check_destination"))
        self.enterContext(patch.object(m, "client", return_value="pg_dump"))
        self.enterContext(
            patch.object(
                m,
                "inspect_source",
                return_value=m.Plan(
                    ("public",), [("public", "things")], [], 3, 2, 45, "snapshot", 17
                ),
            )
        )
        self.restore = self.enterContext(patch.object(m, "restore", return_value=105))

    def history(self):
        with self.store.db.connect() as conn:
            return list(conn.scalars(select(events.c.message).order_by(events.c.id)))

    def run_command(self):
        m.run_import(self.store, self.args)

    def test_preview_never_restores_or_logs(self):
        self.args.preview = True
        self.run_command()
        self.answer.assert_not_called()
        self.restore.assert_not_called()
        self.db.commit.assert_not_called()
        self.assertNotIn("PGOPTIONS", os.environ)
        self.assertEqual(self.history()[-1], "Ready")
        self.assertNotIn("test-db-only", self.output.getvalue())

    def test_confirmation_matches_destination_only(self):
        self.answer.return_value = CLOUD
        self.run_command()
        self.restore.assert_not_called()
        self.assertEqual(self.history()[-1], "Ready")

    def test_preexisting_data_blocks_before_password(self):
        self.empty.side_effect = m.ImportIssue("Already in use")
        with self.assertRaisesRegex(m.ImportIssue, "Already in use"):
            self.run_command()
        self.password.assert_not_called()
        self.restore.assert_not_called()

    def test_success_records_only_ref_and_counts(self):
        self.run_command()
        self.db.commit.assert_called_once()
        self.assertEqual(
            self.history()[-1],
            f"Database imported from {CLOUD}. Verified 105 application rows and 3 Supabase Auth accounts.",
        )
        self.assertNotIn("test-db-only", self.output.getvalue())

    def test_database_error_does_not_echo_customer_record(self):
        self.restore.side_effect = psycopg.ProgrammingError("sensitive data here")
        with self.assertRaises(m.ImportIssue) as error:
            self.run_command()
        self.assertNotIn("sensitive", str(error.exception) + self.output.getvalue())
        self.db.commit.assert_not_called()
        self.assertEqual(self.history()[-1], "Ready")

    def setup_files(self):
        self.run_command()
        self.args.action = "import-storage"
        self.password.reset_mock()
        self.password.side_effect = ["source-id", "source-secret"]
        self.db.execute.return_value = [("media",)]
        # The two file services it would speak to, and the copy between them.
        self.services = []

        def service(*settings, **more):
            self.services.append(settings)
            return settings[-1]

        self.enterContext(patch.object(m, "Service", side_effect=service))
        return self.enterContext(
            patch.object(
                m, "copy_bucket", return_value=Outcome(copied=3, present=1, size=2048)
            )
        )

    def test_files_must_match_import(self):
        run = self.setup_files()
        self.args.source = "x" * 20
        with self.assertRaisesRegex(m.ImportIssue, "this source"):
            self.run_command()
        self.password.assert_not_called()
        run.assert_not_called()

    def test_storage_requires_confirmation(self):
        run = self.setup_files()
        self.answer.return_value = ""
        self.run_command()
        self.password.assert_not_called()
        run.assert_not_called()

    def test_non_destructive_file_copy_and_readback(self):
        run = self.setup_files()
        self.run_command()
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[:3], ("cloud project", "new project", "media"))
        cloud, local = self.services
        self.assertEqual(
            cloud,
            (
                f"https://{CLOUD}.supabase.co/storage/v1/s3",
                "ca-central-1",
                "source-id",
                "source-secret",
                "cloud project",
            ),
        )
        self.assertEqual(local[0], "http://127.0.0.1:24000/storage/v1/s3")
        self.assertEqual(local[2:], ("local-id", "local-secret", "new project"))
        for secret in ["local-id", "local-secret", "source-id", "source-secret"]:
            self.assertNotIn(secret, str(self.history()) + self.output.getvalue())
        self.assertIn("3 files copied, 1 already there", self.output.getvalue())
        self.assertIn("Storage copied and verified", self.history()[-1])

    def test_mismatch_never_marked_verified(self):
        run = self.setup_files()
        run.return_value = Outcome(copied=2, different=["logo.png"])
        with self.assertRaisesRegex(m.ImportIssue, "check failed.*'logo.png' is different"):
            self.run_command()
        self.assertNotIn("Storage copied", self.history()[-1])

    def test_a_file_that_would_not_copy_is_named_with_its_reason(self):
        run = self.setup_files()
        run.return_value = Outcome(failed=[("video.mp4", "larger than this project's file size limit")])
        with self.assertRaisesRegex(m.ImportIssue, "'video.mp4' larger than this project's file size limit"):
            self.run_command()
        self.assertNotIn("Storage copied", self.history()[-1])

    def test_keys_the_cloud_refuses_stop_the_copy_in_plain_words(self):
        run = self.setup_files()
        run.side_effect = Refused("The cloud project did not accept these S3 keys.")
        with self.assertRaisesRegex(m.ImportIssue, "did not accept these S3 keys. Copies already made are kept"):
            self.run_command()
        self.assertNotIn("Storage copied", self.history()[-1])
