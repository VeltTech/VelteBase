"""Host facts separate from durable project lifecycle and activity history."""

import os
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Event, Thread

from .runtime import (
    CONFIG_ERROR,
    PIN,
    DOCKER_TIMEOUT,
    PendingDocker,
    ProvisionError,
    directory,
    docker_snapshot,
    service_status,
    project_settings,
)


@contextmanager
def worker_heartbeat(root):
    """Independent of long-running Compose commands. Also works with a separate worker."""
    beat = root / ("worker-%d.beat" % os.getpid())
    stop = Event()

    def pulse():
        while not stop.wait(5):
            try:
                beat.touch()
            except OSError:
                continue

    beat.touch()
    thread = Thread(target=pulse, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        beat.unlink(missing_ok=True)


def worker_online(root):
    for path in root.glob("worker-*.beat"):
        try:
            # The file's time can read a few milliseconds ahead of the clock
            # on Windows, so a beat written just now must still count.
            if -2 <= time.time() - path.stat().st_mtime < 18:
                return True
        except OSError:
            continue
    return False


def host_resources():
    """Small, owner-only Linux host summary. Other platforms omit it."""
    try:
        memory = {}
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            name, _, value = line.partition(":")
            if name in ("MemAvailable", "MemTotal"):
                memory[name] = int(value.split()[0]) // 1024
        return dict(cpus=os.cpu_count(), load=round(os.getloadavg()[0], 2),
                    availableMiB=memory["MemAvailable"], totalMiB=memory["MemTotal"])
    except (AttributeError, OSError, ValueError, IndexError, KeyError):
        return None


def host_status(root, *, force=False, background=False):
    extra = {}
    try:
        snapshot, reason = docker_snapshot(force=force, background=background), None
    except PendingDocker as exc:
        snapshot = exc.snapshot
        reason = str(exc) if snapshot is None else None
        extra["dockerStatus"] = "checking" if snapshot is None else "delayed"
        if exc.confirmed is not None:
            extra["lastConfirmed"] = exc.confirmed
    except ProvisionError as exc:
        snapshot, reason = None, str(exc)
        if reason == DOCKER_TIMEOUT:
            extra["dockerStatus"] = "timeout"
    return {
        **extra,
        "docker": snapshot is not None,
        "reason": reason,
        "worker": worker_online(root),
        "template": (root / "upstream" / PIN / ".verified").is_file(),
    }, snapshot


def report(root, project, host, snapshot):
    path = directory(root, project)
    reason = None
    services = []
    built = (path / "compose.yml").is_file()
    configured = True
    try:
        if project["state"] in ("ready", "paused"):
            if not built:
                raise ProvisionError(CONFIG_ERROR)
            project_settings(path)
        if built and snapshot is not None:
            services = service_status(root, project, snapshot) or []
    except ProvisionError as exc:
        configured, reason = False, str(exc)
    if built and not reason:
        reason = host["reason"]
    healthy = sum(s["status"] == "healthy" for s in services)
    if project["state"] != "ready":
        live = project["state"]
    elif reason or not services:
        live = "unknown"
    elif healthy == len(services):
        live = "ready"
    elif all(s["status"] in ("stopped", "waiting") for s in services):
        live = "stopped"
    else:
        live = "degraded"
    return dict(
        available=not reason,
        built=built,
        configured=configured,
        reason=reason,
        services=services,
        healthy=healthy,
        total=len(services),
        live=live,
    )
