"""Build isolated project directories from a pinned upstream Supabase distribution."""

import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import time
from functools import lru_cache
from threading import Condition, Thread
from urllib.parse import urlsplit

from filelock import FileLock, Timeout
from sqlalchemy import func, select
import yaml
import requests
from .store import events, projects

PIN = "86854671e95be31e24fa0785cded0579fe692fcb"
REPO = "https://github.com/supabase/supabase.git"
BASE = Path(__file__).resolve().parents[1]
REGION = "This computer"


class ProvisionError(Exception):
    """Safe to display to a project member."""


# A process manager such as PM2 gives the program it starts a Node.js IPC
# channel through these. Velte's own Node.js helpers must not inherit them:
# the channel does not exist in a grandchild, and Node.js aborts (signal 6).
PARENT_CHANNEL = ("NODE_CHANNEL_FD", "NODE_CHANNEL_SERIALIZATION_MODE")


def child_env(env=None):
    """The environment for a program Velte starts."""
    env = dict(os.environ if env is None else env)
    for name in PARENT_CHANNEL:
        env.pop(name, None)
    return env


def command(
    args, *, cwd=None, data=None, timeout=120, error="Command failed", env=None,
    say=False,
):
    try:
        answer = subprocess.run(
            args,
            cwd=cwd,
            input=data,
            capture_output=True,
            timeout=timeout,
            check=False,
            env=child_env(env),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProvisionError(error) from exc
    if answer.returncode:
        if args[0] == "docker" and any(
            word in answer.stderr.lower()
            for word in (b"access is denied", b"permission denied")
        ):
            raise ProvisionError(
                "Docker access denied. Start Docker Desktop and run Velte from the same account that can run docker info."
            )
        if say:
            lines = [
                line.strip()
                for line in answer.stderr.decode(errors="replace").splitlines()
                if line.strip()
            ]
            named = [
                line for line in lines
                if re.search(r"unhealthy|error|fail|exited|denied|conflict|in use", line, re.I)
            ]
            reason = safe_reason((named or lines or [""])[-1])
            if reason:
                raise ProvisionError(error + " Reason: " + reason + ".")
        raise ProvisionError(error)
    return answer.stdout


def sdk_probe(entries, *, timeout, error):
    """Run the SDK acceptance script and keep its one-line reason on failure.

    The script prints fixed labels only, never keys, so the reason is safe to
    show to a project member.
    """
    try:
        answer = subprocess.run(
            ["node", str(BASE / "acceptance" / "verify.mjs")],
            input=json.dumps(entries).encode(),
            capture_output=True,
            timeout=timeout,
            check=False,
            env=child_env(),
        )
    except subprocess.TimeoutExpired as exc:
        raise ProvisionError(
            error + " Reason: it took longer than %d seconds." % timeout
        ) from exc
    except OSError as exc:
        raise ProvisionError(
            error + " Reason: Node.js could not be started (%s)." % safe_reason(exc.strerror or "")
        ) from exc
    if answer.returncode:
        raise ProvisionError(error + " Reason: " + probe_reason(answer) + ".")
    return answer.stdout


def safe_reason(text):
    """One line fit to show a project member: no URL query, no long token-like
    words, only plain characters."""
    text = re.sub(r"\?\S*", "", text)
    text = " ".join(
        w for w in text.split()
        if len(w) <= 32 or re.fullmatch(r"velte-[0-9a-f]{20}-[a-z]+(-[a-z]+)*-[0-9]+", w)
    )
    return re.sub(r"[^A-Za-z0-9 ,.:'()_-]", "", text)[:160].strip(" .:")


def probe_reason(answer):
    output = answer.stderr.decode(errors="replace")
    if "ERR_MODULE_NOT_FOUND" in output:
        return "the client library is not installed (run npm ci --ignore-scripts)"
    for line in output.splitlines():
        if line.startswith("SDK check failed: "):
            return safe_reason(line.removeprefix("SDK check failed: ")) or "unknown"
    if answer.returncode < 0:
        return "the check was stopped by signal %d" % -answer.returncode
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    errors = [line for line in lines if re.match(r"^[A-Za-z]*(Error|Exception)\b", line)]
    said = safe_reason((errors or lines or [""])[-1])
    return said or "the check ended with code %d and said nothing" % answer.returncode


def prepare_template(root, local=None):
    target = root / "upstream" / PIN
    if (target / ".verified").is_file():
        return target
    target.parent.mkdir(exist_ok=True)
    with FileLock(str(target.parent / "prepare.lock")):
        if (target / ".verified").is_file():
            return target
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            repo = Path(tmp) / "source"
            if local:
                repo = Path(local).resolve()
            else:
                command(["git", "init", "--quiet", str(repo)])
                command(["git", "remote", "add", "origin", REPO], cwd=repo)
                command(
                    ["git", "fetch", "--depth=1", "--filter=blob:none", "origin", PIN],
                    cwd=repo,
                    timeout=300,
                    error="Could not fetch the pinned project release.",
                )
            # Export committed bytes, even when the supplied local checkout has working-tree edits.
            import io
            import zipfile

            archive = command(
                ["git", "archive", "--format=zip", PIN, "docker"],
                cwd=repo,
                timeout=300,
                error="The pinned Docker distribution is unavailable.",
            )
            stage = Path(tmp) / "export"
            with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
                bundle.extractall(stage)
            template = stage / "docker"
            if (
                not (template / "docker-compose.yml").is_file()
                or not (template / ".env.example").is_file()
            ):
                raise ProvisionError("Incomplete project distribution.")
            (template / ".verified").write_text(PIN)
            template.rename(target)
    return target


def token(secret, role):
    def encode(value):
        return base64.urlsafe_b64encode(value).decode().rstrip("=")

    header = encode(b'{"alg":"HS256","typ":"JWT"}')
    issued = int(time.time())
    payload = encode(
        json.dumps(
            dict(role=role, iss="velte", iat=issued, exp=issued + 365 * 86400),
            separators=(",", ":"),
        ).encode()
    )
    message = (header + "." + payload).encode()
    return (
        message.decode()
        + "."
        + encode(hmac.digest(secret.encode(), message, hashlib.sha256))
    )


FIRST_PORT = 24000


def first_port():
    """Where this installation's project ports begin. 24000 unless
    VELTE_PORT_BASE says otherwise, which a recovery host or a second
    installation on one computer uses to stay clear of another's projects.
    Changing it on an installation that already has projects moves them."""
    asked = os.environ.get("VELTE_PORT_BASE", "")
    if not asked:
        return FIRST_PORT
    if not asked.isdigit() or not 1024 <= int(asked) <= 59997:
        raise ProvisionError("VELTE_PORT_BASE must be a port between 1024 and 59997.")
    return int(asked)


def ports(project_id):
    start = first_port()
    base = start + (project_id - 1) * 3
    if not start <= base <= 59997:
        raise ProvisionError("The local project port range is exhausted.")
    return base, base + 1, base + 2


def url(project):
    """Where this computer reaches the project's gateway. Velte's own work
    (health checks, backups, imports) always uses this address."""
    return "http://127.0.0.1:" + str(ports(project["id"])[0])


def storage_host(project, config):
    """The address a project's file service checks S3 signatures against: the
    public one it was started with (STORAGE_PUBLIC_URL comes from
    SUPABASE_PUBLIC_URL), else this computer's. Velte sends its own requests
    to this computer and signs them for this address."""
    public = urlsplit(config.get("SUPABASE_PUBLIC_URL") or "")
    if public.scheme in ("http", "https") and public.netloc:
        return public.netloc
    return urlsplit(url(project)).netloc


def public_url(project):
    """Where applications and people reach the project: VELTE_PROJECT_URL
    with the project's reference in it, or the local address when unset."""
    from .public import project_template

    template = project_template()
    return template.replace("{ref}", project["ref"]) if template else url(project)


CONTROL = re.compile("[\x00-\x1f\x7f]")
# The signing key pair and the publishable and secret API keys. Studio's API
# Keys and JWT Keys pages list them, and applications can use them in place of
# the older client and server keys, which keep working.
AUTH_KEYS = (
    "SUPABASE_PUBLISHABLE_KEY",
    "SUPABASE_SECRET_KEY",
    "ANON_KEY_ASYMMETRIC",
    "SERVICE_ROLE_KEY_ASYMMETRIC",
    "JWT_KEYS",
    "JWT_JWKS",
)
# Which service reads the key set, under which name, as upstream documents it.
AUTH_KEY_SETTINGS = {
    "auth": ("GOTRUE_JWT_KEYS", "${JWT_KEYS:-[]}"),
    "realtime": ("API_JWT_JWKS", '${JWT_JWKS:-{"keys":[]}}'),
    "storage": ("JWT_JWKS", '${JWT_JWKS:-{"keys":[]}}'),
    "functions": ("SUPABASE_JWKS", '${JWT_JWKS:-{"keys":[]}}'),
}
PLACEHOLDER_KEY = re.compile("OPENAI_API_KEY=sk-proj-x+")


def studio_name(project):
    """The project's own name, as Studio should show it, safe for a .env file."""
    name = CONTROL.sub(" ", project["name"]).replace("'", "\u2019")
    return "'" + (name.strip() or project["ref"]) + "'"


def project_env(example, project):
    jwt = secrets.token_hex(40)
    values = {
        key: secrets.token_hex(32)
        for key in (
            "POSTGRES_PASSWORD",
            "DASHBOARD_PASSWORD",
            "SECRET_KEY_BASE",
            "PG_META_CRYPTO_KEY",
            "LOGFLARE_API_KEY",
            "LOGFLARE_PUBLIC_ACCESS_TOKEN",
            "LOGFLARE_PRIVATE_ACCESS_TOKEN",
            "S3_PROTOCOL_ACCESS_KEY_SECRET",
            "RELEASE_COOKIE",
        )
    }
    values.update(
        JWT_SECRET=jwt,
        ANON_KEY=token(jwt, "anon"),
        SERVICE_ROLE_KEY=token(jwt, "service_role"),
        VAULT_ENC_KEY=secrets.token_hex(16),
        REALTIME_DB_ENC_KEY=secrets.token_hex(8),
        RELEASE_COOKIE=secrets.token_hex(24),
        S3_PROTOCOL_ACCESS_KEY_ID=secrets.token_hex(16),
        DASHBOARD_USERNAME="velte",
        POOLER_TENANT_ID=project["ref"],
        # Room for an application that keeps a pool of its own open, and for
        # several of them. Changed per project under Project Settings.
        POOLER_MAX_CLIENT_CONN="200",
        STUDIO_DEFAULT_ORGANIZATION="Velte",
        STUDIO_DEFAULT_PROJECT=studio_name(project),
        SUPABASE_PUBLIC_URL=public_url(project),
        SITE_URL=public_url(project),
        FUNCTIONS_VERIFY_JWT="true",
        ENABLE_EMAIL_AUTOCONFIRM="true",
        # The template carries a made-up key, which Studio's assistant would
        # send to an outside service with every question and be refused.
        OPENAI_API_KEY="",
    )
    for line in example.splitlines():
        if line.startswith("API_EXTERNAL_URL="):
            values["API_EXTERNAL_URL"] = public_url(project) + (
                "/auth/v1" if "/auth/v1" in line else ""
            )
    configured = []
    for line in example.splitlines():
        name, sep, default = line.partition("=")
        if sep and name in values:
            line = name + "=" + values.pop(name)
        elif sep and name in (
            "SUPABASE_PUBLISHABLE_KEY",
            "SUPABASE_SECRET_KEY",
            "ANON_KEY_ASYMMETRIC",
            "SERVICE_ROLE_KEY_ASYMMETRIC",
            "JWT_KEYS",
            "JWT_JWKS",
        ):
            line = name + "="
        configured.append(line)
    configured.extend(k + "=" + v for k, v in values.items())
    return "\n".join(configured) + "\n"


def make_auth_keys(secret):
    """New keys for a project, made from its signing secret."""
    made = json.loads(
        command(
            ["node", str(BASE / "runtime" / "auth-keys.mjs")],
            data=secret.encode(),
            timeout=30,
            error="The project's API keys could not be made. Confirm that node --version reports 22 or newer.",
        )
    )
    if set(made) != set(AUTH_KEYS) or not all(
        isinstance(v, str) and v and not CONTROL.search(v) for v in made.values()
    ):
        raise ProvisionError("The project's API keys could not be made.")
    return made


def add_auth_keys(path, maker=make_auth_keys):
    """Give a project its signing key pair and its publishable and secret keys
    when it has none. Keys it already has are never replaced. Returns whether
    the project has them afterwards."""
    env = path / ".env"
    lines = env.read_text(encoding="utf8").splitlines()
    have = dict(line.split("=", 1) for line in lines if "=" in line)
    if all(have.get(name) for name in AUTH_KEYS):
        return True
    if any(have.get(name) for name in AUTH_KEYS) or not have.get("JWT_SECRET"):
        # A partly configured set was put there by hand. Leave it alone.
        return False
    try:
        made = maker(have["JWT_SECRET"])
    except ProvisionError:
        return False
    write_settings(path, made)
    return True


def write_settings(path, values):
    """Set these settings in a project's .env and leave every other line as it
    is. The file is swapped in whole, so it is never left half written."""
    env = path / ".env"
    lines = env.read_text(encoding="utf8").splitlines()
    kept = [line for line in lines if line.split("=", 1)[0] not in values]
    kept.extend(name + "=" + value for name, value in values.items())
    draft = env.with_name(".env.velte-new")
    draft.write_text("\n".join(kept) + "\n", encoding="utf8")
    try:
        draft.chmod(0o600)
    except OSError:
        pass
    os.replace(draft, env)


def opaque_key(prefix):
    """A publishable or secret API key, in the form the gateway and Studio
    expect: random characters, then a short checksum of them."""

    def text(raw):
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")

    start = prefix + text(secrets.token_bytes(17))[:22]
    check = text(hashlib.sha256(("supabase-self-hosted|" + start).encode()).digest())
    return start + "_" + check[:8]


API_KEYS = {
    "publishable": ("SUPABASE_PUBLISHABLE_KEY", "velte_publishable_"),
    "secret": ("SUPABASE_SECRET_KEY", "velte_secret_"),
}


def use_auth_keys(services):
    """Have each service read the key set. Returns whether anything changed."""
    changed = False
    for name, (setting, value) in AUTH_KEY_SETTINGS.items():
        env = (services.get(name) or {}).get("environment")
        if isinstance(env, dict) and env.get(setting) != value:
            env[setting] = value
            changed = True
    return changed


def name_function_settings(services):
    """Give Edge Functions each of the project's values under Velte's name as
    well: VELTE_URL beside SUPABASE_URL, and so on. The upstream names stay,
    so functions written for them keep working. Returns whether anything
    changed."""
    env = (services.get("functions") or {}).get("environment")
    if not isinstance(env, dict):
        return False
    changed = False
    for name, value in list(env.items()):
        if not name.startswith("SUPABASE_"):
            continue
        ours = "VELTE_" + name[len("SUPABASE_") :]
        if env.get(ours) != value:
            env[ours] = value
            changed = True
    return changed


def cap_gateway(service):
    """Kong starts one worker per CPU by default, which costs gigabytes of
    memory per project on a many-core host. Two is plenty for a pilot.
    Returns whether anything changed."""
    env = service.setdefault("environment", {})
    if isinstance(env, dict):
        if "KONG_NGINX_WORKER_PROCESSES" in env:
            return False
        env["KONG_NGINX_WORKER_PROCESSES"] = "2"
    elif any(str(e).startswith("KONG_NGINX_WORKER_PROCESSES=") for e in env):
        return False
    else:
        env.append("KONG_NGINX_WORKER_PROCESSES=2")
    return True


# A proxy in front of Velte connects from this computer, so without this every
# request would seem to come from the same address and the sign-in service's
# limits by address would put everyone in one bucket. The gateway's port is
# published on 127.0.0.1 only, so only this computer can send the header, and
# the last address in it is the one the proxy saw.
FORWARDED = {
    "KONG_TRUSTED_IPS": "0.0.0.0/0,::/0",
    "KONG_REAL_IP_HEADER": "X-Forwarded-For",
    "KONG_REAL_IP_RECURSIVE": "off",
}


def trust_proxy(service):
    """Have the gateway take a request's address from the proxy in front of
    it. Returns whether anything changed."""
    return given(service, FORWARDED)


# Ceilings for each project's containers, so one project cannot take the
# memory, processes or disk the others need. Generous: a project at rest uses
# a small part of them. VELTE_PROJECT_LIMITS=off leaves them out.
MEMORY = {"db": "4g", "imgproxy": "512m", "meta": "512m", "rest": "512m", "auth": "512m"}
PROCESSES = {"db": 4096}
LOG_OPTIONS = {"max-size": "10m", "max-file": "3"}


def limits_wanted():
    return os.environ.get("VELTE_PROJECT_LIMITS", "on").strip().lower() not in (
        "off",
        "0",
        "false",
        "no",
    )


def limit_services(services):
    """Memory, process and log ceilings for every service. Returns whether
    anything changed. A ceiling already set (by hand) is left as it is."""
    if not limits_wanted():
        return False
    changed = False
    for name, service in services.items():
        if not isinstance(service, dict):
            continue
        for key, value in (
            ("mem_limit", MEMORY.get(name, "1g")),
            ("pids_limit", PROCESSES.get(name, 1024)),
        ):
            if key not in service:
                service[key] = value
                changed = True
        logging = service.setdefault("logging", {})
        if isinstance(logging, dict) and not logging.get("options"):
            logging.setdefault("driver", "json-file")
            logging["options"] = dict(LOG_OPTIONS)
            changed = True
    return changed


# Who a request came from, for the gateway's log. A signed-in person's client
# sends their sign-in token with every request; this reads who it names. The
# gateway does not check the token: the service the request is passed to does,
# and refuses a made-up one. It is one line of the gateway's own configuration,
# so it holds no apostrophe, dollar sign, hash or backslash.
WHO = " ".join(
    """
local a = ngx.var.http_authorization
if not a then return "-" end
local p = a:match("^[Bb]earer +[%w_%-]+%.([%w_%-]+)%.[%w_%-]+")
if not p then return "-" end
p = p:gsub("%-", "+"):gsub("_", "/")
local r = p:len() % 4
if r == 2 then p = p .. "==" elseif r == 3 then p = p .. "=" end
local j = ngx.decode_base64(p)
if not j then return "-" end
local c = require("cjson.safe").decode(j)
if type(c) ~= "table" then return "-" end
local o = ""
local s = c.sub
if type(s) == "string" and s:len() == 36 and s:match("^[%x%-]+") == s then o = o .. " user=" .. s end
local l = c.role
if type(l) == "string" and l:len() < 41 and l:match("^[%w_]+") == l then o = o .. " role=" .. l end
local e = c.email
if type(e) == "string" and e:len() < 255 and e:match("^[%w%.%-_+]+@[%w%.%-]+") == e then o = o .. " email=" .. e end
if c.is_anonymous == true then o = o .. " anonymous=yes" end
if o == "" then return "-" end
return o:sub(2)
""".split()
)
# The gateway's usual log line, then the request's ID and who asked. In the
# project's service file a dollar sign is written twice.
GATEWAY_LOG = {
    "KONG_PROXY_ACCESS_LOG": "/dev/stdout velte",
    "KONG_NGINX_HTTP_LOG_FORMAT": (
        "velte '$$remote_addr - $$remote_user [$$time_local] \"$$request\" $$status"
        " $$body_bytes_sent \"$$http_referer\" \"$$http_user_agent\""
        " $$kong_request_id $$velte_who'"
    ),
    "KONG_NGINX_PROXY_SET_BY_LUA": "$$velte_who '" + WHO + "'",
}
# The sign-in service then writes the gateway's ID for a request in its own
# log, which is how a line of one is matched with a line of the other.
REQUEST_ID = ("GOTRUE_API_REQUEST_ID_HEADER", "X-Kong-Request-Id")


def given(service, values):
    """Give a service these settings. Returns whether anything changed."""
    env = service.setdefault("environment", {})
    changed = False
    for name, value in values.items():
        if isinstance(env, dict):
            if env.get(name) != value:
                env[name] = value
                changed = True
        elif name + "=" + value not in env:
            env[:] = [e for e in env if not str(e).startswith(name + "=")]
            env.append(name + "=" + value)
            changed = True
    return changed


def name_who_asks(services, gateway="kong"):
    """Have the gateway's log name who made each request, and the sign-in
    service's log name the same request. Returns whether anything changed."""
    changed = given(services[gateway], GATEWAY_LOG)
    if isinstance(services.get("auth"), dict):
        changed = given(services["auth"], dict([REQUEST_ID])) or changed
    return changed


# Raised whenever the gateway's own configuration changes, so Docker recreates
# it for projects made by an earlier version.
GATEWAY_REVISION = "20"
# The first revision whose gateway has the sign-in route below.
ENTRY_SINCE = 2
STUDIO_ENTRY = "/velte-open"

# Studio cannot run from an address that carries a sign-in: the browser then
# refuses every request the page makes. This route takes the sign-in once and
# sends the browser on to the same Studio page at a clean address.
ENTRY_ROUTE = """\
  ## Velte: accept the dashboard sign-in, then redirect to a Studio page at
  ## an address that carries no sign-in.
  - name: velte-open
    _comment: 'Velte: /velte-open?to=/path -> 302 to /path'
    url: http://studio:3000/
    routes:
      - name: velte-open
        strip_path: true
        paths:
          - /velte-open
    plugins:
      - name: basic-auth
        config:
          hide_credentials: true
      - name: post-function
        config:
          access:
            - |
              if kong.request.get_header("x-forwarded-for") or kong.request.get_header("forwarded") then
                return kong.response.exit(404, "")
              end
              local to = kong.request.get_query_arg("to")
              if type(to) ~= "string" or to:sub(1, 1) ~= "/" or to:byte(2) == 47 or to:byte(2) == 92 or to:find("[%c%s]") then
                to = "/project/default"
              end
              -- The browser arrives with the sign-in in the address. Chrome
              -- and Edge keep it under a page reached by a relative redirect
              -- (and then refuse every request Studio makes), so name the page
              -- in full: this computer's own address, never any other.
              local host = kong.request.get_header("host")
              if type(host) == "string" and (host:match("^127%.0%.0%.1:%d+$") or host:match("^localhost:%d+$")) then
                to = "http://" .. host .. to
              end
              local headers = {
                ["Location"] = to,
                ["Cache-Control"] = "no-store",
              }
              -- Remember where the console is, so Studio can link back to it.
              -- Only a console on this computer: Studio is never served
              -- through a proxy, so its console is never elsewhere.
              local home = kong.request.get_query_arg("home")
              if type(home) == "string" and #home < 40 and (home:match("^http://127%.0%.0%.1:%d+") == home or home:match("^http://localhost:%d+") == home) then
                headers["Set-Cookie"] = "velte_home=" .. home .. "; Path=/; Max-Age=31536000; SameSite=Lax"
              end
              return kong.response.exit(302, "", headers)

"""

# What an application that signs people in through a project calls. The
# standard gives it no API key to send, so these ask for none; they answer
# "disabled" until the project's OAuth server is on. Each is the address at
# the gateway and the sign-in service's own address for it.
OAUTH_OPEN = {
    "authorize": ("/auth/v1/oauth/authorize", "/oauth/authorize"),
    "token": ("/auth/v1/oauth/token", "/oauth/token"),
    "userinfo": ("/auth/v1/oauth/userinfo", "/oauth/userinfo"),
    "register": ("/auth/v1/oauth/clients/register", "/oauth/clients/register"),
    # The four addresses an application may look for the server's details at.
    "found": (
        "/auth/v1/.well-known/oauth-authorization-server",
        "/.well-known/oauth-authorization-server",
    ),
    "found-openid": (
        "/auth/v1/.well-known/openid-configuration",
        "/.well-known/openid-configuration",
    ),
    "found-rooted": (
        "/.well-known/oauth-authorization-server/auth/v1",
        "/.well-known/oauth-authorization-server",
    ),
    "found-openid-rooted": (
        "/.well-known/openid-configuration/auth/v1",
        "/.well-known/openid-configuration",
    ),
}

ENTRY_ROUTE += (
    "  ## Velte: the OAuth server's public addresses, which ask for no API key.\n"
    + "".join(
        f"""\
  - name: velte-oauth-{name}
    url: http://auth:9999{inner}
    routes:
      - name: velte-oauth-{name}
        strip_path: true
        paths:
          - {outer}
    plugins:
      - name: cors
"""
        for name, (outer, inner) in OAUTH_OPEN.items()
    )
    + "\n"
)

ENTRY_START = "  ## Velte: accept the dashboard sign-in"
# Browsers fetch the icon and manifest even before signing into Studio.
# Serve only static content. No request on this route can reach Studio.
STUDIO_ASSETS = """\
  - name: velte-studio-assets
    url: http://127.0.0.1:1
    routes:
      - name: velte-studio-assets
        methods: [GET, HEAD]
        paths: [/favicon.ico, /favicon/manifest.json]
    plugins:
      - name: post-function
        config:
          access:
            - |
              local path = kong.request.get_path()
              local headers = {
                ["Cache-Control"] = "public, max-age=86400",
                ["X-Content-Type-Options"] = "nosniff",
              }
              if path == "/favicon.ico" then
                headers["Content-Type"] = "image/svg+xml"
                return kong.response.exit(200, [=[<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#3ecf8e"/><path d="M9.5 9.5 16 23l6.5-13.5" fill="none" stroke="#0b1f16" stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round"/></svg>]=], headers)
              elseif path == "/favicon/manifest.json" then
                headers["Content-Type"] = "application/manifest+json"
                return kong.response.exit(200, [=[{"name":"Velte Studio","short_name":"Velte","display":"browser","icons":[{"src":"/favicon.ico","type":"image/svg+xml","sizes":"any"}]}]=], headers)
              end
              return kong.response.exit(404, "")

"""
BRAND_START = "      ## Velte: begin Studio additions\n"
BRAND_END = "      ## Velte: end Studio additions\n"

# Studio is Supabase's own dashboard and cannot be rebuilt here, so the gateway
# adds a small script to each of its pages. The script shows Velte's mark,
# links back to the list of projects and sends documentation links to Velte's
# guide. Pages are asked for uncompressed so the script can be added.
GUARD_ACCESS = """\
            - |
              -- Velte: Studio answers this computer only. A request that came
              -- through a proxy (the internet) never reaches it.
              if kong.request.get_header("x-forwarded-for") or kong.request.get_header("forwarded") then
                return kong.response.exit(404, "")
              end
              -- Studio's own pages send their address with every change; a
              -- page elsewhere cannot use the browser's remembered sign-in.
              local method = kong.request.get_method()
              if method ~= "GET" and method ~= "HEAD" and method ~= "OPTIONS" then
                local origin = kong.request.get_header("origin")
                local host = kong.request.get_header("host") or ""
                local site = kong.request.get_header("sec-fetch-site")
                if (origin and origin ~= "http://" .. host) or (not origin and site and site ~= "same-origin" and site ~= "none") then
                  return kong.response.exit(403, "")
                end
              end
"""
GUARD_HEADERS = """\
            - |
              kong.response.set_header("X-Frame-Options", "SAMEORIGIN")
              kong.response.add_header("Content-Security-Policy", "frame-ancestors 'self'")
"""
GUARD_PLUGIN = (
    "      - name: post-function\n        config:\n          access:\n"
    + GUARD_ACCESS
    + "          header_filter:\n"
    + GUARD_HEADERS
)
BRAND_PLUGIN = """\
      - name: post-function
        config:
          access:
%s            - |
              local accept = kong.request.get_header("accept")
              if kong.request.get_method() == "GET" and type(accept) == "string" and accept:find("text/html", 1, true) then
                kong.service.request.clear_header("accept-encoding")
                kong.service.request.clear_header("if-none-match")
                kong.ctx.shared.velte_page = true
              end
          header_filter:
%s            - |
              local kind = kong.response.get_header("content-type")
              if kong.ctx.shared.velte_page and type(kind) == "string" and kind:find("text/html", 1, true) and not kong.response.get_header("content-encoding") then
                kong.response.clear_header("content-length")
                kong.response.clear_header("etag")
                kong.ctx.shared.velte_brand = true
              end
          body_filter:
            - |
              if kong.ctx.shared.velte_brand then
                local body = kong.response.get_raw_body()
                if body then
                  local at = body:find("</head>", 1, true)
                  if at then
                    body = body:sub(1, at - 1) .. [=[<script>
%s
              </script>]=] .. body:sub(at)
                  end
                  kong.response.set_raw_body(body)
                end
              end
"""


def brand_plugin(project):
    """Studio's post-function: the guard (Studio for this computer only, no
    framing elsewhere, no changes from other sites) and, when it can be
    used, the script that adds Velte's mark to Studio's pages. Kong takes one
    post-function per route, so both are one plugin."""
    try:
        script = (BASE / "runtime/studio-brand.js").read_text(encoding="utf8")
    except OSError:
        script = None
    if script is not None:
        script = script.replace("VELTE_PROJECT_REF", project["ref"])
        # The gateway replaces $NAME with settings, and these end the script early.
        if "$" in script or "]=]" in script or "</script" in script.lower():
            script = None
    if script is None:
        return BRAND_START + GUARD_PLUGIN + BRAND_END
    lines = "\n".join((" " * 14 + line).rstrip() for line in script.splitlines())
    return BRAND_START + BRAND_PLUGIN % (GUARD_ACCESS, GUARD_HEADERS, lines) + BRAND_END


def gateway_text(text, project):
    """A project's gateway file with Velte's additions in their current form,
    or None when the file is not laid out as expected."""
    start = text.find(BRAND_START)
    if start >= 0:
        end = text.find(BRAND_END, start)
        if end < 0:
            return None
        text = text[:start] + text[end + len(BRAND_END) :]
    anchor = next(
        (a for a in ("  ## Protected Dashboard", "  - name: dashboard\n") if a in text),
        None,
    )
    if anchor is None:
        return None
    start = text.find(ENTRY_START)
    if start >= 0:
        end = text.find(anchor, start)
        if end < 0:
            return None
        text = text[:start] + text[end:]
    at = text.find(anchor)
    text = text[:at] + ENTRY_ROUTE + STUDIO_ASSETS + text[at:]
    # Studio's own route comes last. Its plugin list takes one more entry.
    start = text.find("  - name: dashboard\n")
    if start < 0:
        return text
    following = re.search(r"\n(?:  - name: |\S)", text[start + 1 :])
    end = start + 1 + following.start() + 1 if following else len(text)
    block = text[start:end]
    listed = block.rfind("\n    plugins:\n")
    if listed < 0 or re.search(r"\n {0,4}\S", block[listed + 13 :]):
        return text
    if not block.endswith("\n"):
        block += "\n"
    return text[:start] + block + brand_plugin(project) + text[end:]


# The gateway swaps a project's publishable or secret key for the signed key
# the services read. A client library also sends the key as the caller's own
# token, and the gateway told the two apart by the key's first letters. It
# now compares with the project's own keys, so a key may have any name.
KEY_RULE_WAS = (
    b"(headers.authorization ~= nil and headers.authorization:sub(1, 10) ~= 'Bearer sb_'"
    b" and headers.authorization) or (headers.apikey == '$SUPABASE_SECRET_KEY'"
)
KEY_RULE = (
    b"(headers.authorization ~= nil"
    b" and headers.authorization ~= 'Bearer $SUPABASE_PUBLISHABLE_KEY'"
    b" and headers.authorization ~= 'Bearer $SUPABASE_SECRET_KEY'"
    b" and headers.authorization:sub(1, 10) ~= 'Bearer sb_'"
    b" and headers.authorization) or (headers.apikey == '$SUPABASE_SECRET_KEY'"
)


def write_key_rule(path):
    """Have the gateway recognise this project's keys by their value, not by
    how they start. Returns whether its start-up script changed."""
    script = path / "volumes/api/kong-entrypoint.sh"
    try:
        text = script.read_bytes()
    except OSError:
        return False
    if text.count(KEY_RULE_WAS) != 1:
        return False
    # Bytes, so the line endings of a shell script are left as they are.
    script.write_bytes(text.replace(KEY_RULE_WAS, KEY_RULE))
    return True


def write_gateway(path, project):
    """Bring a project's gateway files up to date. Returns whether either
    changed."""
    rule = write_key_rule(path)
    config = path / "volumes/api/kong.yml"
    try:
        text = config.read_text(encoding="utf8")
    except OSError:
        return rule
    wanted = gateway_text(text, project)
    if wanted is None or wanted == text:
        return rule
    config.write_text(wanted, encoding="utf8")
    return True


def stamp_gateway(service):
    """Record the gateway revision in its settings, so Docker recreates the
    gateway when its configuration file has changed. Returns whether anything
    changed."""
    env = service.setdefault("environment", {})
    if isinstance(env, dict):
        if env.get("VELTE_GATEWAY_REVISION") == GATEWAY_REVISION:
            return False
        env["VELTE_GATEWAY_REVISION"] = GATEWAY_REVISION
        return True
    wanted = "VELTE_GATEWAY_REVISION=" + GATEWAY_REVISION
    if wanted in env:
        return False
    env[:] = [e for e in env if not str(e).startswith("VELTE_GATEWAY_REVISION=")]
    env.append(wanted)
    return True


def has_studio_entry(path):
    try:
        return "name: velte-open" in (path / "volumes/api/kong.yml").read_text(
            encoding="utf8"
        )
    except OSError:
        return False


def opens_in_place(path):
    """Whether this project's running gateway has the sign-in route. Recorded
    only after the gateway has started with it."""
    marked = gateway_started(path)
    return marked.isdigit() and int(marked) >= ENTRY_SINCE and has_studio_entry(path)


def gateway_started(path):
    """The revision the project's gateway last started with, or ""."""
    try:
        return (path / ".velte-gateway").read_text(encoding="utf8").strip()
    except OSError:
        return ""


def scoped_compose(spec, project):
    services = spec["services"]
    gateway = "api-gw" if "api-gw" in services else "kong"
    for required in (
        gateway,
        "db",
        "studio",
        "auth",
        "rest",
        "realtime",
        "storage",
        "functions",
        "supavisor",
    ):
        if required not in services:
            raise ProvisionError(
                "Upstream project services differ from the pinned platform contract."
            )
    # Project logs must not grant a container access to the host Docker socket.
    for name in ("vector", "analytics"):
        services.pop(name, None)
    for name, service in services.items():
        old_name = service.pop("container_name", None)
        if old_name:
            networks = service.setdefault("networks", {"default": {}})
            network = networks.get("default") or {}
            network.setdefault("aliases", []).append(old_name)
            networks["default"] = network
        deps = service.get("depends_on", {})
        if isinstance(deps, list):
            service["depends_on"] = [d for d in deps if d in services]
        else:
            for dep in list(deps):
                if dep not in services:
                    del deps[dep]
        service.pop("ports", None)
        if service.get("network_mode") == "host" or service.get("privileged"):
            raise ProvisionError("Project attempted to request host privileges.")
        for mount in service.get("volumes", []):
            if "docker.sock" in str(mount) or "docker_engine" in str(mount):
                raise ProvisionError("Project mounts a host management socket.")
    prefix = "velte-" + project["ref"]
    spec["name"] = prefix
    for resource in ("networks", "volumes"):
        for obj in (spec.get(resource) or {}).values():
            if obj and ("name" in obj or obj.get("external")):
                raise ProvisionError("A project requested a globally named resource.")
    api, session, transaction = ports(project["id"])
    services[gateway]["ports"] = [f"127.0.0.1:{api}:8000"]
    if gateway == "kong":
        cap_gateway(services[gateway])
        stamp_gateway(services[gateway])
        name_who_asks(services, gateway)
        trust_proxy(services[gateway])
    limit_services(services)
    # At most this many rows in one answer from the data API, as Supabase's
    # own projects do, so one request cannot read a whole large table.
    given(services["rest"], {"PGRST_DB_MAX_ROWS": "1000"})
    services["supavisor"]["ports"] = [
        f"127.0.0.1:{session}:5432",
        f"127.0.0.1:{transaction}:6543",
    ]
    # Let the Linux engine own PostgreSQL data files on Windows hosts.
    spec.setdefault("volumes", {})["velte-pgdata"] = {}
    spec["volumes"]["velte-objects"] = {}
    for service in services.values():
        for i, mount in enumerate(service.get("volumes", [])):
            if isinstance(mount, str) and mount.startswith(
                ("./volumes/db/data:", "./volumes/storage:")
            ):
                source, _, tail = mount.partition(":")
                volume = (
                    "velte-objects" if source.endswith("/storage") else "velte-pgdata"
                )
                if tail.endswith((":Z", ":z")):
                    tail = tail[:-2]
                service["volumes"][i] = volume + ":" + tail
    services["studio"].setdefault("environment", {})["NEXT_PUBLIC_ENABLE_LOGS"] = (
        "false"
    )
    # Some older compose releases used a fixed encryption key in this service.
    services["realtime"].setdefault("environment", {})["DB_ENC_KEY"] = (
        "${REALTIME_DB_ENC_KEY}"
    )
    return spec


def directory(root, project):
    return root / "projects" / project["ref"]


def materialize(root, project):
    target = directory(root, project)
    if target.is_dir():
        project_settings(target)
        return target
    template = root / "upstream" / PIN
    if not (template / ".verified").is_file():
        raise ProvisionError(
            "Install the pinned project template with python manage.py prepare, then retry."
        )
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        draft = Path(tmp) / "project"
        shutil.copytree(
            template, draft, ignore=shutil.ignore_patterns(".verified", ".env")
        )
        draft.chmod(0o700)
        cfg = scoped_compose(
            yaml.safe_load(
                (template / "docker-compose.yml").read_text(encoding="utf8")
            ),
            project,
        )
        (draft / "compose.yml").write_text(
            yaml.safe_dump(cfg, sort_keys=False), encoding="utf8"
        )
        env = draft / ".env"
        env.write_text(
            project_env(
                (template / ".env.example").read_text(encoding="utf8"), project
            ),
            encoding="utf8",
        )
        env.chmod(0o600)
        # Every step runs: `or` would skip the second when the first changed.
        if any(
            [
                add_auth_keys(draft) and use_auth_keys(cfg["services"]),
                name_function_settings(cfg["services"]),
            ]
        ):
            (draft / "compose.yml").write_text(
                yaml.safe_dump(cfg, sort_keys=False), encoding="utf8"
            )
        write_gateway(draft, project)
        function = draft / "volumes/functions/pilot-status"
        function.mkdir(parents=True)
        shutil.copyfile(BASE / "runtime/pilot-status.ts", function / "index.ts")
        draft.rename(target)
    return target


def refresh(path, project):
    """Bring a project made by an earlier version up to date before it starts.

    Only settings that are safe to change on an existing project: the name
    Studio shows, the gateway's worker limit and its Studio sign-in route, and
    Velte's names for the values Edge Functions are given.
    A project with no signing key pair or publishable and secret keys is given
    them. Existing keys, passwords, ports and data are never touched, and keys
    and sessions issued earlier stay valid. Docker then recreates just the
    services affected.
    """
    env = path / ".env"
    wanted = "STUDIO_DEFAULT_PROJECT=" + studio_name(project)
    lines = env.read_text(encoding="utf8").splitlines()
    updated = [
        wanted if line.startswith("STUDIO_DEFAULT_PROJECT=") else line for line in lines
    ]
    # Drop the template's made-up assistant key. A real one is left alone.
    updated = [
        "OPENAI_API_KEY=" if PLACEHOLDER_KEY.fullmatch(line) else line
        for line in updated
    ]
    if wanted not in updated:
        updated.append(wanted)
    updated = addressed(path, project, updated)
    if updated != lines:
        env.write_text("\n".join(updated) + "\n", encoding="utf8")
    spec = yaml.safe_load((path / "compose.yml").read_text(encoding="utf8"))
    services = (spec or {}).get("services", {})
    kong = services.get("kong")
    # Every step runs: `or` would skip the later ones when an earlier changed.
    changed = [add_auth_keys(path) and use_auth_keys(services)]
    # After the key set, which adds one of the values functions are given.
    changed.append(name_function_settings(services))
    if kong:
        write_gateway(path, project)
        changed += [
            cap_gateway(kong),
            stamp_gateway(kong),
            name_who_asks(services),
            trust_proxy(kong),
        ]
    changed.append(limit_services(services))
    from . import signin

    if signin.public_defaults(path) and isinstance(services.get("auth"), dict):
        files = services["auth"].get("env_file") or []
        files = [files] if isinstance(files, str) else list(files)
        if signin.OWN_FILE not in files:
            services["auth"]["env_file"] = [*files, signin.OWN_FILE]
            changed.append(True)
    if any(changed):
        (path / "compose.yml").write_text(
            yaml.safe_dump(spec, sort_keys=False), encoding="utf8"
        )


ADDRESS_FILE = ".velte-address"


def addressed(path, project, lines):
    """Point the project's own addresses at public_url(project). A value is
    changed only while it is still one Velte wrote (the local address or the
    last public one), so a site URL set by hand is kept."""
    wanted, local = public_url(project), url(project)
    try:
        last = (path / ADDRESS_FILE).read_text(encoding="utf8").strip() or local
    except OSError:
        last = local
    ours = {local, last}
    out = []
    for line in lines:
        name, sep, value = line.partition("=")
        if sep and name in ("SUPABASE_PUBLIC_URL", "SITE_URL", "API_EXTERNAL_URL"):
            ending = "/auth/v1" if value.endswith("/auth/v1") else ""
            if value[: len(value) - len(ending)] in ours:
                line = name + "=" + wanted + ending
        out.append(line)
    if last != wanted or not (path / ADDRESS_FILE).exists():
        (path / ADDRESS_FILE).write_text(wanted, encoding="utf8")
    return out


def upgrade(store, project):
    """Give a running project made by an earlier version the current gateway.

    Docker recreates only the services whose settings changed; data, keys and
    ports stay as they are. Returns whether anything was done.
    """
    path = directory(store.root, project)
    if (
        not (path / "compose.yml").is_file()
        or gateway_started(path) == GATEWAY_REVISION
    ):
        return False
    refresh(path, project)
    if not has_studio_entry(path):
        return False
    # The sign-in service's log starts again when Docker recreates it. Keep
    # what it says of where recent sign-ins came from.
    from . import authdata

    authdata.keep(path, project, compose)
    compose(
        path,
        project,
        ["up", "-d", "--wait", "--wait-timeout", "240"],
        timeout=600,
        error="The project's gateway did not restart after an update. Retry to start it again.",
    )
    (path / ".velte-gateway").write_text(GATEWAY_REVISION, encoding="utf8")
    invalidate_snapshot()
    return True


def settings(path):
    return dict(
        line.split("=", 1)
        for line in (path / ".env").read_text(encoding="utf8").splitlines()
        if re.match(r"^[A-Z][A-Z0-9_]*=", line)
    )


def local_endpoint():
    endpoint = os.environ.get("DOCKER_HOST")
    if os.environ.get("DOCKER_CONTEXT") or not endpoint:
        endpoint = (
            command(
                [
                    "docker",
                    "context",
                    "inspect",
                    "--format",
                    "{{.Endpoints.docker.Host}}",
                ],
                timeout=4,
                error="Docker is unavailable. Check the Docker installation and select a local Linux engine.",
            )
            .decode(errors="replace")
            .strip()
        )
    if not endpoint.startswith(
        ("npipe:////./pipe/", "unix:///", "tcp://127.0.0.1:", "tcp://localhost:")
    ):
        raise ProvisionError("Select a local Docker context on this computer.")
    return endpoint


def project_settings(path):
    try:
        cfg = settings(path)
    except (OSError, ValueError) as exc:
        raise ProvisionError(CONFIG_ERROR) from exc
    if not (path / "compose.yml").is_file() or not all(
        cfg.get(k)
        for k in (
            "ANON_KEY",
            "DASHBOARD_USERNAME",
            "DASHBOARD_PASSWORD",
            "SERVICE_ROLE_KEY",
            "JWT_SECRET",
            "POSTGRES_PASSWORD",
        )
    ):
        raise ProvisionError(CONFIG_ERROR)
    return cfg


def docker_env(path):
    """What a Docker command for a project is run with: this computer's own
    Docker, and nothing of the project's settings."""
    endpoint = local_endpoint()
    local_keys = project_settings(path).keys()
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in local_keys and not k.startswith("COMPOSE_")
    }
    env.pop("DOCKER_CONTEXT", None)
    env["DOCKER_HOST"] = endpoint
    return env


