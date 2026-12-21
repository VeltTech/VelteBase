"""More than one publishable or secret API key for a project, each with a time
at which it stops working.

The project's main keys stay where they have always been, in its .env. Every
other key is kept in keys.json beside it, and the gateway is given one step
that runs before its own key check. A listed key that has not ended is
swapped there for the main key of its kind, so everything behind the gateway
sees what it always saw. A listed key that has ended is refused there, by the
gateway's own clock, whether or not Velte is running at that moment.

Adding, ending or removing a key reloads the gateway's configuration without
restarting it, so requests in flight are not dropped. Making a new main key
restarts the three services that read it, as it always has.
"""

import json
import re
import secrets
import time
import urllib.error
import urllib.request
from pathlib import Path

import yaml
from filelock import FileLock, Timeout

from .runtime import (
    API_KEYS,
    AUTH_KEYS,
    ProvisionError,
    compose,
    directory,
    invalidate_snapshot,
    opaque_key,
    ports,
    project_settings,
    write_settings,
)


class KeyIssue(Exception):
    """A key change that was refused."""


class KeyTrouble(KeyIssue):
    """A key change that was accepted and could not be carried out."""


FILE = "keys.json"
GATEWAY = "volumes/api/kong.yml"
KINDS = ("publishable", "secret")
# Other keys a project may hold beside its two main ones.
MOST = 20
# The shortest and longest time from now at which a key may be set to end.
SHORTEST, LONGEST = 60, 366 * 24 * 3600
# An ended key stays listed this long, so the gateway can say that it ended
# rather than that it never existed. Then it is forgotten.
FORGET = 7 * 24 * 3600
NAME_LENGTH = 60

START = "###\n### Velte: begin extra API keys\n"
END = "### Velte: end extra API keys\n"

# Runs in the gateway before it checks the key. `kong.request` reads what
# `kong.service.request` has set, so the gateway's own check, and the steps
# after it, see the main key.
STEP = """\
if kong.request.get_header("x-velte-keys") == "%s" then
  return kong.response.exit(204)
end
local keys = {
%s}
local main = { p = "$SUPABASE_PUBLISHABLE_KEY", s = "$SUPABASE_SECRET_KEY" }
local now = ngx.time()
local function use(value)
  local key = keys[value]
  if not key then
    return nil
  end
  if key[2] > 0 and now >= key[2] then
    return kong.response.exit(401, {
      message = "This API key has ended.",
      hint = "Ask the project's owner for a current key.",
    })
  end
  return main[key[1]]
end
local sent = kong.request.get_header("apikey")
if type(sent) == "string" then
  local swap = use(sent)
  if swap then
    kong.service.request.set_header("apikey", swap)
  end
end
local auth = kong.request.get_header("authorization")
if type(auth) == "string" and auth:sub(1, 7):lower() == "bearer " then
  local swap = use(auth:sub(8))
  if swap then
    kong.service.request.set_header("authorization", "Bearer " .. swap)
  end
end
local asked = kong.request.get_query_arg("apikey")
if type(asked) == "string" then
  local swap = use(asked)
  if swap then
    local query = kong.request.get_query()
    query.apikey = swap
    kong.service.request.set_query(query)
  end
end
"""

# Reads the gateway's file again the way its start-up script does, then has
# the running gateway take it up.
RELOAD = (
    "sed 's#^exec /entrypoint.sh kong docker-start#kong reload#'"
    " /home/kong/kong-entrypoint.sh | sh"
)


