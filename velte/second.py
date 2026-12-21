"""The second sign-in step: six-digit codes from an authenticator app.

This is the standard time-based one-time password (RFC 6238, SHA-1, six
digits, thirty seconds), so Google Authenticator, Microsoft Authenticator,
1Password, Authy and the like all work with it.
"""

import base64
import hashlib
import hmac
import json
import secrets
import struct
import time
from urllib.parse import quote

PERIOD = 30
DIGITS = 6
RECOVERY_CODES = 8


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code_at(secret, step):
    digest = hmac.digest(base64.b32decode(secret), struct.pack(">Q", step), "sha1")
    start = digest[-1] & 15
    number = struct.unpack(">I", digest[start : start + 4])[0] & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def matching_step(secret, code, after=0, *, now=None):
    """The time step this code belongs to, or None. A code is accepted for the
    current thirty seconds and the ones either side, to allow for a clock that
    is a little off, and never for a step at or before one already used."""
    code = "".join(c for c in str(code) if not c.isspace())
    if len(code) != DIGITS or not code.isdigit():
        return None
    current = int((time.time() if now is None else now) // PERIOD)
    found = None
    for step in (current - 1, current, current + 1):
        # Compare every candidate so timing says nothing about which matched.
        if hmac.compare_digest(code_at(secret, step), code) and step > after:
            found = step if found is None else found
    return found


def address(secret, email, issuer="Velte"):
    """What the authenticator app reads from the picture."""
    return "otpauth://totp/%s:%s?secret=%s&issuer=%s&algorithm=SHA1&digits=%d&period=%d" % (
        quote(issuer),
        quote(email),
        secret,
        quote(issuer),
        DIGITS,
        PERIOD,
    )


def picture(text):
    """The QR code for this text as rows of "1" and "0", or None when the
    optional qrcode package is missing. The secret can always be typed in."""
    try:
        import qrcode
        from qrcode.constants import ERROR_CORRECT_M
    except ImportError:
        return None
    code = qrcode.QRCode(error_correction=ERROR_CORRECT_M, border=0)
    code.add_data(text)
    code.make(fit=True)
    return ["".join("1" if cell else "0" for cell in row) for row in code.get_matrix()]


def tidy(code):
    return "".join(c for c in str(code).lower() if c.isalnum())


def digest(code):
    return hashlib.sha256(tidy(code).encode()).hexdigest()


def new_recovery():
    """One-time codes for when the phone is lost. Returns the codes to show
    once, and what to store: only their hashes."""
    codes = []
    for _ in range(RECOVERY_CODES):
        raw = secrets.token_hex(5)
        codes.append(raw[:5] + "-" + raw[5:])
    return codes, json.dumps([digest(c) for c in codes])


def spend_recovery(stored, code):
    """The stored hashes without this code, or None when it is not one of them."""
    try:
        hashes = json.loads(stored or "[]")
    except ValueError:
        return None
    wanted = digest(code)
    if len(tidy(code)) != 10:
        return None
    left = [h for h in hashes if not hmac.compare_digest(h, wanted)]
    return json.dumps(left) if len(left) != len(hashes) else None


def recovery_left(stored):
    try:
        return len(json.loads(stored or "[]"))
    except ValueError:
        return 0
