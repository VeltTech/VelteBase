"""Agents over the web: each project's tools at <console>/mcp/<ref>.

An agent reaches them with a token that works for one member and one project.
It gets one of two ways:

* Signing in (OAuth 2.1 with PKCE, as MCP clients such as AgentX do it). The
  agent registers itself, sends its person to the console to sign in and say
  yes, and gets a short-lived token with a refresh token. It may only send its
  person back to this computer's own addresses (localhost), so a sign-in
  started by someone else ends on their victim's own computer, not with them.
* A key made on the Connect tab, for scripts. It is shown once.

Only hashes of tokens, keys and codes are kept. A token works only while its
member may still open the project as an owner or developer, and stops for good
once ended. The tools are the same as the stdio server's (velte.agent).
"""

import base64
import hashlib
import json
import re
import secrets
import time
from collections import deque
from threading import Lock
from urllib.parse import urlencode, urlsplit

from flask import Response, abort, g, jsonify, redirect, request
from sqlalchemy import func, select

from . import agent as tools
from .store import agent_access, agent_clients, agent_requests, projects, users

# A day: every request still checks the token, the member and their access
# against the catalog, so ending access takes effect at once; AgentX (with
# MCP 1.28) cannot renew a token after it restarts, so a short one would
# ask its person to sign in again every hour.
ACCESS_SECONDS = 86400
REFRESH_SECONDS = 30 * 86400
REQUEST_SECONDS = 600
CODE_SECONDS = 300
# How much one MCP message may hold: a migration's SQL fits easily.
BODY_LIMIT = 256 * 1024
KEYS_PER_PROJECT = 20
CLIENTS_KEPT = 1000
PREFIX = {"signin": "velte_at_", "refresh": "velte_rt_", "key": "velte_agent_"}
LOOPBACK = {"localhost", "127.0.0.1", "::1"}
CHALLENGE = re.compile(r"[A-Za-z0-9._~-]{43,128}")
REF = re.compile(r"[0-9a-f]{1,24}")
# Requests a minute: (per source, all sources) for registration and tokens,
# and per token for the tools.
LIMITS = {"register": (10, 60), "token": (30, 300), "tools": (300, None)}


def digest(value):
    return hashlib.sha256(value.encode("utf8")).hexdigest()


def challenge_of(verifier):
    raw = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def loopback(uri):
    """Whether an agent may send its person back to `uri`: plain http to this
    computer, as RFC 8252 has native apps do it."""
    if not isinstance(uri, str) or len(uri) > 300 or any(c.isspace() for c in uri):
        return False
    try:
        parts = urlsplit(uri)
        parts.port
    except ValueError:
        return False
    return (
        parts.scheme == "http"
        and (parts.hostname or "") in LOOPBACK
        and "@" not in parts.netloc
        and not parts.fragment
    )


def origin():
    return request.host_url.rstrip("/")


def resource_ref(resource):
    """The project a resource address names, or None."""
    if not isinstance(resource, str):
        return None
    base = origin() + "/mcp/"
    if not resource.lower().startswith(base.lower()):
        return None
    ref = resource[len(base):].rstrip("/")
    return ref if REF.fullmatch(ref) else None


class Limits:
    def __init__(self):
        self.seen, self.lock = deque(), Lock()

    def take(self, kind, who):
        each, overall = LIMITS[kind]
        with self.lock:
            now = time.monotonic()
            while self.seen and self.seen[0][0] < now - 60:
                self.seen.popleft()
            same = [s for s in self.seen if s[1] == kind]
            if sum(s[2] == who for s in same) >= each or (overall and len(same) >= overall):
                return False
            self.seen.append((now, kind, who))
            return True


