"""What a member is told has happened: the bell at the top of every page.

A project's history is already kept, as its events. This reads the events of
every project a member can open as one list, says which of them are new to
that member, and adds what needs attention at this moment. It also watches
the running projects for what nobody at the console did, a service that
stops answering, a new user, a key that ends, and notes those as events too.
"""

import json
import re
import time

from sqlalchemy import func, select

from . import apikeys
from .health import host_status, report
from .runtime import ProvisionError, compose, directory
from .store import events, projects, users

MOST = 30
# How far back the count of new ones looks. More than this reads as "99+".
COUNTED = 500

# Stages of something still under way, and requests whose outcome follows.
# A project's own Activity page lists them. The bell does not.
STAGES = re.compile(
    r"(Checking the local Docker engine|Configuring the isolated|Starting project containers"
    r"|Applying database and storage policies|Verifying authentication|Project requested"
    r"|(Pause|Start|Retry|Delete) requested|Gateway updated)"
)
PROBLEM = re.compile(r"fail|interrupted|could not|cannot|not answering|stopped|did not", re.I)
DONE = re.compile(r"checks passed|imported|verified|answering again", re.I)

# Where an event belongs, by how its message begins: the part of the project
# it is about, and the page of the project that shows it.
PLACES = (
    (r".*\bAPI key\b", "API Keys", "&view=keys"),
    (r"Authentication settings changed", "Authentication", "&view=auth&page=signin"),
    (r".*\bOAuth application\b", "Authentication", "&view=auth&page=apps"),
    (r"New user\b|\d[\d,]* new users\b", "Authentication", "&view=auth&page=audit"),
    (r"Database imported|Storage copied", "Import", "&view=import"),
    (r"Connection pooling changed", "Database", "&view=settings"),
    (r"An agent changed the database", "Database", "&view=activity"),
    (r"Not answering|All services are answering|Its services", "Services", "#services"),
    (r"All project service checks passed|Paused\.", "Project", ""),
)
PLACES = tuple((re.compile(start), area, where) for start, area, where in PLACES)


def placed(message, kind):
    """What an event is to the bell: its kind, the part of the project it is
    about and where that is shown. Nothing for one the bell leaves out."""
    if kind == "step" or (kind is None and STAGES.match(message)):
        return None
    if kind not in ("problem", "done"):
        kind = "problem" if PROBLEM.search(message) else "done" if DONE.search(message) else "info"
    for start, area, where in PLACES:
        if start.match(message):
            return kind, area, where
    return kind, "Project", "&view=activity"


def page(ref, where, role):
    # A viewer is shown the project itself: the pages for its keys, its
    # sign-in settings and its import are not theirs to open.
    return "/project?ref=" + ref + ("" if role == "viewer" and where != "#services" else where)


def listing(store, member, *, most=MOST, before=None):
    """The newest events of the projects a member can open, the ones the
    bell shows, with how many are new to the member."""
    seen = member["seen_event"] or 0
    told = (
        select(
            events.c.id, events.c.time, events.c.message, events.c.kind,
            projects.c.ref, projects.c.name,
        )
        .join(projects, events.c.project == projects.c.id)
        .where(store.visible(member))
        .order_by(events.c.id.desc())
    )
    items, cursor, more = [], before, False
    with store.db.connect() as con:
        newest = con.scalar(
            select(func.max(events.c.id))
            .join(projects, events.c.project == projects.c.id)
            .where(store.visible(member))
        ) or 0
        unread = sum(
            placed(row.message, row.kind) is not None
            for row in con.execute(told.where(events.c.id > seen).limit(COUNTED))
        )
        while not more:
            batch = con.execute(
                (told if cursor is None else told.where(events.c.id < cursor)).limit(200)
            ).all()
            for row in batch:
                found = placed(row.message, row.kind)
                if found is None:
                    continue
                if len(items) == most:
                    more = True
                    break
                kind, area, where = found
                items.append(
                    {
                        "id": row.id,
                        "time": row.time,
                        "message": row.message,
                        "kind": kind,
                        "area": area,
                        "project": {"ref": row.ref, "name": row.name},
                        "path": page(row.ref, where, member["role"]),
                        "unread": row.id > seen,
                    }
                )
            if len(batch) < 200:
                break
            cursor = batch[-1].id
    return {"items": items, "unread": unread, "more": more, "newest": newest, "seen": seen}


def mark(store, member, upto):
    """Note that a member has been shown everything up to an event. Never
    backwards, and never past what there is."""
    with store.db.begin() as con:
        newest = con.scalar(select(func.max(events.c.id))) or 0
        seen = max(member["seen_event"] or 0, min(upto, newest))
        con.execute(users.update().where(users.c.id == member["id"]).values(seen_event=seen))
    return seen


def trouble(status):
    """What is wrong with a ready project's services, in a line. Nothing
    when they all answer, or when Docker cannot say."""
    if status["live"] == "stopped":
        return "Its services are stopped"
    if status["live"] != "degraded":
        return None
    down = [s["label"] for s in status["services"] if s["status"] != "healthy"]
    return "Not answering: " + ", ".join(down[:4]) + (
        " and %d more" % (len(down) - 4) if len(down) > 4 else ""
    )


