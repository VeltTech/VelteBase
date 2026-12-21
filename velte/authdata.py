"""What a project's sign-in service holds, beyond its settings: the
applications registered to sign people in through the project (OAuth apps),
and its audit trail.

OAuth apps are kept by the sign-in service itself, so Velte asks it, through
the project's gateway, with the project's own service key. The audit trail is
a table in the project's database, read with one fixed query that changes
nothing.
"""

import ipaddress
import json
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .runtime import (
    ProvisionError,
    command,
    compose,
    directory,
    docker_env,
    ports,
    project_settings,
)
from .signin import bare

MOST_APPS = 200
NAME_LENGTH = 120
APP_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
KINDS = ("confidential", "public")
# Where an application may send people back to: its own address, or a scheme
# of its own for an app on a phone or a desktop.
REDIRECT = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[A-Za-z0-9_.:@%~-]+(/[A-Za-z0-9_./:@%+=~?&-]*)?")


class AuthIssue(Exception):
    """What was asked for cannot be done, in words for the person asking."""


class AuthTrouble(AuthIssue):
    """The sign-in service did not answer as it should have."""


def ask(root, project, method, tail, body=None):
    """One request to the sign-in service's own administration. Returns the
    status and what it sent back."""
    config = project_settings(directory(root, project))
    key = bare(config.get("SERVICE_ROLE_KEY", ""))
    if not key:
        raise AuthTrouble("This project has no service key to ask its sign-in service with.")
    request = urllib.request.Request(
        "http://127.0.0.1:%d/auth/v1/admin/oauth/clients%s"
        % (ports(project["id"])[0], tail),
        method=method,
        data=None if body is None else json.dumps(body).encode("utf8"),
        headers={
            "apikey": key,
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            status, raw = response.status, response.read(2_000_000)
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read(200_000)
    except (OSError, ValueError) as exc:
        raise AuthTrouble(
            "The project's sign-in service did not answer. Check that the project is running."
        ) from exc
    try:
        data = json.loads(raw) if raw.strip() else {}
    except ValueError:
        data = {}
    return status, data if isinstance(data, dict) else {}


def shown(app):
    """An application as the page is given it. Never its secret."""
    return {
        "id": str(app.get("client_id", "")),
        "name": str(app.get("client_name", ""))[:NAME_LENGTH],
        "kind": app.get("client_type") if app.get("client_type") in KINDS else "confidential",
        "redirects": [str(uri) for uri in app.get("redirect_uris") or []][:50],
        # "dynamic" when the application registered itself.
        "registered": "dynamic" if app.get("registration_type") == "dynamic" else "manual",
        "created": str(app.get("created_at", ""))[:40],
    }


def off(status, data):
    return status == 404 and data.get("error_code") == "feature_disabled"


def refused(status, data, what):
    if off(status, data):
        raise AuthIssue("Turn the OAuth server on first, under OAuth Server.")
    message = str(data.get("msg") or data.get("message") or "")[:300]
    raise AuthTrouble(what + (" The sign-in service said: " + message if message else ""))


def apps(root, project):
    """The applications registered with this project, newest first, and
    whether the OAuth server is on at all."""
    found, page = [], 1
    while len(found) < MOST_APPS:
        status, data = ask(root, project, "GET", "?page=%d&per_page=50" % page)
        if off(status, data):
            return {"on": False, "apps": [], "most": MOST_APPS}
        if status != 200:
            refused(status, data, "The applications could not be listed.")
        batch = [a for a in data.get("clients") or [] if isinstance(a, dict)]
        found += batch
        if len(batch) < 50:
            break
        page += 1
    listed = sorted((shown(a) for a in found), key=lambda a: a["created"], reverse=True)
    return {"on": True, "apps": listed[:MOST_APPS], "most": MOST_APPS}


def named(name):
    if not isinstance(name, str) or not name.strip():
        raise AuthIssue("Give the application a name. People see it when they are asked to approve it.")
    name = " ".join(name.split())
    if len(name) > NAME_LENGTH or re.search(r"[\x00-\x1f\x7f]", name):
        raise AuthIssue("The name can be %d characters at most." % NAME_LENGTH)
    return name


def redirects(values):
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise AuthIssue("Send the redirect addresses as a list.")
    items = list(dict.fromkeys(v.strip() for v in values if v.strip()))
    if not items:
        raise AuthIssue(
            "Add at least one redirect address: where the application takes "
            "people back to after they approve."
        )
    if len(items) > 10:
        raise AuthIssue("An application can have 10 redirect addresses at most.")
    for item in items:
        if (
            len(item) > 2000
            or not REDIRECT.fullmatch(item)
            or "#" in item
            or item.split(":", 1)[0].lower() in ("javascript", "data", "vbscript", "file", "blob")
        ):
            raise AuthIssue(
                f"“{item[:80]}” is not an address this can use. Write it in full, "
                "such as https://app.example.com/callback, or "
                "com.example.app://callback for an app on a phone."
            )
    return items


def add(root, project, name, uris, kind):
    """Register an application. Returns it with its secret, which the sign-in
    service keeps only a fingerprint of and cannot show again."""
    name, uris = named(name), redirects(uris)
    if kind not in KINDS:
        raise AuthIssue("Choose whether the application can keep a secret.")
    if len(apps(root, project)["apps"]) >= MOST_APPS:
        raise AuthIssue("This project has %d applications. Remove one first." % MOST_APPS)
    status, data = ask(
        root,
        project,
        "POST",
        "",
        {"client_name": name, "redirect_uris": uris, "client_type": kind},
    )
    if status not in (200, 201) or not APP_ID.fullmatch(str(data.get("client_id", ""))):
        refused(status, data, "The application was not registered.")
    return shown(data), str(data.get("client_secret") or "")


def one(root, project, app_id):
    if not isinstance(app_id, str) or not APP_ID.fullmatch(app_id):
        raise AuthIssue("That application is no longer in the list.")
    status, data = ask(root, project, "GET", "/" + app_id)
    if status == 404 and not off(status, data):
        raise AuthIssue("That application is no longer in the list.")
    if status != 200:
        refused(status, data, "The application could not be read.")
    return shown(data)


def new_secret(root, project, app_id):
    """A new secret for an application. The earlier one stops working."""
    app = one(root, project, app_id)
    if app["kind"] != "confidential":
        raise AuthIssue("This application has no secret: it is one that cannot keep one.")
    status, data = ask(root, project, "POST", "/" + app_id + "/regenerate_secret")
    if status != 200 or not data.get("client_secret"):
        refused(status, data, "A new secret was not made.")
    return app, str(data["client_secret"])


def remove(root, project, app_id):
    """Remove an application. Sign-ins through it stop."""
    app = one(root, project, app_id)
    status, data = ask(root, project, "DELETE", "/" + app_id)
    if status not in (200, 204):
        refused(status, data, "The application was not removed.")
    return app


# Fixed. Nothing a browser sends becomes part of it but the two numbers.
# The answer is jsonb, which the database writes on one line.
AUDIT = """\
select coalesce(jsonb_agg(to_jsonb(t)), '[]'::jsonb) from (
  select id::text as id,
         to_char(created_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"') as "at",
         coalesce(payload->>'action', '') as action,
         coalesce(payload->>'actor_username', '') as actor,
         coalesce(payload->>'actor_id', '') as "actorId",
         coalesce(payload->>'log_type', '') as kind,
         coalesce(payload->'traits'->>'provider', '') as provider,
         coalesce(payload->'traits'->>'user_email', '') as subject,
         coalesce(ip_address, '') as address
  from auth.audit_log_entries
  where created_at < to_timestamp(:before)
  order by created_at desc
  limit :most
) t;
"""
AUDIT_MOST = 200


# Where each entry came from. The sign-in service leaves the table's own
# column for it empty, and writes the address in its log instead, with the
# entry's ID. The log starts again whenever the service does, so what is read
# from it is kept in the project's folder. An entry the log no longer holds
# is kept too, as nothing, so it is not looked for again.
FROM_FILE = "audit-from.json"
FROM_MOST = 5000
ENTRY_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
CONTAINER = re.compile(r"[0-9a-f]{12,64}")
networks, networks_guard = {}, threading.Lock()


def remembered(path):
    try:
        found = json.loads((Path(path) / FROM_FILE).read_text(encoding="utf8"))
        seen = found["seen"]
        return seen if isinstance(seen, dict) else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def remember(path, seen):
    file = Path(path) / FROM_FILE
    kept = dict(list(seen.items())[-FROM_MOST:])
    swap = file.with_name(FROM_FILE + ".new")
    swap.write_text(json.dumps({"seen": kept}) + "\n", encoding="utf8")
    swap.replace(file)


def container(path, project, run):
    out = run(path, project, ["ps", "-q", "auth"], timeout=20, error="No sign-in service.")
    found = out.decode("utf8", "replace").split()
    if not found or not CONTAINER.fullmatch(found[0]):
        raise ProvisionError("No sign-in service.")
    return found[0]


def said(path, name, since, timeout):
    """What the sign-in service's log says, from a time on, of where audited
    requests came from: by entry ID, the address and the program that asked.
    Also whether the log was read to its end."""
    reading = subprocess.Popen(
        ["docker", "logs", "--since", since, name],
        env=docker_env(path),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    stopped = []

    def stop():
        stopped.append(True)
        reading.kill()

    limit = threading.Timer(timeout, stop)
    limit.start()
    events, addresses = {}, {}
    try:
        for raw in reading.stdout:
            audited = b'"auth_audit_event"' in raw
            if not audited and b'"auth_event"' not in raw:
                continue
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            if audited:
                event = line.get("auth_audit_event")
                if isinstance(event, dict) and isinstance(event.get("audit_log_id"), str):
                    events[event["audit_log_id"]] = (
                        str(event.get("request_id") or ""),
                        str(event.get("user_agent") or "")[:200],
                        str(event.get("ip_address") or ""),
                    )
            elif line.get("request_id") and isinstance(line.get("remote_addr"), str):
                addresses[str(line["request_id"])] = line["remote_addr"][:64]
    finally:
        limit.cancel()
        reading.stdout.close()
        reading.wait()
    found = {
        entry: [own or addresses.get(request, ""), agent]
        for entry, (request, agent, own) in events.items()
    }
    return found, not stopped and reading.returncode == 0


def network(path, project, name):
    """The address Docker gives this computer on the project's network, and
    the network itself."""
    with networks_guard:
        known = networks.get(project["ref"])
    if known and known[1] > time.monotonic():
        return known[0]
    out = command(
        ["docker", "inspect", "-f"]
        + ["{{range .NetworkSettings.Networks}}{{.Gateway}}/{{.IPPrefixLen}} {{end}}", name],
        env=docker_env(path),
        timeout=20,
        error="The project's network could not be read.",
    )
    found = []
    for part in out.decode("utf8", "replace").split():
        try:
            found.append((ipaddress.ip_interface(part).ip, ipaddress.ip_network(part, strict=False)))
        except ValueError:
            pass
    with networks_guard:
        networks[project["ref"]] = (found, time.monotonic() + 300)
    return found


def where(address, found):
    """Whether an address is this computer or one of the project's own
    services. A project's port is open to this computer only, so a request
    from outside the project arrives from Docker's address for it."""
    try:
        asked = ipaddress.ip_address(address)
    except ValueError:
        return ""
    if asked.is_loopback or any(asked == gateway for gateway, _ in found):
        return "computer"
    if any(asked in net for _, net in found):
        return "project"
    return ""


def placed(path, project, entries, run=None, timeout=15):
    """The entries with where each came from: "address", "agent" and
    "where". Without the sign-in service's log they are left as they are."""
    run = run or compose
    seen = remembered(path)
    missing = [
        e for e in entries
        if not e.get("address") and ENTRY_ID.fullmatch(str(e.get("id"))) and e["id"] not in seen
    ]
    name = None
    if missing:
        try:
            oldest = min(
                datetime.strptime(e["at"], "%Y-%m-%dT%H:%M:%S.%fZ") for e in missing
            ).replace(tzinfo=timezone.utc)
            name = container(path, project, run)
            since = (oldest - timedelta(seconds=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
            found, whole = said(path, name, since, timeout)
            settled = datetime.now(timezone.utc) - timedelta(minutes=2)
            for entry in missing:
                if entry["id"] in found:
                    seen[entry["id"]] = found[entry["id"]]
                elif whole and datetime.strptime(
                    entry["at"], "%Y-%m-%dT%H:%M:%S.%fZ"
                ).replace(tzinfo=timezone.utc) < settled:
                    seen[entry["id"]] = None
            remember(path, seen)
        except (OSError, ValueError, KeyError, ProvisionError):
            pass
    found = None
    for entry in entries:
        known = seen.get(entry.get("id"))
        address = entry.get("address") or (known[0] if known else "")
        entry["address"], entry["agent"], entry["where"] = address, (known[1] if known else ""), ""
        if not address:
            continue
        if found is None:
            try:
                found = network(path, project, name or container(path, project, run))
            except (OSError, ValueError, ProvisionError):
                found = []
        entry["where"] = where(address, found)
    return entries


def keep(path, project, run=None):
    """Before the sign-in service is started again: keep where the newest
    entries came from. Never in the way of what it is called from."""
    try:
        entries, _ = rows(path, project, AUDIT_MOST, None, run or compose)
        placed(path, project, entries, run, timeout=60)
    except Exception:  # noqa: BLE001
        pass


def audit(root, project, most=100, before=None):
    """The newest entries of the sign-in audit trail, where each came from,
    and how many there are."""
    if isinstance(most, bool) or not isinstance(most, int) or not 1 <= most <= AUDIT_MOST:
        raise AuthIssue("Ask for between 1 and %d entries." % AUDIT_MOST)
    if before is not None and (
        isinstance(before, bool) or not isinstance(before, (int, float)) or before <= 0
    ):
        raise AuthIssue("That is not a time to list entries before.")
    path = directory(root, project)
    entries, total = rows(path, project, most, before, compose)
    try:
        entries = placed(path, project, entries)
    except Exception:  # noqa: BLE001
        # The trail is still the trail without where its entries came from.
        for entry in entries:
            entry.setdefault("agent", "")
            entry.setdefault("where", "")
    return {"entries": entries, "total": total, "most": AUDIT_MOST}


def rows(path, project, most, before, run):
    try:
        out = run(
            path,
            project,
            ["exec", "-T", "-e", "PGOPTIONS=-c default_transaction_read_only=on"]
            + ["-e", "PGAPPNAME=velte-console", "db", "psql", "-XAtw"]
            + ["-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "postgres"]
            + ["-v", "most=%d" % most, "-v", "before=%.3f" % (before or 4102444800)]
            + ["-f", "-"],
            data=(AUDIT + "select count(*) from auth.audit_log_entries;\n").encode("utf8"),
            timeout=30,
            error="The audit trail could not be read.",
        )
    except ProvisionError as exc:
        raise AuthTrouble(
            "The audit trail could not be read. Check that the project is running."
        ) from exc
    lines = out.decode("utf8", "replace").strip().splitlines()
    try:
        entries, total = json.loads(lines[0]), int(lines[-1])
    except (ValueError, IndexError) as exc:
        raise AuthTrouble("The audit trail could not be read.") from exc
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise AuthTrouble("The audit trail could not be read.")
    return entries, total
