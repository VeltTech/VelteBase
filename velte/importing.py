"""Imports started from the console's Import data page.

The work is migration.py's, unchanged: the same checks, the same single
transaction, the same verified TLS. What differs is who answers its
questions. At a terminal that is the keyboard. Here it is the owner's
browser, through the console, which listens on this computer only.

Secrets typed on the page are held in memory for the one job and handed
over once. They are never written down, logged or sent back.
"""

from pathlib import Path
import re
import shutil
import tempfile
import traceback
from threading import Event, Lock, Thread
import time
from types import SimpleNamespace

from . import migration
from .migration import ImportIssue

# How long a finished check waits for the owner to say copy or cancel. The
# source keeps a read-only snapshot open for as long.
REVIEW_SECONDS = 600
# The certificate that last proved a connection, kept beside the catalog. It
# is the cloud's public certificate, not a secret, and saves choosing the
# same file for every import.
KEPT = "import-certificate.pem"
RUNNING = ("checking", "review", "copying")
# Log lines an import keeps for the page to show.
KEPT_LINES = 1200
CERTIFICATE = re.compile(
    r"\s*(-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----\s*)+"
)


class Busy(ValueError):
    """An import is already under way for this project."""


def certificate_text(text):
    """A certificate chain as the cloud dashboard downloads it, or nothing."""
    if text in (None, ""):
        return None
    if not isinstance(text, str) or len(text) > 7000 or not CERTIFICATE.fullmatch(text):
        raise ImportIssue(
            "Choose the certificate file downloaded from the source project's Database Settings."
        )
    return text.replace("\r\n", "\n")


HERE = Path(__file__).resolve().parent
FAULTS = "import-faults.log"


def steps(exc):
    """Where an error passed through Velte's own code, innermost last."""
    return [
        (Path(frame.filename).name, frame.lineno, frame.name)
        for frame in traceback.extract_tb(exc.__traceback__)
        if Path(frame.filename).resolve().parent == HERE
    ]


def fault(exc):
    """The kind of error and the line of Velte it came from. Never its words."""
    kind = type(exc).__name__
    passed = steps(exc)
    if not passed:
        return kind
    name, line, _ = passed[-1]
    return f"{kind} at {name} line {line}"


def remember_fault(root, kind, exc):
    """Keep the path the error took, for whoever has to find it. The error's
    own words are left out: they can hold an address or a row."""
    try:
        with (Path(root) / FAULTS).open("a", encoding="utf8", newline="\n") as log:
            log.write(
                time.strftime("%Y-%m-%d %H:%M:%S ")
                + f"{kind} import: {type(exc).__name__}\n"
                + "".join(f"    {name}:{line} in {func}\n" for name, line, func in steps(exc))
            )
    except OSError:
        pass


class Job(Thread):
    """One import, answering migration.py's questions for the console."""

    certificate_hint = "choose it under Database certificate, then check again."

    def __init__(self, store, kind, args, answers, certificate=None):
        super().__init__(daemon=True, name="velte-import-" + args.ref)
        self.store, self.kind, self.args = store, kind, args
        self.answers = dict(answers)
        self.pem = certificate
        self.proved = None
        self.guard = Lock()
        self.decided = Event()
        self.go = False
        self.state = "checking" if kind == "database" else "copying"
        self.milestone = {"phase": "connect" if kind == "database" else "buckets"}
        self.lines, self.plan, self.error, self.needs = [], None, None, None
        # When each line was written, so the page can show the log with times.
        self.stamps = []
        self.started, self.finished = time.time(), None

    # What migration.py asks of whoever runs it.

    def ready(self):
        pass

    def progress(self, phase, completed=0, total=0, item=None):
        # Only phase names, counts and the name of the table or bucket in
        # hand, which the log names too. No SQL, credentials or row contents.
        with self.guard:
            self.milestone = {"phase": phase, "completed": completed, "total": total}
            if item:
                self.milestone["item"] = str(item)[:120]

    def say(self, *words):
        text = " ".join(str(word) for word in words).strip()
        if text:
            with self.guard:
                self.note(text[:300])

    def note(self, text):
        """Add a line and its time. Hold the guard. A database of a thousand
        tables keeps every line; beyond that the oldest go."""
        self.lines.append(text)
        self.stamps.append(round(time.time(), 3))
        del self.lines[:-KEPT_LINES], self.stamps[:-KEPT_LINES]

    def secret(self, name):
        # Handed over once. Nothing keeps it after the work has it.
        return self.answers.pop(name, "")

    def connected(self):
        """The connection was verified. Remember what verified it."""
        if self.pem:
            self.proved = self.pem

    def certificate(self):
        with self.guard:
            self.needs = "certificate"
        raise ImportIssue(
            "This connection could not be verified. Download the certificate from the "
            "source project's Database Settings, choose it under Database certificate, "
            "then check again."
        )

    def review(self, project, ref, plan):
        with self.guard:
            self.plan = {
                "source": ref,
                "version": plan.major,
                "schemas": list(plan.schemas),
                "tables": len(plan.tables),
                "sequences": len(plan.sequences),
                "users": plan.users,
                "buckets": plan.buckets,
                "files": plan.files,
                # Turned on in the destination before the tables are made.
                "extensions": [name for name, _ in plan.enable],
                # Kinds of bucket this import leaves where they are.
                "otherBuckets": {k: n for k, n in plan.elsewhere.items() if n},
                # Bucket settings in use that this Velte's Storage cannot keep.
                "leftOut": migration.left_out_notes(plan.left_out),
            }

    def confirm(self, ref, what):
        if what != "database":
            # The files step starts from a button beside its own warning.
            return True
        with self.guard:
            self.state = "review"
            self.milestone = {"phase": "review"}
        self.decided.wait(REVIEW_SECONDS)
        with self.guard:
            if not self.decided.is_set():
                self.note("Nobody answered in time, so the check was closed.")
            self.decided.set()
            if self.go:
                self.state = "copying"
                self.milestone = {"phase": "schema"}
            return self.go

    # The console's side.

    def decide(self, go):
        with self.guard:
            if self.state != "review" or self.decided.is_set():
                return False
            self.go = bool(go)
            self.decided.set()
            return True

    def run(self):
        folder = None
        try:
            kept = self.store.root / KEPT
            if self.pem:
                folder = tempfile.mkdtemp(prefix="velte-import-")
                path = Path(folder) / "source-ca.crt"
                path.write_text(self.pem, encoding="ascii", newline="\n")
                self.args.ca = str(path)
            elif self.kind == "database" and kept.is_file():
                self.args.ca = str(kept)
            outcome = migration.run_import(self.store, self.args, self)
            state = "cancelled" if outcome == "cancelled" else "done"
            error = None
        except ImportIssue as exc:
            state, error = "failed", str(exc)
        except Exception as exc:
            # Anything unforeseen may carry connection details in its words.
            # Say only what kind of fault it was and where in Velte it arose,
            # which is enough to find it and gives nothing away.
            state = "failed"
            where = fault(exc)
            error = (
                "The import stopped on a fault in Velte itself"
                + (f" ({where})" if where else "")
                + ". Nothing you entered caused it. Check the project before trying again."
            )
            remember_fault(self.store.root, self.kind, exc)
        finally:
            self.answers.clear()
            if self.proved:
                try:
                    (self.store.root / KEPT).write_text(self.proved, encoding="ascii", newline="\n")
                except OSError:
                    pass
            self.pem = self.proved = None
            if folder:
                shutil.rmtree(folder, ignore_errors=True)
        with self.guard:
            self.state, self.error, self.finished = state, error, time.time()

    def status(self):
        with self.guard:
            return {
                "kind": self.kind,
                "state": self.state,
                "progress": dict(self.milestone),
                "startedAt": self.started,
                "finishedAt": self.finished,
                "lines": list(self.lines),
                "stamps": list(self.stamps),
                "plan": self.plan,
                "error": self.error,
                "needs": self.needs,
                "source": self.args.source,
            }


