"""Velte's own file copier: what it signs, what it sends and what it proves.

The signing is held to Amazon's published examples. The requests are sent
to a small S3 double that refuses any request whose signature does not
match what actually arrived, so a path or query written one way and signed
another is caught here and not at the first real import.
"""

import datetime
import hashlib
import threading
from unittest import TestCase
from urllib.parse import parse_qsl, quote, unquote
from xml.sax.saxutils import escape

from werkzeug.serving import WSGIRequestHandler, make_server
from werkzeug.wrappers import Request, Response

from velte import filecopy as f

EMPTY = hashlib.sha256(b"").hexdigest()
# Amazon's documentation examples for Signature Version 4 on S3.
AWS = dict(region="us-east-1", key_id="AKIAIOSFODNN7EXAMPLE", secret="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY")
WHEN = datetime.datetime(2013, 5, 24, tzinfo=datetime.timezone.utc)
HOST = "examplebucket.s3.amazonaws.com"


class Signing(TestCase):
    def signed(self, method, path, query=(), headers=(), payload=EMPTY):
        sent = f.signed(method, HOST, path, list(query), dict(headers), payload, when=WHEN, **AWS)
        return sent["Authorization"].rsplit("Signature=", 1)[1], sent

    def test_reading_a_file_matches_amazons_example(self):
        signature, sent = self.signed("GET", "/test.txt", headers={"Range": "bytes=0-9"})
        self.assertEqual(signature, "f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41")
        self.assertIn("SignedHeaders=host;range;x-amz-content-sha256;x-amz-date", sent["Authorization"])
        self.assertEqual(sent["x-amz-date"], "20130524T000000Z")

    def test_listing_a_bucket_matches_amazons_example(self):
        signature, _ = self.signed("GET", "/", query=[("prefix", "J"), ("max-keys", "2")])
        self.assertEqual(signature, "34b48302e7b5fa45bde8084f4b7868a86f0a534bc59db6670ed5711ef69dc6f7")

    def test_writing_a_file_matches_amazons_example(self):
        signature, _ = self.signed(
            "PUT",
            f.path("test$file.text"),
            headers={"Date": "Fri, 24 May 2013 00:00:00 GMT", "x-amz-storage-class": "REDUCED_REDUNDANCY"},
            payload=hashlib.sha256(b"Welcome to Amazon S3.").hexdigest(),
        )
        self.assertEqual(signature, "98ad721746da40c64f1a55b78f14c238d841ea1380cd77a1b5971af0ece108bd")

    def test_a_name_is_written_into_the_address_one_way_only(self):
        self.assertEqual(f.path("photos", "a b/ü+1 (2).png"), "/photos/a%20b/%C3%BC%2B1%20%282%29.png")


class Quiet(WSGIRequestHandler):
    def log(self, *a):
        pass


