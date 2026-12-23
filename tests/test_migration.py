from contextlib import nullcontext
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

    def test_line_endings_inside_definitions_are_kept(self):
        # A function written on Windows keeps CR LF in its body. pg_dump on
        # Linux writes it as it is; pg_dump on Windows also turns every newline
        # it writes into CR LF. Either way the body must come out unchanged.
        body = "SELECT 1;\r\n"
        unix = (
            "--\n-- PostgreSQL database dump\n--\n\n"
            'CREATE FUNCTION "f"() RETURNS int AS $$' + body + "$$ LANGUAGE sql;\n"
        ).encode()
        windows = unix.replace(b"\n", b"\r\n")
        for label, written in (("Linux", unix), ("Windows", windows)):
            with self.subTest(label), patch.object(
                m.subprocess,
                "run",
                return_value=SimpleNamespace(returncode=0, stdout=written),
            ):
                ddl = m.schema_dump(
                    m.source_address(CLOUD, POOL), "x", ("public",), "pre-data", "pg_dump"
                )
                self.assertIn("$$" + body + "$$", ddl)
                self.assertEqual(ddl.count("\r"), 1)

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
            f"Database imported from {CLOUD}. Verified 105 application rows and 3 Auth accounts.",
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
        self.assertIn("Verified 4 files.", self.history()[-1])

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


class ColumnGrants(TestCase):
    """Taking UPDATE away from a whole table takes it from every column too,
    so a profile table that lets people change only their own name would be
    closed entirely. What the restore wrote is put back."""

    class Table:
        def __init__(self, grants):
            self.grants = set(grants)
            self.ran = []

        def execute(self, statement, args=None):
            if isinstance(statement, str) and "pg_attribute" in statement:
                return list(self.grants)
            self.ran.append(statement.as_string(None) if hasattr(statement, "as_string") else statement)
            return []

    def test_lost_column_grants_are_put_back_as_they_were(self):
        before = {
            ("public.user_profiles", "full_name", "authenticated", "UPDATE", False),
            ("public.user_profiles", "last_organization_id", "authenticated", "UPDATE", True),
        }
        db = self.Table(set())  # the revoke wiped them
        self.assertEqual(m.keep_column_grants(db, before, ["public"]), 2)
        self.assertEqual(
            db.ran,
            [
                'GRANT UPDATE ("full_name") ON TABLE public.user_profiles TO "authenticated"',
                'GRANT UPDATE ("last_organization_id") ON TABLE public.user_profiles TO "authenticated" WITH GRANT OPTION',
            ],
        )

    def test_nothing_is_granted_that_was_not_there(self):
        kept = ("public.notifications", "read_at", "authenticated", "UPDATE", False)
        db = self.Table({kept})
        self.assertEqual(m.keep_column_grants(db, {kept}, ["public"]), 0)
        self.assertEqual(db.ran, [])

    def test_import_and_restore_both_keep_them(self):
        import inspect
        from velte import restore

        self.assertIn("keep_column_grants(dst, columns, schemas)", inspect.getsource(m.match_grants))
        self.assertIn("migration.keep_column_grants(db, columns, schemas)", inspect.getsource(restore.match_grants))


class Fake:
    """A connection that answers the questions these steps ask by the words
    in them, and keeps what it was told to run."""

    def __init__(self, answers):
        self.answers = answers
        self.ran = []

    def execute(self, statement, args=None):
        text = statement.as_string(None) if hasattr(statement, "as_string") else statement
        for words, answer in self.answers.items():
            if words in text:
                value = answer(args) if callable(answer) else answer
                return _Rows(value)
        self.ran.append((text, args))
        return _Rows([])


class _Rows(list):
    def fetchall(self):
        return list(self)

    def fetchone(self):
        return self[0] if self else None


