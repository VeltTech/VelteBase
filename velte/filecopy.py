"""Copy the files of imported buckets into a project, and prove each arrived.

Both ends are spoken to over the S3 protocol their file service already
offers, so nothing has to be installed. A file is read from the cloud once,
kept in memory (on disk when it is large) while its SHA-256 is taken, written
to the project, then read back from the project and compared. A file that is
already in the project is never replaced: it is compared, and counted as there
or reported as different. Nothing is ever written to or removed from the cloud.
"""

import datetime
import hashlib
import hmac
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from urllib.parse import quote, unquote_plus, urlsplit
from xml.etree import ElementTree

import requests

EMPTY = hashlib.sha256(b"").hexdigest()
BLOCK = 1 << 20
# Kept in memory up to this size while it is checked, on disk beyond it.
IN_MEMORY = 16 << 20
LISTING_LIMIT = 8 << 20


class Refused(Exception):
    """The copy cannot go on. The message is plain words, safe to show."""


class Answer(Exception):
    """A file service said no to one request."""

    def __init__(self, status, code):
        super().__init__(f"{status} {code}")
        self.status, self.code = status, code


@dataclass
class Outcome:
    copied: int = 0
    present: int = 0
    size: int = 0
    different: list = field(default_factory=list)
    failed: list = field(default_factory=list)


def parsed(data):
    """An S3 answer as XML. These never declare a document type, so one that
    does is refused unread: that is what entity tricks are made of."""
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ValueError("unexpected document type")
    return ElementTree.fromstring(data)


def encoded(text):
    return quote(text, safe="")


def path(*parts):
    """The address of a bucket or a file, percent-encoded the one way that is
    both sent and signed. A slash inside a file's name separates folders."""
    return "/" + "/".join(quote(part, safe="/") for part in parts)


def signed(method, host, path, query, headers, payload, region, key_id, secret, when=None):
    """The headers to send for one request, with its Signature Version 4.

    `path` is already percent-encoded; `query` is a list of plain pairs;
    `payload` is the SHA-256 of the body in hex."""
    when = when or datetime.datetime.now(datetime.timezone.utc)
    stamp, day = when.strftime("%Y%m%dT%H%M%SZ"), when.strftime("%Y%m%d")
    sent = dict(headers) | {"x-amz-date": stamp, "x-amz-content-sha256": payload}
    covered = {name.lower(): " ".join(str(value).split()) for name, value in sent.items()} | {"host": host}
    names = ";".join(sorted(covered))
    request = "\n".join(
        [
            method,
            path,
            "&".join(sorted(encoded(k) + "=" + encoded(v) for k, v in query)),
            "".join(f"{name}:{covered[name]}\n" for name in sorted(covered)),
            names,
            payload,
        ]
    )
    scope = f"{day}/{region}/s3/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(request.encode()).hexdigest()])
    key = ("AWS4" + secret).encode()
    for part in (day, region, "s3", "aws4_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    sent["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={key_id}/{scope},SignedHeaders={names},Signature={signature}"
    )
    return sent


def carriable(name):
    """A browser-style address would quietly rewrite these names on the way."""
    return bool(name) and all(part not in ("", ".", "..") for part in name.split("/"))


class Service:
    """One project's file service, spoken to over S3."""

    def __init__(self, endpoint, region, key_id, secret, label="cloud project", signed_for=None):
        """signed_for: the address the service checks signatures against,
        when it is not the one the requests are sent to."""
        parts = urlsplit(endpoint)
        # Signed requests go over TLS, or to this computer and nowhere else.
        if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname == "127.0.0.1"):
            raise ValueError("A file service is reached over https, or on this computer.")
        self.origin, self.base = f"{parts.scheme}://{parts.netloc}", parts.path.rstrip("/")
        self.host = signed_for or parts.netloc
        self.region, self.key_id, self.secret, self.label = region, key_id, secret, label
        self.local = threading.local()

    def session(self):
        if not hasattr(self.local, "session"):
            session = requests.Session()
            # No proxy, netrc or certificate bundle taken from the environment.
            session.trust_env = False
            self.local.session = session
        return self.local.session

    def ask(self, method, bucket, name="", query=(), headers=None, body=None, payload=EMPTY, stream=False):
        where = self.base + path(bucket, name) if name else self.base + path(bucket)
        query = sorted(query)
        sent = signed(method, self.host, where, query, headers or {}, payload, self.region, self.key_id, self.secret)
        sent["Accept-Encoding"] = "identity"
        address = self.origin + where
        if query:
            address += "?" + "&".join(encoded(k) + "=" + encoded(v) for k, v in query)
        answer = self.session().request(
            method, address, headers=sent, data=body, stream=stream, timeout=(10, 120), allow_redirects=False
        )
        if answer.status_code >= 300:
            code = ""
            try:
                found = parsed(answer.raw.read(65536, decode_content=True) if stream else answer.content[:65536])
                code = (found.findtext("{*}Code") or found.findtext("Code") or "")[:60]
            except (ElementTree.ParseError, ValueError):
                pass
            finally:
                answer.close()
            raise Answer(answer.status_code, "".join(c for c in code if c.isalnum()))
        return answer

    def refused(self, answer, bucket):
        """Words for an answer that stops the whole copy, or None."""
        if answer.code == "NoSuchBucket":
            return Refused(f"The {self.label} has no bucket named {ascii(bucket)}.")
        if answer.status in (401, 403):
            return Refused(
                f"The {self.label} did not accept these S3 keys. Check the access key ID, "
                "the secret access key and the region."
            )
        return None

    def names(self, bucket):
        """Every file in the bucket with its size."""
        found, token = {}, None
        while True:
            query = [("list-type", "2"), ("max-keys", "1000"), ("encoding-type", "url")]
            if token:
                query.append(("continuation-token", token))
            try:
                answer = self.ask("GET", bucket, query=query)
            except Answer as said:
                raise self.refused(said, bucket) or Refused(
                    f"The {self.label} could not list {ascii(bucket)} ({said.status} {said.code})."
                ) from None
            except requests.RequestException as trouble:
                raise Refused(f"The {self.label} could not be reached ({type(trouble).__name__}).") from None
            if len(answer.content) > LISTING_LIMIT:
                raise Refused(f"The {self.label} sent a listing too large to read.")
            try:
                listing = parsed(answer.content)
            except (ElementTree.ParseError, ValueError):
                raise Refused(f"The {self.label} sent a listing that could not be read.") from None
            plain = (listing.findtext("{*}EncodingType") or "") != "url"
            for entry in listing.iterfind("{*}Contents"):
                name = entry.findtext("{*}Key") or ""
                found[name if plain else unquote_plus(name)] = int(entry.findtext("{*}Size") or 0)
            token = listing.findtext("{*}NextContinuationToken")
            if (listing.findtext("{*}IsTruncated") or "").lower() != "true" or not token:
                return found

    def read(self, bucket, name):
        """The file as it is stored, to be read in blocks and then closed."""
        return self.ask("GET", bucket, name, stream=True)

    def write(self, bucket, name, body, digest, kind=None, cache=None):
        headers = {"Content-Type": kind or "application/octet-stream"}
        if cache:
            headers["Cache-Control"] = cache
        self.ask("PUT", bucket, name, headers=headers, body=body, payload=digest).close()