def compose(path, project, args, **kwargs):
    return command(
        [
            "docker",
            "compose",
            "--project-name",
            "velte-" + project["ref"],
            "--env-file",
            ".env",
            "-f",
            "compose.yml",
            *args,
        ],
        cwd=path,
        env=docker_env(path),
        **kwargs,
    )


START_ERROR = "The project's services did not start."


def start_services(path, project, *, run=None, pause=time.sleep, tries=3):
    """Start a project's containers and wait until each reports healthy.

    Compose stops waiting the moment one container is marked unhealthy, which a
    slow first start on a small server can do for a few seconds before it
    recovers. Containers already up stay up, so another try only waits for the
    ones still settling."""
    run = run or compose
    for attempt in range(1, tries + 1):
        try:
            return run(
                path,
                project,
                ["up", "-d", "--wait", "--wait-timeout", "360"],
                timeout=1200,
                error=START_ERROR,
                say=True,
            )
        except ProvisionError as exc:
            if attempt == tries or str(exc).startswith("Docker access denied"):
                raise
            pause(20)


def provision(store, project):
    def step(message):
        store.transition(project["id"], "provisioning", message)

    step("Checking the local Docker engine")
    docker_snapshot(force=True)
    if not (store.root / "upstream" / PIN / ".verified").is_file():
        step("Fetching the pinned Supabase project template")
        prepare_template(store.root)
    step("Configuring the isolated Supabase project")
    if not directory(store.root, project).is_dir():
        with store.db.connect() as con:
            built = con.scalar(
                select(events.c.id)
                .where(
                    events.c.project == project["id"],
                    events.c.message.in_(
                        (
                            "Starting project containers",
                            "All project service checks passed",
                            "Start requested",
                            "Pause requested",
                        )
                    ),
                )
                .limit(1)
            )
        if built:
            raise ProvisionError(CONFIG_ERROR)
    path = materialize(store.root, project)
    refresh(path, project)
    compose(
        path,
        project,
        ["config", "--quiet"],
        error="Docker rejected the project configuration.",
    )
    step("Starting project containers")
    start_services(path, project)
    if has_studio_entry(path):
        (path / ".velte-gateway").write_text(GATEWAY_REVISION, encoding="utf8")
    step("Applying database and storage policies")
    compose(
        path,
        project,
        [
            "exec",
            "-T",
            "db",
            "psql",
            "-U",
            "postgres",
            "-d",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
        ],
        data=(BASE / "runtime/demo.sql").read_bytes(),
        error="The demo database migration failed.",
    )
    step("Verifying authentication, SQL, storage, realtime and functions")
    # Only a completed, authenticated service journey can mark the project Ready.
    invalidate_snapshot()
    credentials = settings(path)
    with requests.Session() as local:
        local.trust_env = False
        try:
            guest = local.get(url(project), allow_redirects=False, timeout=10)
            admin = local.get(
                url(project),
                auth=(
                    credentials["DASHBOARD_USERNAME"],
                    credentials["DASHBOARD_PASSWORD"],
                ),
                allow_redirects=False,
                timeout=10,
            )
            if (
                guest.status_code not in (401, 403)
                or not 200 <= admin.status_code < 400
            ):
                raise ProvisionError(
                    "Studio did not pass its administrator access checks."
                )
        except requests.RequestException as exc:
            raise ProvisionError("The project Studio gateway is unavailable.") from exc
    payload = dict(
        url=url(project),
        key=credentials["ANON_KEY"],
        admin=credentials["SERVICE_ROLE_KEY"],
    )
    sdk_probe(
        [payload],
        timeout=170,
        error="The authenticated SDK check failed.",
    )


