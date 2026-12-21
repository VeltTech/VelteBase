"""The client for applications that use a Velte project.

    from velte_client import create_client

    velte = create_client(VELTE_URL, VELTE_KEY)
    rows = velte.table("tasks").select("*").limit(5).execute().data

Both values are on the project's Connect screen. Nothing else needs
installing: the client uses only Python's standard library.
"""

import os

from ._auth import Auth, AuthResponse
from ._data import Data, Query, Response
from ._files import Bucket, Functions, Storage
from ._http import VERSION, Http, Record, VelteError

__version__ = VERSION
__all__ = [
    "AuthResponse",
    "Client",
    "Record",
    "Response",
    "VelteError",
    "create_client",
    "load_env",
]


def load_env(path=".env"):
    """Read ``NAME=value`` lines from a file into the environment, so the
    project's address and key can sit in a file beside the code instead of
    in it. A name the environment already has is left alone. Returns the
    names it set; a missing file sets none."""
    added = []
    try:
        with open(path, encoding="utf-8") as source:
            lines = source.read().splitlines()
    except FileNotFoundError:
        return added
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        name = name.strip()
        if name.startswith("export "):
            name = name[7:].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if name and name not in os.environ:
            os.environ[name] = value
            added.append(name)
    return added


class Client:
    """One Velte project.

    ``table()`` and ``rpc()`` reach the database, ``auth`` signs people in,
    ``storage`` holds files and ``functions`` calls Edge Functions. Once
    someone is signed in through ``auth``, everything else is done as them.
    """

    def __init__(self, url, key, *, schema=None, timeout=30, headers=None):
        if not url or not key:
            raise VelteError(
                "create_client needs the Project URL and a key. "
                "Both are on the project's Connect screen."
            )
        if not str(url).startswith(("http://", "https://")):
            raise VelteError("The Project URL starts with http:// or https://.")
        self._http = Http(str(url), str(key), timeout=timeout, headers=headers)
        self._data = Data(self._http, schema)
        self.auth = Auth(self._http)
        self.storage = Storage(self._http)
        self.functions = Functions(self._http)

    def table(self, name) -> Query:
        """A table or view, to read or change."""
        return self._data.table(name)

    # The name the JavaScript client uses; ``from`` is a word Python keeps.
    from_ = table

    def rpc(self, name, params=None) -> Query:
        """Call a database function with these arguments."""
        return self._data.rpc(name, params)

    def schema(self, name) -> Data:
        """Tables and functions of a schema other than ``public``."""
        return Data(self._http, name)


def create_client(url=None, key=None, *, schema=None, timeout=30, headers=None) -> Client:
    """Connect to a Velte project.

    ``url`` is the Project URL and ``key`` the publishable key, both from
    the project's Connect screen. Left out, they are read from ``VELTE_URL``
    and ``VELTE_KEY`` in the environment. Use the secret key only in code
    that runs on a server you control.
    """
    return Client(
        url or os.environ.get("VELTE_URL"),
        key or os.environ.get("VELTE_KEY"),
        schema=schema,
        timeout=timeout,
        headers=headers,
    )
