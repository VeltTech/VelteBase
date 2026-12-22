"""Studio at a project's public address, behind the console's own sign-in.

Studio holds full control of a project's database, so it never answers the
internet by itself. When projects have a public address (VELTE_PROJECT_URL)
and the console is served on a domain, the server's nginx sends every Studio
request on that address to the console first (deploy/project_sites.py):

1. An owner signed in to the console asks to open Studio. The console gives
   back a ticket good for one use within a minute, never Studio's password.
2. The browser takes the ticket to the project's address. nginx hands it to
   the console, which exchanges it for a Studio sign-in cookie that belongs
   to that address alone, and sends the browser on to the Studio page.
3. On every Studio request nginx asks the console whether the cookie still
   holds. It holds while the console sign-in it came from does, for an owner
   who can still see the project; the console then gives nginx Studio's own
   sign-in to pass on. Signing out of the console ends it.

Only nginx can ask: each question carries a key only it and the console know.
Sign-ins are kept in memory, so a console restart asks for Studio once more.
"""

import base64
import hashlib
import os
import secrets
import threading
import time

KEY_FILE = "studio-gate.key"
COOKIE = "__Host-velte_studio"
TICKET_SECONDS = 60
SESSION_SECONDS = 12 * 3600
# How long a yes is remembered, so each of a page's many files does not ask
# the catalogue again. A sign-out takes effect within this.
REMEMBER_SECONDS = 10
HOME = "/project/default"
clock = time.time


def gate_key(root):
    """The key nginx sends with each question, made once, readable by the
    console's owner and root only."""
    path = root / KEY_FILE
    if not path.exists():
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "w") as out:
                out.write(secrets.token_urlsafe(32))
    return path.read_text().strip()


def safe_path(to):
    """A Studio page on the same address, or Studio's home."""
    if (
        not isinstance(to, str)
        or not to.startswith("/")
        or to[1:2] in ("/", "\\")
        or len(to) > 2000
        or any(ord(c) <= 32 or ord(c) == 127 for c in to)
    ):
        return HOME
    return to


def basic(username, password):
    return "Basic " + base64.b64encode(("%s:%s" % (username, password)).encode()).decode()


def hashed(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Gate:
    def __init__(self, root):
        self.key = gate_key(root)
        self.lock = threading.Lock()
        self.tickets = {}
        self.sessions = {}
        self.remembered = {}

    def asked_by_nginx(self, given):
        return isinstance(given, str) and secrets.compare_digest(given.encode(), self.key.encode())

    def _tidy(self, now):
        for table, life in ((self.tickets, TICKET_SECONDS), (self.sessions, SESSION_SECONDS)):
            for old in [k for k, v in table.items() if v["at"] < now - life]:
                del table[old]
        for old in [k for k, v in self.remembered.items() if v[0] < now - REMEMBER_SECONDS]:
            del self.remembered[old]

    def ticket(self, member, sign_in, version, ref):
        token = secrets.token_urlsafe(32)
        now = clock()
        with self.lock:
            self._tidy(now)
            self.tickets[hashed(token)] = dict(member=member, sign_in=sign_in, version=version, ref=ref, at=now)
        return token

    def enter(self, ticket, ref):
        """A Studio sign-in for a fresh ticket of this project, or None. A
        ticket works once."""
        if not isinstance(ticket, str) or not ticket:
            return None
        now = clock()
        with self.lock:
            self._tidy(now)
            held = self.tickets.pop(hashed(ticket), None)
            if not held or held["ref"] != ref:
                return None
            token = secrets.token_urlsafe(32)
            self.sessions[hashed(token)] = dict(held, at=now)
        return token

    def find(self, token, ref):
        """The sign-in behind this cookie for this project, or None."""
        if not isinstance(token, str) or not token:
            return None
        now = clock()
        with self.lock:
            self._tidy(now)
            held = self.sessions.get(hashed(token))
            return dict(held) if held and held["ref"] == ref else None

    def recall(self, token):
        with self.lock:
            kept = self.remembered.get(hashed(token))
            return kept[1] if kept and kept[0] >= clock() - REMEMBER_SECONDS else None

    def remember(self, token, answer):
        with self.lock:
            self.remembered[hashed(token)] = (clock(), answer)