def alerts(store, rows):
    """What needs attention at this moment, read from Docker and not from
    history: it is gone from here as soon as it is put right."""
    host, snapshot = host_status(store.root, background=True)
    found = []
    if not host["docker"] and host.get("dockerStatus") != "checking":
        found.append(
            {
                "key": "docker",
                "message": host["reason"] or "Docker is not running, so no project can be reached.",
                "path": "/",
            }
        )
    elif not host["worker"]:
        found.append(
            {
                "key": "worker",
                "message": "Velte's worker is not running, so nothing can be started, paused or deleted.",
                "path": "/",
            }
        )
    for p in rows:
        said = None
        if p["state"] == "failed":
            said = p["step"]
        elif p["state"] == "ready" and host["docker"]:
            said = trouble(report(store.root, p, host, snapshot))
        if said:
            found.append(
                {
                    "key": "project:" + p["ref"],
                    "message": said,
                    "project": {"ref": p["ref"], "name": p["name"]},
                    "path": "/project?ref=" + p["ref"] + "#services",
                }
            )
    # A backup that is overdue or cannot run is as much a thing to act on.
    from . import schedule

    return found + schedule.alerts(store, rows, host["worker"])


def badge(unread, attention):
    """The bell's count as a small picture: a number when something is new,
    a dot when something only needs attention, and nothing otherwise."""
    colour = "#e5484d" if attention else "#3ecf8e"
    ink = "#fff" if attention else "#0b1f16"
    if unread:
        count = str(unread) if unread < 10 else "9+"
        mark = (
            '<rect x="1" y="2" width="16" height="14" rx="7" fill="%s"/>'
            '<text x="9" y="12.6" text-anchor="middle" font-family="system-ui,sans-serif" '
            'font-size="9.5" font-weight="700" fill="%s">%s</text>' % (colour, ink, count)
        )
    elif attention:
        mark = '<circle cx="12" cy="6" r="4" fill="%s"/>' % colour
    else:
        mark = ""
    return '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 18 18">%s</svg>' % mark


# ---- What happens in the projects on their own -------------------------

FILE = "notices.json"
EVERY = 60
ARRIVALS = (
    "select count(*)::text || chr(9)"
    " || coalesce(max(created_at), nullif(:'since', '')::timestamptz, now())::text || chr(9)"
    " || coalesce((array_agg(coalesce(nullif(email, ''), nullif(phone, ''), '')"
    " order by created_at desc))[1], '')"
    " from auth.users where created_at > nullif(:'since', '')::timestamptz;\n"
)


def remembered(root):
    try:
        found = json.loads((root / FILE).read_text(encoding="utf8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def remember(root, state):
    swap = root / (FILE + ".new")
    swap.write_text(json.dumps(state) + "\n", encoding="utf8")
    swap.replace(root / FILE)


def health(mine, status):
    """A service that stops answering is told once it has been seen down
    twice running, so a restart of a few seconds is not news. So is its
    return."""
    said = trouble(status)
    if status["live"] == "unknown":
        return []
    if not said:
        mine.pop("waiting", None)
        return [("All services are answering again", "done")] if mine.pop("down", None) else []
    if mine.get("down"):
        return []
    if mine.get("waiting") != said:
        mine["waiting"] = said
        return []
    mine.pop("waiting")
    mine["down"] = said
    return [(said, "problem")]


def arrivals(path, project, mine, run):
    """The users added to a project since it was last looked at. The first
    look only notes the time."""
    out = run(
        path,
        project,
        ["exec", "-T", "-e", "PGOPTIONS=-c default_transaction_read_only=on"]
        + ["-e", "PGAPPNAME=velte-console", "db", "psql", "-XAtw"]
        + ["-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "postgres"]
        + ["-v", "since=" + mine.get("users", ""), "-f", "-"],
        data=ARRIVALS.encode("utf8"),
        timeout=20,
        error="The project's users could not be counted.",
    )
    count, newest, who = (out.decode("utf8", "replace").strip().split("\t") + ["", ""])[:3]
    if not re.fullmatch(r"\d+", count) or not re.fullmatch(r"[\d: .+-]{19,40}", newest):
        return []
    first, mine["users"] = "users" not in mine, newest
    if first or count == "0":
        return []
    if count == "1":
        return [("New user: " + (who or "an anonymous visitor"), None)]
    return [("{:,} new users were added".format(int(count)), None)]


def endings(path, mine, now):
    """The keys whose end time has come since the last look."""
    keys = [k for k in apikeys.kept(path) if isinstance(k, dict)]
    over = [k for k in keys if apikeys.ended(k, now)]
    first, told = "ended" not in mine, set(mine.get("ended", []))
    mine["ended"] = [k["id"] for k in over]
    if first:
        return []
    return [
        ('The %s API key "%s" ended' % (k.get("kind"), k.get("name")), None)
        for k in over
        if k["id"] not in told
    ]


def watch(store, *, now=None, run=compose):
    """Look once at every ready project, and note what has happened in it
    since the last look."""
    host, snapshot = host_status(store.root)
    if not host["docker"]:
        return 0
    state = remembered(store.root)
    with store.db.connect() as con:
        rows = con.execute(select(projects).order_by(projects.c.id)).mappings().all()
    noted = []
    for p in rows:
        mine = state.setdefault(p["ref"], {})
        if p["state"] != "ready":
            # Paused, failed or being changed at the console: said already.
            mine.pop("waiting", None)
            mine.pop("down", None)
            continue
        path = directory(store.root, p)
        status = report(store.root, p, host, snapshot)
        found = health(mine, status)
        try:
            if status["live"] == "ready":
                found += arrivals(path, p, mine, run)
            found += endings(path, mine, int(now or time.time()))
        except (ProvisionError, apikeys.KeyIssue, OSError, ValueError):
            pass
        noted += [(p["id"], message, kind) for message, kind in found]
    for ref in set(state) - {p["ref"] for p in rows}:
        del state[ref]
    if noted:
        with store.db.begin() as con:
            for project, message, kind in noted:
                store.log(con, project, message, kind)
    remember(store.root, state)
    return len(noted)


def keep_watch(store, every=EVERY):
    while True:
        try:
            watch(store)
        except Exception:  # noqa: BLE001
            # Never in the way of the console: the next look tries again.
            pass
        time.sleep(every)
