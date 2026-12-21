"""Handing a project's connection details to an application from the command
line: which project is meant, what is shown, and what is written into the
application's settings file without any secret being printed."""

import contextlib
import io
from pathlib import Path
import tempfile
from unittest import TestCase
from uuid import uuid4

from sqlalchemy import select

from velte import connecting, runtime
from velte.connecting import ConnectingIssue
from velte.store import Store, users


PASSWORD = "p@ss/w:rd #1"
SECRETS = {
    "ANON_KEY": "anon-" + uuid4().hex,
    "SERVICE_ROLE_KEY": "service-" + uuid4().hex,
    "JWT_SECRET": "signing-" + uuid4().hex,
    "POSTGRES_PASSWORD": PASSWORD,
    "SUPABASE_PUBLISHABLE_KEY": "velte_publishable_" + uuid4().hex,
    "SUPABASE_SECRET_KEY": "velte_secret_" + uuid4().hex,
    "S3_PROTOCOL_ACCESS_KEY_ID": uuid4().hex,
    "S3_PROTOCOL_ACCESS_KEY_SECRET": uuid4().hex + uuid4().hex,
}


class Project(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.store = Store(self.folder / "state")
        self.addCleanup(self.store.db.dispose)
        self.store.add_user("owner@example.test", uuid4().hex, "Test", "owner")
        with self.store.db.connect() as con:
            owner = con.execute(select(users)).mappings().one()
        self.project = self.make(owner, "Sports Club")
        self.other = self.make(owner, "Sports Shop", state="paused")
        self.ports = runtime.ports(self.project["id"])

    def make(self, owner, name, state="ready"):
        project = self.store.create(owner, name, uuid4().hex)
        self.store.transition(project["id"], state, state.title())
        path = runtime.directory(self.store.root, project)
        path.mkdir(parents=True)
        lines = [k + "=" + v for k, v in SECRETS.items()]
        lines += ["REGION=local", "POOLER_TENANT_ID=" + project["ref"], "POOLER_DEFAULT_POOL_SIZE=20", "POOLER_MAX_CLIENT_CONN=200"]
        (path / ".env").write_text("\n".join(lines) + "\n", encoding="utf8")
        return dict(project) | {"state": state}

    def said(self, *args, **kwargs):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            connecting.run(self.store, *args, **kwargs)
        return out.getvalue()

    def assert_no_secret(self, text):
        for name, value in SECRETS.items():
            self.assertNotIn(value, text, name)
        self.assertNotIn("p%40ss", text)


class Finding(Project):
    def test_a_project_is_found_by_reference_name_or_part_of_a_name(self):
        for word in (self.project["ref"], "Sports Club", "sports club", "club"):
            self.assertEqual(connecting.found(self.store, word)["ref"], self.project["ref"], word)

    def test_a_word_that_fits_two_projects_or_none_is_refused_with_the_choices(self):
        with self.assertRaises(ConnectingIssue) as two:
            connecting.found(self.store, "sports")
        self.assertIn("Sports Club", str(two.exception))
        self.assertIn("Sports Shop", str(two.exception))
        with self.assertRaises(ConnectingIssue) as none:
            connecting.found(self.store, "bakery")
        self.assertIn("No project", str(none.exception))


class Showing(Project):
    def test_the_list_names_every_project_with_its_state_and_ports(self):
        text = self.said(None)
        for project in (self.project, self.other):
            self.assertIn(project["name"], text)
            self.assertIn(project["ref"], text)
        self.assertIn("ready", text)
        self.assertIn("paused", text)
        self.assertIn("http://127.0.0.1:" + str(self.ports[0]), text)
        self.assert_no_secret(text)

    def test_one_project_shows_addresses_and_what_can_be_written_but_no_secret(self):
        text = self.said("club")
        api, session, transaction = self.ports
        self.assertIn("http://127.0.0.1:" + str(api), text)
        self.assertIn("127.0.0.1:" + str(session), text)
        self.assertIn("127.0.0.1:" + str(transaction), text)
        self.assertIn("postgres." + self.project["ref"], text)
        self.assertIn("20", text)
        self.assertIn("200", text)
        for kind in connecting.KINDS:
            self.assertIn(kind, text)
        self.assert_no_secret(text)

    def test_a_project_that_is_not_running_says_so(self):
        self.assertIn("not running", self.said("shop"))


class Writing(Project):
    def test_values_go_into_the_file_and_only_their_names_are_printed(self):
        target = self.folder / "app" / ".env"
        target.parent.mkdir()
        target.write_text("# my app\nPORT=8000\nDATABASE_URL=postgresql://old\nDEBUG=1\n", encoding="utf8")
        text = self.said(
            "club",
            env=str(target),
            pairs=["DATABASE_URL=database-url", "VELTE_URL=api-url", "VELTE_KEY=publishable-key", "JWT=jwt-secret"],
        )
        self.assert_no_secret(text)
        for line in ("DATABASE_URL  <-  database-url", "VELTE_URL  <-  api-url", "VELTE_KEY  <-  publishable-key", "JWT  <-  jwt-secret"):
            self.assertIn(line, text)
        kept = target.read_text(encoding="utf8").splitlines()
        api, session, _ = self.ports
        self.assertEqual(kept[:2], ["# my app", "PORT=8000"])
        self.assertEqual(
            kept[2],
            "DATABASE_URL=postgresql://postgres." + self.project["ref"]
            + ":p%40ss%2Fw%3Ard%20%231@127.0.0.1:" + str(session) + "/postgres",
        )
        self.assertEqual(kept[3], "DEBUG=1")
        self.assertIn("VELTE_URL=http://127.0.0.1:" + str(api), kept)
        self.assertIn("VELTE_KEY=" + SECRETS["SUPABASE_PUBLISHABLE_KEY"], kept)
        self.assertIn("JWT=" + SECRETS["JWT_SECRET"], kept)
        self.assertEqual(len(kept), 7)

    def test_storage_s3_settings_can_be_written_and_only_the_address_is_shown(self):
        api = self.ports[0]
        shown = self.said("club")
        self.assert_no_secret(shown)
        self.assertIn("Storage over S3      http://127.0.0.1:" + str(api) + "/storage/v1/s3   region: local", shown)
        for kind in ("s3-endpoint", "s3-region", "s3-access-key-id", "s3-secret-access-key"):
            self.assertRegex(shown, "\n  " + kind + "  +[A-Z]")
        target = self.folder / ".env"
        text = self.said(
            "club",
            env=str(target),
            pairs=[
                "S3_ENDPOINT=s3-endpoint", "S3_REGION=s3-region",
                "S3_ACCESS_KEY_ID=s3-access-key-id", "S3_SECRET_ACCESS_KEY=s3-secret-access-key",
            ],
        )
        self.assert_no_secret(text)
        self.assertIn("S3_SECRET_ACCESS_KEY  <-  s3-secret-access-key", text)
        self.assertEqual(
            target.read_text(encoding="utf8").splitlines(),
            [
                "S3_ENDPOINT=http://127.0.0.1:" + str(api) + "/storage/v1/s3",
                "S3_REGION=local",
                "S3_ACCESS_KEY_ID=" + SECRETS["S3_PROTOCOL_ACCESS_KEY_ID"],
                "S3_SECRET_ACCESS_KEY=" + SECRETS["S3_PROTOCOL_ACCESS_KEY_SECRET"],
            ],
        )
        self.said("club", env=str(target), pairs=["S3_ENDPOINT=s3-endpoint"], container=True)
        self.assertIn(
            "S3_ENDPOINT=http://host.docker.internal:" + str(api) + "/storage/v1/s3",
            target.read_text(encoding="utf8").splitlines(),
        )

    def test_a_new_file_is_made_and_a_value_with_spaces_is_quoted(self):
        target = self.folder / ".env.local"
        self.said("club", env=str(target), pairs=["PGPASSWORD=database-password", "PGPORT=transaction-port"])
        self.assertEqual(
            target.read_text(encoding="utf8").splitlines(),
            ['PGPASSWORD="' + PASSWORD + '"', "PGPORT=" + str(self.ports[2])],
        )

    def test_an_application_in_a_container_gets_the_address_that_reaches_this_computer(self):
        target = self.folder / ".env"
        self.said("club", env=str(target), pairs=["A=api-url", "D=transaction-url", "H=database-host"], container=True)
        a, d, h = target.read_text(encoding="utf8").splitlines()
        self.assertEqual(a, "A=http://host.docker.internal:" + str(self.ports[0]))
        self.assertIn("@host.docker.internal:" + str(self.ports[2]) + "/postgres", d)
        self.assertEqual(h, "H=host.docker.internal")

    def test_a_database_address_can_carry_the_options_a_driver_wants(self):
        target = self.folder / ".env"
        text = self.said(
            "club",
            env=str(target),
            pairs=["NEXT_PUBLIC_A_VERY_LONG_NAME_FOR_A_URL=transaction-url?pgbouncer=true&connection_limit=1"],
        )
        self.assertIn("NEXT_PUBLIC_A_VERY_LONG_NAME_FOR_A_URL  <-  transaction-url?pgbouncer=true&connection_limit=1", text)
        self.assertTrue(
            target.read_text(encoding="utf8").strip().endswith(
                "@127.0.0.1:" + str(self.ports[2]) + "/postgres?pgbouncer=true&connection_limit=1"
            )
        )
        for pair in ("K=publishable-key?x=1", "D=database-url?", "D=database-url?a b=1", "D=database-url?x"):
            with self.assertRaises(ConnectingIssue, msg=pair):
                self.said("club", env=str(target), pairs=[pair])

    def test_nothing_is_written_when_any_part_of_the_request_is_wrong(self):
        target = self.folder / ".env"
        target.write_text("KEEP=1\n", encoding="utf8")
        for pairs, said in (
            (["DATABASE_URL=database-url", "X=nonsense"], "nonsense"),
            (["lower=api-url"], "lower"),
            (["NOEQUALS"], "NOEQUALS"),
            ([], "--set"),
        ):
            with self.assertRaises(ConnectingIssue) as issue:
                self.said("club", env=str(target), pairs=pairs)
            self.assertIn(said, str(issue.exception))
            self.assertEqual(target.read_text(encoding="utf8"), "KEEP=1\n")
        with self.assertRaises(ConnectingIssue):
            self.said("club", pairs=["A=api-url"])
        with self.assertRaises(ConnectingIssue):
            self.said("club", env=str(self.folder / "missing" / ".env"), pairs=["A=api-url"])

    def test_an_example_file_that_gets_shared_is_refused(self):
        for name in (".env.example", ".env.sample", "env.template"):
            with self.assertRaises(ConnectingIssue) as issue:
                self.said("club", env=str(self.folder / name), pairs=["A=api-url"])
            self.assertIn("shared", str(issue.exception))
            self.assertFalse((self.folder / name).exists())
