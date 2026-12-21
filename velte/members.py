"""The people in a workspace, managed by its owners from the console.

Every change is made by an owner, to a member of the owner's own workspace,
and never to the owner's own account: their own password and second step are
changed in their own settings, and an owner cannot step down or leave, so a
workspace always keeps at least one owner. Project access is given to a
production project and its branches together, as a new branch takes its
access from production.
"""
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from velte.store import agent_access, agent_requests, console_sessions, grants, orgs, projects, users

ROLES = ("owner", "developer", "viewer")


class MemberIssue(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _password(value):
    if not isinstance(value, str) or not 12 <= len(value) <= 1024:
        raise MemberIssue(400, "Choose a password with 12 to 1024 characters.")
    return value


def _role(value):
    if value not in ROLES:
        raise MemberIssue(400, "Choose owner, developer or viewer.")
    return value


def _target(con, owner, member_id):
    if not isinstance(member_id, int):
        raise MemberIssue(404, "No member of this workspace has that number.")
    found = (
        con.execute(select(users).where(users.c.id == member_id, users.c.org == owner["org"]))
        .mappings()
        .first()
    )
    if not found:
        raise MemberIssue(404, "No member of this workspace has that number.")
    if found["id"] == owner["id"]:
        raise MemberIssue(
            409,
            "You cannot change your own account here. Change your password and "
            "second step above; another owner can change your role.",
        )
    return found


def listing(store, owner):
    with store.db.connect() as con:
        people = con.execute(
            select(users).where(users.c.org == owner["org"]).order_by(users.c.email)
        ).mappings().all()
        rows = con.execute(
            select(projects.c.id, projects.c.ref, projects.c.name, projects.c.parent_ref)
            .where(projects.c.org == owner["org"])
            .order_by(projects.c.name)
        ).mappings().all()
        given = con.execute(
            select(grants.c.member, grants.c.project).where(
                grants.c.member.in_([p["id"] for p in people])
            )
        ).all()
    refs = {r["ref"] for r in rows}
    # A branch whose production is gone stands alone.
    family = {
        r["id"]: r["parent_ref"] if r["parent_ref"] in refs else r["ref"] for r in rows
    }
    production = [r for r in rows if family[r["id"]] == r["ref"]]
    access = {}
    for member, project in given:
        if project in family:
            access.setdefault(member, set()).add(family[project])
    return dict(
        members=[
            dict(
                id=p["id"],
                email=p["email"],
                role=p["role"],
                second=bool(p["second_on"]),
                you=p["id"] == owner["id"],
                projects=sorted(access.get(p["id"], ())),
            )
            for p in people
        ],
        projects=[dict(ref=r["ref"], name=r["name"]) for r in production],
    )


def add(store, owner, email, role, password):
    if not isinstance(email, str):
        raise MemberIssue(400, "Enter the person's email address.")
    email = email.strip().lower()
    if not email or "@" not in email or len(email) > 254 or any(c.isspace() for c in email):
        raise MemberIssue(400, "Enter the person's email address.")
    _role(role)
    _password(password)
    with store.db.connect() as con:
        org = con.scalar(select(orgs.c.name).where(orgs.c.id == owner["org"]))
        taken = con.scalar(select(users.c.id).where(users.c.email == email))
    if taken:
        raise MemberIssue(409, "Someone already signs in with this email address.")
    try:
        store.add_user(email, password, org, role)
    except IntegrityError:
        raise MemberIssue(409, "Someone already signs in with this email address.") from None
    except ValueError as exc:
        raise MemberIssue(400, str(exc)) from None


def set_role(store, owner, member_id, role):
    _role(role)
    with store.db.begin() as con:
        _target(con, owner, member_id)
        con.execute(users.update().where(users.c.id == member_id).values(role=role))


def reset_password(store, owner, member_id, password):
    """A new password the owner passes on. It signs the member out everywhere."""
    _password(password)
    with store.db.begin() as con:
        _target(con, owner, member_id)
        con.execute(
            users.update()
            .where(users.c.id == member_id)
            .values(password=generate_password_hash(password))
        )


def second_off(store, owner, member_id):
    """For a member who lost both the phone and the recovery codes."""
    with store.db.begin() as con:
        found = _target(con, owner, member_id)
        if not found["second_on"] and not found["second"]:
            raise MemberIssue(409, "The authenticator step is not on for this member.")
        con.execute(
            users.update()
            .where(users.c.id == member_id)
            .values(second=None, second_on=0, second_step=0, recovery=None)
        )


def set_access(store, owner, member_id, ref, allowed):
    if not isinstance(ref, str) or not isinstance(allowed, bool):
        raise MemberIssue(400, "Name a project and whether to give or remove access.")
    with store.db.begin() as con:
        found = _target(con, owner, member_id)
        if found["role"] == "owner":
            raise MemberIssue(409, "Owners see every project already.")
        project = (
            con.execute(
                select(projects).where(projects.c.ref == ref, projects.c.org == owner["org"])
            )
            .mappings()
            .first()
        )
        if not project:
            raise MemberIssue(404, "No project of this workspace has that reference.")
        if project["parent_ref"] and con.scalar(
            select(projects.c.id).where(projects.c.ref == project["parent_ref"])
        ):
            raise MemberIssue(409, "Give access to the production project: its branches come with it.")
        family = [project["id"]] + list(
            con.scalars(
                select(projects.c.id).where(
                    projects.c.parent_ref == ref, projects.c.org == owner["org"]
                )
            )
        )
        if allowed:
            for pid in family:
                con.execute(
                    store.insert_once(grants, dict(project=pid, member=member_id), ["project", "member"])
                )
        else:
            con.execute(
                delete(grants).where(grants.c.member == member_id, grants.c.project.in_(family))
            )


def remove(store, owner, member_id):
    """The member can no longer sign in. Projects they made stay, under the
    owner who removed them."""
    with store.db.begin() as con:
        _target(con, owner, member_id)
        con.execute(
            projects.update().where(projects.c.creator == member_id).values(creator=owner["id"])
        )
        con.execute(delete(grants).where(grants.c.member == member_id))
        con.execute(delete(console_sessions).where(console_sessions.c.member == member_id))
        # Agents signed in as them, and keys they made, stop with them.
        con.execute(delete(agent_access).where(agent_access.c.member == member_id))
        con.execute(delete(agent_requests).where(agent_requests.c.member == member_id))
        con.execute(delete(users).where(users.c.id == member_id))
