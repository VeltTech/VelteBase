import argparse
import getpass
import os
from pathlib import Path
import sys
import threading
import time

from sqlalchemy import select
from filelock import FileLock, Timeout
from sqlalchemy.exc import IntegrityError
from waitress import create_server
from velte.agent import serve as serve_agent
from velte.health import host_status, report, worker_heartbeat
from velte import jobs, notices, pitr, schedule
from velte.runtime import (
    BASE,
    ProvisionError,
    directory,
    prepare_template,
    sdk_probe,
    service_status,
    settings,
    upgrade,
    url,
    work_once,
)
from velte.store import Store, grants, orgs, projects, users
from velte.public import from_environment
from velte.web import app_for


def sdk_check(store, rows):
    entries = []
    for p in rows:
        cfg = settings(directory(store.root, p))
        entries.append(
            dict(
                url=url(p),
                key=cfg["ANON_KEY"],
                admin=cfg["SERVICE_ROLE_KEY"],
                studioUser=cfg["DASHBOARD_USERNAME"],
                studioPass=cfg["DASHBOARD_PASSWORD"],
            )
        )
    return sdk_probe(
        entries,
        timeout=max(180, len(entries) * 170),
        error="The live SDK isolation check failed.",
    )


def all_running(store, project):
    """Whether every one of a project's services is up, as Docker sees it."""
    try:
        listed = service_status(store.root, project)
    except ProvisionError:
        return False
    return bool(listed) and all(s["status"] == "healthy" for s in listed)


def check_ready_pair(store, refs, validator=sdk_check, running=None):
    message = "Two-project SDK isolation verified"
    try:
        with FileLock(str(store.root / "pilot-pair.lock"), timeout=0):
            with store.db.connect() as con:
                rows = (
                    con.execute(select(projects).where(projects.c.ref.in_(refs)))
                    .mappings()
                    .all()
                )
            if (
                len(rows) != 2
                or any(p["state"] != "ready" for p in rows)
                or all(p["step"] == message for p in rows)
            ):
                return
            # The check talks to both projects, so it only means something
            # while both are running. A project whose services were stopped
            # outside Velte must not drag a healthy partner into Failed: its
            # own page already offers to start its services.
            if running is not None and not all(running(store, p) for p in rows):
                return
            try:
                validator(store, rows)
                state, report = "ready", message
            except (ProvisionError, OSError) as exc:
                reason = (
                    " ".join(str(exc).split())[:90]
                    if isinstance(exc, ProvisionError)
                    else ""
                )
                state, report = (
                    "failed",
                    "Two-project SDK isolation check failed."
                    + (" Reason: " + reason if reason else "")
                    + " Inspect both projects and retry.",
                )
            with store.db.begin() as con:
                for p in rows:
                    result = con.execute(
                        projects.update()
                        .where(
                            projects.c.id == p["id"],
                            projects.c.state == "ready",
                            projects.c.step == p["step"],
                        )
                        .values(state=state, step=report[:180])
                    )
                    if result.rowcount:
                        store.log(con, p["id"], report)
    except Timeout:
        return


def upgrade_running(store, upgrader=upgrade, running=all_running):
    """Bring running projects made by an earlier version up to date, once,
    when the worker starts. A project that is paused, failed or has stopped
    services is left alone: it is updated the next time it is started."""
    locks = store.root / "locks"
    locks.mkdir(exist_ok=True)
    with store.db.connect() as con:
        ready = (
            con.execute(
                select(projects)
                .where(projects.c.state == "ready")
                .order_by(projects.c.id)
            )
            .mappings()
            .all()
        )
    for project in ready:
        try:
            with FileLock(str(locks / (project["ref"] + ".lock")), timeout=0):
                with store.db.connect() as con:
                    current = con.scalar(
                        select(projects.c.state).where(projects.c.id == project["id"])
                    )
                if current != "ready" or not running(store, project):
                    continue
                try:
                    if upgrader(store, project):
                        with store.db.begin() as con:
                            store.log(
                                con,
                                project["id"],
                                "Gateway updated. Studio now shows Velte and links back to all projects.",
                                # Upkeep on Velte's side, for the project's
                                # own history and not for the bell.
                                "step",
                            )
                except ProvisionError as exc:
                    store.transition(
                        project["id"], "failed", str(exc), expected="ready"
                    )
        except Timeout:
            continue


