import hashlib
import hmac
import json
import os
import re
import secrets
from collections import deque
from threading import Lock
from urllib.parse import urlsplit
import time

from filelock import FileLock, Timeout
from flask import (
    Response,
    Flask,
    abort,
    g,
    has_request_context,
    jsonify,
    redirect,
    request,
    send_from_directory,
    session,
)
from flask.sessions import SecureCookieSessionInterface
import psycopg
from sqlalchemy import select
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash
from . import second
from .agent import Project as Agent, Refused
from .store import console_sessions, events, import_checks, orgs, projects, users
from .health import host_resources, host_status, report
from .importing import Busy, Imports
from . import pooling
from . import apikeys, authdata, branches, notices, recoveryweb, schedule, signin
from . import agentweb, members
from . import relink
from . import studiogate
from .public import project_template
from .migration import ImportIssue

# Where AgentX installs Velte's skill from: the folder agentx/velte-project in
# Velte's own repository on GitHub. VELTE_SKILL_SOURCE names another GitHub
# link (a fork, a branch) or a folder, for a copy of Velte kept elsewhere.
SKILL_SOURCE = "https://github.com/VeltTech/VelteBase/tree/main/agentx/velte-project"


def skill_source():
    return (os.environ.get("VELTE_SKILL_SOURCE") or "").strip() or SKILL_SOURCE
from .metrics import WINDOWS, readings
from .runtime import (
    BASE,
    REGION,
    ProvisionError,
    STUDIO_ENTRY,
    public_url,
    directory,
    opens_in_place,
    ports,
    pending_jobs,
    project_settings,
    url,
)

# The console is a Next.js static export. Build it with `npm run build` in ui/.
SITE = BASE / "ui" / "out"
NOT_BUILT = (
    "The console interface has not been built yet. In the ui folder, run "
    "`npm ci` and then `npm run build`, or start Velte with Start-Velte.cmd."
)


def script_hashes():
    """Hashes of the inline bootstrap scripts Next.js writes into each page.

    Listing them keeps the policy strict: no other inline script can run.
    """
    try:
        listed = json.loads((SITE / "csp.json").read_text(encoding="utf8"))
    except (OSError, ValueError):
        return ""
    return "".join(
        " '" + item + "'"
        for item in listed
        if isinstance(item, str) and re.fullmatch(r"sha256-[A-Za-z0-9+/=]{44}", item)
    )


_hashes = {"stamp": None, "value": ""}


def current_hashes():
    """The hashes for the interface as it is on disk right now, so a rebuilt
    interface is allowed to run without restarting the console."""
    try:
        stamp = (SITE / "csp.json").stat().st_mtime_ns
    except OSError:
        return ""
    if _hashes["stamp"] != stamp:
        _hashes.update(stamp=stamp, value=script_hashes())
    return _hashes["value"]


# What a member may still do before setting up the authenticator app, where
# the workspace requires it: see who they are, set it up, or sign out.
BEFORE_SETUP = {
    "/api/session",
    "/api/logout",
    "/api/second/start",
    "/api/second/confirm",
}


def client_packages():
    """The newest build of each client package in clients/dist, by language."""
    found = {}
    for language, pattern in (
        ("js", r"velte-client-(\d+)\.(\d+)\.(\d+)\.tgz"),
        ("python", r"velte_client-(\d+)\.(\d+)\.(\d+)-py3-none-any\.whl"),
    ):
        builds = []
        try:
            for path in (BASE / "clients" / "dist").iterdir():
                version = re.fullmatch(pattern, path.name)
                if version and path.is_file():
                    builds.append((tuple(map(int, version.groups())), path.name))
        except OSError:
            pass
        if builds:
            found[language] = max(builds)[1]
    return found


# Failed password or code checks allowed in any 60 seconds. On 127.0.0.1 every
# request has the same source, so these match the limits Velte always had
# (12 per member, 100 in all). Behind a proxy, one address can no longer use
# up the budget that every other member and address shares.
PER_MEMBER_AND_SOURCE = 12
PER_SOURCE = 100
PER_MEMBER = 60
OVERALL = 1000
# Wrong second-step codes in a row before a member's codes are not checked
# for a while: 15 minutes, doubling with every further 10, at most a day.
SECOND_MISSES = 10
SECOND_WAIT = 15 * 60
SIGN_IN_HOURS = 8


class ConsoleSessions(SecureCookieSessionInterface):
    """Over HTTPS the cookie is Secure and named __Host-, so the browser
    sends it only to this exact origin over HTTPS: never to a project
    gateway, another port or a plain-HTTP address on the same host."""

    def get_cookie_name(self, app):
        if has_request_context() and request.is_secure:
            return "__Host-" + app.config["SESSION_COOKIE_NAME"]
        return app.config["SESSION_COOKIE_NAME"]

    def get_cookie_secure(self, app):
        return bool(has_request_context() and request.is_secure) or app.config[
            "SESSION_COOKIE_SECURE"
        ]


def sign_in_id(token):
    return hashlib.sha256(token.encode()).hexdigest()


