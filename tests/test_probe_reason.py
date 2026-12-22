import subprocess
import unittest
from unittest.mock import patch

from velte import runtime


def done(code, stderr):
    return subprocess.CompletedProcess(["node"], code, b"", stderr.encode())


class ProbeReason(unittest.TestCase):
    """Every failed service check tells the member why, on the screen."""

    def fails(self, **kwargs):
        with self.assertRaises(runtime.ProvisionError) as caught:
            runtime.sdk_probe([{}], timeout=5, error="The authenticated SDK check failed.")
        return str(caught.exception)

    def test_the_scripts_own_reason_is_shown(self):
        with patch.object(runtime.subprocess, "run", return_value=done(1, "SDK check failed: Realtime subscribe timed out\n")):
            self.assertEqual(self.fails(), "The authenticated SDK check failed. Reason: Realtime subscribe timed out.")

    def test_a_crash_without_the_label_still_says_something(self):
        trace = "file:///app/acceptance/verify.mjs:90\nTypeError: fetch failed\n    at node:internal\nNode.js v22.22.1\n"
        with patch.object(runtime.subprocess, "run", return_value=done(1, trace)):
            self.assertEqual(self.fails(), "The authenticated SDK check failed. Reason: TypeError: fetch failed.")

    def test_silence_and_signals_are_named(self):
        with patch.object(runtime.subprocess, "run", return_value=done(1, "")):
            self.assertIn("Reason: the check ended with code 1 and said nothing.", self.fails())
        with patch.object(runtime.subprocess, "run", return_value=done(-9, "")):
            self.assertIn("Reason: the check was stopped by signal 9.", self.fails())

    def test_a_missing_node_and_a_timeout_are_named(self):
        with patch.object(runtime.subprocess, "run", side_effect=FileNotFoundError(2, "No such file or directory")):
            self.assertIn("Reason: Node.js could not be started (No such file or directory).", self.fails())
        with patch.object(runtime.subprocess, "run", side_effect=subprocess.TimeoutExpired("node", 5)):
            self.assertIn("Reason: it took longer than 5 seconds.", self.fails())

    def test_no_token_or_query_reaches_the_screen(self):
        token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoiYW5vbiJ9.c2lnbmF0dXJl"
        line = "SDK check failed: Storage refused http://127.0.0.1:24000/object/sign/x?token=" + token + " " + token
        with patch.object(runtime.subprocess, "run", return_value=done(1, line)):
            said = self.fails()
        self.assertNotIn("eyJ", said)
        self.assertNotIn("token", said)
        self.assertIn("Storage refused", said)


class UnderAProcessManager(unittest.TestCase):
    """PM2 gives Velte a Node.js IPC channel; Velte's own helpers must not
    inherit it, or Node.js aborts with signal 6."""

    def test_the_channel_is_not_passed_on(self):
        env = runtime.child_env({"PATH": "x", "NODE_CHANNEL_FD": "3", "NODE_CHANNEL_SERIALIZATION_MODE": "json"})
        self.assertEqual(env, {"PATH": "x"})

    @unittest.skipUnless(__import__("shutil").which("node"), "Node.js is not installed")
    def test_node_runs_although_velte_was_given_a_channel(self):
        with patch.dict(runtime.os.environ, {"NODE_CHANNEL_FD": "3", "NODE_CHANNEL_SERIALIZATION_MODE": "json"}):
            out = runtime.command(["node", "-e", "process.stdout.write('alive')"], error="node failed")
        self.assertEqual(out, b"alive")


class StartingServices(unittest.TestCase):
    def runner(self, outcomes):
        calls = []

        def run(path, project, args, **kwargs):
            calls.append((args, kwargs))
            outcome = outcomes[len(calls) - 1]
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        return run, calls

    def test_a_service_that_settles_late_gets_more_tries(self):
        late = runtime.ProvisionError(runtime.START_ERROR + " Reason: container x-db-1 is unhealthy.")
        run, calls = self.runner([late, late, b"up"])
        pauses = []
        self.assertEqual(runtime.start_services("p", {"ref": "r"}, run=run, pause=pauses.append), b"up")
        self.assertEqual(len(calls), 3)
        self.assertEqual(pauses, [20, 20])
        self.assertEqual(calls[0][0], ["up", "-d", "--wait", "--wait-timeout", "360"])
        self.assertTrue(calls[0][1]["say"])

    def test_after_three_tries_the_reason_is_kept(self):
        late = runtime.ProvisionError(runtime.START_ERROR + " Reason: container x-db-1 is unhealthy.")
        run, calls = self.runner([late] * 3)
        with self.assertRaises(runtime.ProvisionError) as caught:
            runtime.start_services("p", {"ref": "r"}, run=run, pause=lambda s: None)
        self.assertEqual(str(caught.exception), "The project's services did not start. Reason: container x-db-1 is unhealthy.")
        self.assertEqual(len(calls), 3)

    def test_docker_access_is_not_retried(self):
        denied = runtime.ProvisionError("Docker access denied. Start Docker Desktop and run Velte from the same account that can run docker info.")
        run, calls = self.runner([denied])
        with self.assertRaises(runtime.ProvisionError):
            runtime.start_services("p", {"ref": "r"}, run=run, pause=lambda s: None)
        self.assertEqual(len(calls), 1)

    def test_compose_says_which_service(self):
        import sys
        said = (
            " Container velte-ee7f754e446c67d324ef-db-1  Healthy\\n"
            "dependency failed to start: container velte-ee7f754e446c67d324ef-auth-1 is unhealthy\\n"
        )
        with self.assertRaises(runtime.ProvisionError) as caught:
            runtime.command(
                [sys.executable, "-c", "import sys; sys.stderr.write('%s'); sys.exit(1)" % said],
                error=runtime.START_ERROR,
                say=True,
            )
        self.assertEqual(
            str(caught.exception),
            "The project's services did not start. Reason: dependency failed to start: "
            "container velte-ee7f754e446c67d324ef-auth-1 is unhealthy.",
        )
