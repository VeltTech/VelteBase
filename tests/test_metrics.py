import unittest
from datetime import datetime
from unittest.mock import patch

from velte import metrics


class Metrics(unittest.TestCase):
    def test_live_pooler_reading_is_independent_of_http_requests(self):
        replies = [
            b"abcabcabcabc|db\n123456789012|kong\n987654321012|supavisor\n",
            b"",
            b"1.50%|3.75%",
            b'10485760|4|80|[["172.20.0.2",true,100],["172.20.0.2",false,90],'
            b'["172.20.0.9",true,120],["fd00::5",false,null]]',
            b"172.20.0.2 fd00::5\n",
        ]
        with (
            patch.object(metrics, "local_endpoint", return_value="unix:///fixture"),
            patch.object(metrics, "command", side_effect=replies) as command,
        ):
            sample = metrics.collect("abc")
        self.assertEqual(sample["resources"]["pool"], dict(connected=3, active=1, lastQuery=100))
        self.assertNotIn("172.20", repr(sample))
        self.assertEqual(command.call_args.args[0][-1], "987654321012")
        self.assertEqual(metrics.aggregate(sample["samples"], 60, sample["end"])["total"], 0)
        self.assertEqual(metrics.pool_activity(b"[]", b"172.20.0.2"),
                         dict(connected=0, active=0, lastQuery=None))
        self.assertIsNone(metrics.pool_activity(b"[]", b""))

    def test_health_checks_and_studio_are_not_app_requests(self):
        end = int(datetime.fromisoformat("2026-12-16T02:04:00Z").timestamp())
        messages = [
            'request_id=check-42 region=local [info] HEAD /api/health',
            'request_id=check-42 region=local [info] Sent 204 in 729µs',
            '[notice] 1#0: start worker process 1407',
            '127.0.0.1 - - [time] "GET /project/default HTTP/1.1" 200 17',
        ]

        def counts():
            raw = "\n".join("2026-12-16T02:03:45.029000000Z " + msg for msg in messages)
            events, _ = metrics.access_samples(raw.encode())
            return metrics.aggregate(events, 60, end)

        self.assertEqual(counts()["total"], 0)
        messages.append('127.0.0.1 - - [time] "GET /rest/v1/tasks HTTP/1.1" 200 36')
        result = counts()
        self.assertEqual((result["total"], result["successes"]), (1, 1))
        self.assertEqual(result["series"]["rest"]["bars"][-1], 1)

    def test_counts_windows_and_privacy(self):
        lines = [
            f'2026-01-01T{when}.345678912Z 127.0.0.1 - - [time] "GET /{path} HTTP/1.1" {code} 10 "-" "browser"'
            for when, path, code in [
                ("11:01:00", "rest/v1/private?token=do-not-return", 200),
                ("11:30:00", "auth/v1/user", 403),
                ("11:52:00", "functions/v1/test", 502),
                ("11:59:30", "storage/v1/object/user", 201),
                ("11:59:55", "project/default/sql", 200),
            ]
        ]
        events, limited = metrics.access_samples("\n".join(lines).encode())
        self.assertFalse(limited)
        self.assertNotIn("private", repr(events))
        self.assertNotIn("token", repr(events))
        end = int(datetime.fromisoformat("2026-01-01T12:00:00Z").timestamp())
        result = metrics.aggregate(events, 60, end)
        self.assertEqual((result["total"], result["successes"]), (4, 2))
        self.assertEqual(result["series"]["functions"]["errors"], 1)
        self.assertEqual(result["series"]["auth"]["warnings"], 1)
        self.assertEqual(result["series"]["storage"]["bars"][-1], 1)
        self.assertEqual(metrics.aggregate(events, 15, end)["total"], 2)
        self.assertIsNone(metrics.access_samples(b"unrecognized format")[0])

    def test_resource_collection_and_cache_boundaries(self):
        replies = [
            b"abcabcabcabc|db\n123456789012|kong\n",
            b"",
            b"1.50%|3.75%",
            b"10485760|4|80\n",
        ]
        with (
            patch.object(metrics, "local_endpoint", return_value="unix:///fixture"),
            patch.object(metrics, "command", side_effect=replies) as command,
        ):
            sample = metrics.collect("abc")
            self.assertIn(
                "label=com.docker.compose.project=velte-abc",
                command.call_args_list[0].args[0],
            )
        self.assertEqual(sample["resources"]["connections"], 4)
        self.assertEqual(sample["resources"]["cpu"], 1.5)
        self.assertEqual(sample["resources"]["bytes"], 10485760)
        metrics._cache.clear()
        with patch.object(metrics, "collect", return_value=sample) as lookup:
            metrics.readings("one", "abc", 15)
            metrics.readings("one", "abc", 60)
            metrics.readings("one", "cde", 15)
            metrics.readings("two", "abc", 60)
            self.assertEqual(lookup.call_count, 3)
        metrics._cache.clear()
