"""How every part of the client talks to a Velte project. Standard library
only, so installing the client installs nothing else."""

import json
import urllib.error
import urllib.parse
import urllib.request

VERSION = "1.0.0"


class VelteError(Exception):
    """The project refused a request, or could not be reached.

    ``message`` says what went wrong. ``code``, ``details`` and ``hint`` carry
    what the project added, when it added anything, and ``status`` is the HTTP
    status (0 when the project could not be reached at all).
    """

    def __init__(self, message, *, code=None, details=None, hint=None, status=0):
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details
        self.hint = hint
        self.status = status


class Record(dict):
    """A JSON object whose fields can also be read as attributes:
    ``user["email"]`` and ``user.email`` are the same thing."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


def record(value):
    """Turn JSON objects, however deep, into records."""
    if isinstance(value, dict):
        return Record((key, record(item)) for key, item in value.items())
    if isinstance(value, list):
        return [record(item) for item in value]
    return value


def said(body, status):
    """The error a project described in the body of a refusal. Its services
    word this differently, so look for each of their ways."""
    try:
        told = json.loads(body.decode("utf-8")) if body else {}
    except (ValueError, UnicodeDecodeError):
        told = {}
    if not isinstance(told, dict):
        told = {}
    message = (
        told.get("message")
        or told.get("msg")
        or told.get("error_description")
        or (told.get("error") if isinstance(told.get("error"), str) else None)
        or body.decode("utf-8", "replace").strip()[:300]
        or "The project answered with status %d." % status
    )
    code = told.get("code") or told.get("error_code") or told.get("statusCode")
    return VelteError(
        str(message),
        code=str(code) if code is not None else None,
        details=told.get("details"),
        hint=told.get("hint"),
        status=status,
    )


class Http:
    """One project's address and key, and the signed-in user's token once
    there is one."""

    def __init__(self, url, key, *, timeout=30, headers=None):
        self.url = url.rstrip("/")
        self.key = key
        self.timeout = timeout
        self.extra = dict(headers or {})
        # Set by sign-in: requests are then made as that user.
        self.token = None

    def headers(self, more=None):
        found = {
            "apikey": self.key,
            "Authorization": "Bearer " + (self.token or self.key),
            "X-Client-Info": "velte-client-python/" + VERSION,
        }
        found.update(self.extra)
        found.update(more or {})
        return found

    def send(self, method, path, *, query=None, body=None, data=None, headers=None):
        """Make one request. ``body`` is sent as JSON, ``data`` as it is.
        Returns the status, the response headers and the raw bytes."""
        address = self.url + path
        if query:
            address += "?" + urllib.parse.urlencode(query, safe="*,().:\"")
        sending = self.headers(headers)
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            sending.setdefault("Content-Type", "application/json")
        request = urllib.request.Request(address, data=data, method=method, headers=sending)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as answer:
                return answer.status, answer.headers, answer.read()
        except urllib.error.HTTPError as refused:
            raise said(refused.read(), refused.code) from None
        except (urllib.error.URLError, OSError) as failed:
            raise VelteError(
                "Could not reach the project at %s: %s"
                % (self.url, getattr(failed, "reason", failed))
            ) from None

    def json(self, method, path, **more):
        """Make one request and read its answer as JSON (None when empty)."""
        _, _, raw = self.send(method, path, **more)
        if not raw.strip():
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise VelteError("The project's answer was not JSON.") from None
