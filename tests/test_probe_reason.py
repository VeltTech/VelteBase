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