class Double:
    """Enough of S3 to hold files, and strict about signatures."""

    def __init__(self, key_id="double-id", secret="double-secret", region="eu-test-1", page=3, public=None):
        self.key_id, self.secret, self.region, self.page = key_id, secret, region, page
        # Like a project's storage started with STORAGE_PUBLIC_URL: it checks
        # signatures against that address, wherever the request was sent.
        self.public = public
        self.buckets, self.seen, self.spoil, self.limit = {}, [], set(), None
        self.server = make_server("127.0.0.1", 0, self.app, threaded=True, request_handler=Quiet)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.endpoint = "http://127.0.0.1:%d/storage/v1/s3" % self.server.server_port

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def fail(self, status, code):
        return Response(f"<Error><Code>{code}</Code><Message>no</Message></Error>", status, content_type="application/xml")

    @Request.application
    def app(self, request):
        raw = request.environ["RAW_URI"] if "RAW_URI" in request.environ else request.environ["REQUEST_URI"]
        path, _, query = raw.partition("?")
        self.seen.append((request.method, path, query))
        given = request.headers.get("Authorization", "")
        if "Credential=" + self.key_id + "/" not in given:
            return self.fail(403, "InvalidAccessKeyId")
        names = given.split("SignedHeaders=")[1].split(",")[0].split(";")
        body = request.get_data()
        claimed = request.headers["x-amz-content-sha256"]
        if claimed != "UNSIGNED-PAYLOAD" and claimed != hashlib.sha256(body).hexdigest():
            return self.fail(400, "XAmzContentSHA256Mismatch")
        when = datetime.datetime.strptime(request.headers["x-amz-date"], "%Y%m%dT%H%M%SZ").replace(tzinfo=datetime.timezone.utc)
        expected = f.signed(
            request.method, self.public or request.host, path, parse_qsl(query, keep_blank_values=True),
            {n: request.headers[n] for n in names if n not in ("host", "x-amz-date", "x-amz-content-sha256")},
            claimed, self.region, self.key_id, self.secret, when,
        )["Authorization"]
        if expected != given:
            return self.fail(403, "SignatureDoesNotMatch")
        parts = unquote(path[len("/storage/v1/s3/"):]).split("/", 1)
        bucket, name = parts[0], parts[1] if len(parts) > 1 else ""
        if bucket not in self.buckets:
            return self.fail(404, "NoSuchBucket")
        files = self.buckets[bucket]
        if not name:
            asked = dict(parse_qsl(query))
            names = sorted(files)
            start = int(asked.get("continuation-token") or 0)
            shown = names[start : start + self.page]
            more = start + self.page < len(names)
            xml = "<ListBucketResult><EncodingType>url</EncodingType>"
            xml += "".join(f"<Contents><Key>{escape(quote(n, safe='/'))}</Key><Size>{len(files[n][0])}</Size></Contents>" for n in shown)
            xml += f"<IsTruncated>{'true' if more else 'false'}</IsTruncated>"
            xml += f"<NextContinuationToken>{start + self.page}</NextContinuationToken>" if more else ""
            return Response(xml + "</ListBucketResult>", content_type="application/xml")
        if request.method == "PUT":
            if self.limit is not None and len(body) > self.limit:
                return self.fail(413, "EntityTooLarge")
            if int(request.headers["Content-Length"]) != len(body):
                return self.fail(400, "IncompleteBody")
            kept = body[:-1] + b"?" if name in self.spoil and body else body
            files[name] = (kept, request.headers.get("Content-Type"), request.headers.get("Cache-Control"))
            return Response("")
        if name not in files:
            return self.fail(404, "NoSuchKey")
        data, kind, cache = files[name]
        answer = Response(data, content_type=kind or "binary/octet-stream")
        if cache:
            answer.headers["Cache-Control"] = cache
        return answer


class PublicAddress(TestCase):
    """A project with a public address checks signatures against it, while
    Velte sends its own requests to this computer."""

    def test_signed_for_the_public_address_while_sent_here(self):
        from velte.runtime import storage_host

        public = "abcdefghijabcdefghij.database.example.test"
        local = Double("local-id", "local-secret", region="stub", public=public)
        self.addCleanup(local.close)
        local.buckets["media"] = {"a.txt": (b"a", "text/plain", None)}
        settings = dict(endpoint=local.endpoint, region="stub", key_id="local-id", secret="local-secret", label="new project")
        with self.assertRaises(f.Refused) as said:
            f.Service(**settings).names("media")
        self.assertIn("did not accept these S3 keys", str(said.exception))
        project = {"id": 1, "ref": "abcdefghijabcdefghij"}
        host = storage_host(project, {"SUPABASE_PUBLIC_URL": "https://" + public})
        self.assertEqual(host, public)
        self.assertEqual(f.Service(**settings, signed_for=host).names("media"), {"a.txt": 1})

    def test_without_a_public_address_this_computer_is_signed_for(self):
        from velte.runtime import storage_host, url

        project = {"id": 1, "ref": "abcdefghijabcdefghij"}
        here = url(project).removeprefix("http://")
        self.assertEqual(storage_host(project, {"SUPABASE_PUBLIC_URL": url(project)}), here)
        self.assertEqual(storage_host(project, {}), here)


