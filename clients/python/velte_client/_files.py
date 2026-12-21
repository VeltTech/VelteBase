"""Files in the project's Storage, and calls to its Edge Functions."""

import json
import mimetypes
import os
import urllib.parse

from ._http import VelteError, record


def path_of(bucket, name):
    return urllib.parse.quote(bucket, safe="") + "/" + urllib.parse.quote(name.lstrip("/"), safe="/")


class Bucket:
    """The files of one bucket."""

    def __init__(self, http, bucket):
        self._http = http
        self._bucket = bucket

    def upload(self, path, file, *, content_type=None, upsert=False, cache_control="3600"):
        """Store a file at ``path``. ``file`` is bytes, an open binary file,
        or the name of a file on disk. ``upsert=True`` replaces a file that
        is already there."""
        if isinstance(file, (str, os.PathLike)):
            content_type = content_type or mimetypes.guess_type(str(file))[0]
            with open(file, "rb") as source:
                data = source.read()
        elif hasattr(file, "read"):
            data = file.read()
        else:
            data = bytes(file)
        kind = content_type or mimetypes.guess_type(path)[0] or "application/octet-stream"
        return record(
            self._http.json(
                "POST",
                "/storage/v1/object/" + path_of(self._bucket, path),
                data=data,
                headers={
                    "Content-Type": kind,
                    "x-upsert": "true" if upsert else "false",
                    "Cache-Control": "max-age=" + str(cache_control),
                },
            )
        )

    def download(self, path):
        """The file's bytes."""
        _, _, raw = self._http.send("GET", "/storage/v1/object/" + path_of(self._bucket, path))
        return raw

    def list(self, prefix="", *, limit=100, offset=0, sort_by="name", descending=False):
        """The files and folders directly under ``prefix``."""
        return record(
            self._http.json(
                "POST",
                "/storage/v1/object/list/" + urllib.parse.quote(self._bucket, safe=""),
                body={
                    "prefix": prefix,
                    "limit": limit,
                    "offset": offset,
                    "sortBy": {"column": sort_by, "order": "desc" if descending else "asc"},
                },
            )
        )

    def remove(self, paths):
        """Delete these files. Returns the ones that were deleted."""
        if isinstance(paths, str):
            paths = [paths]
        return record(
            self._http.json(
                "DELETE",
                "/storage/v1/object/" + urllib.parse.quote(self._bucket, safe=""),
                body={"prefixes": list(paths)},
            )
        )

    def move(self, source, destination):
        self._http.json(
            "POST",
            "/storage/v1/object/move",
            body={"bucketId": self._bucket, "sourceKey": source, "destinationKey": destination},
        )

    def copy(self, source, destination):
        self._http.json(
            "POST",
            "/storage/v1/object/copy",
            body={"bucketId": self._bucket, "sourceKey": source, "destinationKey": destination},
        )

    def create_signed_url(self, path, expires_in):
        """An address that opens a private file for ``expires_in`` seconds."""
        told = self._http.json(
            "POST",
            "/storage/v1/object/sign/" + path_of(self._bucket, path),
            body={"expiresIn": int(expires_in)},
        )
        signed = (told or {}).get("signedURL") or (told or {}).get("signedUrl")
        if not signed:
            raise VelteError("The project did not return a signed address.")
        return self._http.url + "/storage/v1" + signed

    def get_public_url(self, path):
        """The address of a file in a public bucket. Nothing is checked:
        the address works only if the bucket is public and the file is
        there."""
        return self._http.url + "/storage/v1/object/public/" + path_of(self._bucket, path)


class Storage:
    """The project's buckets."""

    def __init__(self, http):
        self._http = http

    def from_(self, bucket):
        return Bucket(self._http, bucket)

    def list_buckets(self):
        return record(self._http.json("GET", "/storage/v1/bucket"))

    def get_bucket(self, bucket):
        return record(
            self._http.json("GET", "/storage/v1/bucket/" + urllib.parse.quote(bucket, safe=""))
        )

    def create_bucket(self, bucket, *, public=False, file_size_limit=None, allowed_mime_types=None):
        body = {"id": bucket, "name": bucket, "public": bool(public)}
        if file_size_limit is not None:
            body["file_size_limit"] = file_size_limit
        if allowed_mime_types is not None:
            body["allowed_mime_types"] = list(allowed_mime_types)
        return record(self._http.json("POST", "/storage/v1/bucket", body=body))

    def empty_bucket(self, bucket):
        self._http.json(
            "POST", "/storage/v1/bucket/" + urllib.parse.quote(bucket, safe="") + "/empty", body={}
        )

    def delete_bucket(self, bucket):
        """Delete a bucket. It has to be empty first."""
        self._http.json("DELETE", "/storage/v1/bucket/" + urllib.parse.quote(bucket, safe=""))


class Functions:
    """The project's Edge Functions."""

    def __init__(self, http):
        self._http = http

    def invoke(self, name, *, body=None, headers=None, method="POST"):
        """Call a function. A dict or list is sent as JSON, bytes and text
        as they are. Returns parsed JSON when the function answers with
        JSON, text when it answers with text, and bytes otherwise."""
        sending = dict(headers or {})
        data = None
        if isinstance(body, (bytes, bytearray)):
            data, body = bytes(body), None
            sending.setdefault("Content-Type", "application/octet-stream")
        elif isinstance(body, str):
            data, body = body.encode("utf-8"), None
            sending.setdefault("Content-Type", "text/plain")
        _, told, raw = self._http.send(
            method,
            "/functions/v1/" + urllib.parse.quote(name, safe=""),
            body=body,
            data=data,
            headers=sending,
        )
        kind = (told.get("Content-Type") or "").split(";")[0].strip().lower()
        if kind == "application/json" or kind.endswith("+json"):
            return record(json.loads(raw.decode("utf-8"))) if raw.strip() else None
        if kind.startswith("text/"):
            return raw.decode("utf-8", "replace")
        return raw