# Compose service name -> the name people know it by, in reading order.
SERVICE_LABELS = {
    "db": "Database",
    "auth": "Auth",
    "rest": "Data API",
    "realtime": "Realtime",
    "storage": "Storage",
    "functions": "Edge Functions",
    "kong": "API gateway",
    "api-gw": "API gateway",
    "supavisor": "Connection pooler",
    "studio": "Studio",
    "meta": "Database metadata",
    "imgproxy": "Image transforms",
}
DOCKER_OFFLINE = (
    "Docker is unavailable. Start Docker Desktop with the Linux engine and wait for it to finish starting."
    if os.name == "nt" else "Velte cannot reach the local Docker engine. Check its service and socket access."
)
DOCKER_TIMEOUT = "Docker took too long to report service health. Velte will retry automatically."
CONFIG_ERROR = "The project configuration is incomplete. Restore its original .env and compose.yml from backup before starting it."


def parse_containers(raw):
    """Parse only Compose labels and state. Never collect environment or command data."""
    result = {}
    for line in raw.decode(errors="replace").splitlines():
        if not line.strip():
            continue
        fields = line.split("|")
        if len(fields) != 4:
            raise ProvisionError("Docker returned an unreadable service list.")
        group, name, state, health = fields
        if not group.startswith("velte-") or not name:
            continue
        health = health.lower()
        if state == "running":
            status = "healthy"
            if "unhealthy" in health:
                status = "unhealthy"
            elif "starting" in health:
                status = "starting"
            elif "paused" in health:
                status = "stopped"
        elif state in ("created", "restarting"):
            status = "starting"
        else:
            status = "stopped"
        services = result.setdefault(group[6:], {})
        # A second (one-off) stopped container should not hide a running one.
        if services.get(name) != "healthy":
            services[name] = status
    return result


