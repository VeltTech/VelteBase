"""Sealing recovery sets: who can read one, and how one is known to be Velte's.

Two keys do two jobs. A recovery set is encrypted to a recipient, in the age
format, so the console can write a backup with a public key and nothing that
reads one back. Reading one back takes the matching identity, which belongs
in the recovery kit, held away from this computer and from the backups. A
set's manifest is signed with a separate Ed25519 key, so a set somebody else
wrote into the repository is refused before any of it is run.

The age format is read by the standard `age` program as well, so a set can be
opened on a clean computer that has no Velte on it.
"""

import base64
from datetime import datetime, timezone
import hashlib
import json
import os

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
import pyrage
from pyrage import x25519

FOLDER = "recovery"
RECIPIENTS, IDENTITIES, SIGNING, TRUSTED = (
    "recipients.txt",
    "identities.txt",
    "signing.key",
    "trusted-signers.txt",
)
# Which reading keys are on this computer only for one restore, and until when.
LENT = "lent.json"
# A recovery kit is a few hundred bytes. Anything much larger is not one.
KIT_BYTES = 64 * 1024


class KeyIssue(Exception):
    """A key is missing or is not the right one. Safe to show."""

    code = "key_unavailable"


def canonical(value):
    """The one way a manifest is written before it is signed or hashed."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def lines(path, start=""):
    try:
        text = path.read_text(encoding="utf8")
    except OSError:
        return []
    return [line.strip() for line in text.splitlines() if line.strip().startswith(start) and line.strip()[:1] != "#"]


def private(path, text):
    """Write a secret so only this account reads it, never half written."""
    draft = path.with_name(path.name + ".new")
    fd = os.open(draft, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf8", newline="\n") as out:
        out.write(text)
    os.replace(draft, path)


def key_name(recipient):
    """A short name for a recipient, to say which key a set was sealed for."""
    return "k-" + hashlib.sha256(recipient.encode()).hexdigest()[:10]


def recipients(root):
    return lines(root / FOLDER / RECIPIENTS, "age1")


def trusted(root):
    return lines(root / FOLDER / TRUSTED, "ed25519:")


def identities_here(root):
    return lines(root / FOLDER / IDENTITIES, "AGE-SECRET-KEY-")


def ready(root):
    """Whether this installation can seal a set at all."""
    return bool(recipients(root)) and (root / FOLDER / SIGNING).is_file() and bool(trusted(root))


def custody(root):
    """What may be said about the keys. Never a key that reads or signs."""
    found = recipients(root)
    return {
        "ready": ready(root),
        "key": key_name(found[0]) if found else None,
        # A backup kept beside the key that opens it protects against a lost
        # file, not against a lost computer.
        "identityHere": bool(identities_here(root)),
        # Here only while one restore runs, then taken off again.
        "lent": lent(root),
        "signers": len(trusted(root)),
    }


def identity_name(identity):
    """The name of the key an identity reads: the same name its sets carry."""
    try:
        return key_name(str(x25519.Identity.from_str(identity).to_public()))
    except pyrage.IdentityError as exc:
        raise KeyIssue("A reading key in the recovery kit is not valid.") from exc


def kit_identities(text):
    """The reading keys in a recovery kit a person handed over as text."""
    if not isinstance(text, str) or not text.strip():
        raise KeyIssue("Choose the recovery kit file.")
    if len(text.encode("utf8", "replace")) > KIT_BYTES:
        raise KeyIssue("That file is too large to be a recovery kit.")
    found = [
        line.strip() for line in text.splitlines()
        if line.strip().startswith("AGE-SECRET-KEY-")
    ]
    if not found:
        raise KeyIssue("That file is not a recovery kit: it holds no reading key.")
    found = list(dict.fromkeys(found))
    for identity in found:
        identity_name(identity)
    return found


def opens(identities, key):
    """Whether one of these reading keys is the one a set was sealed for."""
    return any(identity_name(identity) == key for identity in identities)


def lent(root):
    """The restore a reading key is here for, or None."""
    try:
        found = json.loads((root / FOLDER / LENT).read_text(encoding="utf8"))
        return {"job": found.get("job"), "until": float(found["until"])}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def lend(root, identities, *, until, job=None):
    """Put a kit's reading keys on this computer for one restore. Only the
    ones that were not here already are remembered, so taking them off again
    leaves alone a key somebody chose to keep here."""
    folder = root / FOLDER
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    here = identities_here(root)
    try:
        earlier = json.loads((folder / LENT).read_text(encoding="utf8")).get("names", [])
    except (OSError, ValueError):
        earlier = []
    added = [identity for identity in identities if identity not in here]
    names = list(dict.fromkeys(earlier + [identity_name(identity) for identity in added]))
    if not names:
        return False
    # The note first: a key that is here with no note would never be taken off.
    private(folder / LENT, json.dumps({"job": job, "until": until, "names": names}) + "\n")
    if added:
        private(folder / IDENTITIES, "\n".join(dict.fromkeys(added + here)) + "\n")
    return True


def lent_to(root, job):
    """Say which restore the lent key is for, once that restore has a number."""
    path = root / FOLDER / LENT
    try:
        found = json.loads(path.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return
    private(path, json.dumps(found | {"job": job}) + "\n")


def take_back(root):
    """Take the lent reading keys off this computer again."""
    folder = root / FOLDER
    try:
        names = set(json.loads((folder / LENT).read_text(encoding="utf8")).get("names", []))
    except (OSError, ValueError):
        names = set()
    kept = []
    for identity in identities_here(root):
        try:
            if identity_name(identity) not in names:
                kept.append(identity)
        except KeyIssue:
            kept.append(identity)
    if kept:
        private(folder / IDENTITIES, "\n".join(kept) + "\n")
    elif names:
        (folder / IDENTITIES).unlink(missing_ok=True)
    (folder / LENT).unlink(missing_ok=True)


def signer(root):
    try:
        raw = base64.b64decode((root / FOLDER / SIGNING).read_text(encoding="ascii").strip())
        return Ed25519PrivateKey.from_private_bytes(raw)
    except (OSError, ValueError) as exc:
        raise KeyIssue("This installation's signing key is missing. Restore it from the recovery kit.") from exc


def verify_name(public):
    raw = public.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return "ed25519:" + base64.b64encode(raw).decode("ascii")


def sign(root, data):
    return base64.b64encode(signer(root).sign(data)).decode("ascii")


def signed_by(keys, data, signature):
    """Which of the trusted keys signed this, or None."""
    try:
        given = base64.b64decode(signature, validate=True)
    except (ValueError, TypeError):
        return None
    for name in keys:
        try:
            public = Ed25519PublicKey.from_public_bytes(base64.b64decode(name.removeprefix("ed25519:")))
            public.verify(given, data)
            return name
        except (InvalidSignature, ValueError):
            continue
    return None


def kit(root, fresh_identity=None, earlier=()):
    """The recovery kit as text: everything a person needs to open this
    installation's sets without this computer. It holds the key that reads
    them, so it is shown once and kept somewhere else."""
    held = list(dict.fromkeys(([fresh_identity] if fresh_identity else []) + identities_here(root) + list(earlier)))
    return kit_text(recipients(root), trusted(root), held)


def kit_text(found, signers, held):
    return "\n".join(
        [
            "# Velte recovery kit",
            "# Made " + datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "# Keep this away from the computer running Velte and away from the backups.",
            "# Whoever holds it can read every recovery set sealed for these keys.",
            "#",
            "# Sets are sealed for: " + ", ".join(key_name(r) for r in found),
            "# Recipients (public):",
            *("#   " + r for r in found),
            "# Manifests are signed by (public):",
            *("#   " + name for name in signers),
            "#",
            "# The lines below are age identities. Save this whole file and pass it",
            "# as --kit to `python manage.py recovery ...`, or as -i to `age -d`.",
            *held,
            "",
        ]
    )


def setup(root, *, keep_identity=False):
    """Make this installation's keys, once. Returns the recovery kit, which
    is the only copy of the reading key unless keep_identity is set."""
    folder = root / FOLDER
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if recipients(root) or (folder / SIGNING).exists():
        raise KeyIssue("This installation already has recovery keys. Rotate them instead.")
    return add_keys(root, keep_identity=keep_identity, new_signer=True)


def add_keys(root, *, keep_identity, new_signer, earlier=()):
    folder = root / FOLDER
    identity = x25519.Identity.generate()
    private(folder / RECIPIENTS, "\n".join([str(identity.to_public()), *recipients(root)]) + "\n")
    if new_signer:
        globals()["new_signer"](root)
    if keep_identity:
        private(folder / IDENTITIES, "\n".join([str(identity), *identities_here(root)]) + "\n")
    return kit(root, str(identity), earlier)


def draft(root, earlier=()):
    """New keys that are not in use yet, and the kit that goes with them.
    Nothing on this computer changes until `adopt` is given the same draft:
    a key whose kit nobody saved must never be the key sets are sealed for."""
    identity = x25519.Identity.generate()
    key = Ed25519PrivateKey.generate()
    raw = key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    before = recipients(root)
    # The new reading key and the ones the caller handed over, never a key
    # kept or lent on this computer: the kit leaves this computer through
    # the browser.
    held = list(dict.fromkeys([str(identity)] + list(earlier)))
    return {
        "identity": str(identity),
        "recipient": str(identity.to_public()),
        "signing": base64.b64encode(raw).decode("ascii"),
        "signer": verify_name(key.public_key()),
        "before": before,
        "kit": kit_text([str(identity.to_public()), *before], [verify_name(key.public_key()), *trusted(root)], held),
    }


def adopt(root, drafted):
    """Bring drafted keys into use: new sets are sealed for them from now on.
    Earlier keys and signers stay known, so earlier sets still verify."""
    folder = root / FOLDER
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if recipients(root) != drafted["before"]:
        raise KeyIssue("The recovery keys changed while this kit was being saved. Start again.")
    earlier_signers = trusted(root)
    private(folder / RECIPIENTS, "\n".join([drafted["recipient"], *drafted["before"]]) + "\n")
    private(folder / SIGNING, drafted["signing"] + "\n")
    private(folder / TRUSTED, "\n".join([drafted["signer"], *earlier_signers]) + "\n")


def new_signer(root):
    """A fresh key for signing manifests on this computer. Earlier signers
    stay trusted, so the sets they signed still verify."""
    folder = root / FOLDER
    key = Ed25519PrivateKey.generate()
    raw = key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    private(folder / SIGNING, base64.b64encode(raw).decode("ascii") + "\n")
    private(folder / TRUSTED, "\n".join([verify_name(key.public_key()), *trusted(root)]) + "\n")


def rotate(root, *, keep_identity=False, earlier=()):
    """New keys for the sets made from now on. Earlier sets stay sealed for
    the earlier key. Given the earlier reading keys, the new kit carries
    them, so one kit opens everything; without them the earlier kit is
    still needed for the earlier sets."""
    if not ready(root):
        raise KeyIssue("Set up recovery keys before rotating them.")
    return add_keys(root, keep_identity=keep_identity, new_signer=True, earlier=earlier)


def forget_identity(root):
    """Stop keeping the reading key on this computer."""
    path = root / FOLDER / IDENTITIES
    path.unlink(missing_ok=True)
    (root / FOLDER / LENT).unlink(missing_ok=True)


def seal(root, source, target):
    """Encrypt a file for this installation's current recipient."""
    found = recipients(root)
    if not found:
        raise KeyIssue("This installation has no recovery keys yet. Set them up before backing up.")
    try:
        pyrage.encrypt_file(str(source), str(target), [x25519.Recipient.from_str(found[0])])
    except (pyrage.EncryptError, pyrage.RecipientError, OSError) as exc:
        raise KeyIssue("The recovery key on this installation could not be used to seal a file.") from exc
    return key_name(found[0])