class Imports:
    """The imports this console is running, one per project at most."""

    def __init__(self, store):
        self.store, self.jobs, self.guard = store, {}, Lock()
        self.counted = {}

    def begin(self, job):
        with self.guard:
            current = self.jobs.get(job.args.ref)
            if current and current.state in RUNNING:
                raise Busy(
                    "An import is already under way for this project. Wait for it to finish."
                )
            self.jobs[job.args.ref] = job
            self.counted.pop(job.args.ref, None)
        job.start()
        return job

    def database(self, project, source, host, password, certificate=None):
        """Check the source, wait for the owner, then copy the database."""
        pem = certificate_text(certificate)
        # Refuse a wrong address here, before anything is started.
        migration.source_address(source, host)
        if not isinstance(password, str) or not password or len(password) > 1024:
            raise ImportIssue("A database password is required.")
        args = SimpleNamespace(
            action="import-database",
            ref=project["ref"],
            source=source,
            host=host,
            ca=None,
            preview=False,
        )
        return self.begin(Job(self.store, "database", args, {"database": password}, pem))

    def files(self, project, source, region, key_id, key_secret):
        """Copy the files of buckets the database import already created."""
        for value in (key_id, key_secret):
            if not isinstance(value, str) or not value or len(value) > 512:
                raise ImportIssue("Both temporary S3 credentials are required.")
        if not isinstance(source, str) or not isinstance(region, str):
            raise ImportIssue(
                "Check your source project and the region shown in S3 settings."
            )
        args = SimpleNamespace(
            action="import-storage", ref=project["ref"], source=source, region=region
        )
        answers = {"s3 id": key_id, "s3 secret": key_secret}
        return self.begin(Job(self.store, "files", args, answers))

    def certificate_kept(self):
        """Whether a certificate from an earlier import is ready to be used."""
        return (self.store.root / KEPT).is_file()

    def buckets(self, project):
        """How many Storage buckets the project holds besides Velte's sample,
        or None when it cannot be asked. Remembered for a few seconds."""
        ref = project["ref"]
        known = self.counted.get(ref)
        if known and time.monotonic() - known[0] < 15:
            return known[1]
        try:
            config = migration.project_settings(migration.directory(self.store.root, project))
            address = migration.destination(project, config) | {"connect_timeout": 2}
            with migration.psycopg.connect(**address) as db:
                found = int(
                    db.execute(
                        "SELECT count(*) FROM storage.buckets WHERE id <> 'pilot-files'"
                    ).fetchone()[0]
                )
        except Exception:
            found = None
        self.counted[ref] = (time.monotonic(), found)
        return found

    def status(self, ref):
        job = self.jobs.get(ref)
        return job.status() if job else None

    def decide(self, ref, go):
        job = self.jobs.get(ref)
        return bool(job and job.decide(go))
