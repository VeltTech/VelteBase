"""How many database connections a project's pooler gives out.

The numbers live in the running pooler, which is asked and told through its own
management address inside the project. The project's settings file is kept in
step, so a pooler that is ever made again starts with the same numbers.
"""

import json

from .runtime import (
    ProvisionError,
    compose,
    directory,
    project_settings,
    token,
    write_settings,
)

# What a new project starts with.
POOL_SIZE = 20
MAX_CLIENTS = 200

# The database accepts 100 connections and its own services use about 25. Each
# pooler mode can open a pool of this size, so 30 leaves the services room.
LIMITS = {"poolSize": (5, 30), "maxClients": (20, 1000)}

NAMES = {
    "poolSize": ("default_pool_size", "POOLER_DEFAULT_POOL_SIZE"),
    "maxClients": ("default_max_clients", "POOLER_MAX_CLIENT_CONN"),
}


class PoolingIssue(Exception):
    """What was asked for cannot be done, in words for the person asking."""


def checked(wanted):
    """The two numbers as integers inside their limits, or a PoolingIssue."""
    values = {}
    for name, label in (
        ("poolSize", "Pool size"),
        ("maxClients", "Client connection limit"),
    ):
        low, high = LIMITS[name]
        value = wanted.get(name) if isinstance(wanted, dict) else None
        if isinstance(value, bool) or not isinstance(value, int):
            raise PoolingIssue(f"{label} must be a whole number.")
        if not low <= value <= high:
            raise PoolingIssue(f"{label} must be between {low} and {high}.")
        values[name] = value
    if values["maxClients"] < values["poolSize"]:
        raise PoolingIssue(
            "The client connection limit cannot be lower than the pool size."
        )
    return values


def saved(config):
    """The numbers the project's settings file holds."""

    def number(name, default):
        try:
            return int(config.get(name, ""))
        except ValueError:
            return default

    return {
        "poolSize": number("POOLER_DEFAULT_POOL_SIZE", POOL_SIZE),
        "maxClients": number("POOLER_MAX_CLIENT_CONN", MAX_CLIENTS),
    }


def ask(path, project, config, method, body=None):
    """One request to the pooler's management address, made from inside its
    own container. The token and the body go in on standard input, so neither
    is ever part of a command line."""
    tenant = config.get("POOLER_TENANT_ID") or project["ref"]
    request = [
        f'url = "http://127.0.0.1:4000/api/tenants/{tenant}"',
        f'request = "{method}"',
        'header = "Authorization: Bearer '
        + token(config["JWT_SECRET"], "service_role")
        + '"',
        'header = "Content-Type: application/json"',
    ]
    if body is not None:
        request.append("data = " + json.dumps(json.dumps(body)))
    answer = compose(
        path,
        project,
        ["exec", "-T", "supavisor", "curl", "-sS", "-f", "-m", "15", "-K", "-"],
        data=("\n".join(request) + "\n").encode(),
        timeout=40,
        error="The connection pooler did not answer.",
    )
    try:
        tenant = json.loads(answer)["data"]
        return {name: int(tenant[field]) for name, (field, _) in NAMES.items()}
    except (ValueError, KeyError, TypeError) as exc:
        raise ProvisionError("The connection pooler gave an unexpected answer.") from exc


def read(root, project):
    """The numbers in force, and whether the running pooler confirmed them."""
    path = directory(root, project)
    config = project_settings(path)
    if project["state"] == "ready":
        try:
            return ask(path, project, config, "GET") | {"live": True}
        except ProvisionError:
            pass
    return saved(config) | {"live": False}


def apply(root, project, wanted):
    """Give the running pooler new numbers. It closes the connections it has
    open so that the new limits hold from then on; programs connect again."""
    values = checked(wanted)
    path = directory(root, project)
    config = project_settings(path)
    before = saved(config)
    try:
        before = ask(path, project, config, "GET")
        after = ask(
            path,
            project,
            config,
            "PUT",
            {"tenant": {NAMES[name][0]: value for name, value in values.items()}},
        )
    except ProvisionError as exc:
        raise PoolingIssue(
            "The connection pooler did not take the change. "
            "Check that the project is running, then try again."
        ) from exc
    if after != values:
        raise PoolingIssue("The connection pooler kept its old settings.")
    write_settings(
        path, {NAMES[name][1]: str(value) for name, value in values.items()}
    )
    return before, after