def readers(root=None, kit_path=None):
    """The identities that can open sets: the kit's, then any kept here."""
    found = []
    if kit_path:
        found += lines(kit_path, "AGE-SECRET-KEY-")
        if not found:
            raise KeyIssue("That recovery kit holds no reading key.")
    if root is not None:
        found += identities_here(root)
    try:
        return [x25519.Identity.from_str(text) for text in dict.fromkeys(found)]
    except pyrage.IdentityError as exc:
        raise KeyIssue("A reading key in the recovery kit is not valid.") from exc


def kit_signers(kit_path):
    """The signers a recovery kit names, for a computer that trusts none yet."""
    return [line.removeprefix("#").strip() for line in lines_raw(kit_path) if "ed25519:" in line]


def lines_raw(path):
    try:
        return path.read_text(encoding="utf8").splitlines()
    except OSError:
        return []


def open_sealed(identities, source, target):
    """Decrypt a file with whichever identity fits."""
    if not identities:
        raise KeyIssue(
            "The key that reads this recovery set is not on this computer. "
            "Supply the recovery kit."
        )
    try:
        pyrage.decrypt_file(str(source), str(target), identities)
    except pyrage.DecryptError as exc:
        raise KeyIssue(
            "None of the keys supplied opens this recovery set. It was sealed for a different key."
        ) from exc
