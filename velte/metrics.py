"""Read-only project telemetry. Cache numbers only, never log lines or query strings."""

from collections import OrderedDict
from datetime import datetime
from ipaddress import ip_address
import json
import os
import re
from threading import BoundedSemaphore, Lock
import time

from .runtime import ProvisionError, command, local_endpoint

WINDOWS = (15, 60, 180, 1440)
ROUTES = ("rest", "functions", "auth", "storage")
LIMIT = 5000
ACCESS = re.compile(
    rb"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?Z\s+"
    rb'.*?"[A-Z]+ /([^/ ?"]+)[^ "]* HTTP/[\d.]+" (\d{3})\b'
)
CACHE_SECONDS = 30
_cache = OrderedDict()
_guard = Lock()
_slots = BoundedSemaphore(2)


def access_samples(output):
    """Reduce Docker timestamped Kong access entries to time, service and status."""
    lines = output.splitlines()
    rows = []
    recognized = False
    for line in lines[-LIMIT:]:
        match = ACCESS.match(line)
        if not match:
            continue
        recognized = True
        route = match[2].decode("ascii", errors="ignore")
        if route not in ROUTES:
            continue
        try:
            stamp = datetime.fromisoformat(match[1].decode() + "+00:00")
        except ValueError:
            continue
        rows.append((int(stamp.timestamp()), route, int(match[3])))
    return (rows if recognized or not lines else None), len(lines) > LIMIT


def aggregate(samples, minutes, end):
    if samples is None:
        return None
    buckets = min(60, minutes)
    start = end - minutes * 60
    series = {
        name: dict(count=0, warnings=0, errors=0, bars=[0] * buckets) for name in ROUTES
    }
    total = successes = 0
    for stamp, route, code in samples:
        if stamp < start or stamp > end:
            continue
        index = min(buckets - 1, (stamp - start) * buckets // (minutes * 60))
        row = series[route]
        row["count"] += 1
        row["bars"][index] += 1
        total += 1
        if code >= 500:
            row["errors"] += 1
        elif code >= 400:
            row["warnings"] += 1
        else:
            successes += 1
    return dict(total=total, successes=successes, series=series)


def pool_activity(clients, addresses):
    """Count Postgres backends reached through this project's pooler.

    Both pooler modes can reuse a backend. These are open SQL connections,
    not HTTP requests, individual users or cumulative transaction counts.
    Only aggregate numbers leave the collector.
    """
    peers = {ip_address(addr) for addr in addresses.decode("ascii").split()}
    if not peers:
        return None
    active = opened = 0
    latest = 0
    for address, busy, started in json.loads(clients):
        if ip_address(address) in peers:
            opened += 1
            active += int(busy is True)
            latest = max(latest, started or 0)
    return dict(connected=opened, active=active, lastQuery=latest or None)


def collect(ref):
    # Constrain every call to the same local engine and compose project.
    endpoint = local_endpoint()
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("DOCKER_CONTEXT", "DOCKER_HOST")
    }

    def run(*args, timeout=4):
        return command(
            ["docker", "--host", endpoint, *args],
            env=env,
            timeout=timeout,
            error="Local readings are unavailable.",
        )

    containers = {}
    listing = run(
        "ps",
        "--filter",
        "label=com.docker.compose.project=velte-" + ref,
        "--format",
        '{{.ID}}|{{.Label "com.docker.compose.service"}}',
    )
    for row in listing.decode(errors="replace").splitlines():
        cid, _, service = row.partition("|")
        if re.fullmatch("[0-9a-f]{12,64}", cid):
            containers[service] = cid
    db = containers.get("db")
    pool = containers.get("supavisor")
    gateway = containers.get("kong") or containers.get("api-gw")
    resources, samples, limited = {}, None, False
    if gateway:
        try:
            samples, limited = access_samples(
                run(
                    "logs",
                    "--timestamps",
                    "--since",
                    "24h",
                    "--tail",
                    str(LIMIT + 1),
                    gateway,
                )
            )
        except ProvisionError:
            pass
    if db:
        try:
            usage = run(
                "stats", "--no-stream", "--format", "{{.CPUPerc}}|{{.MemPerc}}", db
            )
            cpu, ram = usage.decode("ascii").strip().split("|")
            for key, value in (("cpu", cpu), ("ram", ram)):
                if re.fullmatch(r"\d+(?:\.\d+)?%", value):
                    resources[key] = round(float(value[:-1]), 1)
        except (ProvisionError, ValueError):
            pass
        try:
            # Fixed read-only query. No browser input or application rows enter SQL.
            result = run(
                "exec",
                db,
                "psql",
                "-XAtw",
                "-U",
                "postgres",
                "-d",
                "postgres",
                "-c",
                "select pg_database_size(current_database()), "
                "count(*) filter (where backend_type='client backend' and pid <> pg_backend_pid()), "
                "current_setting('max_connections'), "
                "coalesce(json_agg(json_build_array(host(client_addr), state='active', "
                "floor(extract(epoch from query_start))::bigint)) filter ("
                "where backend_type='client backend' and datname=current_database() "
                "and client_addr is not null and pid <> pg_backend_pid()), '[]') "
                "from pg_stat_activity",
            )
            columns = result.strip().split(b"|", 3)
            size, used, capacity = map(int, columns[:3])
            resources.update(bytes=size, connections=used, capacity=capacity)
            if pool and len(columns) == 4:
                addresses = run(
                    "inspect", "--type", "container", "--format",
                    "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{.GlobalIPv6Address}} {{end}}",
                    pool,
                )
                activity = pool_activity(columns[3], addresses)
                if activity is not None:
                    resources["pool"] = activity
        except (ProvisionError, ValueError, TypeError):
            pass
    return dict(
        resources=resources, samples=samples, limited=limited, end=int(time.time())
    )


def readings(root, ref, minutes):
    """Bound Docker work even with multiple tabs. Never serve another project's data."""
    key = (str(root), ref)
    with _guard:
        item = _cache.get(key)
        if not item or time.monotonic() - item[0] >= CACHE_SECONDS:
            if not _slots.acquire(blocking=False):
                return None
            item = (time.monotonic(), None)
            _cache[key] = item
            owner = True
        else:
            owner = False
    if owner:
        try:
            try:
                result = collect(ref)
            except ProvisionError:
                result = None
            with _guard:
                item = (time.monotonic(), result)
                _cache[key] = item
                _cache.move_to_end(key)
                while len(_cache) > 64:
                    _cache.popitem(last=False)
        finally:
            _slots.release()
    data = item[1]
    if data is None:
        return None
    return dict(
        resources=data["resources"],
        traffic=aggregate(data["samples"], minutes, data["end"]),
        limited=data["limited"],
        end=data["end"],
    )