class DefaultPrivileges(TestCase):
    """A new project gives the API roles everything postgres makes later.
    The source may have taken that away; the copy must too."""

    OPEN = {
        ("public", "r", "anon", "SELECT", False),
        ("public", "r", "authenticated", "SELECT", False),
        ("public", "S", "anon", "USAGE", False),
    }

    def test_what_the_source_took_away_is_taken_away(self):
        state = set(self.OPEN)
        db = Fake({"pg_default_acl": lambda args: sorted(state)})
        changed = m.match_default_privileges(db, set(), ["public"])
        self.assertEqual(changed, 3)
        self.assertEqual(
            [text for text, _ in db.ran],
            [
                'ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA "public" REVOKE USAGE ON SEQUENCES FROM "anon"',
                'ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA "public" REVOKE SELECT ON TABLES FROM "anon"',
                'ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA "public" REVOKE SELECT ON TABLES FROM "authenticated"',
            ],
        )

    def test_what_the_source_gives_is_given(self):
        wanted = {("public", "f", "service_role", "EXECUTE", True)}
        db = Fake({"pg_default_acl": []})
        self.assertEqual(m.match_default_privileges(db, wanted, ["public"]), 1)
        self.assertEqual(
            db.ran[0][0],
            'ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA "public" GRANT EXECUTE ON FUNCTIONS TO "service_role" WITH GRANT OPTION',
        )

    def test_the_same_changes_nothing(self):
        db = Fake({"pg_default_acl": sorted(self.OPEN)})
        self.assertEqual(m.match_default_privileges(db, self.OPEN, ["public"]), 0)
        self.assertEqual(db.ran, [])

    def test_unexpected_words_are_refused(self):
        db = Fake({"pg_default_acl": [("public", "r", "anon", "SELECT; DROP", False)]})
        with self.assertRaises(m.ImportIssue):
            m.match_default_privileges(db, set(), ["public"])
        self.assertEqual(db.ran, [])

    def test_import_backup_and_restore_all_carry_them(self):
        import inspect
        from velte import backup, branches, restore

        self.assertIn("match_default_privileges(dst, defaults, plan.schemas)", inspect.getsource(m.restore))
        self.assertIn('found["default_privileges"]', inspect.getsource(backup.describe))
        self.assertIn("match_defaults(db, expected)", inspect.getsource(restore))
        self.assertIn("restore.match_defaults(db, expected)", inspect.getsource(branches))

    def test_an_older_set_is_not_said_to_differ(self):
        from velte import backup

        old = {"tables": {}, "sequences": {}, "users": 0, "identities": 0, "policies": [], "roles": [], "extensions": [], "objects": []}
        new = dict(old, default_privileges=[["public", "r", "anon", "SELECT", False]])
        found = [d["what"] for d in backup.differences(old, new)]
        self.assertNotIn("default privileges", found)
        self.assertIn("default privileges", [d["what"] for d in backup.differences(dict(old, default_privileges=[]), new)])


class Vault(TestCase):
    """Apps read secrets back by the id they keep in their own rows, and
    functions read keys by name. Every secret comes along with its id; one
    that is the cloud project's address points here instead."""

    CLOUD = "https://abcdefghijklmnopqrst.supabase.co"
    HERE = "https://ref.database.example.test"
    CARD = "00000000-0000-4000-8000-000000000001"
    KEY = "00000000-0000-4000-8000-000000000002"
    URL = "00000000-0000-4000-8000-000000000003"

    def pair(self, rows, present=(), reads_back=True):
        src = Fake({"to_regclass('vault.decrypted_secrets')": [(True,)], "FROM vault.decrypted_secrets": rows})
        dst = Fake({
            "_crypto_aead_det_encrypt' AND": [(True,)],
            "SELECT id, name FROM vault.secrets": list(present),
            "decrypted_secret = %s": [(reads_back,)],
        })
        return src, dst

    def test_every_secret_comes_with_its_id(self):
        src, dst = self.pair([
            (self.URL, "project_url", "where jobs call", self.CLOUD + "/"),
            (self.KEY, "hmac_key", None, "test-only-value"),
            (self.CARD, None, "", "GHA-000000000-0"),
        ])
        said = []
        copied = m.vault_secrets(src, lambda: nullcontext(dst), (self.CLOUD, self.HERE), say=said.append)
        self.assertEqual(copied, 3)
        insert = "INSERT INTO vault.secrets (id, name, description, secret) VALUES (%s, %s, %s, %s)"
        update = m.ENCRYPT
        self.assertEqual(
            dst.ran,
            [
                (insert, (self.URL, "project_url", "where jobs call", self.HERE)),
                (update, (self.HERE, self.URL)),
                (insert, (self.KEY, "hmac_key", "", "test-only-value")),
                (update, ("test-only-value", self.KEY)),
                (insert, (self.CARD, None, "", "GHA-000000000-0")),
                (update, ("GHA-000000000-0", self.CARD)),
            ],
        )
        log = " ".join(said)
        self.assertIn("'project_url'", log)
        self.assertIn("1 of them unnamed", log)
        self.assertNotIn("test-only-value", log)
        self.assertNotIn("GHA-", log)

    def test_a_secret_already_here_stops_the_copy(self):
        for present in [(("ffffffff-0000-4000-8000-000000000000", "hmac_key"),), ((self.CARD, None),)]:
            with self.subTest(present=present):
                src, dst = self.pair(
                    [(self.KEY, "hmac_key", None, "test-only-value"), (self.CARD, None, "", "GHA-000000000-0")],
                    present=present,
                )
                with self.assertRaises(m.ImportIssue) as stop:
                    m.vault_secrets(src, lambda: nullcontext(dst), say=lambda *_: None)
                self.assertNotIn("test-only-value", str(stop.exception))
                self.assertNotIn("GHA-", str(stop.exception))
                self.assertEqual(dst.ran, [])

    def test_a_value_that_does_not_read_back_stops_the_copy(self):
        src, dst = self.pair([(self.CARD, None, "", "GHA-000000000-0")], reads_back=False)
        with self.assertRaises(m.ImportIssue) as stop:
            m.vault_secrets(src, lambda: nullcontext(dst), say=lambda *_: None)
        self.assertNotIn("GHA-", str(stop.exception))

    def test_the_vault_is_written_as_the_administrator(self):
        address = {"user": "postgres.abc123", "host": "127.0.0.1", "password": "test-only"}
        self.assertEqual(m.administrator(address)["user"], "supabase_admin.abc123")
        self.assertEqual(address["user"], "postgres.abc123")

    def test_the_vault_is_never_written_through_the_cloud(self):
        # restore() is handed the source's address for pg_dump; the vault
        # step must not be able to use it.
        cloud = {"user": "postgres.abcdefghijklmnopqrst", "host": "aws-0-eu-west-2.pooler.supabase.com"}
        with self.assertRaises(m.ImportIssue):
            m.administrator(cloud)
        with self.assertRaises(m.ImportIssue):
            m.open_vault(cloud | {"user": "supabase_admin.abcdefghijklmnopqrst"})
        with self.assertRaises(m.ImportIssue):
            m.open_vault(None)

    def test_nothing_is_opened_when_there_is_nothing_to_copy(self):
        src = Fake({"to_regclass('vault.decrypted_secrets')": [(True,)], "FROM vault.decrypted_secrets": []})
        def refuse():
            raise AssertionError("opened the vault with nothing to copy")
        self.assertEqual(m.vault_secrets(src, refuse, say=lambda *_: None), 0)

    def test_the_import_writes_the_vault_through_the_destination(self):
        # Where run_import calls restore(): the vault address comes from the
        # destination, never from the source address restore() reads.
        import inspect
        text = inspect.getsource(m.run_import)
        self.assertIn("vault_address=administrator(destination(project, config))", text)
        self.assertNotIn("administrator(address)", inspect.getsource(m.restore))

    def test_a_source_without_a_vault_is_fine(self):
        src = Fake({"to_regclass('vault.decrypted_secrets')": [(False,)]})
        dst = Fake({})
        self.assertEqual(m.vault_secrets(src, lambda: nullcontext(dst), say=lambda *_: None), 0)
        self.assertEqual(dst.ran, [])


