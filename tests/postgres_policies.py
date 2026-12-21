"""Run only in a NEW, disposable PostgreSQL database owned by the test operator.
Supabase-owned helper functions are fixtures. The project migration and RLS engine are real."""

import os
from pathlib import Path
from uuid import uuid4
import psycopg

dsn = os.environ["VELTE_EMPTY_PG_TEST_DSN"]
with psycopg.connect(dsn, autocommit=True) as db:
    name = db.execute("select current_database()").fetchone()[0]
    if not name.startswith("velte_pilot_test_"):
        raise SystemExit("A dedicated velte_pilot_test_* database is required.")
    db.execute("""
      CREATE SCHEMA auth; CREATE SCHEMA storage; CREATE SCHEMA realtime;
      CREATE TABLE auth.users(id uuid PRIMARY KEY);
      CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS
        'select nullif(current_setting(''request.jwt.claim.sub'',true),'''')::uuid';
      CREATE TABLE storage.buckets(id text PRIMARY KEY,name text,public boolean);
      CREATE TABLE storage.objects(bucket_id text,name text);
      ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;
      CREATE FUNCTION storage.foldername(text) RETURNS text[] LANGUAGE sql IMMUTABLE AS
        'select string_to_array($1,''/'')';
      CREATE TABLE realtime.messages(id int);
      ALTER TABLE realtime.messages ENABLE ROW LEVEL SECURITY;
      CREATE FUNCTION realtime.topic() RETURNS text LANGUAGE sql STABLE AS
        'select current_setting(''realtime.topic'',true)';
      CREATE PUBLICATION supabase_realtime;
      GRANT USAGE ON SCHEMA auth,storage,realtime TO authenticated;
      GRANT SELECT,INSERT,UPDATE,DELETE ON storage.objects TO authenticated;
      GRANT SELECT ON realtime.messages TO authenticated;
    """)
    migration = (Path(__file__).resolve().parents[1] / "runtime/demo.sql").read_text()
    db.execute(migration)
    db.execute(migration)
    a, b = uuid4(), uuid4()
    db.execute("insert into auth.users values(%s),(%s)", (a, b))
    db.execute("set role authenticated")
    db.execute("select set_config('request.jwt.claim.sub',%s,false)", (str(a),))
    row = db.execute(
        "insert into public.pilot_jobs(title) values ('Private delivery') returning id"
    ).fetchone()[0]
    db.execute(
        "insert into storage.objects values('pilot-files',%s)",
        (str(a) + "/receipt.txt",),
    )
    assert db.execute("select count(*) from public.pilot_jobs").fetchone()[0] == 1
    assert db.execute("select count(*) from storage.objects").fetchone()[0] == 1
    db.execute("select set_config('request.jwt.claim.sub',%s,false)", (str(b),))
    assert db.execute("select count(*) from public.pilot_jobs").fetchone()[0] == 0
    assert db.execute("select count(*) from storage.objects").fetchone()[0] == 0
    assert db.execute("delete from public.pilot_jobs where id=%s", (row,)).rowcount == 0
    try:
        db.execute(
            "insert into public.pilot_jobs(owner_id,title) values(%s,'Invalid')", (a,)
        )
    except psycopg.errors.InsufficientPrivilege:
        pass
    else:
        raise AssertionError("Foreign owner insert unexpectedly succeeded.")
    db.execute("reset role")
    db.execute("set role anon")
    try:
        db.execute("select * from public.pilot_jobs")
    except psycopg.errors.InsufficientPrivilege:
        pass
    else:
        raise AssertionError("Anonymous read unexpectedly succeeded.")
print(
    "PostgreSQL pilot migration, rerun, row ownership, object policies and anonymous access passed."
)
