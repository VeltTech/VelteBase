"""End-to-end database import into two disposable native PostgreSQL databases.

Run python -m tests.migration_check with PG_BIN pointing to PostgreSQL 17+.
Never uses the Velte catalog or any managed project.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
import subprocess
import tempfile
import psycopg

from tests.postgres_pair import binary, free_port, initialise
from velte.migration import ImportIssue, check_destination, inspect_source, restore

BASELINE = """
CREATE ROLE anon;
CREATE ROLE authenticated;
CREATE ROLE service_role;
CREATE SCHEMA auth;
CREATE TABLE auth.users (id uuid PRIMARY KEY, encrypted_password text);
CREATE TABLE auth.identities (id uuid PRIMARY KEY, user_id uuid REFERENCES auth.users);
CREATE TABLE auth.mfa_factors (id uuid PRIMARY KEY, user_id uuid REFERENCES auth.users);
CREATE SCHEMA storage;
CREATE TABLE storage.buckets (id text PRIMARY KEY, public boolean);
CREATE TABLE storage.objects (id text, bucket_id text REFERENCES storage.buckets);
CREATE PUBLICATION supabase_realtime;
"""
SOURCE = r"""
INSERT INTO auth.users VALUES ('f0000000-0000-0000-0000-000000000001', 'fictional hash');
INSERT INTO auth.identities VALUES (gen_random_uuid(), 'f0000000-0000-0000-0000-000000000001');
INSERT INTO storage.buckets VALUES ('photos', false);
INSERT INTO storage.objects VALUES ('a', 'photos');
CREATE SCHEMA finance;
CREATE TYPE finance.approval AS ENUM ('pending', 'signed');
CREATE TABLE public.contacts (
    id int GENERATED ALWAYS AS IDENTITY PRIMARY KEY, "odd name" text,
    owner uuid REFERENCES auth.users, doc bytea, stage finance.approval, extra jsonb,
    folded text GENERATED ALWAYS AS (lower("odd name")) STORED
);
INSERT INTO public.contacts ("odd name", owner, doc, stage, extra)
SELECT E'Prince\tA\nZ', id, '\x00ff', 'signed', '{"hello":true}'::jsonb FROM auth.users;
INSERT INTO public.contacts ("odd name") SELECT 'record '||x FROM generate_series(1,10000) x;
CREATE TABLE finance.children (id serial PRIMARY KEY, contact_id integer REFERENCES public.contacts);
INSERT INTO finance.children(contact_id) VALUES (1);
CREATE VIEW public.current_contacts AS SELECT id FROM public.contacts;
ALTER TABLE public.contacts ENABLE ROW LEVEL SECURITY;
GRANT SELECT ON public.contacts TO authenticated;
CREATE POLICY allowed ON public.contacts USING (id > 0);
CREATE POLICY photos_read ON storage.objects FOR SELECT USING (bucket_id='photos');
CREATE FUNCTION public.register() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN INSERT INTO public.contacts ("odd name", owner) VALUES ('new', new.id); RETURN new; END; $$;
CREATE TRIGGER signup AFTER INSERT ON auth.users FOR EACH ROW EXECUTE FUNCTION public.register();
ALTER PUBLICATION supabase_realtime ADD TABLE public.contacts;
-- The cloud's services are newer than the ones a project runs here: a bucket
-- setting nobody changed, one a bucket uses, one never filled, and a sign-in
-- column left at its default.
ALTER TABLE storage.buckets
    ADD COLUMN versioning_status text NOT NULL DEFAULT 'DISABLED',
    ADD COLUMN lifecycle_configuration jsonb,
    ADD COLUMN lifecycle_configuration_generation uuid;