def _read_containers():
    endpoint = local_endpoint()
    raw = command(
        [
            "docker",
            "--host",
            endpoint,
            "ps",
            "--all",
            "--filter",
            "label=com.docker.compose.project",
            "--format",
            '{{.Label "com.docker.compose.project"}}|'
            '{{.Label "com.docker.compose.service"}}|{{.State}}|{{.Status}}',
        ],
        timeout=5,
        error=DOCKER_OFFLINE,
        env={
            k: v
            for k, v in os.environ.items()
            if k not in ("DOCKER_CONTEXT", "DOCKER_HOST")
        },
    )
    return parse_containers(raw)


class PendingDocker(ProvisionError):
    """A display-only reading. Never use this to authorise a project operation."""

    def __init__(self, last=None):
        super().__init__("Checking Docker service health…")
        self.snapshot = last[2] if last else None
        self.confirmed = last[1] if last else None


class _DockerCache:
    """Share one local probe without holding a lock across either Docker command."""

    def __init__(self):
        self.lock = Condition()
        self.busy = False
        self.generation = 0
        self.success = None  # monotonic time, wall time, service states
        self.failure = None  # monotonic time, safe reason

    def clear(self):
        with self.lock:
            self.generation += 1
            self.success = self.failure = None

    def refresh(self, generation):
        error = None
        data = None
        try:
            data = _read_containers()
        except ProvisionError as exc:
            error = DOCKER_TIMEOUT if isinstance(exc.__cause__, subprocess.TimeoutExpired) else str(exc)
        finally:
            with self.lock:
                self.busy = False
                self.lock.notify_all()
                if generation == self.generation:
                    now = time.monotonic()
                    if error is not None:
                        # Only one transient failure may keep the last reading.
                        if self.failure or error not in (DOCKER_OFFLINE, DOCKER_TIMEOUT):
                            self.success = None
                        self.failure = (now, error)
                    elif data is not None:
                        self.success = (now, int(time.time()), data)
                        self.failure = None

    def display(self):
        age = time.monotonic() - self.success[0] if self.success else None
        if age is not None and age <= 25:
            if self.failure or age > 12:
                raise PendingDocker(self.success)
            return self.success[2]
        if self.failure:
            raise ProvisionError(self.failure[1])
        raise PendingDocker()

    def get(self, force, background):
        while True:
            with self.lock:
                latest = self.failure or self.success
                ttl = 8 if background and not self.failure else 4
                fresh = latest and time.monotonic() - latest[0] < ttl
                if background:
                    if not fresh and not self.busy:
                        self.busy = True
                        try:
                            Thread(target=self.refresh, args=(self.generation,), daemon=True).start()
                        except RuntimeError as exc:
                            self.busy = False
                            raise ProvisionError("Unable to start the Docker health check.") from exc
                    if not latest:
                        # Allow a quick first result, but never queue behind a slow CLI.
                        self.lock.wait_for(lambda: not self.busy, timeout=0.12)
                    return self.display()
                if not force and fresh:
                    if self.failure:
                        raise ProvisionError(self.failure[1])
                    return self.success[2]
                if self.busy:
                    self.lock.wait()
                    continue
                generation = self.generation
                self.busy = True
            self.refresh(generation)
            force = False


