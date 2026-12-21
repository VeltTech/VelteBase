"""Disposable projects for backup and recovery rehearsals.

    python -m tests.recovery_lab guard
    python -m tests.recovery_lab up A            create and start a project
    python -m tests.recovery_lab seed A          synthetic users, rows and files
    python -m tests.recovery_lab expect A        what the project holds now
    python -m tests.recovery_lab probe A         sign in and test access as each user
    python -m tests.recovery_lab stop A | start A | destroy A | status

This never runs against the installation people use. It refuses to start
unless VELTE_STATE names a state folder of its own, outside the source folder's
.velte, and VELTE_PORT_BASE moves its projects off the usual ports. Every
project it makes is named "Lab <name>" and recorded in lab.json in that state
folder, and it only ever stops or removes the projects recorded there.

The data is made up. Passwords are generated per lab and kept in lab.json,
which sits in the lab's own state folder and nowhere else.
"""

import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

import requests
from sqlalchemy import select

from velte import runtime
from velte.runtime import BASE, ProvisionError, compose, directory, settings, url
from velte.store import Store, projects, users

OWNER = "lab-owner@lab.test"
PEOPLE = ("ada", "ben")
# How much memory Docker must have to spare before another project is started
# beside the ones people use.
HEADROOM_MB = int(os.environ.get("VELTE_LAB_HEADROOM_MB", "3500"))


class LabIssue(Exception):
    pass


def guard():
    """Where this lab keeps its state, after proving it is not the real one."""
    asked = os.environ.get("VELTE_STATE")
    if not asked:
        raise LabIssue("Set VELTE_STATE to the lab's own state folder first.")
    root = Path(asked).resolve()
    usual = (BASE / ".velte").resolve()
    if root == usual or usual in root.parents or root in usual.parents:
        raise LabIssue("VELTE_STATE is the installation's own state. Use another folder.")
    if os.environ.get("VELTE_CATALOG_URL"):
        raise LabIssue("Unset VELTE_CATALOG_URL: the lab keeps its own catalogue file.")
    if runtime.first_port() == runtime.FIRST_PORT:
        raise LabIssue("Set VELTE_PORT_BASE so lab projects stay off the usual ports.")
    marker = root / "LAB"
    if root.exists() and any(root.iterdir()) and not marker.is_file():
        raise LabIssue("That state folder holds something else. Choose an empty one.")
    root.mkdir(parents=True, exist_ok=True)
    marker.write_text("A recovery lab. Everything here is disposable.\n", encoding="utf8")
    return root