def install(app, store):
    """Add the agent routes to the console app."""
    limits = Limits()

    def oauth_error(code, about, status=400):
        return jsonify(error=code, error_description=about), status

    def member_may(con, member_id, ref):
        """The member and project when this member may still use the
        project's tools, else None."""
        member = con.execute(select(users).where(users.c.id == member_id)).mappings().first()
        if not member or member["role"] == "viewer":
            return None
        project = store.access(con, member, ref)
        return (member, project) if project else None

    def issue(con, member, project, kind, label, read_only, client=None):
        """A new token (and refresh token for a sign-in), stored as hashes."""
        token = PREFIX[kind] + secrets.token_urlsafe(32)
        now = time.time()
        values = dict(
            member=member["id"],
            project=project["id"],
            kind=kind,
            client=client,
            label=label[:80],
            read_only=1 if read_only else 0,
            token=digest(token),
            until=None if kind == "key" else now + ACCESS_SECONDS,
            created=now,
        )
        refresh = None
        if kind == "signin":
            refresh = PREFIX["refresh"] + secrets.token_urlsafe(32)
            values.update(refresh=digest(refresh), refresh_until=now + REFRESH_SECONDS)
        con.execute(agent_access.insert().values(**values))
        return token, refresh

    # ---- What an agent reads first ------------------------------------------

    @app.get("/.well-known/oauth-protected-resource/mcp/<ref>")
    def protected_resource(ref):
        if not REF.fullmatch(ref):
            abort(404)
        return jsonify(
            resource=origin() + "/mcp/" + ref,
            authorization_servers=[origin()],
            bearer_methods_supported=["header"],
            resource_name="Velte project " + ref,
        )

    @app.get("/.well-known/oauth-authorization-server")
    def authorization_server():
        return jsonify(
            issuer=origin(),
            authorization_endpoint=origin() + "/oauth/authorize",
            token_endpoint=origin() + "/oauth/token",
            registration_endpoint=origin() + "/oauth/register",
            response_types_supported=["code"],
            grant_types_supported=["authorization_code", "refresh_token"],
            code_challenge_methods_supported=["S256"],
            token_endpoint_auth_methods_supported=["none"],
        )

    # ---- Registering, signing in, tokens ------------------------------------

    @app.post("/oauth/register")
    def register():
        if not limits.take("register", request.remote_addr or "-"):
            return oauth_error("slow_down", "Too many registrations. Try again in a minute.", 429)
        given = request.get_json(silent=True)
        if not isinstance(given, dict):
            return oauth_error("invalid_client_metadata", "Send the client's details as JSON.")
        uris = given.get("redirect_uris")
        if (
            not isinstance(uris, list)
            or not 1 <= len(uris) <= 5
            or not all(loopback(u) for u in uris)
        ):
            return oauth_error(
                "invalid_redirect_uri",
                "Velte sends people back only to this computer: http://localhost or http://127.0.0.1.",
            )
        if given.get("token_endpoint_auth_method", "none") != "none":
            return oauth_error(
                "invalid_client_metadata", "Velte registers public clients only (token_endpoint_auth_method none)."
            )
        name = given.get("client_name")
        name = name.strip()[:80] if isinstance(name, str) and name.strip() else "An agent"
        client = secrets.token_hex(16)
        with store.db.begin() as con:
            if con.scalar(select(func.count()).select_from(agent_clients)) >= CLIENTS_KEPT:
                # Forget the oldest registrations that never signed anyone in.
                used = select(agent_access.c.client).where(agent_access.c.client.is_not(None))
                stale = select(agent_clients.c.id).where(
                    agent_clients.c.id.not_in(used),
                    agent_clients.c.created < time.time() - 86400,
                )
                con.execute(agent_clients.delete().where(agent_clients.c.id.in_(stale)))
                if con.scalar(select(func.count()).select_from(agent_clients)) >= CLIENTS_KEPT:
                    return oauth_error("temporarily_unavailable", "Too many agents are registered.", 503)
            con.execute(
                agent_clients.insert().values(
                    id=client, name=name, redirects=json.dumps(uris), created=time.time()
                )
            )
        return (
            jsonify(
                client_id=client,
                client_id_issued_at=int(time.time()),
                client_name=name,
                redirect_uris=uris,
                token_endpoint_auth_method="none",
                grant_types=["authorization_code", "refresh_token"],
                response_types=["code"],
            ),
            201,
        )

    @app.get("/oauth/authorize")
    def authorize():
        asked = request.args
        with store.db.connect() as con:
            client = (
                con.execute(select(agent_clients).where(agent_clients.c.id == asked.get("client_id", "")))
                .mappings()
                .first()
            )
        back = asked.get("redirect_uri", "")
        if not client or back not in json.loads(client["redirects"]):
            # Nowhere safe to send the answer, so say it here.
            return Response(
                "This sign-in link is not valid: the agent is not registered with this Velte, "
                "or it asked to send you somewhere it did not register. Start again from the agent.",
                400,
                content_type="text/plain; charset=utf-8",
            )
        state = asked.get("state")

        def refuse(code, about):
            answer = dict(error=code, error_description=about, iss=origin())
            if state is not None:
                answer["state"] = state
            return redirect(back + ("&" if "?" in back else "?") + urlencode(answer), 303)

        if asked.get("response_type") != "code":
            return refuse("unsupported_response_type", "Velte answers with a code.")
        if asked.get("code_challenge_method") != "S256" or not CHALLENGE.fullmatch(
            asked.get("code_challenge", "")
        ):
            return refuse("invalid_request", "Send a PKCE code challenge (S256).")
        if state is not None and len(state) > 500:
            return refuse("invalid_request", "The state is too long.")
        ref = resource_ref(asked.get("resource"))
        if not ref:
            return refuse("invalid_target", "Name the project: its address on this console, ending in /mcp/<ref>.")
        token = secrets.token_urlsafe(32)
        now = time.time()
        with store.db.begin() as con:
            # Sign-ins nobody finished are of no use to anyone.
            con.execute(
                agent_requests.delete().where(
                    agent_requests.c.created < now - 86400,
                )
            )
            con.execute(
                agent_requests.insert().values(
                    id=digest(token),
                    client=client["id"],
                    redirect=back,
                    state=state,
                    challenge=asked["code_challenge"],
                    project_ref=ref,
                    created=now,
                )
            )
        # The console page asks the person to sign in, then to say yes.
        return redirect("/authorize?request=" + token, 303)

    def waiting(con, token):
        """A sign-in request still waiting for its yes, with its client."""
        if not isinstance(token, str) or not 20 <= len(token) <= 100:
            return None
        row = (
            con.execute(
                select(agent_requests, agent_clients.c.name.label("client_name"))
                .join(agent_clients, agent_clients.c.id == agent_requests.c.client)
                .where(agent_requests.c.id == digest(token))
            )
            .mappings()
            .first()
        )
        if not row or row["member"] is not None or row["created"] < time.time() - REQUEST_SECONDS:
            return None
        return row

    @app.get("/api/agent-signin")
    def signin_request():
        with store.db.connect() as con:
            row = waiting(con, request.args.get("request"))
            if not row:
                abort(404, "This sign-in has expired or was already answered. Start it again from the agent.")
            if g.member["role"] == "viewer":
                abort(403, "Viewers cannot give agents a project's tools.")
            project = store.access(con, g.member, row["project_ref"])
        if not project:
            abort(404, "This sign-in is for a project you cannot open.")
        return jsonify(
            client=row["client_name"],
            back=urlsplit(row["redirect"]).netloc,
            project=dict(name=project["name"], ref=project["ref"]),
            email=g.member["email"],
        )

    @app.post("/api/agent-signin")
    def signin_answer():
        given = request.get_json(silent=True) or {}
        token, allow = given.get("request"), given.get("allow") is True
        read_only = given.get("readOnly") is not False
        with store.db.begin() as con:
            row = waiting(con, token)
            if not row:
                abort(404, "This sign-in has expired or was already answered. Start it again from the agent.")
            if g.member["role"] == "viewer":
                abort(403, "Viewers cannot give agents a project's tools.")
            project = store.access(con, g.member, row["project_ref"])
            if not project:
                abort(404, "This sign-in is for a project you cannot open.")
            answer = dict(iss=origin())
            if row["state"] is not None:
                answer["state"] = row["state"]
            if allow:
                code = secrets.token_urlsafe(32)
                answered = con.execute(
                    agent_requests.update()
                    .where(agent_requests.c.id == row["id"], agent_requests.c.member.is_(None))
                    .values(
                        member=g.member["id"],
                        read_only=1 if read_only else 0,
                        code=digest(code),
                        code_until=time.time() + CODE_SECONDS,
                    )
                )
                if not answered.rowcount:
                    abort(404, "This sign-in was already answered. Start it again from the agent.")
                answer["code"] = code
            else:
                con.execute(agent_requests.delete().where(agent_requests.c.id == row["id"]))
                answer.update(error="access_denied", error_description="The person said no.")
        back = row["redirect"]
        return jsonify(to=back + ("&" if "?" in back else "?") + urlencode(answer))

    @app.post("/oauth/token")
    def token():
        if not limits.take("token", request.remote_addr or "-"):
            return oauth_error("slow_down", "Too many requests. Try again in a minute.", 429)
        form = request.form
        grant = form.get("grant_type")
        client = form.get("client_id", "")
        asked_ref = form.get("resource")
        if asked_ref is not None:
            asked_ref = resource_ref(asked_ref)
            if not asked_ref:
                return oauth_error("invalid_target", "That is not a project on this console.")
        now = time.time()
        if grant == "authorization_code":
            code, verifier = form.get("code", ""), form.get("code_verifier", "")
            with store.db.begin() as con:
                row = (
                    con.execute(select(agent_requests).where(agent_requests.c.code == digest(code)))
                    .mappings()
                    .first()
                )
                if (
                    not row
                    or row["used"] is not None
                    or row["code_until"] < now
                    or row["client"] != client
                    or row["redirect"] != form.get("redirect_uri")
                    or not CHALLENGE.fullmatch(verifier)
                    or not secrets.compare_digest(challenge_of(verifier), row["challenge"])
                    or (asked_ref and asked_ref != row["project_ref"])
                ):
                    return oauth_error("invalid_grant", "This code is not valid. Sign in again.")
                spent = con.execute(
                    agent_requests.update()
                    .where(agent_requests.c.id == row["id"], agent_requests.c.used.is_(None))
                    .values(used=now)
                )
                if not spent.rowcount:
                    return oauth_error("invalid_grant", "This code was already used. Sign in again.")
                held = member_may(con, row["member"], row["project_ref"])
                if not held:
                    return oauth_error("invalid_grant", "You can no longer use this project's tools.")
                member, project = held
                name = con.scalar(select(agent_clients.c.name).where(agent_clients.c.id == client))
                access, refresh = issue(
                    con, member, project, "signin", name or "An agent", row["read_only"], client
                )
                store.log(
                    con,
                    project["id"],
                    "%s signed in to this project's tools for %s%s"
                    % (name or "An agent", member["email"], " (looking only)" if row["read_only"] else ""),
                )
        elif grant == "refresh_token":
            old = form.get("refresh_token", "")
            with store.db.begin() as con:
                row = (
                    con.execute(select(agent_access).where(agent_access.c.refresh == digest(old)))
                    .mappings()
                    .first()
                )
                if (
                    not row
                    or row["ended"] is not None
                    or row["refresh_until"] < now
                    or row["client"] != client
                ):
                    return oauth_error("invalid_grant", "This sign-in has ended. Sign in again.")
                ref = con.scalar(select(projects.c.ref).where(projects.c.id == row["project"]))
                if asked_ref and asked_ref != ref:
                    return oauth_error("invalid_grant", "This sign-in is for another project.")
                if not member_may(con, row["member"], ref):
                    return oauth_error("invalid_grant", "You can no longer use this project's tools.")
                access = PREFIX["signin"] + secrets.token_urlsafe(32)
                refresh = PREFIX["refresh"] + secrets.token_urlsafe(32)
                # The old refresh token stops working as the new one is given.
                turned = con.execute(
                    agent_access.update()
                    .where(agent_access.c.id == row["id"], agent_access.c.refresh == row["refresh"])
                    .values(
                        token=digest(access),
                        until=now + ACCESS_SECONDS,
                        refresh=digest(refresh),
                        refresh_until=now + REFRESH_SECONDS,
                    )
                )
                if not turned.rowcount:
                    return oauth_error("invalid_grant", "This sign-in has ended. Sign in again.")
        else:
            return oauth_error("unsupported_grant_type", "Velte gives tokens for a code or a refresh token.")
        return jsonify(
            access_token=access,
            token_type="Bearer",
            expires_in=ACCESS_SECONDS,
            refresh_token=refresh,
        )

    # ---- The tools ----------------------------------------------------------

    @app.route("/mcp/<ref>", methods=["GET", "POST", "DELETE"])
    def mcp(ref):
        # A page in a browser must not drive these tools (DNS rebinding).
        sent_from = request.headers.get("Origin")
        if sent_from and sent_from != origin():
            abort(403, "Agents call these tools directly, not from a web page.")
        if not REF.fullmatch(ref):
            abort(404)
        metadata = origin() + "/.well-known/oauth-protected-resource/mcp/" + ref

        def unauthorized(error=None):
            challenge = 'Bearer resource_metadata="%s"' % metadata
            if error:
                challenge += ', error="%s"' % error
            response = jsonify(error="Sign in to use this project's tools.")
            response.status_code = 401
            response.headers["WWW-Authenticate"] = challenge
            return response

        given = request.headers.get("Authorization", "")
        if not given.lower().startswith("bearer ") or not given[7:].strip():
            return unauthorized()
        presented = given[7:].strip()
        now = time.time()
        with store.db.connect() as con:
            row = (
                con.execute(select(agent_access).where(agent_access.c.token == digest(presented)))
                .mappings()
                .first()
            )
            held = None
            if row and row["ended"] is None and (row["until"] is None or row["until"] > now):
                held = member_may(con, row["member"], ref)
                if held and held[1]["id"] != row["project"]:
                    held = None
        if not held:
            return unauthorized("invalid_token")
        member, project = held
        if request.method != "POST":
            response = jsonify(error="Send MCP messages with POST.")
            response.status_code = 405
            response.headers["Allow"] = "POST"
            return response
        if not limits.take("tools", row["id"]):
            abort(429, "Too many requests. Try again in a minute.")
        if row["used"] is None or row["used"] < now - 60:
            with store.db.begin() as con:
                con.execute(agent_access.update().where(agent_access.c.id == row["id"]).values(used=now))
        if not request.is_json:
            abort(415, "Send MCP messages as JSON.")
        try:
            message = json.loads(request.get_data(cache=False) or b"null")
        except ValueError:
            return jsonify(jsonrpc="2.0", id=None, error=dict(code=-32700, message="Parse error")), 400
        worker = tools.Project(store, project, read_only=bool(row["read_only"]), actor=member["email"])
        if isinstance(message, list):
            replies = [r for r in (tools.answer(worker, item) for item in message) if r is not None]
            return (jsonify(replies), 200) if replies else ("", 202)
        reply = tools.answer(worker, message)
        return (jsonify(reply), 200) if reply is not None else ("", 202)

    # ---- Keys and sign-ins, on the Connect tab ------------------------------

    def project_for(ref):
        with store.db.connect() as con:
            project = store.access(con, g.member, ref)
        if not project:
            abort(404)
        if g.member["role"] == "viewer":
            abort(403, "Agent access is for owners and developers.")
        return project

    @app.get("/api/projects/<ref>/agents")
    def agents(ref):
        project = project_for(ref)
        owner = g.member["role"] == "owner"
        query = (
            select(agent_access, users.c.email)
            .join(users, users.c.id == agent_access.c.member)
            .where(agent_access.c.project == project["id"], agent_access.c.ended.is_(None))
            .order_by(agent_access.c.created.desc())
        )
        if not owner:
            query = query.where(agent_access.c.member == g.member["id"])
        now = time.time()
        with store.db.connect() as con:
            rows = con.execute(query).mappings().all()
        return jsonify(
            agents=[
                dict(
                    id=row["id"],
                    kind=row["kind"],
                    label=row["label"],
                    readOnly=bool(row["read_only"]),
                    created=int(row["created"]),
                    used=int(row["used"]) if row["used"] else None,
                    email=row["email"],
                    mine=row["member"] == g.member["id"],
                )
                for row in rows
                # A sign-in whose refresh token has run out is over.
                if row["kind"] == "key" or (row["refresh_until"] or 0) > now
            ]
        )

    @app.post("/api/projects/<ref>/agents")
    def make_key(ref):
        project = project_for(ref)
        given = request.get_json(silent=True) or {}
        label = given.get("label")
        label = label.strip()[:80] if isinstance(label, str) and label.strip() else "Key"
        read_only = given.get("readOnly") is not False
        with store.db.begin() as con:
            count = con.scalar(
                select(func.count())
                .select_from(agent_access)
                .where(
                    agent_access.c.project == project["id"],
                    agent_access.c.member == g.member["id"],
                    agent_access.c.kind == "key",
                    agent_access.c.ended.is_(None),
                )
            )
            if count >= KEYS_PER_PROJECT:
                abort(409, "You have %d keys for this project. End one first." % KEYS_PER_PROJECT)
            key, _ = issue(con, g.member, project, "key", label, read_only)
            store.log(
                con,
                project["id"],
                "%s made an agent key%s" % (g.member["email"], " (looking only)" if read_only else ""),
            )
        return jsonify(key=key)

    @app.post("/api/projects/<ref>/agents/<int:access_id>/end")
    def end_agent(ref, access_id):
        project = project_for(ref)
        with store.db.begin() as con:
            row = (
                con.execute(
                    select(agent_access).where(
                        agent_access.c.id == access_id,
                        agent_access.c.project == project["id"],
                        agent_access.c.ended.is_(None),
                    )
                )
                .mappings()
                .first()
            )
            if not row or (row["member"] != g.member["id"] and g.member["role"] != "owner"):
                abort(404)
            con.execute(
                agent_access.update().where(agent_access.c.id == access_id).values(ended=time.time())
            )
            store.log(
                con,
                project["id"],
                "%s ended agent access (%s)" % (g.member["email"], row["label"]),
            )
        return jsonify(ok=True)