def worker(store, refs=()):
    with worker_heartbeat(store.root):
        # Beside the queue, never ahead of it: what happens in the projects
        # on their own is noted for the bell at the top of every page.
        threading.Thread(target=notices.keep_watch, args=(store,), daemon=True).start()
        # Backups, checks and restores have a queue of their own, so a long
        # one never holds up starting or pausing a project. The schedule is
        # looked at between them.
        name = jobs.worker_name()
        threading.Thread(
            target=jobs.keep_running,
            args=(store, name),
            kwargs={"beside": lambda s: (schedule.tick(s, worker=name), pitr.tick(s))},
            daemon=True,
        ).start()
        upgraded, next_check = False, 0
        while True:
            try:
                if jobs.recovery_mode(store.root):
                    # A recovered catalog is not acted on until someone has
                    # reconciled it with what is really on this computer.
                    time.sleep(2)
                    continue
                if work_once(store, wait_for_engine=True):
                    continue
                # Slow maintenance must not precede the user's queue on launch.
                if time.monotonic() >= next_check and (not upgraded or refs):
                    next_check = time.monotonic() + 20
                    host, _ = host_status(store.root)
                    if host["docker"]:
                        if not upgraded:
                            upgrade_running(store)
                            upgraded = True
                        if refs:
                            check_ready_pair(store, refs, running=all_running)
                time.sleep(1)
            except Exception as exc:
                # Avoid logging raw connection parameters, SQL or file contents.
                print(
                    f"Worker error ({type(exc).__name__}). Retrying in five seconds.",
                    file=sys.stderr,
                )
                time.sleep(5)


def doctor(store):
    host, snapshot = host_status(store.root, force=True)
    print("Docker:", "connected" if host["docker"] else host["reason"])
    print(
        "Worker:",
        "online"
        if host["worker"]
        else "not detected. Start the console or run python manage.py worker.",
    )
    print(
        "Template:", "installed" if host["template"] else "will download on first setup"
    )
    with store.db.connect() as con:
        rows = con.execute(select(projects).order_by(projects.c.id)).mappings().all()
    ok = host["docker"] and host["worker"]
    for project in rows:
        status = report(store.root, project, host, snapshot)
        counts = (
            f"{status['healthy']}/{status['total']} services healthy"
            if status["total"]
            else "no service reading"
        )
        print(
            f"{project['name']} | saved {project['state']} | now {status['live']} | {counts}"
        )
        if not status["configured"]:
            print("  ", status["reason"])
        if not status["configured"] or status["live"] in (
            "unknown",
            "degraded",
            "stopped",
            "failed",
        ):
            ok = False
    return ok


def console_server(app, port, public=None):
    """The console's web server, on this computer only.

    Behind a web server on a public address, waitress would otherwise drop the
    X-Forwarded headers the proxy adds, before Velte's own ProxyFix could read
    them: every https visit would look like http and be sent to https again,
    without end. Velte trusts exactly the configured number of proxies itself,
    and only programs on this computer can reach 127.0.0.1.
    """
    return create_server(
        app,
        host="127.0.0.1",
        port=port,
        threads=8,
        clear_untrusted_proxy_headers=not public,
    )


def pilot_projects(store, create=False):
    with store.db.connect() as con:
        owner = (
            con.execute(
                select(users)
                .join(orgs, orgs.c.id == users.c.org)
                .where(orgs.c.name == "Velte", users.c.role == "owner")
                .order_by(users.c.id)
                .limit(1)
            )
            .mappings()
            .first()
        )
    if not owner:
        raise ValueError("The pilot needs an owner in the Velte organization.")
    refs = []
    for key, name in (
        ("velte-pilot-gallery", "Gallery Demo"),
        ("velte-pilot-fleet", "Fleet Demo"),
    ):
        if create:
            refs.append(store.create(owner, name, key)["ref"])
        else:
            with store.db.connect() as con:
                row = (
                    con.execute(
                        select(projects).where(
                            projects.c.org == owner["org"],
                            projects.c.request_key == key,
                        )
                    )
                    .mappings()
                    .first()
                )
            if not row or row["state"] != "ready":
                raise ValueError(
                    f"{name} must finish provisioning before the two-project check."
                )
            refs.append(row["ref"])
    return refs


