"""Where recovery sets are kept.

A repository is a folder, or a bucket spoken to over S3. Both are used the
same way: a file is put under a name, read back, listed and, by the one
operation allowed to, removed. Which repositories exist, and the keys of an
S3 one, are set on this computer in repositories.json in the state folder.
The catalogue only ever holds a repository's name.

How far a repository is from the projects it protects is its class:

    same-disk   on the drive that holds the projects
    local       another drive of this computer, or a service on this computer
    off-host    somewhere else

Only off-host survives the loss of this computer, and nothing else is ever
reported as off-host.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
from urllib.parse import urlsplit

import requests

from .filecopy import Answer, BLOCK, EMPTY, Service
from .store import now

FILE = "repositories.json"
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,30}")
KEY = re.compile(r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*")
IDENTITY = "velte-repository.json"


class Unavailable(Exception):
    """The repository cannot be reached or used right now. Safe to show."""

    code = "repository_unavailable"


class Misconfigured(Unavailable):
    """The repository's settings on this computer are wrong."""

    code = "repository_misconfigured"


def safe(key):
    if not KEY.fullmatch(key) or ".." in key.split("/"):
        raise Misconfigured("A recovery set named a file outside its repository.")
    return key


def digest(path):
    found = hashlib.sha256()
    with open(path, "rb") as source:
        for block in iter(lambda: source.read(BLOCK), b""):
            found.update(block)
    return found.hexdigest()


class Folder:
    kind = "folder"

    def __init__(self, name, path, root=None, may_remove=True):
        self.name, self.path, self.may_remove = name, Path(path), may_remove
        if not self.path.is_absolute():
            raise Misconfigured("A folder repository needs a full path.")
        text = str(self.path)
        if text.startswith("\\\\") or text.startswith("//"):
            # A share on another computer. Whether it is one is the operator's
            # word, so it is called a network share and not off-host.
            self.distance = "network-share"
        elif root is not None and Path(root).resolve().anchor.lower() == self.path.resolve().anchor.lower():
            self.distance = "same-disk"
        else:
            self.distance = "local"

    def where(self, key):
        return self.path / Path(*safe(key).split("/"))

    def check(self):
        try:
            self.path.mkdir(parents=True, exist_ok=True)
            probe = self.path / (".probe-" + secrets.token_hex(4))
            probe.write_bytes(b"velte")
            probe.unlink()
        except OSError as exc:
            raise Unavailable(
                'The repository "%s" cannot be written to. Check that its folder is there.' % self.name
            ) from exc

    def free(self):
        try:
            return shutil.disk_usage(self.path).free
        except OSError:
            return None

    def put(self, key, source):
        target = self.where(key)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            draft = target.with_name(target.name + ".part-" + secrets.token_hex(4))
            shutil.copyfile(source, draft)
            os.replace(draft, target)
        except OSError as exc:
            raise Unavailable('The repository "%s" did not take a file.' % self.name) from exc

    def write(self, key, data):
        target = self.where(key)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            draft = target.with_name(target.name + ".part-" + secrets.token_hex(4))
            draft.write_bytes(data)
            os.replace(draft, target)
        except OSError as exc:
            raise Unavailable('The repository "%s" did not take a file.' % self.name) from exc

    def read(self, key, limit=8 << 20):
        try:
            with open(self.where(key), "rb") as source:
                data = source.read(limit + 1)
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise Unavailable('The repository "%s" could not be read.' % self.name) from exc
        if len(data) > limit:
            raise Unavailable("A file in the repository is larger than it should be.")
        return data

    def get(self, key, target):
        try:
            shutil.copyfile(self.where(key), target)
        except FileNotFoundError:
            return False
        except OSError as exc:
            raise Unavailable('The repository "%s" could not be read.' % self.name) from exc
        return True

    def digest(self, key):
        """The SHA-256 and length of a stored file, read back from where it
        is kept, or None when it is not there."""
        try:
            path = self.where(key)
            return digest(path), path.stat().st_size
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise Unavailable('The repository "%s" could not be read.' % self.name) from exc

    def list(self, prefix):
        base = self.where(prefix) if prefix else self.path
        found = {}
        try:
            if not base.is_dir():
                return found
            for path in base.rglob("*"):
                if path.is_file() and ".part-" not in path.name and not path.name.startswith(".probe-"):
                    found[path.relative_to(self.path).as_posix()] = path.stat().st_size
        except OSError as exc:
            raise Unavailable('The repository "%s" could not be listed.' % self.name) from exc
        return found

    def remove(self, key):
        if not self.may_remove:
            raise Misconfigured('This installation may only add to the repository "%s".' % self.name)
        try:
            self.where(key).unlink(missing_ok=True)
            folder = self.where(key).parent
            while folder != self.path and not any(folder.iterdir()):
                folder.rmdir()
                folder = folder.parent
        except OSError as exc:
            raise Unavailable('The repository "%s" did not remove a file.' % self.name) from exc