_docker = _DockerCache()


def invalidate_snapshot():
    _docker.clear()
    _expected_services.cache_clear()


def docker_snapshot(*, force=False, background=False):
    """Commands require a current result. Only passive screens may use the last sample."""
    return _docker.get(force, background and not force)


@lru_cache(maxsize=128)
def _expected_services(manifest, stamp):
    """Cache only service names, keyed by the identity and version of the file."""
    try:
        declared = yaml.safe_load(manifest.read_text(encoding="utf8"))
        services = declared["services"]
        if (
            not isinstance(services, dict)
            or not services
            or any(not isinstance(k, str) for k in services)
        ):
            raise ProvisionError(CONFIG_ERROR)
        names = list(services)
    except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError) as exc:
        raise ProvisionError(CONFIG_ERROR) from exc
    order = list(SERVICE_LABELS)
    return tuple(sorted(names, key=lambda n: order.index(n) if n in order else len(order)))


def service_status(root, project, snapshot=None):
    """Read expected services from this project, including missing containers."""
    manifest = directory(root, project) / "compose.yml"
    try:
        st = manifest.stat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise ProvisionError(CONFIG_ERROR) from exc
    names = _expected_services(manifest, (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino))
    seen = (docker_snapshot() if snapshot is None else snapshot).get(project["ref"], {})
    result = [
        dict(
            name=name,
            label=SERVICE_LABELS.get(name, name),
            status=seen.get(name, "waiting"),
        )
        for name in names
    ]
    return result