def app_for(store, *, second_required=False, public_address=None):
    """The console. With second_required, a member whose authenticator step
    is off can sign in with the password but reaches nothing until it is on.
    public_address (velte.public.Public) is the domain a proxy serves it on;
    None keeps it a 127.0.0.1-only console."""
    app = Flask(__name__, static_folder=None)
    app.session_interface = ConsoleSessions()
    key = store.root / "session.key"
    with FileLock(str(store.root / "session-key.lock")):
        if not key.exists():
            fd = os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "wb") as out:
                out.write(secrets.token_bytes(48))
    app.config.update(
        SECRET_KEY=key.read_bytes(),
        SESSION_COOKIE_NAME="velte_console",
        SESSION_REFRESH_EACH_REQUEST=False,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        MAX_CONTENT_LENGTH=8192,
        TRUSTED_HOSTS=["127.0.0.1", "localhost"]
        + ([public_address.hostname] if public_address else []),
        PERMANENT_SESSION_LIFETIME=3600 * SIGN_IN_HOURS,
    )
    if public_address:
        # Trust the forwarded address, scheme and host from exactly the
        # configured number of proxies, so Origin checks, the Secure cookie
        # and the per-source limits see what the browser really used.
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=public_address.hops,
            x_proto=public_address.hops,
            x_host=public_address.hops,
        )
    failures, throttle = deque(), Lock()
    dummy = generate_password_hash(secrets.token_urlsafe(32))

    def version(member):
        # Changing the password, or turning the second step on or off, signs
        # every other browser out.
        proof = member["password"]
        if member["second_on"]:
            proof += "|" + (member["second"] or "")
        return hmac.digest(app.secret_key, proof.encode(), "sha256").hex()

    # Studio at each project's public address, behind this console's sign-in
    # (velte/studiogate.py). Only when the console itself is on a domain.
    template = project_template() if public_address else None
    gate = studiogate.Gate(store.root) if template else None

    # Where the projects run, as the screens say it.
    region = "This server" if public_address else REGION

    def studio_address(ref):
        # Beside the project's own address, never on it: that one serves
        # uploaded files and Edge Functions (deploy/project_sites.py).
        return template.replace("{ref}", ref + "-studio")

    def in_app_studio(ref):
        # The installed console can host a project tool on a child domain.
        # Keep the Studio session on that domain, with its existing SameSite rules.
        return bool(
            gate
            and request.host.split(":")[0] == public_address.hostname
            and re.fullmatch(r"[a-z0-9]{20}", ref)
            and urlsplit(studio_address(ref)).hostname.endswith("." + public_address.hostname)
        )

    def body():
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}

    def second_waiting(member):
        """Seconds before this member's codes are checked again, or 0."""
        with store.db.connect() as con:
            until = con.scalar(
                select(users.c.second_wait).where(users.c.id == member["id"])
            )
        return max(0, int(until or 0) - int(time.time()))

    def second_missed(member):
        with store.db.begin() as con:
            con.execute(
                users.update()
                .where(users.c.id == member["id"])
                .values(second_misses=users.c.second_misses + 1)
            )
            misses = con.scalar(
                select(users.c.second_misses).where(users.c.id == member["id"])
            )
            if misses and misses % SECOND_MISSES == 0:
                wait = min(SECOND_WAIT * 2 ** (misses // SECOND_MISSES - 1), 86400)
                con.execute(
                    users.update()
                    .where(users.c.id == member["id"])
                    .values(second_wait=int(time.time()) + wait)
                )

    def second_ok(member, code):
        """Accept a code from the authenticator app, or a recovery code. Each
        works once: the catalog records it before the answer is given. Wrong
        codes are counted in the catalog; after SECOND_MISSES in a row no code
        is checked for a while (second_waiting), even across restarts."""
        if not isinstance(code, str) or not member["second"]:
            return False
        if second_waiting(member):
            return False
        step = second.matching_step(member["second"], code, member["second_step"])
        if step is not None:
            with store.db.begin() as con:
                used = con.execute(
                    users.update()
                    .where(users.c.id == member["id"], users.c.second_step < step)
                    .values(second_step=step, second_misses=0, second_wait=0)
                )
            if not used.rowcount:
                second_missed(member)
            return bool(used.rowcount)
        left = second.spend_recovery(member["recovery"], code)
        if left is None:
            second_missed(member)
            return False
        with store.db.begin() as con:
            used = con.execute(
                users.update()
                .where(
                    users.c.id == member["id"],
                    users.c.recovery == member["recovery"],
                )
                .values(recovery=left, second_misses=0, second_wait=0)
            )
        return bool(used.rowcount)

    def waiting_answer(seconds):
        minutes = max(1, -(-seconds // 60))
        return (
            jsonify(
                error="Too many wrong codes for this account. Try again in "
                + ("1 minute." if minutes == 1 else "%d minutes." % minutes),
                second=True,
            ),
            429,
        )

    def sign_in(member):
        token = secrets.token_urlsafe(32)
        now = time.time()
        with store.db.begin() as con:
            # Tidy this member's ended and expired sign-ins.
            con.execute(
                console_sessions.delete().where(
                    console_sessions.c.member == member["id"],
                    (console_sessions.c.ended.is_not(None))
                    | (console_sessions.c.started < now - 3600 * SIGN_IN_HOURS),
                )
            )
            con.execute(
                console_sessions.insert().values(
                    id=sign_in_id(token), member=member["id"], started=now
                )
            )
        session.clear()
        session.update(
            uid=member["id"],
            sid=token,
            csrf=secrets.token_urlsafe(28),
            version=version(member),
        )
        session.permanent = True

    def sign_out():
        """End this browser's sign-in on the server, not only in the cookie,
        so a copy of the cookie stops working too."""
        token = session.get("sid")
        if isinstance(token, str):
            with store.db.begin() as con:
                con.execute(
                    console_sessions.update()
                    .where(
                        console_sessions.c.id == sign_in_id(token),
                        console_sessions.c.ended.is_(None),
                    )
                    .values(ended=time.time())
                )
        session.clear()

    def signed_in(member):
        token = session.get("sid")
        if not member or not isinstance(token, str):
            return False
        with store.db.connect() as con:
            row = con.execute(
                select(console_sessions.c.started, console_sessions.c.ended).where(
                    console_sessions.c.id == sign_in_id(token),
                    console_sessions.c.member == member["id"],
                )
            ).first()
        return bool(
            row
            and row.ended is None
            and row.started > time.time() - 3600 * SIGN_IN_HOURS
        )

    def count_attempt(identity):
        source = request.remote_addr or "-"
        with throttle:
            now = time.monotonic()
            while failures and failures[0][0] < now - 60:
                failures.popleft()
            same_source = [f for f in failures if f[2] == source]
            if (
                len(failures) >= OVERALL
                or len(same_source) >= PER_SOURCE
                or sum(f[1] == identity for f in same_source) >= PER_MEMBER_AND_SOURCE
                or sum(f[1] == identity for f in failures) >= PER_MEMBER
            ):
                abort(429, "Too many attempts. Try again in one minute.")
            attempt = (now, identity, source, object())
            failures.append(attempt)
            return attempt

    def success(attempt):
        with throttle:
            if attempt in failures:
                failures.remove(attempt)

    @app.before_request
    def guard():
        # Read the host on every request, so a name outside TRUSTED_HOSTS is
        # refused (400) even where nothing else looks at it.
        host = request.host
        if (
            public_address
            and not request.is_secure
            and host.split(":")[0] == public_address.hostname
        ):
            # The domain is served over HTTPS only.
            if request.method in ("GET", "HEAD"):
                return redirect(public_address.origin + request.full_path.rstrip("?"), 308)
            abort(403, "Use the console's https address.")
        # Agents call the tools and get their tokens directly, not from the
        # console's pages; those routes make their own checks.
        machine = request.path.startswith("/mcp/") or request.path in (
            "/oauth/token",
            "/oauth/register",
        )
        if request.path.startswith("/mcp/"):
            request.max_content_length = agentweb.BODY_LIMIT
        if request.method not in ("GET", "HEAD", "OPTIONS") and not machine:
            origin = request.headers.get("Origin")
            if not request.is_json or (
                origin and origin != request.host_url.rstrip("/")
            ):
                abort(403, "This request did not come from the Velte console.")
        if (
            request.path.startswith("/api/") or request.path.rstrip("/") == "/demo"
        ) and request.path != "/api/login":
            with store.db.connect() as con:
                g.member = (
                    con.execute(select(users).where(users.c.id == session.get("uid")))
                    .mappings()
                    .first()
                )
            if (
                not g.member
                or not secrets.compare_digest(
                    session.get("version", ""), version(g.member)
                )
                or not signed_in(g.member)
            ):
                abort(401)
            token = request.headers.get("X-CSRF-Token")
            if request.method not in ("GET", "HEAD", "OPTIONS") or token is not None:
                if not token or not secrets.compare_digest(
                    token.encode(), session["csrf"].encode()
                ):
                    abort(
                        403, "Your sign-in changed. Reload this page before continuing."
                    )
            if (
                second_required
                and not g.member["second_on"]
                and request.path not in BEFORE_SETUP
            ):
                if not request.path.startswith("/api/"):
                    return redirect("/")
                return (
                    jsonify(
                        error="Set up the authenticator app to continue.",
                        setup=True,
                    ),
                    403,
                )

    @app.after_request
    def headers(response):
        if request.path.startswith("/_next/static/") and response.status_code == 200:
            # File names carry a content hash, so they can be cached for good.
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        if public_address and request.is_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        response.headers["Referrer-Policy"] = "no-referrer"
        ancestor = getattr(g, "studio_parent", "'none'")
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'" + current_hashes() + "; "
            "style-src 'self'; img-src 'self' data:; object-src 'none'; "
            f"frame-ancestors {ancestor}; base-uri 'none'; form-action 'self'"
        )
        if getattr(g, "studio_frame", None):
            response.headers["Content-Security-Policy"] += "; frame-src " + g.studio_frame
        if getattr(g, "project_url", None):
            response.headers["Content-Security-Policy"] += (
                "; connect-src 'self' "
                + g.project_url
                + " "
                + g.project_url.replace("http:", "ws:")
            )
        return response

    def page(name, status=200):
        if not (SITE / name).is_file():
            return NOT_BUILT, 503, {"Content-Type": "text/plain; charset=utf-8"}
        response = send_from_directory(SITE, name)
        response.status_code = status
        return response

    @app.errorhandler(ProvisionError)
    def unavailable(exc):
        return jsonify(error=str(exc)), 503

    @app.errorhandler(400)
    @app.errorhandler(401)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(405)
    @app.errorhandler(409)
    @app.errorhandler(413)
    @app.errorhandler(415)
    @app.errorhandler(503)
    @app.errorhandler(429)
    def error(exc):
        if (
            exc.code == 404
            and request.method == "GET"
            and not request.path.startswith(("/api/", "/_next/"))
            and "text/html" in request.headers.get("Accept", "")
        ):
            return page("404.html", 404)
        return jsonify(error=exc.description), exc.code

    @app.get("/")
    def home():
        return page("index.html")

    @app.get("/sdk/supabase.js")
    def sdk():
        return send_from_directory(
            BASE / "node_modules/@supabase/supabase-js/dist/umd", "supabase.js"
        )

    @app.get("/sdk/<name>")
    def client_package(name):
        """Velte's own client packages, for npm and pip to install. They hold
        no secret, and npm and pip cannot sign in, so anyone who can reach
        the console can fetch them."""
        if name not in client_packages().values():
            abort(404)
        return send_from_directory(BASE / "clients" / "dist", name, as_attachment=True)

    @app.get("/studio")
    def studio_window():
        ref = request.args.get("ref", "")
        if not in_app_studio(ref):
            abort(404)
        # This shell has no credentials. The authenticated Studio POST below
        # checks the member, project and live services before issuing a ticket.
        g.studio_frame = studio_address(ref)
        return page("studio.html")

    @app.get("/demo")
    def demo():
        ref = request.args.get("ref", "")
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
        if not p:
            abort(404)
        if p["state"] != "ready" or g.member["role"] == "viewer":
            abort(403)
        # Only this page may talk to the project's own gateway.
        g.project_url = public_url(p)
        return page("demo.html")

    @app.get("/demo/<ref>")
    def old_demo(ref):
        # Links from the earlier console; anything else is a page data file.
        if not re.fullmatch(r"[0-9a-f]{1,24}", ref):
            return site("demo/" + ref)
        return redirect("/demo?ref=" + ref)

    @app.get("/<path:path>")
    def site(path):
        # Serve the exported console: real files first, then clean page URLs.
        candidates = [path, path + ".html", path.rstrip("/") + "/index.html"]
        # Next.js asks for page data as "__next.a.b.txt" but exports it as
        # "__next.a/b.txt", so translate the dots back into folders.
        folder, _, name = path.rpartition("/")
        if name.startswith("__next.") and name.endswith(".txt"):
            nested = "__next." + name[7:-4].replace(".", "/") + ".txt"
            candidates.append(folder + "/" + nested if folder else nested)
        for candidate in candidates:
            if (SITE / candidate).is_file() and candidate != "csp.json":
                return send_from_directory(SITE, candidate)
        abort(404)

    @app.post("/api/login")
    def login():
        payload = request.get_json()
        if not isinstance(payload, dict):
            abort(400)
        email, password = payload.get("email"), payload.get("password")
        if not isinstance(email, str) or not isinstance(password, str):
            abort(400)
        email = email.strip().lower()
        attempt = count_attempt(email)
        with store.db.connect() as con:
            who = (
                con.execute(select(users).where(users.c.email == email.strip().lower()))
                .mappings()
                .first()
            )
        valid = check_password_hash(who["password"] if who else dummy, password)
        if not who or not valid:
            abort(401, "The email or password is incorrect.")
        if who["second_on"]:
            code = payload.get("code")
            if code is None or code == "":
                # The password was right, so this is not a failed attempt.
                success(attempt)
                return (
                    jsonify(
                        error="Enter the code from your authenticator app.",
                        second=True,
                    ),
                    401,
                )
            waiting = second_waiting(who)
            if waiting:
                return waiting_answer(waiting)
            if not second_ok(who, code):
                waiting = second_waiting(who)
                if waiting:
                    return waiting_answer(waiting)
                return (
                    jsonify(
                        error="That code is not right. Codes change every 30 "
                        "seconds and each works once, so use the newest one.",
                        second=True,
                    ),
                    401,
                )
        success(attempt)
        sign_in(who)
        return jsonify(ok=True)

    @app.post("/api/second/start")
    def second_start():
        """Make a new authenticator secret. The step stays off until a first
        code proves the app holds it."""
        if g.member["second_on"]:
            abort(409, "The second sign-in step is already on for this account.")
        attempt = count_attempt(g.member["email"])
        given = body().get("password")
        if not isinstance(given, str) or not check_password_hash(
            g.member["password"], given
        ):
            abort(403, "The password is incorrect.")
        success(attempt)
        secret = second.new_secret()
        with store.db.begin() as con:
            con.execute(
                users.update()
                .where(users.c.id == g.member["id"], users.c.second_on == 0)
                .values(second=secret, second_step=0, recovery=None)
            )
        return jsonify(
            secret=secret,
            picture=second.picture(second.address(secret, g.member["email"])),
        )

    @app.post("/api/second/confirm")
    def second_confirm():
        if g.member["second_on"] or not g.member["second"]:
            abort(409, "Start setting up the second sign-in step again.")
        attempt = count_attempt(g.member["email"])
        code = body().get("code")
        step = (
            second.matching_step(g.member["second"], code)
            if isinstance(code, str)
            else None
        )
        if step is None:
            abort(
                400,
                "That code is not right. Enter the six digits the app shows now.",
            )
        success(attempt)
        codes, stored = second.new_recovery()
        with store.db.begin() as con:
            turned_on = con.execute(
                users.update()
                .where(
                    users.c.id == g.member["id"],
                    users.c.second == g.member["second"],
                    users.c.second_on == 0,
                )
                .values(second_on=1, second_step=step, recovery=stored)
            )
        if not turned_on.rowcount:
            abort(409, "Start setting up the second sign-in step again.")
        session["version"] = version({**g.member, "second_on": 1})
        return jsonify(recovery=codes)

    @app.post("/api/second/remove")
    def second_remove():
        if not g.member["second_on"]:
            abort(409, "The second sign-in step is not on for this account.")
        attempt = count_attempt(g.member["email"])
        data = body()
        if not isinstance(data.get("password"), str) or not check_password_hash(
            g.member["password"], data["password"]
        ):
            abort(403, "The password is incorrect.")
        waiting = second_waiting(g.member)
        if waiting:
            return waiting_answer(waiting)
        if not second_ok(g.member, data.get("code")):
            abort(403, "That code is not right. Use the newest code from the app.")
        success(attempt)
        with store.db.begin() as con:
            con.execute(
                users.update()
                .where(users.c.id == g.member["id"])
                .values(second=None, second_on=0, second_step=0, recovery=None)
            )
        session["version"] = version({**g.member, "second_on": 0})
        return jsonify(ok=True)

    @app.post("/api/password")
    def password():
        data = request.get_json()
        if not isinstance(data, dict) or not isinstance(data.get("current"), str):
            abort(400, "Enter your current password.")
        new = data.get("new")
        if (
            not isinstance(new, str)
            or not 12 <= len(new) <= 1024
            or new == data["current"]
        ):
            abort(400, "Choose a different password with 12 to 1024 characters.")
        attempt = count_attempt(g.member["email"])
        if not check_password_hash(g.member["password"], data["current"]):
            abort(403, "The current password is incorrect.")
        success(attempt)
        encoded = generate_password_hash(new)
        with store.db.begin() as con:
            changed = con.execute(
                users.update()
                .where(
                    users.c.id == g.member["id"],
                    users.c.password == g.member["password"],
                )
                .values(password=encoded)
            )
            if not changed.rowcount:
                abort(409, "The password has already changed. Sign in again.")
            # Every sign-in of this member ends with the old password.
            con.execute(
                console_sessions.update()
                .where(
                    console_sessions.c.member == g.member["id"],
                    console_sessions.c.ended.is_(None),
                )
                .values(ended=time.time())
            )
        session.clear()
        return jsonify(ok=True)

    @app.post("/api/logout")
    def logout():
        sign_out()
        return jsonify(ok=True)

    @app.get("/api/session")
    def identity():
        with store.db.connect() as con:
            org = con.scalar(select(orgs.c.name).where(orgs.c.id == g.member["org"]))
        return jsonify(
            email=g.member["email"],
            role=g.member["role"],
            organization=org,
            csrf=session["csrf"],
            region=region,
            second=bool(g.member["second_on"]),
            secondRequired=second_required,
            recoveryCodes=second.recovery_left(g.member["recovery"])
            if g.member["second_on"]
            else 0,
        )

    # ---- Members, managed by the workspace's owners -----------------------

    @app.errorhandler(members.MemberIssue)
    def member_issue(exc):
        return jsonify(error=str(exc)), exc.status

    def owner_only():
        if g.member["role"] != "owner":
            abort(403, "Only owners can manage the members of this workspace.")

    def owner_confirmed():
        """Changes to who can sign in, and as what, take the owner's own
        password, so an unattended browser cannot make them."""
        owner_only()
        data = body()
        attempt = count_attempt(g.member["email"])
        given = data.get("password")
        if not isinstance(given, str) or not check_password_hash(
            g.member["password"], given
        ):
            abort(403, "Your password is incorrect.")
        success(attempt)
        return data

    @app.get("/api/members")
    def member_list():
        owner_only()
        return jsonify(members.listing(store, g.member))

    @app.post("/api/members")
    def member_add():
        data = owner_confirmed()
        members.add(
            store, g.member, data.get("email"), data.get("role"), data.get("newPassword")
        )
        return jsonify(members.listing(store, g.member)), 201

    @app.post("/api/members/<int:member_id>/role")
    def member_role(member_id):
        data = owner_confirmed()
        members.set_role(store, g.member, member_id, data.get("role"))
        return jsonify(members.listing(store, g.member))

    @app.post("/api/members/<int:member_id>/password")
    def member_password(member_id):
        data = owner_confirmed()
        members.reset_password(store, g.member, member_id, data.get("newPassword"))
        return jsonify(members.listing(store, g.member))

    @app.post("/api/members/<int:member_id>/second-off")
    def member_second_off(member_id):
        owner_confirmed()
        members.second_off(store, g.member, member_id)
        return jsonify(members.listing(store, g.member))

    @app.post("/api/members/<int:member_id>/access")
    def member_access(member_id):
        owner_only()
        data = body()
        members.set_access(
            store, g.member, member_id, data.get("ref"), data.get("allowed")
        )
        return jsonify(members.listing(store, g.member))

    @app.post("/api/members/<int:member_id>/remove")
    def member_remove(member_id):
        owner_confirmed()
        members.remove(store, g.member, member_id)
        return jsonify(members.listing(store, g.member))

    def public(p):
        return dict(
            ref=p["ref"],
            name=p["name"],
            state=p["state"],
            step=p["step"],
            created=p["created"],
            region=region,
            parent=p["parent_ref"],
            branch=p["branch"],
        )

    def queue_positions(con):
        rows = con.execute(pending_jobs(store.visible(g.member)))
        return {row.ref: i for i, row in enumerate(rows, 1)}

    def observed(p, host, snapshot, positions, *, detail=False):
        item = public(p)
        status = report(store.root, p, host, snapshot)
        item.update(
            live=status["live"],
            healthy=status["healthy"],
            total=status["total"],
            reason=status["reason"],
            position=positions.get(p["ref"]),
        )
        if detail:
            item.update(services=status, host=host)
        else:
            item["checks"] = status["services"]
        return item

    def signing_key(cfg):
        """What may be said about the key pair that signs sessions: its name
        and kind. Never the key itself."""
        try:
            listed = json.loads(cfg.get("JWT_JWKS") or "{}").get("keys", [])
        except (ValueError, AttributeError):
            return None
        for item in listed if isinstance(listed, list) else []:
            if isinstance(item, dict) and item.get("kty") == "EC":
                return {
                    "id": item.get("kid"),
                    "algorithm": item.get("alg") or "ES256",
                    "curve": item.get("crv"),
                }
        return None

    @app.get("/api/overview")
    def overview():
        with store.db.connect() as con:
            rows = (
                con.execute(
                    select(projects)
                    .where(store.visible(g.member))
                    .order_by(projects.c.id)
                )
                .mappings()
                .all()
            )
            positions = queue_positions(con)
        host, snapshot = host_status(store.root, background=True)
        if g.member["role"] == "owner" and (resources := host_resources()):
            host["resources"] = resources
        # While an installation is being recovered, every page says so.
        host["recovery"] = (store.root / "recovery-mode").is_file()
        return jsonify(
            host=host, projects=[observed(p, host, snapshot, positions) for p in rows]
        )

    def mine():
        with store.db.connect() as con:
            return (
                con.execute(
                    select(projects)
                    .where(store.visible(g.member))
                    .order_by(projects.c.id)
                )
                .mappings()
                .all()
            )

    @app.get("/api/notifications")
    def notifications():
        """What has happened in the projects this member can open, newest
        first, and what needs attention now."""
        told = notices.listing(store, g.member, before=request.args.get("before", type=int))
        return jsonify(told | {"alerts": notices.alerts(store, mine())})

    @app.get("/api/notifications/badge.svg")
    def notifications_badge():
        """The bell's count as a picture, for the database tools' pages.
        They are at another address, so they can show it and not read it."""
        told = notices.listing(store, g.member, most=1)
        drawn = notices.badge(told["unread"], len(notices.alerts(store, mine())))
        return Response(drawn, mimetype="image/svg+xml")

    @app.post("/api/notifications/seen")
    def notifications_seen():
        data = request.get_json()
        upto = data.get("upTo") if isinstance(data, dict) else None
        if isinstance(upto, bool) or not isinstance(upto, int) or upto < 0:
            abort(400, "Say which notification was the newest one shown.")
        return jsonify(ok=True, seen=notices.mark(store, g.member, upto))

    @app.get("/api/projects")
    def index():
        with store.db.connect() as con:
            rows = con.execute(
                select(projects).where(store.visible(g.member)).order_by(projects.c.id)
            ).mappings()
            return jsonify([public(p) for p in rows])

    @app.post("/api/projects")
    def create():
        if g.member["role"] == "viewer":
            abort(403, "Viewers cannot create projects.")
        data = request.get_json()
        name = data.get("name") if isinstance(data, dict) else None
        key = request.headers.get("Idempotency-Key", "")
        if (
            not isinstance(name, str)
            or not 1 <= len(name.strip()) <= 70
            or any(ord(c) < 32 for c in name)
        ):
            abort(400, "Enter a project name between 1 and 70 characters.")
        if not re.fullmatch(r"[a-zA-Z0-9_-]{12,64}", key):
            abort(400, "Supply an Idempotency-Key of 12 to 64 characters.")
        if re.match(r"(?:restore|branch)-", key, re.I):
            # The keys restore and branch jobs reserve their new project by.
            abort(400, "Idempotency-Keys starting restore- or branch- are kept for Velte's own jobs.")
        try:
            made = store.create(g.member, name.strip(), key)
        except ValueError as exc:
            abort(409, str(exc))
        # A new project is backed up every day, at the time it was made, in
        # the creator's own time zone, unless someone turns it off.
        schedule.starting_policy(store, made, g.member, data.get("timezone"))
        return jsonify(public(made)), 202

    def transfer_history(con, project_id):
        """Use committed audit events, including imports made before checklists."""
        query = (
            select(events.c.id, events.c.time, events.c.message)
            .where(events.c.project == project_id)
            .order_by(events.c.id.desc()).limit(1)
        )
        database = con.execute(query.where(
            events.c.message.startswith("Database imported from ")
        )).mappings().first()
        if not database:
            return []
        source = re.match(r"Database imported from ([a-z0-9]{20})\.", database["message"])
        if not source:
            return []
        storage = con.execute(query.where(
            events.c.id > database["id"],
            events.c.message.startswith("Storage copied and verified for "),
            events.c.message.contains(f" from {source.group(1)}."),
        )).mappings().first()
        return [database, storage] if storage else [database]

    def review_for(con, transfers):
        # Older file receipts have only a bucket count. Do not substitute the
        # current object count, which may include files added after the copy.
        def number(message, pattern):
            found = re.search(pattern, message)
            return int(found.group(1).replace(",", "")) if found else None

        revision = transfers[-1]["id"]
        database = transfers[0]["message"]
        storage = transfers[1]["message"] if len(transfers) > 1 else ""
        return dict(
            revision=revision,
            checked=list(con.scalars(
                select(import_checks.c.name).where(import_checks.c.transfer == revision)
                .order_by(import_checks.c.name)
            )),
            rows=number(database, r"Verified ([\d,]+) application rows?\b"),
            accounts=number(database, r"and ([\d,]+) (?:Supabase )?Auth accounts?\b"),
            buckets=number(storage, r"for ([\d,]+) buckets?\b"),
            files=number(storage, r"Verified ([\d,]+) files?\b"),
        )

    @app.get("/api/projects/<ref>")
    def detail(ref):
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
            if not p:
                abort(404)
            positions = queue_positions(con)
            history = con.execute(
                select(events.c.time, events.c.message)
                .where(events.c.project == p["id"])
                .order_by(events.c.id.desc())
                .limit(30)
            ).mappings()
            history = [dict(e) for e in history]
            # Keep the owner's file-copy step available even after the
            # database import has rolled out of the recent activity list.
            imports = transfer_history(con, p["id"]) if g.member["role"] == "owner" else []
            review = review_for(con, imports) if imports else None
        host, snapshot = host_status(store.root, background=True)
        item = observed(p, host, snapshot, positions, detail=True)
        item["events"] = history
        if imports:
            item["imports"] = [dict(time=e["time"], message=e["message"]) for e in imports]
            item["importReview"] = review
        item["metricsAvailable"] = True
        if g.member["role"] == "owner" and in_app_studio(ref):
            item["studioInApp"] = True
        if item["live"] == "ready" and g.member["role"] != "viewer":
            _, session_port, transaction_port = ports(p["id"])
            cfg = project_settings(directory(store.root, p))
            item["connection"] = {
                "url": public_url(p),
                "anonKey": cfg["ANON_KEY"],
                # Absent on a project that has not been given the newer keys yet.
                "publishableKey": cfg.get("SUPABASE_PUBLISHABLE_KEY") or None,
                "poolPort": session_port,
                "transactionPort": transaction_port,
                # The pooler tells projects apart by this ending on the user name.
                "databaseUser": "postgres." + (cfg.get("POOLER_TENANT_ID") or p["ref"]),
                "signingKey": signing_key(cfg),
                "sessionSeconds": int(cfg["JWT_EXPIRY"])
                if cfg.get("JWT_EXPIRY", "").isdigit()
                else 3600,
            }
            if cfg.get("S3_PROTOCOL_ACCESS_KEY_ID"):
                # Storage's S3 address. The secret key is shown to owners
                # only, on request, like the project's other secrets.
                item["connection"]["s3"] = {
                    "endpoint": public_url(p) + "/storage/v1/s3",
                    "region": cfg.get("REGION") or "local",
                    "accessKeyId": cfg["S3_PROTOCOL_ACCESS_KEY_ID"],
                }
        return jsonify(item)

    @app.get("/api/projects/<ref>/connect")
    def connect(ref):
        """What the Connect screen needs beyond the addresses and keys: the
        project's own tables, so its examples name a real one, and where an
        agent reaches this project's tools over the web."""
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
            if not p:
                abort(404)
            if g.member["role"] == "viewer":
                abort(403, "Connection details are shown to owners and developers.")
        tables = None
        if p["state"] == "ready":
            try:
                tables = [
                    {
                        "name": row["table"],
                        "rowSecurity": row["row_security"] == "on",
                        "policies": int(row["policies"]),
                        # Whether the app's key is granted any reading at all.
                        "open": row["app_key_may_read"] == "yes",
                    }
                    for row in Agent(store, p).tables()
                ]
            except (Refused, KeyError, ValueError):
                tables = None
        word = re.sub(r"[^a-z0-9]+", "-", p["name"].lower()).strip("-")[:24].strip("-")
        return jsonify(
            tables=tables,
            agent={
                # The name the agent files this project's tools under.
                "name": word if word.startswith("velte") else ("velte-" + word).strip("-"),
                # On this console's own address, so it works from wherever
                # the console is reached, and names nothing on its disk.
                "url": request.host_url.rstrip("/") + "/mcp/" + p["ref"],
                "skill": skill_source(),
            },
            # The file names of Velte's client packages, under /sdk/.
            clients=client_packages(),
        )

    @app.get("/api/projects/<ref>/logs")
    def logs(ref):
        """What the project's services have written lately, newest first."""
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
            if not p:
                abort(404)
            if g.member["role"] == "viewer":
                abort(403, "Logs are shown to owners and developers.")
        asked = request.args
        service = asked.get("service", "")
        search = asked.get("q", "").strip()
        level = asked.get("level", "all")
        if (
            asked.get("minutes", "60") not in ("15", "60", "360", "1440")
            or level not in ("all", "problems")
            or asked.get("checks", "0") not in ("0", "1")
            or len(search) > 100
            or (service and not re.fullmatch(r"[a-z0-9_-]{1,40}", service))
        ):
            abort(400, "That is not a way to ask for logs.")
        try:
            return jsonify(
                Agent(store, p).recent_logs(
                    service=service,
                    minutes=int(asked.get("minutes", "60")),
                    problems=level == "problems",
                    search=search,
                    checks=asked.get("checks") == "1",
                )
            )
        except Refused as exc:
            abort(503, str(exc))

    @app.get("/api/projects/<ref>/metrics")
    def metrics(ref):
        with store.db.connect() as con:
            project = store.access(con, g.member, ref)
        if not project:
            abort(404)
        minutes = request.args.get("minutes", "60")
        if minutes not in {str(n) for n in WINDOWS}:
            abort(400, "Choose a supported time range.")
        if project["state"] != "ready":
            return jsonify(reading=None)
        return jsonify(reading=readings(store.root, project["ref"], int(minutes)))

    @app.get("/api/projects/<ref>/services")
    def services(ref):
        """Live container health, straight from Docker. No secrets involved."""
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
        if not p:
            abort(404)
        host, snapshot = host_status(store.root, background=True)
        return jsonify(report(store.root, p, host, snapshot))

    @app.post("/api/projects/<ref>/studio")
    def studio(ref):
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
            if not p:
                abort(404)
            if g.member["role"] != "owner":
                abort(403, "Database tools are open to workspace owners only.")
            if p["state"] != "ready":
                abort(
                    409,
                    "This project is not Ready, so its database tools are not running.",
                )
        folder = directory(store.root, p)
        host, snapshot = host_status(store.root)
        status = report(store.root, p, host, snapshot)
        if status["live"] != "ready":
            abort(
                409,
                status["reason"] or "Check the project services before opening Studio.",
            )
        if gate and request.host.split(":")[0] == public_address.hostname:
            # Through the domain, Studio opens at the project's own address
            # with a one-use ticket. Its password stays on the server.
            ticket = gate.ticket(
                g.member["id"], sign_in_id(session["sid"]), version(g.member), p["ref"]
            )
            return jsonify(
                url=url(p),
                entry=None,
                open=studio_address(p["ref"]) + "/velte-studio/enter?ticket=" + ticket,
            )
        cfg = project_settings(folder)
        return jsonify(
            url=url(p),
            username=cfg["DASHBOARD_USERNAME"],
            password=cfg["DASHBOARD_PASSWORD"],
            # Where the gateway takes the sign-in and passes the browser on to
            # Studio at a clean address. Absent on a project whose gateway has
            # not been updated yet.
            entry=STUDIO_ENTRY if opens_in_place(folder) else None,
        )

    def asked_by_nginx():
        """The project this question from the server's nginx is about, or a
        404 for anyone else."""
        ref = request.headers.get("X-Velte-Project", "")
        if (
            not gate
            or not re.fullmatch(r"[a-z0-9]{20}", ref)
            or not gate.asked_by_nginx(request.headers.get("X-Velte-Gate"))
        ):
            abort(404)
        return ref

    @app.get("/studio-gate/enter")
    def studio_enter():
        ref = asked_by_nginx()
        # This redirect is served on the Studio host. The outer console and
        # its other pages continue to refuse all framing.
        g.studio_parent = public_address.origin
        token = gate.enter(request.args.get("ticket"), ref)
        if not token:
            # Used, too old or for another project: open it from the console.
            return redirect(public_address.origin + "/project?ref=" + ref, 302)
        response = redirect(
            studio_address(ref) + studiogate.safe_path(request.args.get("to")), 302
        )
        response.set_cookie(
            studiogate.COOKIE,
            token,
            max_age=studiogate.SESSION_SECONDS,
            secure=True,
            httponly=True,
            samesite="Lax",
            path="/",
        )
        rail = request.args.get("rail")
        if rail in ("wide", "compact", "hover"):
            response.set_cookie(
                "velte_rail", rail, secure=True, samesite="Lax", path="/", max_age=31536000
            )
        return response

    def studio_sign_in(held, ref):
        """Studio's own sign-in while the console sign-in behind this one
        holds, for an owner who can still see the project; else ""."""
        with store.db.connect() as con:
            member = (
                con.execute(select(users).where(users.c.id == held["member"]))
                .mappings()
                .first()
            )
            row = con.execute(
                select(console_sessions.c.started, console_sessions.c.ended).where(
                    console_sessions.c.id == held["sign_in"],
                    console_sessions.c.member == held["member"],
                )
            ).first()
            p = store.access(con, member, ref) if member else None
        if (
            not member
            or member["role"] != "owner"
            or (second_required and not member["second_on"])
            or not secrets.compare_digest(version(member), held["version"])
            or not row
            or row.ended is not None
            or row.started <= time.time() - 3600 * SIGN_IN_HOURS
            or not p
        ):
            return ""
        cfg = project_settings(directory(store.root, p))
        return studiogate.basic(cfg["DASHBOARD_USERNAME"], cfg["DASHBOARD_PASSWORD"])

    @app.get("/studio-gate/check")
    def studio_check():
        ref = asked_by_nginx()
        token = request.cookies.get(studiogate.COOKIE)
        held = gate.find(token, ref)
        if not held:
            return "", 401
        answer = gate.recall(token)
        if answer is None:
            answer = studio_sign_in(held, ref)
            gate.remember(token, answer)
        if not answer:
            return "", 401
        return "", 204, {"X-Velte-Authorization": answer}

    @app.post("/api/projects/<ref>/database")
    def database(ref):
        """The database password, for a connection string. It is sent only when
        an owner asks for it, never with the project's other details."""
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
            if not p:
                abort(404)
            if g.member["role"] != "owner":
                abort(403, "The database password is shown to workspace owners only.")
            if p["state"] != "ready":
                abort(409, "This project is not Ready, so its database is not running.")
        return jsonify(
            password=project_settings(directory(store.root, p))["POSTGRES_PASSWORD"]
        )

    SECRETS = {
        "secret": ("SUPABASE_SECRET_KEY", "secret API key"),
        "service": ("SERVICE_ROLE_KEY", "older server key"),
        "jwt": ("JWT_SECRET", "older JWT secret"),
        "s3": ("S3_PROTOCOL_ACCESS_KEY_SECRET", "S3 secret access key"),
    }

    @app.post("/api/projects/<ref>/secrets")
    def reveal(ref):
        """One of the project's secrets, sent only when an owner asks to see
        it, and noted in the project's activity."""
        name = body().get("name")
        if name not in SECRETS:
            abort(400, "Choose which key to show.")
        setting, label = SECRETS[name]
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
            if not p:
                abort(404)
            if g.member["role"] != "owner":
                abort(403, "Secret keys are shown to workspace owners only.")
            if p["state"] not in ("ready", "paused"):
                abort(409, "This project is not set up yet, so it has no keys.")
        value = project_settings(directory(store.root, p)).get(setting)
        if not value:
            abort(409, "This project does not have that key yet. Start it once.")
        with store.db.begin() as con:
            store.log(con, p["id"], "Showed the " + label)
        return jsonify(value=value)

    @app.post("/api/projects/<ref>/delete")
    def delete(ref):
        """Ask the worker to delete a project for good. The project's exact
        name has to be typed, so it cannot happen by a stray click."""
        typed = body().get("name")
        with store.db.begin() as con:
            p = store.access(con, g.member, ref)
            if not p:
                abort(404)
            if g.member["role"] != "owner":
                abort(403, "Projects can be deleted by workspace owners only.")
            if typed != p["name"]:
                abort(400, "Type the project's name exactly as shown to delete it.")
            kept = con.execute(
                select(projects.c.branch).where(projects.c.parent_ref == p["ref"], projects.c.org == p["org"])
            ).scalars().all()
            if kept:
                abort(
                    409,
                    "This project has branches: %s. Delete them first, from each branch's Settings page."
                    % ", ".join(sorted(kept)),
                )
            changed = con.execute(
                projects.update()
                .where(
                    projects.c.id == p["id"],
                    projects.c.state.in_(("ready", "paused", "failed")),
                )
                .values(state="deleting", step="Delete requested")
            )
            if changed.rowcount:
                store.log(con, p["id"], "Delete requested")
            elif p["state"] != "deleting":
                abort(
                    409,
                    "This project is busy with something else right now. "
                    "Delete it when that has finished.",
                )
        return jsonify(ok=True)

    @app.get("/api/projects/<ref>/keys")
    def other_keys(ref):
        """The project's other API keys: the ones beside its two main keys,
        each with the time it ends. Secret values are left out."""
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
            if not p:
                abort(404)
        if g.member["role"] == "viewer":
            abort(403, "Viewers cannot see a project's keys.")
        try:
            return jsonify(apikeys.listing(store.root, p))
        except apikeys.KeyIssue as exc:
            abort(409, str(exc))

    @app.post("/api/projects/<ref>/keys")
    def keys(ref):
        """Make a new main key, add a further key, set when a key ends, remove
        one, or show one. With only a kind, makes a new main key and ends the
        earlier one at once."""
        wanted = body()
        action = wanted.get("action") or "roll"
        if action not in ("roll", "add", "end", "remove", "show"):
            abort(400, "Choose what to do with the key.")
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
            if not p:
                abort(404)
            if g.member["role"] != "owner":
                abort(403, "API keys can be changed by workspace owners only.")
            if p["state"] != "ready":
                abort(409, "Only a Ready project's keys can be changed.")
        try:
            if action == "show":
                value, name, kind = apikeys.value(store.root, p, wanted.get("id"))
                said, answer = None, {"value": value}
                if kind == "secret":
                    said = 'Showed the secret API key "%s"' % name
            elif action == "roll":
                said, answer = apikeys.roll(
                    store.root, p, wanted.get("kind"), wanted.get("ends", "now")
                )
            elif action == "add":
                said, answer = apikeys.add(
                    store.root, p, wanted.get("kind"), wanted.get("name"), wanted.get("ends")
                )
            elif action == "end":
                said, answer = apikeys.end(
                    store.root, p, wanted.get("id"), wanted.get("ends", "now")
                )
            else:
                said, answer = apikeys.remove(store.root, p, wanted.get("id"))
        except apikeys.KeyTrouble as exc:
            abort(503, str(exc))
        except apikeys.KeyIssue as exc:
            abort(400, str(exc))
        if said:
            with store.db.begin() as con:
                store.log(con, p["id"], said)
        return jsonify(answer | {"ok": True})

    def pooling_answer(p, now):
        _, session, transaction = ports(p["id"])
        return jsonify(
            now
            | {
                "limits": {name: list(pair) for name, pair in pooling.LIMITS.items()},
                "sessionPort": session,
                "transactionPort": transaction,
            }
        )

    @app.get("/api/projects/<ref>/pooling")
    def read_pooling(ref):
        """How many database connections this project's pooler gives out."""
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
        if not p:
            abort(404)
        try:
            return pooling_answer(p, pooling.read(store.root, p))
        except ProvisionError as exc:
            abort(409, str(exc))

    @app.post("/api/projects/<ref>/pooling")
    def change_pooling(ref):
        """Give the pooler new limits. It closes its open connections to make
        them hold, so the page asks first."""
        if g.member["role"] == "viewer":
            abort(403, "Viewers cannot change projects.")
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
        if not p:
            abort(404)
        if p["state"] != "ready":
            abort(409, "Connection pooling can be changed while the project is Ready.")
        try:
            before, after = pooling.apply(store.root, p, body())
        except pooling.PoolingIssue as exc:
            abort(400, str(exc))
        except ProvisionError as exc:
            abort(409, str(exc))
        if before != after:
            with store.db.begin() as con:
                store.log(
                    con,
                    p["id"],
                    "Connection pooling changed: pool size "
                    f"{before['poolSize']} to {after['poolSize']}, client connection "
                    f"limit {before['maxClients']} to {after['maxClients']}",
                )
        return pooling_answer(p, after | {"live": True})

    template_origin = public_address.origin if public_address else None

    @app.get("/auth-mail/<ref>/<key>/<token>")
    def auth_mail(ref, key, token):
        # Only the versioned static source requested by this project's mailer.
        if not template_origin or not re.fullmatch("[a-f0-9]{20}", ref):
            abort(404)
        source = signin.mail_source(store.root, {"ref": ref}, key, token, template_origin)
        if source is None:
            abort(404)
        return Response(source, mimetype="text/plain")

    def with_templates(result, project):
        return jsonify(result | {"templates": signin.mail_editor(
            store.root, project, template_origin, g.member["role"] == "owner"
        )})

    @app.get("/api/projects/<ref>/authentication")
    def read_signin(ref):
        """This project's sign-in settings. Passwords and client secrets are
        only reported as set or not."""
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
        if not p:
            abort(404)
        try:
            return with_templates(signin.read(store.root, p), p)
        except ProvisionError as exc:
            abort(409, str(exc))

    @app.post("/api/projects/<ref>/authentication")
    def change_signin(ref):
        """Change sign-in settings. The sign-in service starts again with
        them, so the page asks first."""
        if g.member["role"] == "viewer":
            abort(403, "Viewers cannot change projects.")
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
        if not p:
            abort(404)
        if p["state"] != "ready":
            abort(409, "Sign-in settings can be changed while the project is Ready.")
        try:
            # Only the authenticated settings endpoint accepts template-sized bodies.
            request.max_content_length = 64 * 1024
            answer, changed = signin.apply(
                store.root, p, body().get("values"), owner=g.member["role"] == "owner",
                template_origin=template_origin,
            )
        except signin.SigninIssue as exc:
            abort(400, str(exc))
        except ProvisionError as exc:
            abort(409, str(exc))
        if changed:
            with store.db.begin() as con:
                store.log(
                    con,
                    p["id"],
                    "Authentication settings changed: " + ", ".join(changed),
                )
        return with_templates(answer, p)

    @app.get("/api/projects/<ref>/authentication/apps")
    def read_oauth_apps(ref):
        """The applications registered to sign people in through this
        project. Their secrets are never among them."""
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
        if not p:
            abort(404)
        if p["state"] != "ready":
            abort(409, "Applications are listed while the project is Ready.")
        try:
            return jsonify(authdata.apps(store.root, p))
        except authdata.AuthTrouble as exc:
            abort(503, str(exc))
        except ProvisionError as exc:
            abort(409, str(exc))

    @app.post("/api/projects/<ref>/authentication/apps")
    def change_oauth_apps(ref):
        """Register or remove an application, or give one a new secret. A
        secret is sent back once, when it is made."""
        if g.member["role"] == "viewer":
            abort(403, "Viewers cannot change projects.")
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
        if not p:
            abort(404)
        if p["state"] != "ready":
            abort(409, "Applications can be changed while the project is Ready.")
        sent = body()
        action = sent.get("action")
        try:
            if action == "add":
                app_, secret = authdata.add(
                    store.root, p, sent.get("name"), sent.get("redirects"), sent.get("kind")
                )
                said, answer = "Registered", {"made": app_ | {"secret": secret}}
            elif action == "secret":
                app_, secret = authdata.new_secret(store.root, p, sent.get("id"))
                said, answer = "Made a new secret for", {"made": app_ | {"secret": secret}}
            elif action == "remove":
                app_ = authdata.remove(store.root, p, sent.get("id"))
                said, answer = "Removed", {}
            else:
                abort(400, "Choose what to do with the application.")
            listing = authdata.apps(store.root, p)
        except authdata.AuthTrouble as exc:
            abort(503, str(exc))
        except authdata.AuthIssue as exc:
            abort(400, str(exc))
        except ProvisionError as exc:
            abort(409, str(exc))
        with store.db.begin() as con:
            store.log(con, p["id"], f'{said} the OAuth application "{app_["name"]}"')
        return jsonify(listing | answer)

    @app.get("/api/projects/<ref>/authentication/audit")
    def read_audit(ref):
        """The newest entries of the project's sign-in audit trail."""
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
        if not p:
            abort(404)
        if g.member["role"] == "viewer":
            abort(403, "The audit trail is shown to owners and developers.")
        if p["state"] != "ready":
            abort(409, "The audit trail is read while the project is Ready.")
        asked = request.args
        try:
            most = int(asked.get("most", "100"))
            before = float(asked["before"]) if "before" in asked else None
        except ValueError:
            abort(400, "That is not a part of the audit trail.")
        try:
            return jsonify(authdata.audit(store.root, p, most, before))
        except authdata.AuthTrouble as exc:
            abort(503, str(exc))
        except authdata.AuthIssue as exc:
            abort(400, str(exc))

    running = Imports(store)

    def import_project(ref):
        """The project an owner may import into."""
        with store.db.connect() as con:
            p = store.access(con, g.member, ref)
        if not p:
            abort(404)
        if g.member["role"] != "owner":
            abort(403, "Imports are run by workspace owners only.")
        return p

    def begin_import(start):
        """Start an import, turning what the importer refuses into an answer."""
        try:
            job = start()
        except Busy as exc:
            abort(409, str(exc))
        except ImportIssue as exc:
            abort(400, str(exc))
        return jsonify(job=job.status()), 202

    def text(data, name, limit):
        value = data.get(name)
        if not isinstance(value, str) or not 0 < len(value) <= limit:
            abort(400, "Fill in every field before starting.")
        return value

    @app.get("/api/projects/<ref>/import")
    def import_status(ref):
        """How this project's import is going. Never any of its secrets."""
        p = import_project(ref)
        copied = False
        if p["state"] == "ready":
            with store.db.connect() as con:
                copied = bool(
                    con.scalar(
                        select(events.c.id)
                        .where(
                            events.c.project == p["id"],
                            events.c.message.startswith("Database imported from "),
                        )
                        .limit(1)
                    )
                )
        return jsonify(
            job=running.status(ref),
            # Velte copies files itself. An older console needed rclone for it.
            fileCopier=True,
            # A certificate from an earlier import is kept and used again.
            certificate=running.certificate_kept(),
            # With none, the files step has nothing to copy and says so.
            buckets=running.buckets(p) if copied else None,
        )

    @app.post("/api/projects/<ref>/import")
    def import_database(ref):
        """Check a cloud database, then wait for the owner before copying it.
        The password is used for this one import and kept nowhere."""
        p = import_project(ref)
        if p["state"] != "ready":
            abort(409, "Open a fresh, ready project to import into.")
        data = body()
        certificate = data.get("certificate")
        if certificate is not None and not isinstance(certificate, str):
            abort(400, "Choose the certificate file again.")
        source, host = text(data, "source", 20), text(data, "host", 120)
        password = text(data, "password", 1024)
        return begin_import(
            lambda: running.database(p, source, host, password, certificate)
        )

    @app.post("/api/projects/<ref>/import/checks")
    def set_import_check(ref):
        """Save one manual check. Separate owners can work on different items."""
        p = import_project(ref)
        if p["state"] != "ready":
            abort(409, "Start the project before reviewing this import.")
        data = body()
        name, checked, revision = data.get("name"), data.get("checked"), data.get("revision")
        if (name not in ("access", "auth", "files", "services", "recovery", "app")
                or type(checked) is not bool or type(revision) is not int):
            abort(400, "Choose a valid import check.")
        with store.db.begin() as con:
            transfers = transfer_history(con, p["id"])
            if not transfers or revision != transfers[-1]["id"]:
                abort(409, "The import has changed. Refresh and review the latest copy.")
            if checked:
                con.execute(store.insert_once(
                    import_checks, dict(transfer=revision, name=name), ["transfer", "name"]
                ))
            else:
                con.execute(import_checks.delete().where(
                    import_checks.c.transfer == revision, import_checks.c.name == name
                ))
        return jsonify(saved=True)

    @app.post("/api/projects/<ref>/import/decision")
    def import_decision(ref):
        """Copy what the check found, or close it without writing anything."""
        import_project(ref)
        choice = body().get("copy")
        if not isinstance(choice, bool):
            abort(400, "Choose to copy or to cancel.")
        if not running.decide(ref, choice):
            abort(409, "There is no finished check waiting for an answer.")
        return jsonify(job=running.status(ref))

    @app.post("/api/projects/<ref>/import/files")
    def import_files(ref):
        """Copy the files of the buckets the database import created."""
        p = import_project(ref)
        if p["state"] != "ready":
            abort(409, "Open a fresh, ready project to import into.")
        data = body()
        source, region = text(data, "source", 20), text(data, "region", 40)
        key, secret = text(data, "keyId", 512), text(data, "secret", 512)
        return begin_import(lambda: running.files(p, source, region, key, secret))

    def imported_from(p):
        """The cloud project this one's database was last imported from."""
        with store.db.connect() as con:
            last = con.scalar(
                select(events.c.message)
                .where(
                    events.c.project == p["id"],
                    events.c.message.startswith("Database imported from "),
                )
                .order_by(events.c.id.desc())
                .limit(1)
            )
        found = re.match(r"Database imported from ([a-z0-9]{20})\.", last or "")
        if not found:
            abort(409, "Import a database into this project first.")
        return found.group(1)

    def linked(p):
        if p["state"] != "ready":
            abort(409, "Start this project to update its file links.")
        job = running.status(p["ref"])
        if job and job.get("state") in ("waiting", "checking", "review", "copying"):
            abort(409, "Wait for the import under way to finish.")
        return imported_from(p), project_settings(directory(store.root, p))

    @app.get("/api/projects/<ref>/import/links")
    def import_links(ref):
        """Which columns still hold links to the cloud project's files. Counts
        only: never a row's contents."""
        p = import_project(ref)
        source, cfg = linked(p)
        try:
            return jsonify(relink.report(p, cfg, source))
        except (ImportIssue, psycopg.Error, OSError):
            abort(503, "The project's database did not answer. Try again.")

    @app.post("/api/projects/<ref>/import/links")
    def update_links(ref):
        """Point every link to the cloud project's files at this project."""
        p = import_project(ref)
        source, cfg = linked(p)
        locks = store.root / "locks"
        locks.mkdir(exist_ok=True)
        try:
            with FileLock(str(locks / (p["ref"] + ".lock")), timeout=0):
                changed = relink.apply(p, cfg, source)
        except Timeout:
            abort(409, "This project is busy. Try again when it is done.")
        except ImportIssue as exc:
            abort(409, str(exc))
        except psycopg.errors.LockNotAvailable:
            abort(409, "An app is holding some of these rows. Nothing was written. Try again.")
        except (psycopg.Error, OSError):
            abort(503, "The links could not be changed. Nothing was written.")
        rows = sum(c["rows"] for c in changed)
        if rows:
            with store.db.begin() as con:
                store.log(
                    con,
                    p["id"],
                    f"Pointed {rows:,} file link{'s' if rows != 1 else ''} in "
                    f"{len(changed)} column{'s' if len(changed) != 1 else ''} at this "
                    f"project's storage, from {source}.",
                )
        return jsonify(changed=changed, rows=rows)

    def move(ref, allowed, state, message, underway):
        """Ask the worker to change a project's state. Repeating the same
        request while it is already under way is harmless."""
        if g.member["role"] == "viewer":
            abort(403, "Viewers cannot change projects.")
        with store.db.begin() as con:
            p = store.access(con, g.member, ref)
            if not p:
                abort(404)
            changed = con.execute(
                projects.update()
                .where(projects.c.id == p["id"], projects.c.state.in_(allowed))
                .values(state=state, step=message)
            )
            if changed.rowcount:
                store.log(con, p["id"], message)
            elif p["state"] not in underway:
                abort(409, "This project is busy with something else right now.")
        return jsonify(ok=True)

    building = ("queued", "provisioning")

    @app.post("/api/projects/<ref>/retry")
    def retry(ref):
        return move(ref, ("failed",), "queued", "Retry requested", building)

    @app.post("/api/projects/<ref>/pause")
    def pause(ref):
        return move(ref, ("ready",), "pausing", "Pause requested", ("pausing",))

    @app.post("/api/projects/<ref>/resume")
    def resume(ref):
        # Starting a project runs the same checks as a first build, so Ready
        # always means the services were verified after they came up.
        return move(ref, ("paused", "ready"), "queued", "Start requested", building)

    recoveryweb.register(app, store)
    branches.register(app, store)
    agentweb.install(app, store)
    return app