class Bucket:
    """A bucket of an S3 service: the off-host kind of repository."""

    kind = "s3"

    def __init__(self, name, endpoint, region, bucket, key_id, secret, prefix="", remover=None, may_remove=True):
        self.name, self.bucket = name, bucket
        self.prefix = prefix.strip("/") + "/" if prefix.strip("/") else ""
        try:
            self.service = Service(endpoint, region, key_id, secret, 'repository "%s"' % name)
            # Removing can be given keys of its own, so the keys that write
            # sets every day cannot also destroy them.
            self.remover = Service(endpoint, region, *remover, 'repository "%s"' % name) if remover else None
        except ValueError as exc:
            raise Misconfigured(str(exc)) from exc
        self.may_remove = may_remove
        self.removal = "separate keys" if remover else "the writing keys" if may_remove else "not allowed from here"
        # A service on this computer is lost with this computer.
        self.distance = "local" if urlsplit(endpoint).hostname in ("127.0.0.1", "localhost") else "off-host"

    def trouble(self, exc, doing):
        if isinstance(exc, Answer) and exc.status in (401, 403):
            # Keys do not start working by waiting: this needs a person.
            return Misconfigured(
                'The repository "%s" refused its keys. Check them in repositories.json.' % self.name
            )
        if isinstance(exc, Answer) and exc.code == "NoSuchBucket":
            return Misconfigured('The repository "%s" has no such bucket.' % self.name)
        if isinstance(exc, Answer) and (exc.status == 413 or exc.code == "EntityTooLarge"):
            return Misconfigured(
                'A file is larger than the repository "%s" accepts. Lower the part size.' % self.name
            )
        detail = "%s %s" % (exc.status, exc.code) if isinstance(exc, Answer) else type(exc).__name__
        return Unavailable('The repository "%s" could not %s (%s).' % (self.name, doing, detail.strip()))

    def check(self):
        try:
            self.service.ask("GET", self.bucket, query=[("list-type", "2"), ("max-keys", "1")]).close()
        except Answer as said:
            raise self.trouble(said, "be listed") from None
        except requests.RequestException as exc:
            raise self.trouble(exc, "be reached") from None

    def free(self):
        return None

    def put(self, key, source):
        size = os.path.getsize(source)
        try:
            with open(source, "rb") as body:
                self.service.write(
                    self.bucket, self.prefix + safe(key), _Sized(body, size) if size else b"",
                    digest(source) if size else EMPTY,
                )
        except (Answer, requests.RequestException, OSError) as exc:
            raise self.trouble(exc, "take a file") from None

    def write(self, key, data):
        try:
            self.service.write(self.bucket, self.prefix + safe(key), data, hashlib.sha256(data).hexdigest())
        except (Answer, requests.RequestException) as exc:
            raise self.trouble(exc, "take a file") from None

    def _open(self, key):
        try:
            return self.service.read(self.bucket, self.prefix + safe(key))
        except Answer as said:
            if said.status == 404:
                return None
            raise self.trouble(said, "be read") from None
        except requests.RequestException as exc:
            raise self.trouble(exc, "be read") from None

    def read(self, key, limit=8 << 20):
        answer = self._open(key)
        if answer is None:
            return None
        try:
            data = answer.raw.read(limit + 1, decode_content=False)
        except (requests.RequestException, OSError) as exc:
            raise self.trouble(exc, "be read") from None
        finally:
            answer.close()
        if len(data) > limit:
            raise Unavailable("A file in the repository is larger than it should be.")
        return data

    def get(self, key, target):
        answer = self._open(key)
        if answer is None:
            return False
        try:
            with open(target, "wb") as out:
                for block in answer.raw.stream(BLOCK, decode_content=False):
                    out.write(block)
        except (requests.RequestException, OSError) as exc:
            raise self.trouble(exc, "be read") from None
        finally:
            answer.close()
        return True

    def digest(self, key):
        answer = self._open(key)
        if answer is None:
            return None
        found, length = hashlib.sha256(), 0
        try:
            for block in answer.raw.stream(BLOCK, decode_content=False):
                found.update(block)
                length += len(block)
        except (requests.RequestException, OSError) as exc:
            raise self.trouble(exc, "be read") from None
        finally:
            answer.close()
        return found.hexdigest(), length

    def list(self, prefix):
        from .filecopy import Refused

        try:
            names = self.service.names(self.bucket)
        except Refused as said:
            raise Unavailable(str(said)) from None
        start = self.prefix + prefix
        return {
            name[len(self.prefix):]: size for name, size in names.items() if name.startswith(start)
        }

    def remove(self, key):
        if not self.may_remove:
            raise Misconfigured('This installation may only add to the repository "%s".' % self.name)
        try:
            (self.remover or self.service).ask("DELETE", self.bucket, self.prefix + safe(key)).close()
        except Answer as said:
            if said.status != 404:
                raise self.trouble(said, "remove a file") from None
        except requests.RequestException as exc:
            raise self.trouble(exc, "remove a file") from None