def notes(root):
    try:
        return json.loads((root / "lab.json").read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {"projects": {}, "people": {}}


def keep(root, found):
    (root / "lab.json").write_text(json.dumps(found, indent=1) + "\n", encoding="utf8")


def open_store(root):
    store = Store(root)
    lab = notes(root)
    with store.db.connect() as con:
        owner = con.execute(select(users).where(users.c.email == OWNER)).mappings().first()
    if not owner:
        lab["owner_password"] = secrets.token_urlsafe(18)
        store.add_user(OWNER, lab["owner_password"], "Lab", "owner")
        keep(root, lab)
        with store.db.connect() as con:
            owner = con.execute(select(users).where(users.c.email == OWNER)).mappings().one()
    return store, owner


def project_of(store, root, name):
    ref = notes(root)["projects"].get(name)
    if not ref:
        raise LabIssue("This lab has no project called %s." % name)
    with store.db.connect() as con:
        found = con.execute(select(projects).where(projects.c.ref == ref)).mappings().first()
    if not found:
        raise LabIssue("Project %s is no longer in the lab's catalogue." % name)
    return found


def spare_memory():
    """Megabytes Docker can still give out, or None when it cannot be read."""
    try:
        out = subprocess.run(
            ["wsl", "-d", "docker-desktop", "cat", "/proc/meminfo"],
            capture_output=True, timeout=20, check=False,
        ).stdout.decode("utf8", "replace")
        for line in out.splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return None


def room():
    spare = spare_memory()
    if spare is not None and spare < HEADROOM_MB:
        raise LabIssue(
            "Docker has %d MB to spare and the lab wants %d MB before starting "
            "another project. Stop a lab project first." % (spare, HEADROOM_MB)
        )
    return spare


def wait_ready(store, ref, minutes=25):
    until = time.monotonic() + minutes * 60
    last = None
    while time.monotonic() < until:
        runtime.work_once(store)
        with store.db.connect() as con:
            row = con.execute(select(projects).where(projects.c.ref == ref)).mappings().one()
        if row["step"] != last:
            last = row["step"]
            print("  ", row["state"], "-", last, flush=True)
        if row["state"] in ("ready", "failed", "paused"):
            return row
        time.sleep(2)
    raise LabIssue("The project did not settle in time.")


def up(store, owner, root, name):
    lab = notes(root)
    if name in lab["projects"]:
        raise LabIssue("Project %s already exists in this lab." % name)
    print("Docker has", room(), "MB to spare")
    made = store.create(owner, "Lab " + name, "lab-" + name + "-" + secrets.token_hex(6))
    lab["projects"][name] = made["ref"]
    keep(root, lab)
    print("Lab", name, "is", made["ref"], "on ports", runtime.ports(made["id"]))
    row = wait_ready(store, made["ref"])
    if row["state"] != "ready":
        raise LabIssue("Lab %s did not become ready: %s" % (name, row["step"]))
    return row


def psql(store, project, statement, *, user="supabase_admin"):
    """Run SQL inside the project's own database container."""
    out = compose(
        directory(store.root, project), project,
        ["exec", "-T", "db", "psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-U", user, "-d", "postgres", "-f", "-"],
        data=statement.encode("utf8"), timeout=120,
        error="A statement was refused by the lab project's database.",
    )
    return out.decode("utf8", "replace").strip()


SCHEMA = """
BEGIN;
CREATE SCHEMA IF NOT EXISTS lab;
GRANT USAGE ON SCHEMA lab TO authenticated, service_role;
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'lab_reader') THEN
    CREATE ROLE lab_reader NOLOGIN;
  END IF;
END $$;
CREATE SEQUENCE IF NOT EXISTS public.lab_ticket_seq START 1000 INCREMENT 7;
CREATE TABLE IF NOT EXISTS public.lab_notes (
  id bigint PRIMARY KEY DEFAULT nextval('public.lab_ticket_seq'),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  body text NOT NULL CHECK (length(body) BETWEEN 1 AND 500),
  touched text
);
ALTER TABLE public.lab_notes OWNER TO postgres;
ALTER TABLE public.lab_notes ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.lab_notes FROM PUBLIC, anon;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.lab_notes TO authenticated;
GRANT USAGE ON SEQUENCE public.lab_ticket_seq TO authenticated;
DROP POLICY IF EXISTS lab_notes_owner ON public.lab_notes;
CREATE POLICY lab_notes_owner ON public.lab_notes TO authenticated
  USING (owner_id = (SELECT auth.uid())) WITH CHECK (owner_id = (SELECT auth.uid()));
CREATE OR REPLACE FUNCTION public.lab_touch() RETURNS trigger LANGUAGE plpgsql AS $f$
BEGIN NEW.touched := 'touched:' || length(NEW.body)::text; RETURN NEW; END $f$;
DROP TRIGGER IF EXISTS lab_notes_touch ON public.lab_notes;
CREATE TRIGGER lab_notes_touch BEFORE INSERT OR UPDATE ON public.lab_notes
  FOR EACH ROW EXECUTE FUNCTION public.lab_touch();
CREATE OR REPLACE FUNCTION public.lab_whoami() RETURNS jsonb LANGUAGE sql STABLE
  SECURITY INVOKER SET search_path = '' AS $f$
  SELECT jsonb_build_object('user', (SELECT auth.uid()),
    'notes', (SELECT count(*) FROM public.lab_notes)) $f$;
REVOKE ALL ON FUNCTION public.lab_whoami() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.lab_whoami() TO authenticated;
CREATE TABLE IF NOT EXISTS public.lab_profiles (
  id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  email text NOT NULL
);
ALTER TABLE public.lab_profiles ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.lab_profiles FROM PUBLIC, anon;
GRANT SELECT ON public.lab_profiles TO authenticated;
DROP POLICY IF EXISTS lab_profiles_self ON public.lab_profiles;
CREATE POLICY lab_profiles_self ON public.lab_profiles FOR SELECT TO authenticated
  USING (id = (SELECT auth.uid()));
CREATE OR REPLACE FUNCTION public.lab_new_user() RETURNS trigger LANGUAGE plpgsql
  SECURITY DEFINER SET search_path = '' AS $f$
BEGIN INSERT INTO public.lab_profiles(id, email) VALUES (NEW.id, coalesce(NEW.email, ''))
  ON CONFLICT (id) DO NOTHING; RETURN NEW; END $f$;
DROP TRIGGER IF EXISTS lab_on_user_created ON auth.users;
CREATE TRIGGER lab_on_user_created AFTER INSERT ON auth.users
  FOR EACH ROW EXECUTE FUNCTION public.lab_new_user();
CREATE TABLE IF NOT EXISTS lab.journal (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  at timestamptz NOT NULL DEFAULT now(),
  note text NOT NULL
);
GRANT SELECT ON lab.journal TO lab_reader;
INSERT INTO storage.buckets(id, name, public) VALUES ('lab-private', 'lab-private', false)
  ON CONFLICT (id) DO UPDATE SET public = false;
DROP POLICY IF EXISTS lab_private_owner ON storage.objects;
CREATE POLICY lab_private_owner ON storage.objects TO authenticated
  USING (bucket_id = 'lab-private' AND owner_id = (SELECT auth.uid())::text)
  WITH CHECK (bucket_id = 'lab-private' AND (storage.foldername(name))[1] = (SELECT auth.uid())::text);
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_publication_tables WHERE pubname = 'supabase_realtime'
    AND schemaname = 'public' AND tablename = 'lab_notes') THEN
    ALTER PUBLICATION supabase_realtime ADD TABLE public.lab_notes;
  END IF;
END $$;
NOTIFY pgrst, 'reload schema';
COMMIT;
"""


def made_up(tag, size):
    """The same bytes every time for the same tag, so a hash can be expected."""
    out, block = b"", hashlib.sha256(tag.encode()).digest()
    while len(out) < size:
        out += block
        block = hashlib.sha256(block).digest()
    return out[:size]


class Caller:
    """One signed-in person's requests to one project."""

    def __init__(self, project, config, token=None):
        self.base, self.key, self.token = url(project), config["ANON_KEY"], token
        self.http = requests.Session()
        self.http.trust_env = False

    def headers(self, extra=None):
        sent = {"apikey": self.key, "Authorization": "Bearer " + (self.token or self.key)}
        return sent | (extra or {})

    def ask(self, method, path, **kw):
        kw["headers"] = self.headers(kw.pop("headers", None))
        return self.http.request(method, self.base + path, timeout=30, **kw)


def sign_in(project, config, email, password):
    caller = Caller(project, config)
    answer = caller.ask(
        "POST", "/auth/v1/token?grant_type=password", json={"email": email, "password": password}
    )
    if answer.status_code != 200:
        return None
    return Caller(project, config, answer.json()["access_token"]), answer.json()["user"]["id"]


def seed(store, root, name):
    project = project_of(store, root, name)
    config = settings(directory(store.root, project))
    lab = notes(root)
    psql(store, project, SCHEMA)
    time.sleep(3)  # the data API reads the new tables
    admin = Caller(project, config, config["SERVICE_ROLE_KEY"])
    people = lab["people"].setdefault(name, {})
    for person in PEOPLE:
        email = "%s-%s@lab.test" % (person, name.lower())
        if email not in people:
            people[email] = secrets.token_urlsafe(15) + "aA1!"
            made = admin.ask(
                "POST", "/auth/v1/admin/users",
                json={"email": email, "password": people[email], "email_confirm": True},
            )
            if made.status_code not in (200, 201):
                raise LabIssue("The sign-in service did not create %s (%s)." % (email, made.status_code))
            keep(root, lab)
    for index, (email, password) in enumerate(sorted(people.items())):
        caller, uid = sign_in(project, config, email, password) or (None, None)
        if not caller:
            raise LabIssue("Could not sign in as %s." % email)
        have = caller.ask("GET", "/rest/v1/lab_notes?select=id").json()
        for n in range(len(have), 3 - index):
            body = "%s note %d of %s" % (name, n + 1, email.split("@")[0])
            said = caller.ask("POST", "/rest/v1/lab_notes", json={"body": body})
            if said.status_code != 201:
                raise LabIssue("A note was refused (%s)." % said.status_code)
        for label, size in (("report.txt", 2048), ("scan.bin", 300_000 + index * 7919)):
            path = "/storage/v1/object/lab-private/%s/%s" % (uid, label)
            data = made_up(name + email + label, size)
            kind = "text/plain" if label.endswith(".txt") else "application/octet-stream"
            said = caller.ask("POST", path, data=data, headers={"Content-Type": kind, "x-upsert": "true"})
            if said.status_code != 200:
                raise LabIssue("A file was refused (%s)." % said.status_code)
    psql(store, project, "INSERT INTO lab.journal(note) VALUES ('seeded %s');" % name)
    print("Seeded", name)


EXPECT = """
SELECT jsonb_build_object(
 'notes', (SELECT jsonb_agg(jsonb_build_array(id, owner_id, body, touched) ORDER BY id) FROM public.lab_notes),
 'profiles', (SELECT jsonb_agg(jsonb_build_array(id, email) ORDER BY email) FROM public.lab_profiles),
 'journal', (SELECT jsonb_agg(jsonb_build_array(id, note) ORDER BY id) FROM lab.journal),
 'sequence', (SELECT jsonb_build_array(last_value, is_called) FROM public.lab_ticket_seq),
 'users', (SELECT jsonb_agg(jsonb_build_array(id, email) ORDER BY email) FROM auth.users),
 'objects', (SELECT jsonb_agg(jsonb_build_array(bucket_id, name, owner_id, metadata->>'size') ORDER BY bucket_id, name) FROM storage.objects),
 'policies', (SELECT jsonb_agg(jsonb_build_array(schemaname, tablename, policyname, cmd, qual, with_check) ORDER BY 1, 2, 3)
    FROM pg_policies WHERE schemaname IN ('public', 'lab', 'storage')),
 'owners', (SELECT jsonb_agg(jsonb_build_array(n.nspname, c.relname, r.rolname) ORDER BY 1, 2)
    FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace JOIN pg_roles r ON r.oid = c.relowner
    WHERE n.nspname IN ('public', 'lab') AND c.relkind IN ('r', 'S')),
 'triggers', (SELECT jsonb_agg(jsonb_build_array(tgrelid::regclass::text, tgname) ORDER BY 1, 2)
    FROM pg_trigger WHERE NOT tgisinternal AND tgname LIKE 'lab%'),
 'grants', (SELECT has_table_privilege('lab_reader', 'lab.journal', 'SELECT'))
)::text;
"""


def expect(store, root, name):
    """Everything the lab can say about what a project holds, with a hash of
    each private file as the project itself serves it."""
    project = project_of(store, root, name)
    config = settings(directory(store.root, project))
    found = json.loads(psql(store, project, EXPECT))
    admin = Caller(project, config, config["SERVICE_ROLE_KEY"])
    files = {}
    for bucket, path, _, _ in found["objects"] or []:
        got = admin.ask("GET", "/storage/v1/object/authenticated/%s/%s" % (bucket, path))
        files[bucket + "/" + path] = (
            hashlib.sha256(got.content).hexdigest() if got.status_code == 200 else "unreadable %s" % got.status_code
        )
    found["files"] = files
    # The order a database lists things in is not part of what it holds.
    return {
        key: sorted(value, key=lambda item: json.dumps(item, sort_keys=True)) if isinstance(value, list) else value
        for key, value in found.items()
    }


def probe(store, root, name, people=None):
    """Sign in as each person with their password and try what each may and
    may not do. `people` are the accounts to use, by default this project's."""
    project = project_of(store, root, name)
    config = settings(directory(store.root, project))
    people = people or notes(root)["people"].get(name, {})
    seen, callers = {}, {}
    for email, password in sorted(people.items()):
        signed = sign_in(project, config, email, password)
        seen["sign in " + email] = bool(signed)
        if signed:
            callers[email] = signed
    for email, (caller, uid) in callers.items():
        rows = caller.ask("GET", "/rest/v1/lab_notes?select=owner_id,body").json()
        seen["%s reads only own notes" % email] = bool(rows) and all(r["owner_id"] == uid for r in rows)
        seen["%s note count" % email] = len(rows)
        who = caller.ask("POST", "/rest/v1/rpc/lab_whoami", json={})
        seen["%s database function" % email] = who.status_code == 200 and who.json().get("user") == uid
        own = caller.ask("GET", "/storage/v1/object/authenticated/lab-private/%s/report.txt" % uid)
        seen["%s downloads own file" % email] = own.status_code == 200 and len(own.content) == 2048
        function = caller.ask("POST", "/functions/v1/pilot-status", json={})
        seen["%s edge function" % email] = function.status_code == 200 and function.json().get("user_id") == uid
        for other, (_, theirs) in callers.items():
            if other == email:
                continue
            refused = caller.ask("GET", "/storage/v1/object/authenticated/lab-private/%s/report.txt" % theirs)
            seen["%s is refused %s's file" % (email, other)] = refused.status_code in (400, 403, 404)
    guest = Caller(project, config)
    seen["guest reads no notes"] = guest.ask("GET", "/rest/v1/lab_notes?select=id").status_code in (401, 403) or guest.ask("GET", "/rest/v1/lab_notes?select=id").json() in ([], {})
    seen["guest function refused"] = guest.ask("POST", "/rest/v1/rpc/lab_whoami", json={}).status_code in (401, 403, 404)
    return seen


def stop(store, root, name):
    project = project_of(store, root, name)
    compose(directory(store.root, project), project, ["stop"], timeout=300, error="Could not stop the lab project.")
    runtime.invalidate_snapshot()


def start(store, root, name):
    project = project_of(store, root, name)
    print("Docker has", room(), "MB to spare")
    compose(
        directory(store.root, project), project,
        ["up", "-d", "--wait", "--wait-timeout", "360"], timeout=900,
        error="The lab project's services did not start.",
    )
    runtime.invalidate_snapshot()


def destroy(store, root, name):
    project = project_of(store, root, name)
    runtime.remove(store, project)
    store.forget(project["id"])
    lab = notes(root)
    lab["projects"].pop(name, None)
    lab["people"].pop(name, None)
    keep(root, lab)


def status(store, root):
    snapshot = runtime.docker_snapshot(force=True)
    for name, ref in sorted(notes(root)["projects"].items()):
        with store.db.connect() as con:
            row = con.execute(select(projects).where(projects.c.ref == ref)).mappings().first()
        services = snapshot.get(ref, {})
        healthy = sum(s == "healthy" for s in services.values())
        print(name, ref, row["state"] if row else "gone", "%d/%d healthy" % (healthy, len(services)),
              "ports", runtime.ports(row["id"]) if row else "-")
    print("Docker has", spare_memory(), "MB to spare")


def main(argv):
    if not argv:
        raise LabIssue(__doc__)
    root = guard()
    if argv[0] == "guard":
        print("Lab state:", root)
        print("Project ports start at", runtime.first_port())
        return
    store, owner = open_store(root)
    action, name = argv[0], (argv[1] if len(argv) > 1 else None)
    if action == "status":
        status(store, root)
    elif action == "up":
        up(store, owner, root, name)
    elif action == "seed":
        seed(store, root, name)
    elif action == "expect":
        print(json.dumps(expect(store, root, name), indent=1, sort_keys=True))
    elif action == "probe":
        # probe C A: try project C with the accounts project A was seeded with.
        people = notes(root)["people"].get(argv[2]) if len(argv) > 2 else None
        print(json.dumps(probe(store, root, name, people), indent=1, sort_keys=True))
    elif action == "same":
        # same A C: does C hold what A holds, as each project itself reports it?
        one, other = expect(store, root, name), expect(store, root, argv[2])
        differing = sorted(key for key in one if one[key] != other.get(key))
        print("same" if not differing else "DIFFERENT: " + ", ".join(differing))
        if differing:
            sys.exit(1)
    elif action == "stop":
        stop(store, root, name)
    elif action == "start":
        start(store, root, name)
    elif action == "destroy":
        destroy(store, root, name)
    else:
        raise LabIssue(__doc__)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (LabIssue, ProvisionError) as issue:
        sys.exit(str(issue))