def blocks(answer):
    return answer.raw.stream(BLOCK, decode_content=False)


def taken(answer, keep=None):
    """Read a file to its end. Gives its SHA-256 and length, and keeps the
    bytes in `keep` when one is given."""
    digest, length = hashlib.sha256(), 0
    try:
        for block in blocks(answer):
            digest.update(block)
            length += len(block)
            if keep is not None:
                keep.write(block)
    finally:
        answer.close()
    return digest.hexdigest(), length


class Sized:
    """A kept file as a request body whose length is known before it is sent."""

    def __init__(self, kept, length):
        self.kept, self.length = kept, length

    def __len__(self):
        return self.length

    def __iter__(self):
        self.kept.seek(0)
        return iter(lambda: self.kept.read(BLOCK), b"")


def carry(source, target, bucket, name, size, there):
    """One file. Says what became of it: copied, present, different, or why not."""
    if not carriable(name):
        return "has a name this copy cannot carry"
    if there is not None:
        if there != size:
            return "different"
        ours, _ = taken(target.read(bucket, name))
        theirs, _ = taken(source.read(bucket, name))
        return "present" if ours == theirs else "different"
    with tempfile.SpooledTemporaryFile(max_size=IN_MEMORY) as kept:
        incoming = source.read(bucket, name)
        kind, cache = incoming.headers.get("Content-Type"), incoming.headers.get("Cache-Control")
        digest, length = taken(incoming, kept)
        if length != size:
            return "changed while it was being copied"
        target.write(bucket, name, Sized(kept, length) if length else b"", digest, kind, cache)
    arrived, _ = taken(target.read(bucket, name))
    return "copied" if arrived == digest else "did not read back the same from this project"


def attempt(source, target, bucket, name, size, there, tries=3):
    for turn in range(tries):
        try:
            return carry(source, target, bucket, name, size, there)
        except Answer as said:
            if said.status == 413 or said.code == "EntityTooLarge":
                return "larger than this project's file size limit"
            if said.code == "NoSuchKey":
                return "is no longer there"
            if said.status in (401, 403):
                return "was refused"
            if said.status < 500 and said.status != 429 or turn == tries - 1:
                return f"could not be copied ({said.status} {said.code})".replace(" )", ")")
        except (requests.RequestException, OSError) as trouble:
            if turn == tries - 1:
                return f"could not be copied ({type(trouble).__name__})"
        time.sleep(0.5 * 2**turn)


def copy_bucket(source, target, bucket, say, workers=4):
    """Bring every file of one bucket across. Returns an Outcome."""
    wanted = source.names(bucket)
    have = target.names(bucket)
    outcome, total, done, told = Outcome(), len(wanted), 0, time.monotonic()
    if not total:
        say(f"{bucket}: no files")
        return outcome
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = pool.map(
            lambda name: (name, attempt(source, target, bucket, name, wanted[name], have.get(name))), sorted(wanted)
        )
        for name, result in results:
            done += 1
            if result == "copied":
                outcome.copied += 1
                outcome.size += wanted[name]
            elif result == "present":
                outcome.present += 1
                outcome.size += wanted[name]
            elif result == "different":
                outcome.different.append(name)
            else:
                outcome.failed.append((name, result))
            if done == total or time.monotonic() - told > 2:
                told = time.monotonic()
                say(f"{bucket}: {done:,} of {total:,} files")
    return outcome