def main():
    if sys.argv[1:2] == ["recovery"]:
        # The recovery command reads its own arguments and opens the catalog
        # itself: it has to work on a computer whose catalog is gone.
        from velte import recovery

        root = Path(os.environ.get("VELTE_STATE", BASE / ".velte")).resolve()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        return recovery.main(root, sys.argv[2:], os.environ.get("VELTE_CATALOG_URL"))
    parser = argparse.ArgumentParser(description="Velte private Postgres platform")
    subs = parser.add_subparsers(dest="action", required=True)
    for name in (
        "prepare",
        "serve",
        "worker",
        "add-user",
        "grant",
        "check",
        "doctor",
        "second-step-off",
        "import-database",
        "import-storage",
        "mcp",
        "connection",
        "recovery",
    ):
        sub = subs.add_parser(name)
        if name in ("import-database", "import-storage"):
            sub.add_argument("ref", help="Reference of the new local Velte project")
            sub.add_argument("--source", required=True, help="Hosted project reference")
            if name == "import-database":
                sub.add_argument("--host", required=True, help="Hosted session or direct database hostname")
                sub.add_argument("--ca", help="Path to the source database CA certificate")
                sub.add_argument("--preview", action="store_true", help="Run read-only checks and exit")
            else:
                sub.add_argument("--region", required=True, help="Region in the source project's S3 settings")
        if name == "prepare":
            sub.add_argument(
                "--checkout",
                help="Existing clone containing the pinned Supabase commit",
            )
        if name == "serve":
            sub.add_argument("--port", type=int, default=7340)
            sub.add_argument("--no-worker", action="store_true")
            sub.add_argument("--open-browser", action="store_true")
            sub.add_argument(
                "--second-step",
                choices=["required", "optional"],
                default="required",
                help="Whether every member must sign in with an authenticator "
                "app as well as a password. Required unless you say otherwise.",
            )
            sub.add_argument(
                "--pilot",
                action="store_true",
                help="Queue the two demonstration projects",
            )
        if name == "worker":
            sub.add_argument("--once", action="store_true")
        if name == "mcp":
            # Started by an AI agent such as AgentX, which talks to it over
            # this program's own input and output.
            sub.add_argument("ref", help="The project's reference")
            sub.add_argument(
                "--read-only",
                action="store_true",
                help="Leave out the tool that changes the database",
            )
        if name == "connection":
            # For a terminal or an AI session working in an application's
            # folder: what the Connect screen shows, without the secrets.
            sub.add_argument("project", nargs="?", help="Name or reference. Leave out to list the projects")
            sub.add_argument("--env", help="The application's settings file to write into, such as .env")
            sub.add_argument(
                "--set",
                action="append",
                metavar="NAME=kind",
                help="A line to write, for example DATABASE_URL=database-url. Repeat for more",
            )
            sub.add_argument(
                "--container",
                action="store_true",
                help="The application runs in a container on this computer",
            )
        if name == "add-user":
            sub.add_argument("email")
            sub.add_argument("--org", default="Velte")
            sub.add_argument(
                "--role", choices=["owner", "developer", "viewer"], default="developer"
            )
        if name == "grant":
            sub.add_argument("ref")
            sub.add_argument("email")
        if name == "second-step-off":
            # For a member who has lost both the phone and the recovery codes.
            sub.add_argument("email")
        if name == "check":
            sub.add_argument(
                "refs", nargs="*", help="Defaults to the two pilot projects"
            )
    args = parser.parse_args()
    root = Path(os.environ.get("VELTE_STATE", BASE / ".velte")).resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.action == "prepare":
        print("Supabase template prepared in", prepare_template(root, args.checkout))
        return
    store = Store(root, os.environ.get("VELTE_CATALOG_URL"))
    if args.action in ("import-database", "import-storage"):
        from velte.migration import run_import
        return run_import(store, args)
    if args.action == "doctor":
        sys.exit(0 if doctor(store) else 1)
    if args.action == "add-user":
        store.add_user(
            args.email,
            getpass.getpass("New password (12+ characters): "),
            args.org,
            args.role,
        )
        print("Member created.")
    elif args.action == "second-step-off":
        with store.db.begin() as con:
            changed = con.execute(
                users.update()
                .where(users.c.email == args.email.strip().lower())
                .values(
                    second=None,
                    second_on=0,
                    second_step=0,
                    recovery=None,
                    second_misses=0,
                    second_wait=0,
                )
            )
        if not changed.rowcount:
            raise ValueError("No member has that email address.")
        print("The authenticator step is cleared for this member. They sign in with")
        print("the password and, where the step is required, set it up again at once.")
    elif args.action == "grant":
        with store.db.begin() as con:
            p = (
                con.execute(select(projects).where(projects.c.ref == args.ref))
                .mappings()
                .one_or_none()
            )
            u = (
                con.execute(
                    select(users).where(users.c.email == args.email.strip().lower())
                )
                .mappings()
                .one_or_none()
            )
            if not p or not u or u["org"] != p["org"]:
                raise ValueError(
                    "Member and project must belong to the same organization."
                )
            con.execute(
                store.insert_once(
                    grants, dict(project=p["id"], member=u["id"]), ["project", "member"]
                )
            )
        print("Project access granted.")
    elif args.action == "connection":
        from velte import connecting

        connecting.run(store, args.project, args.env, args.set, args.container)
    elif args.action == "mcp":
        with store.db.connect() as con:
            p = (
                con.execute(select(projects).where(projects.c.ref == args.ref))
                .mappings()
                .one_or_none()
            )
        if not p:
            raise ValueError("No project has that reference.")
        serve_agent(store, p, read_only=args.read_only)
    elif args.action == "worker":
        if args.once:
            work_once(store)
        else:
            worker(store)
    elif args.action == "check":
        rows = []
        requested = args.refs or pilot_projects(store)
        with store.db.connect() as con:
            for ref in requested:
                project = (
                    con.execute(select(projects).where(projects.c.ref == ref))
                    .mappings()
                    .one_or_none()
                )
                if not project:
                    raise ValueError("Unknown project reference.")
                if project["state"] != "ready":
                    raise ValueError(
                        "Every selected project must finish provisioning first."
                    )
                rows.append(project)
        result = sdk_check(store, rows)
        print(result.decode().strip())
    else:
        with store.db.connect() as con:
            first = con.scalar(select(users.c.id).limit(1)) is None
        if first:
            if not sys.stdin.isatty():
                raise ValueError(
                    "Create a local owner interactively with python manage.py add-user EMAIL --role owner."
                )
            print("Create the first Velte workspace owner.")
            store.add_user(
                input("Email: "),
                getpass.getpass("Password (12+ characters): "),
                "Velte",
                "owner",
            )
        public = from_environment()
        try:
            server = console_server(
                app_for(
                    store,
                    second_required=args.second_step == "required",
                    public_address=public,
                ),
                args.port,
                public,
            )
        except OSError as exc:
            raise ValueError(
                f"Cannot open port {args.port}. Check whether Velte is already running."
            ) from exc
        refs = pilot_projects(store, create=True) if args.pilot else ()
        if not args.no_worker:
            threading.Thread(target=worker, args=(store, refs), daemon=True).start()
        print(f"Velte console: http://127.0.0.1:{args.port}", flush=True)
        if public:
            print(
                f"Public address: {public.origin} (through {public.hops} proxy"
                + ("" if public.hops == 1 else "s")
                + ")",
                flush=True,
            )
        if args.open_browser:
            import webbrowser

            webbrowser.open(f"http://127.0.0.1:{args.port}")
        server.run()


if __name__ == "__main__":
    try:
        main()
    except IntegrityError:
        sys.exit("A member with that email already exists.")
    except (ValueError, ProvisionError) as exc:
        sys.exit(str(exc))
