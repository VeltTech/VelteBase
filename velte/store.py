from datetime import datetime, timedelta, timezone
import secrets
import time
from pathlib import Path
from sqlalchemy import (
    BigInteger,
    Column,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    func,
    inspect,
    select,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from werkzeug.security import generate_password_hash

schema = MetaData()
orgs = Table(
    "organizations",
    schema,
    Column("id", Integer, primary_key=True),
    Column("name", String(80), nullable=False, unique=True),
)
users = Table(
    "members",
    schema,
    Column("id", Integer, primary_key=True),
    Column("email", String(254), nullable=False, unique=True),
    Column("password", String, nullable=False),
    Column("org", ForeignKey("organizations.id"), nullable=False),
    Column("role", String(20), nullable=False),
    # The second sign-in step. "second" is the authenticator secret, "second_on"
    # is 1 once a first code has proved the app holds it, "second_step" is the
    # last time step a code was accepted for, so a code cannot be used twice,
    # and "recovery" holds the hashes of the one-time recovery codes.
    Column("second", String(64)),
    Column("second_on", Integer, nullable=False, server_default="0"),
    Column("second_step", Integer, nullable=False, server_default="0"),
    Column("recovery", String),
    # The newest event this member has been shown in the list of
    # notifications. Anything after it is new to them.
    Column("seen_event", Integer, nullable=False, server_default="0"),
    # Wrong second-step codes in a row, and the time (seconds since 1970)
    # before which no further code is checked for this member.
    Column("second_misses", Integer, nullable=False, server_default="0"),
    Column("second_wait", Integer, nullable=False, server_default="0"),
)
# One row per console sign-in. The browser's cookie names a row by the hash of
# its random token, so signing out ends that sign-in on the server too.
console_sessions = Table(
    "console_sessions",
    schema,
    Column("id", String(64), primary_key=True),
    Column("member", ForeignKey("members.id"), nullable=False, index=True),
    Column("started", Float, nullable=False),
    Column("ended", Float),
)
# Columns added after the first release, for a catalog made before them.
ADDED = {
    "members": {
        "second": "VARCHAR(64)",
        "second_on": "INTEGER NOT NULL DEFAULT 0",
        "second_step": "INTEGER NOT NULL DEFAULT 0",
        "recovery": "VARCHAR",
        "seen_event": "INTEGER NOT NULL DEFAULT 0",
        "second_misses": "INTEGER NOT NULL DEFAULT 0",
        "second_wait": "INTEGER NOT NULL DEFAULT 0",
    },
    "project_events": {"kind": "VARCHAR(12)"},
    # Branches: a project made from another to try changes on.
    "projects": {"parent_ref": "VARCHAR(24)", "branch": "VARCHAR(40)", "branch_copy": "VARCHAR(8)"},
    # Point-in-time recovery, for a catalog that had backup schedules before it.
    "backup_policies": {
        "pitr": "INTEGER NOT NULL DEFAULT 0",
        "pitr_base": "VARCHAR(40)",
        "pitr_shipped": "VARCHAR(35)",
        "pitr_covers": "VARCHAR(40)",
        "pitr_problem": "VARCHAR(300)",
    },
}
projects = Table(
    "projects",
    schema,
    Column("id", Integer, primary_key=True),
    Column("ref", String(24), nullable=False, unique=True),
    Column("org", ForeignKey("organizations.id"), nullable=False),
    Column("creator", ForeignKey("members.id"), nullable=False),
    Column("name", String(70), nullable=False),
    Column("request_key", String(64), nullable=False),
    Column("state", String(20), nullable=False),
    Column("step", String(180), nullable=False),
    Column("created", String(35), nullable=False),
    # Set on a branch: the production project it was made from, the branch's
    # name, and whether it was given the structure only or the data too.
    Column("parent_ref", String(24)),
    Column("branch", String(40)),
    Column("branch_copy", String(8)),
    UniqueConstraint("org", "request_key"),
)
# Who may work on a project besides the workspace's owners. This is the only
# source of that access: whoever creates a project is given a grant for it,
# so taking the grant away takes the access away.
grants = Table(
    "project_grants",
    schema,
    Column("project", ForeignKey("projects.id"), primary_key=True),
    Column("member", ForeignKey("members.id"), primary_key=True),
)
# Changes made once to a catalog's rows, by name, so they are never made again.
catalog_changes = Table(
    "catalog_changes",
    schema,
    Column("name", String(60), primary_key=True),
    Column("done", Float, nullable=False),
)
events = Table(
    "project_events",
    schema,
    Column("id", Integer, primary_key=True),
    Column("project", ForeignKey("projects.id"), nullable=False),
    Column("time", String(35), nullable=False),
    Column("message", String(180), nullable=False),
    # What the event is to someone reading it later: "problem", "done",
    # "step" for a stage of something still under way, or nothing.
    Column("kind", String(12)),
)

# Each completed database or file transfer gets a fresh owner checklist.
# Deleting the project also removes these entries with its audit events.
import_checks = Table(
    "import_checks",
    schema,
    Column("transfer", ForeignKey("project_events.id", ondelete="CASCADE"), primary_key=True),
    Column("name", String(24), primary_key=True),
)

# ---- Agents over the web --------------------------------------------------
# A program that signs agents in on someone's behalf, such as AgentX. It
# registers itself and may only send its person back to this computer's own
# addresses (localhost), so a sign-in cannot be sent anywhere else.
agent_clients = Table(
    "agent_clients",
    schema,
    Column("id", String(40), primary_key=True),
    Column("name", String(80), nullable=False),
    # The addresses it may send its person back to, as JSON.
    Column("redirects", Text, nullable=False),
    Column("created", Float, nullable=False),
)
# A sign-in waiting for its person to say yes, then the one-time code that
# yes gave. Only hashes of the request and of the code are kept.
agent_requests = Table(
    "agent_requests",
    schema,
    Column("id", String(64), primary_key=True),
    Column("client", String(40), nullable=False),
    Column("redirect", String(300), nullable=False),
    Column("state", String(500)),
    Column("challenge", String(128), nullable=False),
    Column("project_ref", String(24), nullable=False),
    Column("created", Float, nullable=False),
    Column("member", ForeignKey("members.id")),
    Column("read_only", Integer),
    Column("code", String(64), unique=True),
    Column("code_until", Float),
    Column("used", Float),
)
# What lets an agent use one project's tools for one member: a sign-in made
# through an agent ("signin", with a refresh token) or a key made on the
# Connect tab ("key"). Only hashes of the tokens are kept. It works while the
# member may still open the project, and stops for good once ended.
agent_access = Table(
    "agent_access",
    schema,
    Column("id", Integer, primary_key=True),
    Column("member", ForeignKey("members.id"), nullable=False, index=True),
    Column("project", ForeignKey("projects.id"), nullable=False, index=True),
    Column("kind", String(8), nullable=False),
    Column("client", String(40)),
    Column("label", String(80), nullable=False),
    Column("read_only", Integer, nullable=False),
    Column("token", String(64), nullable=False, unique=True),
    Column("until", Float),
    Column("refresh", String(64), unique=True),
    Column("refresh_until", Float),
    Column("created", Float, nullable=False),
    Column("used", Float),
    Column("ended", Float),
)

# ---- Backups and recovery -------------------------------------------------
# These name a project by its reference and not by its row: a recovery set
# outlives the project it was made from, which is the point of it. None of
# them holds a key, a password or a repository's credentials.
policies = Table(
    "backup_policies",
    schema,
    Column("project_ref", String(24), primary_key=True),
    Column("org", ForeignKey("organizations.id"), nullable=False),
    Column("enabled", Integer, nullable=False, server_default="0"),
    Column("hour", Integer, nullable=False, server_default="2"),
    Column("minute", Integer, nullable=False, server_default="0"),
    Column("timezone", String(64), nullable=False, server_default="UTC"),
    Column("keep_daily", Integer, nullable=False, server_default="7"),
    Column("keep_weekly", Integer, nullable=False, server_default="4"),
    # A repository is named here. Where it is and how it is reached is kept
    # in the installation's own settings, never in the catalog.
    Column("repository", String(31)),
    Column("updated", String(35), nullable=False),
    Column("updated_by", Integer),
    # Point-in-time recovery of the database: whether it is on, the newest
    # base backup, when its log was last stored and up to when that covers.
    Column("pitr", Integer, nullable=False, server_default="0"),
    Column("pitr_base", String(40)),
    Column("pitr_shipped", String(35)),
    Column("pitr_covers", String(40)),
    Column("pitr_problem", String(300)),
)
sets = Table(
    "recovery_sets",
    schema,
    Column("id", Integer, primary_key=True),
    Column("org", ForeignKey("organizations.id"), nullable=False),
    Column("project_ref", String(24), nullable=False),
    Column("project_name", String(70), nullable=False),
    Column("set_id", String(32), nullable=False),
    Column("repository", String(31), nullable=False),
    # How it came to be: "manual", "scheduled", or "found" in a repository.
    Column("origin", String(12), nullable=False),
    Column("created", String(35), nullable=False),
    Column("snapshot", String(35)),
    Column("size", BigInteger, nullable=False, server_default="0"),
    Column("manifest", String(64), nullable=False),
    Column("key", String(16)),
    Column("summary", Text),
    # Three separate facts, never folded into one: the upload completed and
    # read back; every stored part last matched the signed manifest; a
    # restore of it last produced a copy that matched.
    Column("stored", String(35)),
    Column("verified", String(35)),
    Column("verify_failed", String(35)),
    Column("drilled", String(35)),
    Column("hold", Integer, nullable=False, server_default="0"),
    Column("removed", String(35)),
    UniqueConstraint("project_ref", "set_id"),
)
jobs = Table(
    "recovery_jobs",
    schema,
    Column("id", Integer, primary_key=True),
    Column("org", ForeignKey("organizations.id"), nullable=False),
    Column("project_ref", String(24)),
    # The member who asked, or nothing for the schedule.
    Column("actor", Integer),
    Column("request_id", String(36), nullable=False),
    Column("operation", String(20), nullable=False),
    Column("state", String(24), nullable=False),
    Column("step", String(40)),
    Column("attempt", Integer, nullable=False, server_default="0"),
    Column("max_attempts", Integer, nullable=False, server_default="3"),
    # The same request asked twice is one job.
    Column("request_key", String(80), nullable=False),
    # One run of a schedule, whichever worker notices it is due.
    Column("schedule_key", String(80), unique=True),
    # What the job occupies while it is not finished, so that two of the same
    # kind cannot be under way for one project. Emptied when it ends.
    Column("slot", String(80), unique=True),
    # Which worker has it, and until when. A worker that stops renewing loses it.
    Column("lease_owner", String(48)),
    Column("lease_until", Float),
    Column("heartbeat", Float),
    Column("not_before", Float),
    Column("cancel", Integer, nullable=False, server_default="0"),
    Column("progress", Text),
    Column("error_code", String(40)),
    Column("error", String(400)),
    Column("set_id", String(32)),
    Column("repository", String(31)),
    Column("params", Text),
    Column("checkpoint", Text),
    Column("created", String(35), nullable=False),
    Column("started", String(35)),
    Column("finished", String(35)),
    UniqueConstraint("org", "operation", "request_key"),
)
job_events = Table(
    "recovery_job_events",
    schema,
    Column("id", Integer, primary_key=True),
    Column("job", ForeignKey("recovery_jobs.id"), nullable=False),
    Column("time", String(35), nullable=False),
    Column("attempt", Integer, nullable=False, server_default="0"),
    Column("step", String(40)),
    # "step", "info", "warning", "error", "done" or "audit".
    Column("kind", String(12), nullable=False),
    Column("message", String(400), nullable=False),
)
attempts = Table(
    "restore_attempts",
    schema,
    Column("id", Integer, primary_key=True),
    Column("job", ForeignKey("recovery_jobs.id"), nullable=False, unique=True),
    Column("org", ForeignKey("organizations.id"), nullable=False),
    Column("source_ref", String(24), nullable=False),
    Column("set_id", String(32), nullable=False),
    # A destination belongs to one restore and to no other.
    Column("target_ref", String(24), unique=True),
    Column("target_name", String(70)),
    Column("state", String(20), nullable=False),
    Column("report", Text),
    Column("created", String(35), nullable=False),
    Column("finished", String(35)),
)
checks = Table(
    "verification_results",
    schema,
    Column("id", Integer, primary_key=True),
    Column("job", Integer),
    Column("org", ForeignKey("organizations.id"), nullable=False),
    Column("project_ref", String(24), nullable=False),
    Column("set_id", String(32), nullable=False),
    Column("time", String(35), nullable=False),
    # "archive": the stored parts against the manifest. "drill": a restore.
    Column("kind", String(12), nullable=False),
    Column("ok", Integer, nullable=False),
    Column("detail", Text),
)
previews = Table(
    "restore_previews",
    schema,
    Column("token", String(64), primary_key=True),
    Column("org", ForeignKey("organizations.id"), nullable=False),
    Column("actor", Integer, nullable=False),
    Column("project_ref", String(24), nullable=False),
    Column("set_id", String(32), nullable=False),
    Column("manifest", String(64), nullable=False),
    Column("target_name", String(70), nullable=False),
    Column("expires", Float, nullable=False),
    Column("used", Integer, nullable=False, server_default="0"),
)
audit = Table(
    "recovery_audit",
    schema,
    Column("id", Integer, primary_key=True),
    Column("time", String(35), nullable=False),
    Column("org", Integer, nullable=False),
    Column("project_ref", String(24)),
    Column("actor", Integer),
    Column("request_id", String(36), nullable=False),
    Column("action", String(40), nullable=False),
    Column("outcome", String(12), nullable=False),
    Column("detail", String(300)),
)


# What reaching a state is to someone reading the project's history. Every
# other state is a stage on the way to one of these.
ARRIVED = {"failed": "problem", "ready": "done", "paused": None}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, directory, url=None):
        self.root = Path(directory).resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = create_engine(
            url or f"sqlite:///{self.root / 'console.db'}", pool_pre_ping=True
        )
        if self.db.dialect.name == "sqlite":

            @event.listens_for(self.db, "connect")
            def configure(connection, record):
                connection.execute("PRAGMA foreign_keys=ON")
                connection.execute("PRAGMA busy_timeout=15000")
        elif self.db.dialect.name != "postgresql":
            raise ValueError("Use SQLite or PostgreSQL for the project catalog.")
        schema.create_all(self.db)
        fresh = []
        for table, columns in ADDED.items():
            have = {c["name"] for c in inspect(self.db).get_columns(table)}
            for name, kind in columns.items():
                if name not in have:
                    with self.db.begin() as con:
                        con.exec_driver_sql(
                            "ALTER TABLE %s ADD COLUMN %s %s" % (table, name, kind)
                        )
                    fresh.append(name)
        self.once("creators-granted", self.grant_creators)
        if "seen_event" in fresh:
            # A catalog from before notifications: what happened more than a
            # day ago is not news to the members it already has.
            day = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(
                timespec="seconds"
            )
            with self.db.begin() as con:
                old = con.scalar(select(func.max(events.c.id)).where(events.c.time < day))
                con.execute(users.update().values(seen_event=old or 0))

    def once(self, name, change):
        """Make a change to the catalog's rows the first time it is opened
        with this version, never again: a later owner's decision stands."""
        with self.db.begin() as con:
            if con.scalar(select(catalog_changes.c.name).where(catalog_changes.c.name == name)):
                return
            change(con)
            con.execute(catalog_changes.insert().values(name=name, done=time.time()))

    @staticmethod
    def grant_creators(con):
        """Access used to come from having created a project as well as from
        grants. Give every creator the grant, so they keep what they had and
        removing their access now removes it."""
        made = con.execute(select(projects.c.id, projects.c.creator)).all()
        have = set(con.execute(select(grants.c.project, grants.c.member)).all())
        for project, member in made:
            if (project, member) not in have:
                con.execute(grants.insert().values(project=project, member=member))

    def insert_once(self, table, values, unique):
        command = pg_insert if self.db.dialect.name == "postgresql" else sqlite_insert
        return (
            command(table)
            .values(**values)
            .on_conflict_do_nothing(index_elements=unique)
        )

    def add_user(self, email, password, org, role):
        email = email.strip().lower()
        if not email or "@" not in email or len(email) > 254 or len(password) < 12:
            raise ValueError("Enter an email and a password of at least 12 characters.")
        if (
            role not in ("owner", "developer", "viewer")
            or not 1 <= len(org.strip()) <= 80
        ):
            raise ValueError("Invalid role or organization.")
        with self.db.begin() as con:
            con.execute(self.insert_once(orgs, {"name": org}, ["name"]))
            oid = con.scalar(select(orgs.c.id).where(orgs.c.name == org))
            con.execute(
                users.insert().values(
                    email=email,
                    password=generate_password_hash(password),
                    org=oid,
                    role=role,
                    # What happened before someone joined is not news to them.
                    seen_event=con.scalar(select(func.max(events.c.id))) or 0,
                )
            )

    @staticmethod
    def visible(member):
        boundary = projects.c.org == member["org"]
        if member["role"] == "owner":
            return boundary
        assigned = select(grants.c.project).where(grants.c.member == member["id"])
        return boundary & projects.c.id.in_(assigned)

    def create(self, member, name, key, *, parent=None, branch=None, copy=None):
        with self.db.begin() as con:
            ref = secrets.token_hex(10)
            lookup = select(projects).where(
                projects.c.org == member["org"], projects.c.request_key == key
            )
            project = con.execute(lookup).mappings().first()
            if project is None:
                con.execute(
                    self.insert_once(
                        projects,
                        dict(
                            ref=ref,
                            org=member["org"],
                            creator=member["id"],
                            name=name,
                            request_key=key,
                            state="queued",
                            step="Waiting for a worker",
                            created=now(),
                            parent_ref=parent["ref"] if parent else None,
                            branch=branch,
                            branch_copy=copy,
                        ),
                        ["org", "request_key"],
                    )
                )
                project = con.execute(lookup).mappings().one()
                if project["ref"] == ref:
                    # Its creator may work on it, until an owner says otherwise.
                    con.execute(
                        self.insert_once(
                            grants, dict(project=project["id"], member=member["id"]), ["project", "member"]
                        )
                    )
                if parent is not None and project["ref"] == ref:
                    # Whoever may work on production may work on its branches.
                    for (member_id,) in con.execute(
                        select(grants.c.member).where(grants.c.project == parent["id"])
                    ):
                        con.execute(
                            self.insert_once(
                                grants, dict(project=project["id"], member=member_id), ["project", "member"]
                            )
                        )
            if project["creator"] != member["id"] or project["name"] != name:
                raise ValueError(
                    "This request key belongs to a different creation request."
                )
            if project["ref"] == ref:
                self.log(con, project["id"], "Project requested")
            return project

    @staticmethod
    def log(con, project, message, kind=None):
        con.execute(
            events.insert().values(
                project=project, time=now(), message=message[:180], kind=kind
            )
        )

    def transition(self, project, state, message, *, expected=None):
        with self.db.begin() as con:
            query = projects.update().where(projects.c.id == project)
            if expected is not None:
                query = query.where(projects.c.state == expected)
            changed = con.execute(query.values(state=state, step=message[:180]))
            if changed.rowcount:
                self.log(con, project, message, ARRIVED.get(state, "step"))
            return bool(changed.rowcount)

    def forget(self, project):
        """Remove a deleted project from the catalog, with its history and
        the access given to it."""
        with self.db.begin() as con:
            # Its schedule goes with it. Its recovery sets stay: they are how
            # a project deleted by mistake comes back.
            ref = con.scalar(select(projects.c.ref).where(projects.c.id == project))
            con.execute(policies.delete().where(policies.c.project_ref == ref))
            con.execute(events.delete().where(events.c.project == project))
            con.execute(grants.delete().where(grants.c.project == project))
            con.execute(agent_access.delete().where(agent_access.c.project == project))
            con.execute(agent_requests.delete().where(agent_requests.c.project_ref == ref))
            con.execute(projects.delete().where(projects.c.id == project))

    def access(self, con, member, ref):
        return (
            con.execute(
                select(projects).where(projects.c.ref == ref, self.visible(member))
            )
            .mappings()
            .first()
        )
