"""The health display must not stall navigation or weaken a live operation."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from velte import health, runtime


class DashboardHealth(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cache = runtime._DockerCache()
        self.enterContext(patch.object(runtime, "_docker", self.cache))
        self.probe = self.enterContext(patch.object(runtime, "_read_containers"))
        self.good = {"abc": {"db": "healthy"}}
        self.probe.return_value = self.good

    def expire(self, seconds):
        with self.cache.lock:
            if self.cache.success:
                _, wall, data = self.cache.success
                self.cache.success = (runtime.time.monotonic() - seconds, wall, data)

    def wait_done(self):
        with self.cache.lock:
            self.assertTrue(self.cache.lock.wait_for(lambda: not self.cache.busy, timeout=3))

    def test_slow_refresh_is_shared_and_invalidation_wins(self):
        runtime.docker_snapshot()
        self.expire(14)
        release = Event()
        self.probe.side_effect = lambda: self.good if release.wait(4) else {}
        try:
            for _ in range(8):
                host, sample = health.host_status(self.root, background=True)
                self.assertEqual(host["dockerStatus"], "delayed")
                self.assertIsNotNone(host["lastConfirmed"])
                self.assertEqual(sample, self.good)
            self.assertEqual(self.probe.call_count, 2)
            runtime.invalidate_snapshot()
            host, sample = health.host_status(self.root, background=True)
            self.assertIsNone(sample)
            self.assertEqual(host["dockerStatus"], "checking")
        finally:
            release.set()
            self.wait_done()
        self.assertIsNone(self.cache.success)

    def test_first_timeout_preserves_display_only_then_expires_and_recovers(self):
        runtime.docker_snapshot()
        timeout = runtime.ProvisionError(runtime.DOCKER_OFFLINE)
        timeout.__cause__ = subprocess.TimeoutExpired("docker", 5)
        self.probe.side_effect = timeout
        with self.assertRaisesRegex(runtime.ProvisionError, "too long"):
            runtime.docker_snapshot(force=True)
        host, sample = health.host_status(self.root, background=True)
        self.assertEqual(host["dockerStatus"], "delayed")
        self.assertEqual(sample, self.good)
        self.assertFalse(health.host_status(self.root)[0]["docker"])
        self.expire(26)
        self.assertIsNone(health.host_status(self.root, background=True)[1])
        self.probe.side_effect = None
        self.assertEqual(runtime.docker_snapshot(force=True), self.good)
        self.assertNotIn("dockerStatus", health.host_status(self.root, background=True)[0])

    def test_confirmed_failure_or_denied_access_is_visible(self):
        for message, attempts in ((runtime.DOCKER_OFFLINE, 2), ("Docker access denied", 1)):
            self.probe.side_effect = None
            runtime.docker_snapshot(force=True)
            self.probe.side_effect = runtime.ProvisionError(message)
            for _ in range(attempts):
                with self.assertRaises(runtime.ProvisionError):
                    runtime.docker_snapshot(force=True, background=True)
            host, sample = health.host_status(self.root, background=True)
            self.assertIsNone(sample)
            self.assertEqual(host["reason"], message)
            self.assertFalse(host["docker"])

    def test_service_names_are_cached_but_service_states_and_edits_are_live(self):
        project = {"ref": "abc"}
        path = runtime.directory(self.root, project) / "compose.yml"
        path.parent.mkdir(parents=True)
        path.write_text("services: {db: {}}")
        with patch.object(runtime.yaml, "safe_load", wraps=runtime.yaml.safe_load) as load:
            self.assertEqual(runtime.service_status(self.root, project, self.good)[0]["status"], "healthy")
            self.assertEqual(runtime.service_status(self.root, project, {})[0]["status"], "waiting")
            self.assertEqual(load.call_count, 1)
            path.write_text("services: {db: {}, auth: {}}")
            self.assertEqual(len(runtime.service_status(self.root, project, {})), 2)
            self.assertEqual(load.call_count, 2)

    def test_host_load_and_memory_are_optional(self):
        with patch.object(Path, "read_text", return_value="MemTotal: 8192 kB\nMemAvailable: 2048 kB\n"), \
             patch.object(health.os, "getloadavg", return_value=(2.1, 1, 1), create=True):
            result = health.host_resources()
            self.assertEqual(result["load"], 2.1)
            self.assertEqual(result["availableMiB"], 2)
            self.assertEqual(result["totalMiB"], 8)
        with patch.object(Path, "read_text", side_effect=OSError):
            self.assertIsNone(health.host_resources())