class Copying(TestCase):
    def setUp(self):
        self.cloud, self.local = Double("cloud-id", "cloud-secret"), Double("local-id", "local-secret", region="stub")
        self.addCleanup(self.cloud.close)
        self.addCleanup(self.local.close)
        self.cloud.buckets["media"] = {
            "hello.txt": (b"hello", "text/plain", "max-age=3600"),
            "nested/deep/photo 1 (final)+ü.png": (b"\x89PNG" + bytes(range(256)) * 40, "image/png", None),
            "nested/.emptyFolderPlaceholder": (b"", None, None),
            "big.bin": (bytes(range(256)) * 9000, None, None),
            "data/100%.csv": (b"a,b\n1,2\n", "text/csv", None),
        }
        self.local.buckets["media"] = {}
        self.said = []

    def service(self, double, **change):
        settings = dict(endpoint=double.endpoint, region=double.region, key_id=double.key_id, secret=double.secret)
        return f.Service(**(settings | change))

    def copy(self, **change):
        return f.copy_bucket(self.service(self.cloud, **change), self.service(self.local), "media", self.said.append)

    def test_every_file_arrives_with_its_bytes_type_and_caching(self):
        outcome = self.copy()
        self.assertEqual((outcome.copied, outcome.present, outcome.different, outcome.failed), (5, 0, [], []))
        here, there = self.local.buckets["media"], self.cloud.buckets["media"]
        self.assertEqual({n: v[0] for n, v in here.items()}, {n: v[0] for n, v in there.items()})
        self.assertEqual(here["hello.txt"][2], "max-age=3600")
        self.assertTrue(here["hello.txt"][1].startswith("text/plain"), here["hello.txt"][1])
        self.assertEqual(here["nested/deep/photo 1 (final)+ü.png"][1:], ("image/png", None))
        self.assertEqual(outcome.size, sum(len(v[0]) for v in self.cloud.buckets["media"].values()))

    def test_a_long_listing_is_read_to_the_end(self):
        self.cloud.buckets["media"] = {"f%02d.txt" % n: (b"x" * n, "text/plain", None) for n in range(11)}
        self.assertEqual(self.copy().copied, 11)
        self.assertEqual(len([s for s in self.cloud.seen if "list-type=2" in s[2]]), 4)

    def test_each_file_is_read_from_the_cloud_once(self):
        self.copy()
        reads = [path for method, path, query in self.cloud.seen if method == "GET" and "list-type" not in query]
        self.assertEqual(len(reads), 5)
        self.assertEqual(len(set(reads)), 5)

    def test_nothing_is_ever_written_to_or_removed_from_the_cloud(self):
        self.copy()
        self.assertEqual({method for method, _, _ in self.cloud.seen}, {"GET"})

    def test_a_file_already_there_and_the_same_is_left_and_counted(self):
        self.local.buckets["media"]["hello.txt"] = (b"hello", "text/plain", None)
        outcome = self.copy()
        self.assertEqual((outcome.copied, outcome.present, outcome.different), (4, 1, []))
        self.assertNotIn("PUT", [m for m, p, _ in self.local.seen if p.endswith("/hello.txt")])

    def test_a_file_already_there_but_different_is_reported_and_not_replaced(self):
        self.local.buckets["media"]["hello.txt"] = (b"HELLO", "text/plain", None)
        self.local.buckets["media"]["data/100%.csv"] = (b"short", "text/csv", None)
        outcome = self.copy()
        self.assertEqual(sorted(outcome.different), ["data/100%.csv", "hello.txt"])
        self.assertEqual(self.local.buckets["media"]["hello.txt"][0], b"HELLO")
        self.assertEqual(outcome.copied, 3)

    def test_a_copy_that_does_not_read_back_the_same_is_a_failure(self):
        self.local.spoil.add("big.bin")
        outcome = self.copy()
        self.assertEqual([name for name, _ in outcome.failed], ["big.bin"])
        self.assertEqual(outcome.copied, 4)

    def test_a_file_too_large_for_this_project_is_named(self):
        self.local.limit = 100000
        outcome = self.copy()
        self.assertEqual(outcome.failed, [("big.bin", "larger than this project's file size limit")])

    def test_wrong_keys_are_said_plainly_and_nothing_is_copied(self):
        for change in (dict(secret="not-it"), dict(key_id="nobody"), dict(region="us-east-1")):
            with self.assertRaisesRegex(f.Refused, "did not accept"):
                self.copy(**change)
        self.assertEqual(self.local.buckets["media"], {})

    def test_a_bucket_the_cloud_does_not_have_is_said_plainly(self):
        del self.cloud.buckets["media"]
        with self.assertRaisesRegex(f.Refused, "no bucket"):
            self.copy()

    def test_no_key_appears_in_anything_said_or_raised(self):
        self.copy()
        try:
            self.copy(secret="not-it")
        except f.Refused as refused:
            self.said.append(str(refused))
        for secret in ("cloud-secret", "local-secret", "cloud-id", "local-id", "not-it"):
            self.assertNotIn(secret, " ".join(self.said))

    def test_progress_is_told_while_it_runs(self):
        self.copy()
        self.assertTrue(any("5 of 5" in line for line in self.said), self.said)

    def test_only_addresses_of_the_two_file_services_are_ever_asked(self):
        with self.assertRaises(ValueError):
            f.Service("ftp://example.test/storage/v1/s3", "x", "a", "b")
        with self.assertRaises(ValueError):
            f.Service("http://example.test/storage/v1/s3", "x", "a", "b")