def pause(store, project):
    """Stop a project's containers. Volumes, keys and settings stay in place."""
    path = directory(store.root, project)
    if not (path / "compose.yml").is_file():
        raise ProvisionError(CONFIG_ERROR)
    compose(
        path,
        project,
        ["stop"],
        timeout=300,
        error="Docker could not stop this project's services. Check Docker Desktop, then try again.",
    )
    invalidate_snapshot()


def remove(store, project):
    """Delete a project for good: its containers, its database and file
    volumes, and its folder with every key and setting."""
    path = directory(store.root, project)
    home = (store.root / "projects").resolve()
    if path.resolve().parent != home or not re.fullmatch(
        r"[0-9a-f]{8,24}", project["ref"]
    ):
        raise ProvisionError("This project's folder is not where Velte keeps projects.")
    if (path / "compose.yml").is_file() and (path / ".env").is_file():
        compose(
            path,
            project,
            ["down", "--volumes", "--remove-orphans"],
            timeout=300,
            error="Docker could not remove this project's services. Check Docker Desktop, then delete it again.",
        )
        invalidate_snapshot()

    def unlock(function, target, _):
        # Windows refuses to delete a read-only file; clear that and retry.
        os.chmod(target, stat.S_IWRITE)
        function(target)

    if path.exists():
        shutil.rmtree(path, onerror=unlock)
    if path.exists():
        raise ProvisionError(
            "Some of this project's files could not be removed. Close anything "
            "that has them open, then delete it again."
        )