def kept(path):
    """The project's other keys, as they are stored."""
    try:
        found = json.loads((Path(path) / FILE).read_text(encoding="utf8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        raise KeyIssue("This project's list of API keys cannot be read.") from exc
    keys = found.get("keys") if isinstance(found, dict) else None
    if not isinstance(keys, list):
        raise KeyIssue("This project's list of API keys cannot be read.")
    return keys


def save(path, keys):
    file = Path(path) / FILE
    swap = file.with_name(FILE + ".new")
    swap.write_text(json.dumps({"keys": keys}, indent=1) + "\n", encoding="utf8")
    swap.replace(file)


def ended(key, now):
    return key.get("ends") is not None and key["ends"] <= now


def step(keys, revision):
    """The gateway's step for these keys, as a block of its configuration.
    The gateway answers a request that names this revision, which is how
    Velte knows the list it just wrote is the one being served."""
    if not re.fullmatch(r"[0-9a-f]{16}", revision):
        raise KeyIssue("The key list's revision is not in the form Velte makes.")
    rows = []
    for key in keys:
        value = key["key"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{20,200}", value):
            raise KeyIssue("A stored API key is not in the form Velte makes.")
        rows.append('  ["%s"] = { "%s", %d },\n' % (value, key["kind"][0], key.get("ends") or 0))
    lines = (STEP % (revision, "".join(rows))).splitlines()
    body = "".join("          " + line + "\n" for line in lines)
    return (
        START
        + "###\nplugins:\n  - name: pre-function\n    config:\n      access:\n        - |\n"
        + body
        + END
    )


def gateway_with(text, keys, revision):
    """A project's gateway file with the step for these keys in it."""
    at = text.find(START)
    if at >= 0:
        end = text.find(END, at)
        if end < 0:
            raise KeyIssue("This project's gateway file is not laid out as Velte expects.")
        text = text[:at] + text[end + len(END) :]
    if re.search(r"^plugins:", text, re.M):
        raise KeyIssue("This project's gateway file is not laid out as Velte expects.")
    if not text.endswith("\n"):
        text += "\n"
    return text + step(keys, revision)


def wire(path):
    """Let the gateway run a step before its key check. Returns whether the
    project's service file changed."""
    file = Path(path) / "compose.yml"
    spec = yaml.safe_load(file.read_text(encoding="utf8"))
    service = ((spec or {}).get("services") or {}).get("kong")
    env = service.get("environment") if isinstance(service, dict) else None
    if isinstance(env, dict):
        plugins = str(env.get("KONG_PLUGINS") or "")
        if not plugins:
            raise KeyIssue("This project's gateway is not set up as Velte expects.")
        if "pre-function" in plugins.split(","):
            return False
        env["KONG_PLUGINS"] = plugins + ",pre-function"
    elif isinstance(env, list):
        at = next(
            (i for i, e in enumerate(env) if str(e).startswith("KONG_PLUGINS=")), None
        )
        if at is None:
            raise KeyIssue("This project's gateway is not set up as Velte expects.")
        if "pre-function" in str(env[at]).split("=", 1)[1].split(","):
            return False
        env[at] = str(env[at]) + ",pre-function"
    else:
        raise KeyIssue("This project has no gateway to change.")
    file.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf8")
    return True


def restart(path, project, services):
    compose(
        path,
        project,
        ["up", "-d", "--no-deps", "--wait", "--wait-timeout", "180", *services],
        timeout=300,
        error="The project's services did not start with the new keys.",
    )


def reload(path, project):
    """Have the running gateway read its file again. Nothing is restarted."""
    try:
        compose(
            path,
            project,
            ["exec", "-T", "kong", "sh", "-c", RELOAD],
            timeout=60,
            error="The gateway did not take up the change.",
        )
    except ProvisionError:
        compose(
            path,
            project,
            ["up", "-d", "--no-deps", "--force-recreate", "--wait", "--wait-timeout", "120", "kong"],
            timeout=240,
            error="The gateway did not start with the change.",
        )


def serving(project, revision):
    """Whether the gateway answers with this revision of the key list."""
    request = urllib.request.Request(
        "http://127.0.0.1:%d/rest/v1/" % ports(project["id"])[0],
        headers={"x-velte-keys": revision},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as answer:
            return answer.status == 204
    except (OSError, urllib.error.HTTPError):
        return False


def settle(project, revision):
    """Wait until the gateway serves this revision and nothing else. A reload
    hands over to new workers a moment after it returns, and a key that was
    ended has to be refused before Velte says so."""
    seen, until = 0, time.monotonic() + 30
    while time.monotonic() < until:
        seen = seen + 1 if serving(project, revision) else 0
        if seen >= 8:
            return
        time.sleep(0.08)
    raise ProvisionError("The gateway did not take up the change.")


def when(ends):
    return time.strftime("%d %b %Y at %H:%M", time.localtime(ends)).lstrip("0")


def ends_at(wanted, now, *, allow):
    """The moment a key is to end, as seconds since 1970, or None for never.

    `wanted` is "never", "now", {"in": seconds} or {"at": moment}.
    """
    if wanted in allow and wanted in ("never", "now"):
        return None if wanted == "never" else now
    if isinstance(wanted, dict) and len(wanted) == 1:
        (how, value), = wanted.items()
        if type(value) is int and how in ("in", "at"):
            ends = now + value if how == "in" else value
            if ends - now < SHORTEST:
                raise KeyIssue("Choose an end at least one minute from now.")
            if ends - now > LONGEST:
                raise KeyIssue("Choose an end within a year, or no end date.")
            return ends
    raise KeyIssue("Choose when the key ends.")


def named(name, fallback):
    if name is None or name == "":
        return fallback
    if not isinstance(name, str):
        raise KeyIssue("The key's name has to be text.")
    name = " ".join(name.split())
    if not name:
        return fallback
    if len(name) > NAME_LENGTH or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise KeyIssue("Give the key a name of at most %d characters." % NAME_LENGTH)
    return name


def shown(key, now):
    """A key as the page is given it. A secret key's value is left out."""
    item = {
        "id": key["id"],
        "kind": key["kind"],
        "name": key["name"],
        "created": key["created"],
        "ends": key.get("ends"),
        "ended": ended(key, now),
        # How the key begins and ends, which is enough to tell two apart.
        "start": "_".join(key["key"].split("_")[:2]) + "_",
        "tail": key["key"][-4:],
    }
    if key["kind"] == "publishable":
        item["value"] = key["key"]
    return item


def listing(root, project):
    now = int(time.time())
    keys = kept(directory(root, project))
    return {
        "now": now,
        "most": MOST,
        "shortest": SHORTEST,
        "longest": LONGEST,
        "keys": [shown(key, now) for key in keys],
    }


def value(root, project, key_id):
    """A stored key's value and name, for an owner who asks to see it."""
    for key in kept(directory(root, project)):
        if key["id"] == key_id:
            return key["key"], key["name"], key["kind"]
    raise KeyIssue("That key is no longer in the list.")


FILES = (FILE, GATEWAY, "compose.yml", ".env")


def put(path, project, keys, *, main=None):
    """Store the list, give the gateway its copy, and have it take effect.
    With `main`, also set new main keys and restart what reads them. If the
    services do not come up, everything is put back the way it was."""
    before = {}
    for name in FILES:
        try:
            before[name] = (path / name).read_bytes()
        except FileNotFoundError:
            before[name] = None
    revision, recreated = secrets.token_hex(8), False
    try:
        gateway = path / GATEWAY
        gateway.write_text(
            gateway_with(gateway.read_text(encoding="utf8"), keys, revision),
            encoding="utf8",
            newline="\n",
        )
        save(path, keys)
        recreated = wire(path) or bool(main)
        if main:
            write_settings(path, main)
            restart(path, project, ["kong", "functions", "studio"])
        elif recreated:
            restart(path, project, ["kong"])
        else:
            reload(path, project)
        settle(project, revision)
    except (ProvisionError, KeyIssue, OSError, yaml.YAMLError) as exc:
        for name, was in before.items():
            if was is None:
                (path / name).unlink(missing_ok=True)
            else:
                (path / name).write_bytes(was)
        try:
            # Docker starts a service again only when its settings differ, so
            # a gateway that was only reloaded is reloaded back.
            if recreated:
                restart(
                    path, project, ["kong", "functions", "studio"] if main else ["kong"]
                )
            else:
                reload(path, project)
        except ProvisionError:
            pass
        if isinstance(exc, KeyIssue):
            raise
        raise KeyTrouble(
            "The change did not take effect, so the keys are as they were. " + str(exc)
        ) from exc
    finally:
        invalidate_snapshot()


def change(root, project, act):
    """Run one change to a project's keys while nothing else changes them.

    `act(path, keys, now)` returns the new list, any new main keys, the line
    for the project's activity, and what to answer."""
    path = directory(root, project)
    locks = root / "locks"
    locks.mkdir(exist_ok=True)
    try:
        with FileLock(str(locks / (project["ref"] + ".lock")), timeout=15):
            now = int(time.time())
            # Keys that ended a while ago are forgotten on the way.
            keys = [
                key
                for key in kept(path)
                if key.get("ends") is None or key["ends"] > now - FORGET
            ]
            keys, main, said, answer = act(path, keys, now)
            put(path, project, keys, main=main)
            return said, answer | listing(root, project)
    except Timeout as exc:
        raise KeyTrouble(
            "Velte is working on this project right now. Try again in a moment."
        ) from exc


def kind_of(kind):
    if kind not in KINDS:
        raise KeyIssue("Choose the publishable key or the secret key.")
    return kind


def record(kind, name, value, now, ends):
    return {
        "id": secrets.token_hex(4),
        "kind": kind,
        "name": name,
        "key": value,
        "created": now,
        "ends": ends,
    }


def room(keys, now):
    if len(keys) < MOST:
        return keys
    # Make room by forgetting the key that ended longest ago.
    gone = sorted((k for k in keys if ended(k, now)), key=lambda k: k["ends"])
    if not gone:
        raise KeyIssue(
            "This project already has %d other keys. Remove one first." % MOST
        )
    return [k for k in keys if k is not gone[0]]


def add(root, project, kind, name, ends):
    """A further key of this kind, beside the ones the project has."""
    kind = kind_of(kind)

    def act(path, keys, now):
        if not all(project_settings(path).get(key) for key in AUTH_KEYS):
            raise KeyTrouble(
                "This project does not have the newer keys yet. Restart Velte, which adds them, then try again."
            )
        end = ends_at(ends, now, allow=("never",))
        label = named(name, "Temporary key" if end else "Extra key")
        made = record(kind, label, opaque_key(API_KEYS[kind][1]), now, end)
        said = 'Added the %s API key "%s", which %s' % (
            kind,
            label,
            "ends on " + when(end) if end else "has no end date",
        )
        return [*room(keys, now), made], None, said, {"made": {"id": made["id"], "value": made["key"]}}

    return change(root, project, act)


def roll(root, project, kind, ends):
    """A new main key of this kind. The one it takes over from keeps working
    until the chosen moment."""
    kind = kind_of(kind)
    setting, prefix = API_KEYS[kind]

    def act(path, keys, now):
        cfg = project_settings(path)
        if not all(cfg.get(key) for key in AUTH_KEYS):
            raise KeyTrouble(
                "This project does not have the newer keys yet. Restart Velte, which adds them, then try again."
            )
        end = ends_at(ends, now, allow=("never", "now"))
        earlier = record(kind, "Earlier main key", cfg[setting], now, end)
        said = "Made a new main %s API key. The earlier one %s" % (
            kind,
            "stopped working"
            if end == now
            else "works until " + when(end)
            if end
            else "keeps working, with no end date",
        )
        return [*room(keys, now), earlier], {setting: opaque_key(prefix)}, said, {}

    return change(root, project, act)


def end(root, project, key_id, ends):
    """Set when one of the other keys stops working: now, later or never."""

    def act(path, keys, now):
        key = next((k for k in keys if k["id"] == key_id), None)
        if key is None:
            raise KeyIssue("That key is no longer in the list.")
        moment = ends_at(ends, now, allow=("never", "now"))
        said = (
            'Ended the %s API key "%s"' % (key["kind"], key["name"])
            if moment == now
            else 'Changed the %s API key "%s": it %s'
            % (
                key["kind"],
                key["name"],
                "ends on " + when(moment) if moment else "has no end date",
            )
        )
        changed = [k | {"ends": moment} if k is key else k for k in keys]
        return changed, None, said, {}

    return change(root, project, act)


def remove(root, project, key_id):
    """Take one of the other keys off the list. It stops working at once."""

    def act(path, keys, now):
        key = next((k for k in keys if k["id"] == key_id), None)
        if key is None:
            raise KeyIssue("That key is no longer in the list.")
        said = 'Removed the %s API key "%s"' % (key["kind"], key["name"])
        return [k for k in keys if k is not key], None, said, {}

    return change(root, project, act)