class _Sized:
    """An open file as a request body whose length is known before it is sent."""

    def __init__(self, body, length):
        self.body, self.length = body, length

    def __len__(self):
        return self.length

    def __iter__(self):
        self.body.seek(0)
        return iter(lambda: self.body.read(BLOCK), b"")


def settings(root):
    try:
        found = json.loads((Path(root) / FILE).read_text(encoding="utf8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise Misconfigured("repositories.json in the state folder could not be read.") from exc
    if not isinstance(found, dict) or not isinstance(found.get("repositories"), dict):
        raise Misconfigured("repositories.json in the state folder is not laid out as expected.")
    return found


def build(root, name, entry):
    if not NAME.fullmatch(name) or not isinstance(entry, dict):
        raise Misconfigured("A repository in repositories.json has a name that cannot be used.")
    may_remove = entry.get("remove", True) is not False
    if entry.get("kind") == "folder" and isinstance(entry.get("path"), str):
        return Folder(name, entry["path"], root, may_remove)
    if entry.get("kind") == "s3" and all(
        isinstance(entry.get(k), str) and entry.get(k) for k in ("endpoint", "region", "bucket", "keyId", "secret")
    ):
        return Bucket(
            name, entry["endpoint"], entry["region"], entry["bucket"], entry["keyId"], entry["secret"],
            entry.get("prefix") or "",
            (entry["removeKeyId"], entry["removeSecret"])
            if isinstance(entry.get("removeKeyId"), str) and isinstance(entry.get("removeSecret"), str) and may_remove
            else None,
            may_remove,
        )
    raise Misconfigured('The repository "%s" in repositories.json is incomplete.' % name)


def available(root):
    """Every repository this computer is set up with, by name, and which one
    a new policy uses. With no settings file there is one, on this drive."""
    found = settings(root)
    if found is None:
        return {"default": Folder("default", Path(root).resolve() / "backups", root)}, "default"
    made = {name: build(root, name, entry) for name, entry in found["repositories"].items()}
    first = found.get("default")
    if first not in made:
        first = next(iter(made), None)
    return made, first


def named(root, name=None):
    made, first = available(root)
    chosen = made.get(name or first)
    if chosen is None:
        raise Misconfigured("This computer has no repository named %s." % ascii(name or "default"))
    return chosen


def identity(repo, *, create=False):
    """What a repository says it is. Written once, when it is first used, so
    a folder that was swapped for another one is noticed."""
    raw = repo.read(IDENTITY, limit=4096)
    if raw is None:
        if not create:
            return None
        made = {"format": 1, "id": "repo-" + secrets.token_hex(8), "created": now()}
        repo.write(IDENTITY, json.dumps(made, indent=1).encode("utf8"))
        return made
    try:
        found = json.loads(raw)
        if not isinstance(found, dict) or not isinstance(found.get("id"), str):
            raise ValueError
    except ValueError as exc:
        raise Misconfigured('The repository "%s" is not a Velte repository.' % repo.name) from exc
    return found


KNOWN = "repositories-known.json"


def confirm(root, repo):
    """Check that a repository can be used and is the one this installation
    has been using. The first time, it is given an identity and remembered.
    After that an empty place where it should be, such as the folder a drive
    used to be attached at, is not quietly started afresh."""
    repo.check()
    path = Path(root) / KNOWN
    try:
        known = json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        known = {}
    expected = known.get(repo.name)
    found = identity(repo, create=expected is None)
    if found is None:
        raise Unavailable(
            'The repository "%s" is there but empty. Its drive or bucket may not be the one that holds the sets.'
            % repo.name
        )
    if expected is None:
        known[repo.name] = found["id"]
        draft = path.with_suffix(".new")
        draft.write_text(json.dumps(known, indent=1), encoding="utf8")
        os.replace(draft, path)
    elif expected != found["id"]:
        raise Misconfigured(
            'The repository "%s" is not the one this installation has been using. If it was replaced on purpose, '
            "remove its line from %s in the state folder." % (repo.name, KNOWN)
        )
    return found


def describe(repo):
    """What may be said about a repository. Never its keys."""
    return {
        "name": repo.name, "kind": repo.kind, "distance": repo.distance,
        "removal": getattr(repo, "removal", "allowed" if repo.may_remove else "not allowed from here"),
    }