PENDING = ("queued", "provisioning", "pausing", "deleting")


def pending_jobs(visible=None):
    # A retry joins the back of the queue. Interrupted operations resume first.
    latest = (
        select(func.max(events.c.id))
        .where(events.c.project == projects.c.id)
        .scalar_subquery()
    )
    query = select(projects.c.id, projects.c.ref).where(projects.c.state.in_(PENDING))
    if visible is not None:
        query = query.where(visible)
    return query.order_by(projects.c.state == "queued", latest, projects.c.id)


def work_once(
    store, runner=provision, pauser=pause, remover=remove, *, wait_for_engine=False
):
    locks = store.root / "locks"
    locks.mkdir(exist_ok=True)
    with store.db.connect() as con:
        pending = con.execute(pending_jobs()).all()
    if pending and wait_for_engine:
        try:
            docker_snapshot()
        except ProvisionError:
            # Preserve the requested operation and wait for the host to recover.
            return False
    for pid, ref in pending:
        try:
            with FileLock(str(locks / (ref + ".lock")), timeout=0):
                with store.db.connect() as con:
                    project = (
                        con.execute(select(projects).where(projects.c.id == pid))
                        .mappings()
                        .one()
                    )
                if project["state"] == "pausing":
                    try:
                        pauser(store, project)
                        store.transition(
                            pid, "paused", "Paused. Data, keys and settings are kept."
                        )
                    except ProvisionError as exc:
                        store.transition(pid, "failed", str(exc))
                    except Exception:
                        store.transition(
                            pid,
                            "failed",
                            "Pausing was interrupted. Check Docker Desktop and retry.",
                        )
                    return True
                if project["state"] == "deleting":
                    try:
                        remover(store, project)
                        store.forget(pid)
                    except ProvisionError as exc:
                        store.transition(pid, "failed", str(exc))
                    except Exception:
                        store.transition(
                            pid,
                            "failed",
                            "Deleting was interrupted. Nothing else was changed. "
                            "Check Docker Desktop, then delete it again.",
                        )
                    return True
                if project["state"] not in ("queued", "provisioning"):
                    continue
                try:
                    runner(store, project)
                    store.transition(pid, "ready", "All project service checks passed")
                except ProvisionError as exc:
                    store.transition(pid, "failed", str(exc))
                except Exception:
                    store.transition(
                        pid,
                        "failed",
                        "Provisioning interrupted. Check local services and retry.",
                    )
                return True
        except Timeout:
            continue
    return False