UPDATE storage.buckets SET lifecycle_configuration = '{"rules": []}';
ALTER TABLE auth.users ADD COLUMN is_new boolean NOT NULL DEFAULT false;
"""
TARGET = """
CREATE TABLE public.pilot_jobs(id integer);
INSERT INTO storage.buckets VALUES ('pilot-files', false);
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO anon, authenticated;
"""


def main():
    with (
        tempfile.TemporaryDirectory(prefix="velte-copy-test-") as temp,
        ExitStack() as stack,
    ):
        configs = []
        jobs = [
            (Path(temp) / name, name, i)
            for i, name in enumerate(("origin", "destination"), 1)
        ]
        with ThreadPoolExecutor(max_workers=2) as pool:
            prepared = list(pool.map(initialise, jobs))
        for idx, (root, _, password) in enumerate(prepared, 1):
            port = free_port()
            ctl = [binary("pg_ctl"), "-D", str(root / "data"), "-w"]
            subprocess.run(
                [
                    *ctl,
                    "-l",
                    str(root / "test.log"),
                    "-o",
                    f"-h 127.0.0.1 -p {port} -c wal_level=logical",
                    "start",
                ],
                stdout=subprocess.DEVNULL,
                check=True,
            )
            stack.callback(
                subprocess.run,
                [*ctl, "-m", "fast", "stop"],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            conf = dict(
                host="127.0.0.1",
                port=port,
                user="pilot",
                password=password,
                dbname="postgres",
                sslmode="disable",
                prepare_threshold=None,
            )
            configs.append(conf)
            with psycopg.connect(**conf) as db:
                db.execute(BASELINE)
                db.execute(SOURCE if idx == 1 else TARGET)

        origin, destination = configs
        # Force a failure after two account tables have been copied. Both the
        # pre-data schema and the earlier COPY operations must roll back.
        with psycopg.connect(**destination) as db:
            db.execute("ALTER TABLE storage.buckets ADD CHECK (id='pilot-files')")
        stages = []

        named = []

        def observe(phase, completed=0, total=0, item=None):
            # A table is named before it is copied, at the count already reached.
            if item:
                named.append(item)
            if not stages or stages[-1] != (phase, completed, total):
                stages.append((phase, completed, total))

        try:
            with (
                psycopg.connect(**origin) as src,
                psycopg.connect(**destination) as dst,
            ):
                plan = inspect_source(src, dst)
                assert src.execute("show transaction_read_only").fetchone()[0] == "on"
                restore(src, dst, plan, origin, progress=observe)
                raise AssertionError("Unexpected commit")
        except psycopg.errors.CheckViolation:
            assert stages[-1] == ("rows", 0, 2)
        stages.clear()
        with psycopg.connect(**destination) as db:
            assert db.execute("select count(*) from auth.users").fetchone()[0] == 0
            assert (
                db.execute("select to_regclass('public.contacts')").fetchone()[0]
                is None
            )
            db.execute("ALTER TABLE storage.buckets DROP CONSTRAINT buckets_id_check")
        # Sign-in data this project has no column for stops the check itself,
        # by name, before anything is written.
        with psycopg.connect(**origin) as db:
            db.execute("UPDATE auth.users SET is_new = true")
        try:
            with psycopg.connect(**origin) as src, psycopg.connect(**destination) as dst:
                inspect_source(src, dst)
                raise AssertionError("Sign-in data with nowhere to go was accepted")
        except ImportIssue as issue:
            assert "'is_new', used by 1 row." in str(issue), issue
        with psycopg.connect(**origin) as db:
            db.execute("UPDATE auth.users SET is_new = false")
        with psycopg.connect(**origin) as src, psycopg.connect(**destination) as dst:
            plan = inspect_source(src, dst)
            assert (plan.users, plan.files, plan.buckets) == (1, 1, 1)
            # The bucket is copied without the one setting it uses, and says so.
            assert plan.left_out == [("lifecycle_configuration", 1)], plan.left_out
            assert restore(src, dst, plan, origin, progress=observe) == 10002
            # The planner is given real numbers for every copied table.
            assert [
                dst.execute("select reltuples from pg_class where oid = %s::regclass", (name,)).fetchone()[0]
                for name in ("public.contacts", "finance.children")
            ] == [10001, 1], "copied tables were not analysed"
            assert named[-2:] == ["finance.children", "public.contacts"], named
            assert stages == [
                ("schema", 0, 0),
                ("rows", 0, 2), ("rows", 1, 2), ("rows", 2, 2),
                ("rules", 0, 0),
                *(("verify", n, 5) for n in range(6)),
            ], stages
        with psycopg.connect(**destination) as db:
            assert (
                db.execute("select count(*) from public.current_contacts").fetchone()[0]
                == 10001
            )
            assert db.execute(
                "select folded,doc,extra from public.contacts where id=1"
            ).fetchone() == ("prince\ta\nz", bytes([0, 255]), {"hello": True})
            assert (
                db.execute(
                    "select count(*) from pg_policies where policyname in ('allowed','photos_read')"
                ).fetchone()[0]
                == 2
            )
            assert (
                db.execute(
                    "select count(*) from pg_publication_tables where tablename='contacts'"
                ).fetchone()[0]
                == 1
            )
            assert db.execute("select count(*) from storage.objects").fetchone()[0] == 0
            assert db.execute(
                "select count(*) from storage.buckets where id='photos'"
            ).fetchone()[0] == 1, "the bucket did not come across"
            assert db.execute("select count(*) from auth.identities").fetchone()[0] == 1
            assert db.execute(
                "select has_table_privilege('authenticated','public.contacts','SELECT')"
            ).fetchone()[0]
            assert not db.execute(
                "select has_table_privilege('anon','public.contacts','SELECT')"
            ).fetchone()[0]
            assert not db.execute(
                "select has_table_privilege('authenticated','public.contacts','INSERT')"
            ).fetchone()[0]
            assert not db.execute(
                "select has_table_privilege('anon','public.current_contacts','SELECT')"
            ).fetchone()[0]
            db.execute("insert into auth.users(id) values(gen_random_uuid())")
            assert (
                db.execute("select max(id) from public.contacts").fetchone()[0] == 10002
            )
            try:
                check_destination(db)
                raise AssertionError("A second import was allowed")
            except ImportIssue:
                pass
        print(
            "Verified 10,002 app rows, Auth, bucket definitions, RLS, Realtime, sequences, signup trigger and rollback."
        )


if __name__ == "__main__":
    main()