class ScheduledJobs(TestCase):
    """pg_dump leaves out pg_cron's jobs. They come along as they ran."""

    def test_a_source_without_pg_cron_is_fine(self):
        # pg_cron not installed: the question where it lives has no row at all.
        src = Fake({"e.extname='pg_cron'": []})
        dst = Fake({})
        self.assertEqual(m.scheduled_jobs(src, dst, say=lambda *_: None), 0)
        self.assertEqual(dst.ran, [])

    def pair(self, jobs, installed=False):
        src = Fake({
            "e.extname='pg_cron'": [("pg_catalog",)],
            "to_regclass('cron.job')": [(True,)],
            "FROM cron.job": jobs,
        })
        dst = Fake({
            "FROM pg_extension WHERE extname='pg_cron'": [(installed,)],
            "FROM pg_available_extensions": [(True,)],
            "current_user, current_database()": [("postgres", "postgres")],
            "cron.schedule(": [(7,)],
        })
        return src, dst

    def test_jobs_are_scheduled_with_their_state(self):
        src, dst = self.pair([
            ("nightly", "47 3 * * *", "select public.tidy()", "postgres", "postgres", True),
            ("paused", "* * * * *", "select 1", "postgres", "postgres", False),
            ("elsewhere", "* * * * *", "select 1", "other", "postgres", True),
        ])
        said = []
        self.assertEqual(m.scheduled_jobs(src, dst, say=said.append), 2)
        self.assertEqual(
            dst.ran,
            [
                ('CREATE EXTENSION IF NOT EXISTS pg_cron WITH SCHEMA "pg_catalog"', None),
                ("SELECT cron.alter_job(%s, active := false)", (7,)),
            ],
        )
        self.assertIn("'elsewhere'", " ".join(said))

    def test_no_jobs_turns_nothing_on(self):
        src, dst = self.pair([])
        self.assertEqual(m.scheduled_jobs(src, dst, say=lambda *_: None), 0)
        self.assertEqual(dst.ran, [])


class ServicePolicies(TestCase):
    """Private Realtime channels are allowed by the app's own policies on
    realtime.messages. pg_dump leaves them out, as it does Storage's."""

    def test_realtime_and_storage_policies_come_along(self):
        rule = "(topic = ( SELECT realtime.topic() AS topic))"
        src = Fake({
            "FROM pg_trigger": [],
            "FROM pg_policies": [
                ("files_read", "storage", "objects", "PERMISSIVE", ["authenticated"], "SELECT", "true", None),
                ("private_channels", "realtime", "messages", "PERMISSIVE", ["authenticated"], "SELECT", rule, None),
            ],
            "FROM pg_publication_tables": [],
        })
        dst = Fake({})
        m.service_rules(src, dst, SimpleNamespace(schemas=["public"]))
        made = [text for text, _ in dst.ran if text.startswith("CREATE POLICY")]
        self.assertIn(
            'CREATE POLICY "private_channels" ON "realtime"."messages" AS PERMISSIVE FOR SELECT TO "authenticated" USING ('
            + rule + ")",
            made,
        )
        self.assertIn('CREATE POLICY "files_read" ON "storage"."objects" AS PERMISSIVE FOR SELECT TO "authenticated" USING (true)', made)
