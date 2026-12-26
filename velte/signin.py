"""A project's sign-in settings.

Who may sign up, how sessions end, the mail server, request limits, the second
step, passkeys, sign-in through other services, protection against attacks,
hooks, the audit trail, the service's own limits and the OAuth server. Every setting here is one
the project's sign-in service reads when it starts, so a change is written to
the project's files and that one service is started again with it. If the
service does not come back healthy, the earlier files are put back.

Settings the project's own `.env` already names stay there. The rest live in
`auth.env` beside it, which only the sign-in service is given.
"""

import re
import secrets
import threading
from pathlib import Path

import yaml

from .runtime import (
    ProvisionError,
    compose,
    directory,
    project_settings,
    write_settings,
)

OWN_FILE = "auth.env"

# Where a setting is kept.
ENV, OWN = "env", "own"

# The template's stand-in mail server, which does not exist.
NO_MAIL = ("", "supabase-mail")

LOWER = "abcdefghijklmnopqrstuvwxyz"
UPPER = LOWER.upper()
DIGITS = "0123456789"
# A colon separates the groups, so the one inside a group is written "\:".
SYMBOLS = "!@#$%^&*()_+-=[]{};'\\:\"|<>?,./`~"
CHARACTERS = {
    "any": "",
    "letters_digits": LOWER + UPPER + ":" + DIGITS,
    "mixed_digits": ":".join((LOWER, UPPER, DIGITS)),
    "mixed_digits_symbols": ":".join((LOWER, UPPER, DIGITS, SYMBOLS)),
}

# The header the gateway sets to the address a request really came from. A
# client cannot set it, unlike X-Forwarded-For, which the gateway only adds to.
ADDRESS_HEADER = "X-Real-IP"

PROVIDERS = {
    "google": "Google",
    "github": "GitHub",
    "gitlab": "GitLab",
    "bitbucket": "Bitbucket",
    "azure": "Azure",
    "figma": "Figma",
    "kakao": "Kakao",
    "snapchat": "Snapchat",
    "x": "X",
    "zoom": "Zoom",
    "discord": "Discord",
    "facebook": "Facebook",
    "twitch": "Twitch",
    "spotify": "Spotify",
    "notion": "Notion",
    "slack_oidc": "Slack",
    "linkedin_oidc": "LinkedIn",
}

# Points in a sign-in where the service calls the project's own code.
# key: (part of the setting's name, name in the activity log)
HOOKS = {
    "customAccessToken": ("CUSTOM_ACCESS_TOKEN", "customize access token hook"),
    "sendEmail": ("SEND_EMAIL", "send email hook"),
    "beforeUserCreated": ("BEFORE_USER_CREATED", "before user created hook"),
    "passwordVerification": (
        "PASSWORD_VERIFICATION_ATTEMPT",
        "password verification hook",
    ),
    "mfaVerification": ("MFA_VERIFICATION_ATTEMPT", "MFA verification hook"),
}

CAPTCHAS = ("hcaptcha", "turnstile")

# Notification names are the auth service settings, not user-supplied keys.
NOTIFICATIONS = {
    "Password": ("PASSWORD_CHANGED", "Your password was changed"),
    "Email": ("EMAIL_CHANGED", "Your email address was changed"),
    "Phone": ("PHONE_CHANGED", "Your phone number was changed"),
    "Linked": ("IDENTITY_LINKED", "A sign-in method was added"),
    "Unlinked": ("IDENTITY_UNLINKED", "A sign-in method was removed"),
    "Enrolled": ("MFA_FACTOR_ENROLLED", "An MFA method was added"),
    "Unenrolled": ("MFA_FACTOR_UNENROLLED", "An MFA method was removed"),
}

SUBJECTS = {
    "subjectConfirm": ("CONFIRMATION", "Confirm Your Email"),
    "subjectInvite": ("INVITE", "You have been invited"),
    "subjectMagicLink": ("MAGIC_LINK", "Your Magic Link"),
    "subjectRecovery": ("RECOVERY", "Reset Your Password"),
    "subjectEmailChange": ("EMAIL_CHANGE", "Confirm Email Change"),
    "subjectReauth": ("REAUTHENTICATION", "Confirm your identity"),
} | {
    "subject" + key: (name + "_NOTIFICATION", subject)
    for key, (name, subject) in NOTIFICATIONS.items()
}

# Only fields the service populates for each kind of email. The console
# uses the same list to build its insertion buttons.
LINK_FIELDS = ("ConfirmationURL", "Token", "TokenHash", "SiteURL", "Email", "RedirectTo")
MAIL_FIELDS = {
    "subjectConfirm": LINK_FIELDS,
    "subjectInvite": LINK_FIELDS,
    "subjectMagicLink": LINK_FIELDS,
    "subjectRecovery": LINK_FIELDS,
    "subjectEmailChange": LINK_FIELDS + ("NewEmail", "SendingTo"),
    "subjectReauth": ("Token", "Email", "SiteURL"),
    "subjectPassword": ("Email",),
    "subjectEmail": ("Email", "OldEmail"),
    "subjectPhone": ("Email", "Phone", "OldPhone"),
    "subjectLinked": ("Email", "Provider"),
    "subjectUnlinked": ("Email", "Provider"),
    "subjectEnrolled": ("Email", "FactorType"),
    "subjectUnenrolled": ("Email", "FactorType"),
}

# key: (name in the activity log, file, setting, kind, value when not set)
# Kinds: "on" true/false, "off" the same turned round, ("whole", low, high),
# ("seconds", low, high) where 0 means never and the setting is left out,
# ("most", 0, high) where 0 means no limit and the setting is left out,
# "text", "email", "host", "address", "addresses", "origins", "path".
SETTINGS = {
    "signups": ("new sign-ups", ENV, "DISABLE_SIGNUP", "off", True),
    "emailSignIn": ("email sign-in", ENV, "ENABLE_EMAIL_SIGNUP", "on", True),
    "confirmEmail": ("email confirmation", ENV, "ENABLE_EMAIL_AUTOCONFIRM", "off", False),
    "anonymous": ("anonymous sign-ins", ENV, "ENABLE_ANONYMOUS_USERS", "on", False),
    "manualLinking": (
        "manual linking",
        OWN,
        "GOTRUE_SECURITY_MANUAL_LINKING_ENABLED",
        "on",
        False,
    ),
    "secureEmailChange": (
        "secure email change",
        OWN,
        "GOTRUE_MAILER_SECURE_EMAIL_CHANGE_ENABLED",
        "on",
        True,
    ),
    "securePasswordChange": (
        "secure password change",
        OWN,
        "GOTRUE_SECURITY_UPDATE_PASSWORD_REQUIRE_REAUTHENTICATION",
        "on",
        False,
    ),
    "currentPassword": (
        "require current password", OWN,
        "GOTRUE_SECURITY_UPDATE_PASSWORD_REQUIRE_CURRENT_PASSWORD", "on", False,
    ),
    "magicLink": ("magic links and OTP", OWN, "GOTRUE_EXTERNAL_EMAIL_MAGIC_LINK_ENABLED", "on", True),
    "otpExpiry": ("email OTP expiration", OWN, "GOTRUE_MAILER_OTP_EXP", ("whole", 1, 86400), 86400),
    "otpLength": ("email OTP length", OWN, "GOTRUE_MAILER_OTP_LENGTH", ("whole", 6, 10), 6),
    "smsPerHour": ("SMS per hour", OWN, "GOTRUE_RATE_LIMIT_SMS_SENT", ("whole", 1, 100000), 30),
    "web3Per5": ("Web3 requests", OWN, "GOTRUE_RATE_LIMIT_WEB3", ("whole", 1, 100000), 30),
    "lowAalSeconds": (
        "AAL1 session limit", OWN, "GOTRUE_SESSIONS_ALLOW_LOW_AAL", ("seconds", 0, 31536000), 0,
    ),
    "web3Solana": ("Solana sign-in", OWN, "GOTRUE_EXTERNAL_WEB3_SOLANA_ENABLED", "on", False),
    "web3Ethereum": ("Ethereum sign-in", OWN, "GOTRUE_EXTERNAL_WEB3_ETHEREUM_ENABLED", "on", False),
    "passwordLength": (
        "minimum password length",
        OWN,
        "GOTRUE_PASSWORD_MIN_LENGTH",
        ("whole", 6, 72),
        6,
    ),
    "siteUrl": ("site URL", ENV, "SITE_URL", "address", ""),
    "redirectUrls": ("redirect URLs", ENV, "ADDITIONAL_REDIRECT_URLS", "addresses", []),
    "accessTokenSeconds": (
        "access token lifetime",
        ENV,
        "JWT_EXPIRY",
        ("whole", 30, 604800),
        3600,
    ),
    "refreshRotation": (
        "refresh token reuse detection",
        OWN,
        "GOTRUE_SECURITY_REFRESH_TOKEN_ROTATION_ENABLED",
        "on",
        True,
    ),
    "refreshReuseSeconds": (
        "refresh token reuse interval",
        OWN,
        "GOTRUE_SECURITY_REFRESH_TOKEN_REUSE_INTERVAL",
        ("whole", 0, 3600),
        0,
    ),
    "singleSession": (
        "single session per user",
        OWN,
        "GOTRUE_SESSIONS_SINGLE_PER_USER",
        "on",
        False,
    ),
    "sessionSeconds": (
        "session time limit",
        OWN,
        "GOTRUE_SESSIONS_TIMEBOX",
        ("seconds", 0, 31536000),
        0,
    ),
    "idleSeconds": (
        "inactivity limit",
        OWN,
        "GOTRUE_SESSIONS_INACTIVITY_TIMEOUT",
        ("seconds", 0, 31536000),
        0,
    ),
    "emailsPerHour": (
        "emails per hour",
        OWN,
        "GOTRUE_RATE_LIMIT_EMAIL_SENT",
        ("whole", 1, 100000),
        30,
    ),
    "signInsPer5": (
        "sign-up and sign-in limit",
        OWN,
        "GOTRUE_RATE_LIMIT_OTP",
        ("whole", 1, 100000),
        30,
    ),
    "tokensPer5": (
        "token limit",
        OWN,
        "GOTRUE_RATE_LIMIT_TOKEN_REFRESH",
        ("whole", 1, 100000),
        150,
    ),
    "verifyPer5": (
        "verification limit",
        OWN,
        "GOTRUE_RATE_LIMIT_VERIFY",
        ("whole", 1, 100000),
        30,
    ),
    "anonymousPerHour": (
        "anonymous sign-in limit",
        OWN,
        "GOTRUE_RATE_LIMIT_ANONYMOUS_USERS",
        ("whole", 1, 100000),
        30,
    ),
    "maxFactors": (
        "second steps per user",
        OWN,
        "GOTRUE_MFA_MAX_ENROLLED_FACTORS",
        ("whole", 1, 30),
        10,
    ),
    "passkeys": ("passkeys", OWN, "GOTRUE_PASSKEY_ENABLED", "on", False),
    "passkeyName": (
        "passkey application name",
        OWN,
        "GOTRUE_WEBAUTHN_RP_DISPLAY_NAME",
        "text",
        "",
    ),
    "passkeyDomain": ("passkey domain", OWN, "GOTRUE_WEBAUTHN_RP_ID", "host", ""),
    "passkeyOrigins": (
        "passkey origins",
        OWN,
        "GOTRUE_WEBAUTHN_RP_ORIGINS",
        "origins",
        [],
    ),
    "captcha": ("CAPTCHA protection", OWN, "GOTRUE_SECURITY_CAPTCHA_ENABLED", "on", False),
    "leakedPasswords": (
        "leaked password check",
        OWN,
        "GOTRUE_PASSWORD_HIBP_ENABLED",
        "on",
        False,
    ),
    "auditLogs": (
        "audit trail in the database",
        OWN,
        "GOTRUE_AUDIT_LOG_DISABLE_POSTGRES",
        "off",
        True,
    ),
    "requestSeconds": (
        "longest request",
        OWN,
        "GOTRUE_API_MAX_REQUEST_DURATION",
        ("seconds", 1, 120),
        10,
    ),
    "dbConnections": (
        "database connection limit",
        OWN,
        "GOTRUE_DB_MAX_POOL_SIZE",
        ("most", 0, 200),
        0,
    ),
    "oauthServer": ("OAuth server", OWN, "GOTRUE_OAUTH_SERVER_ENABLED", "on", False),
    "oauthDynamic": (
        "OAuth dynamic registration",
        OWN,
        "GOTRUE_OAUTH_SERVER_ALLOW_DYNAMIC_REGISTRATION",
        "on",
        False,
    ),
    "oauthConsentPath": (
        "OAuth consent page",
        OWN,
        "GOTRUE_OAUTH_SERVER_AUTHORIZATION_PATH",
        "path",
        "/oauth/consent",
    ),
    "mailHost": ("mail server", ENV, "SMTP_HOST", "host", ""),
    "mailPort": ("mail server port", ENV, "SMTP_PORT", ("whole", 1, 65535), 587),
    "mailUser": ("mail server user", ENV, "SMTP_USER", "text", ""),
    "mailFrom": ("sender address", ENV, "SMTP_ADMIN_EMAIL", "email", ""),
    "mailName": ("sender name", ENV, "SMTP_SENDER_NAME", "text", ""),
    "mailGapSeconds": (
        "gap between emails to one person",
        OWN,
        "GOTRUE_SMTP_MAX_FREQUENCY",
        ("seconds", 1, 86400),
        60,
    ),
} | {
    key: (
        "email subject",
        OWN,
        "GOTRUE_MAILER_SUBJECTS_" + name,
        "text",
        "",
    )
    for key, (name, _) in SUBJECTS.items()
} | {
    "notify" + key: (
        "email notification for " + name.lower().replace("_", " "), OWN,
        "GOTRUE_MAILER_NOTIFICATIONS_" + name + "_ENABLED", "on", False,
    )
    for key, (name, _) in NOTIFICATIONS.items()
}

PLAIN = re.compile(r"[A-Za-z0-9_./:@%+=,~*?&-]*")
ADDRESS = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[A-Za-z0-9_./:@%+=~*?&-]*")
HOST = re.compile(r"(?=.{1,253}$)[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?")
ORIGIN = re.compile(r"(https?)://([A-Za-z0-9.-]+)(:\d{1,5})?")
EMAIL = re.compile(r"[^\s@<>\"',;]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CLIENT = re.compile(r"[A-Za-z0-9_.:/@+=~-]{1,300}")
PAGE_PATH = re.compile(r"/[A-Za-z0-9_./~-]{0,200}")
NAME = r"[A-Za-z_][A-Za-z0-9_]{0,62}"
# A function in the project's own database, or an address on the web.
HOOK_FUNCTION = re.compile(rf"pg-functions://postgres/({NAME})/({NAME})")
HOOK_ADDRESS = re.compile(r"https?://[A-Za-z0-9.-]+(:\d{1,5})?(/[A-Za-z0-9_./%~+=?&-]*)?")
# Schemes a browser would run or read locally instead of opening a page.
UNSAFE_SCHEMES = ("javascript", "data", "vbscript", "file", "blob")


def address_problem(item):
    """Why a site or redirect address cannot be used, or None. Wildcards are
    for paths and for one part of a host name: a host that is all wildcard
    (https://**) or a wildcard top-level name (https://app.*) would send
    people's sign-in links to any site."""
    scheme, _, rest = item.partition("://")
    if scheme.lower() in UNSAFE_SCHEMES:
        return "a browser would run it instead of opening a page"
    host = re.split(r"[/?]", rest, maxsplit=1)[0]
    if "@" in host:
        return "it carries a user name"
    name, colon, port = host.partition(":")
    if scheme.lower() in ("http", "https"):
        if not name:
            return "a web address needs a host name"
        if colon and (not port.isdecimal() or len(port) > 5 or int(port) > 65535):
            return "the port must be a number from 0 to 65535"
    if any(c in name for c in "*?[]"):
        labels = name.split(".")
        if (
            "**" in name
            or len(labels) < 3
            or any(c in "".join(labels[-2:]) for c in "*?[]")
        ):
            return "a wildcard can stand for part of a host name only, as in https://*.example.com"
    return None


# The form the sign-in service insists on, and refuses to start without.
HOOK_SECRET = re.compile(r"v1,whsec_[A-Za-z0-9+/]{16,200}={0,2}")

locks = {}
guard = threading.Lock()


class SigninIssue(Exception):
    """What was asked for cannot be done, in words for the person asking."""


def quoted(value):
    """A value as a settings file line holds it. Docker reads the quoted form
    back exactly, dollar signs and quotation marks included."""
    if PLAIN.fullmatch(value):
        return value
    return (
        '"'
        + value.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$")
        + '"'
    )


def bare(raw):
    """The value a settings file line stands for."""
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] == '"':
        return re.sub(r"\\(.)", r"\1", raw[1:-1])
    if len(raw) >= 2 and raw[0] == raw[-1] == "'":
        return raw[1:-1]
    return raw


def own(path):
    """The settings in the project's auth.env, or none when it has no file."""
    try:
        text = (Path(path) / OWN_FILE).read_text(encoding="utf8")
    except OSError:
        return {}
    return {
        name: bare(value)
        for name, _, value in (line.partition("=") for line in text.splitlines())
        if re.fullmatch(r"[A-Z][A-Z0-9_]*", name)
    }


def write_own(path, values):
    """Write auth.env whole. The file is swapped in, never left half written."""
    target = Path(path) / OWN_FILE
    draft = target.with_name(OWN_FILE + ".velte-new")
    draft.write_text(
        "# Written by Velte. Change these on the project's Authentication pages.\n"
        + "".join(
            name + "=" + quoted(value) + "\n" for name, value in sorted(values.items())
        ),
        encoding="utf8",
    )
    try:
        draft.chmod(0o600)
    except OSError:
        pass
    draft.replace(target)


def stored(kind, value):
    """A value as the sign-in service reads it. None leaves the setting out."""
    if kind == "on":
        return "true" if value else "false"
    if kind == "off":
        return "false" if value else "true"
    if isinstance(kind, tuple):
        if kind[0] == "seconds":
            return str(value) + "s" if value else None
        if kind[0] == "most":
            return str(value) if value else None
        return str(value)
    if kind in ("addresses", "origins"):
        return ",".join(value)
    return value


def meant(kind, raw, default):
    """What a stored value means, or the default when it is not readable."""
    if raw is None:
        return default
    if kind in ("on", "off"):
        on = raw.strip().lower() in ("true", "1", "yes", "on")
        return on if kind == "on" else not on
    if isinstance(kind, tuple):
        found = re.fullmatch(r"(\d+)(s|m|h)?", raw.strip())
        if not found or (found[2] and kind[0] != "seconds"):
            return default
        return int(found[1]) * {None: 1, "s": 1, "m": 60, "h": 3600}[found[2]]
    if kind in ("addresses", "origins"):
        return [part.strip() for part in raw.split(",") if part.strip()]
    return raw


def checked(key, value):
    """One value in the form it is kept in, or a SigninIssue."""
    label, _, _, kind, _ = SETTINGS[key]
    name = label[0].upper() + label[1:]
    if kind in ("on", "off"):
        if not isinstance(value, bool):
            raise SigninIssue(f"{name} must be on or off.")
        return value
    if isinstance(kind, tuple):
        _, low, high = kind
        if isinstance(value, bool) or not isinstance(value, int):
            raise SigninIssue(f"{name} must be a whole number.")
        if value == 0 and kind[0] in ("seconds", "most") and low == 0:
            return 0
        if not max(low, 1 if kind[0] == "seconds" else low) <= value <= high:
            raise SigninIssue(f"{name} must be between {low} and {high}.")
        return value
    if kind in ("addresses", "origins"):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise SigninIssue(f"{name} must be a list.")
        items = list(dict.fromkeys(v.strip() for v in value if v.strip()))
        if len(items) > 100:
            raise SigninIssue(f"{name} can hold 100 entries at most.")
        pattern = ADDRESS if kind == "addresses" else ORIGIN
        for item in items:
            problem = address_problem(item) if kind == "addresses" else None
            if problem and len(item) <= 2000 and pattern.fullmatch(item):
                raise SigninIssue(f"“{item[:80]}” cannot be used: {problem}.")
            if len(item) > 2000 or not pattern.fullmatch(item):
                raise SigninIssue(
                    f"“{item[:80]}” is not an address this can use. "
                    + (
                        "Write it like https://example.com/** with no spaces or commas."
                        if kind == "addresses"
                        else "Write it like https://app.example.com or "
                        "http://localhost:3000, with no path."
                    )
                )
        return items
    if not isinstance(value, str):
        raise SigninIssue(f"{name} must be text.")
    value = value.strip()
    if len(value) > 300 or re.search(r"[\x00-\x1f\x7f]", value):
        raise SigninIssue(f"{name} must be one line of 300 characters at most.")
    if key == "siteUrl" and "*" in value:
        raise SigninIssue("The site URL cannot contain wildcards.")
    if value and kind == "address" and not ADDRESS.fullmatch(value):
        raise SigninIssue(f"{name} must be an address such as http://localhost:3000.")
    if value and kind == "address" and address_problem(value):
        raise SigninIssue(f"{name} cannot be used: {address_problem(value)}.")
    if value and kind == "host" and not HOST.fullmatch(value):
        raise SigninIssue(f"{name} must be a host name such as smtp.example.com.")
    if value and kind == "email" and not EMAIL.fullmatch(value):
        raise SigninIssue(f"{name} must be an email address.")
    if kind == "path" and not PAGE_PATH.fullmatch(value):
        raise SigninIssue(
            f"{name} must be a path on your site, such as /oauth/consent."
        )
    return value


def state(config, kept):
    """Every setting as it stands, from the project's two files. Secrets are
    reported only as being set or not."""
    values = {}
    for key, (_, where, name, kind, default) in SETTINGS.items():
        raw = config.get(name) if where == ENV else kept.get(name)
        if raw is not None and where == ENV:
            raw = bare(raw)
        values[key] = meant(kind, raw, default)
    values["mail"] = values["mailHost"] not in NO_MAIL
    if not values["mail"]:
        # The template's stand-in values are not anybody's mail server.
        values |= {
            "mailHost": "",
            "mailUser": "",
            "mailFrom": "",
            "mailName": "",
            "mailPort": SETTINGS["mailPort"][4],
        }
    characters = kept.get("GOTRUE_PASSWORD_REQUIRED_CHARACTERS", "")
    values["passwordCharacters"] = next(
        (key for key, text in CHARACTERS.items() if text == characters), "custom"
    )
    values["limitByAddress"] = bool(kept.get("GOTRUE_RATE_LIMIT_HEADER"))
    enroll = meant("on", kept.get("GOTRUE_MFA_TOTP_ENROLL_ENABLED"), True)
    verify = meant("on", kept.get("GOTRUE_MFA_TOTP_VERIFY_ENABLED"), True)
    values["totp"] = "enabled" if enroll and verify else "verify" if verify else "disabled"
    values["providers"] = {
        key: {
            "enabled": meant("on", kept.get(external(key, "ENABLED")), False),
            "clientId": kept.get(external(key, "CLIENT_ID"), ""),
            "hasSecret": bool(kept.get(external(key, "SECRET"))),
        }
        for key in PROVIDERS
    }
    values["hasMailPassword"] = values["mail"] and bool(bare(config.get("SMTP_PASS", "")))
    provider = kept.get("GOTRUE_SECURITY_CAPTCHA_PROVIDER", "")
    values["captchaProvider"] = provider if provider in CAPTCHAS else CAPTCHAS[0]
    values["hasCaptchaSecret"] = bool(kept.get("GOTRUE_SECURITY_CAPTCHA_SECRET"))
    values["hooks"] = {
        key: {
            "enabled": meant("on", kept.get(hook(key, "ENABLED")), False),
            "uri": kept.get(hook(key, "URI"), ""),
            "hasSecret": bool(kept.get(hook(key, "SECRETS"))),
        }
        for key in HOOKS
    }
    return values


def hook(key, part):
    return "GOTRUE_HOOK_" + HOOKS[key][0] + "_" + part


def external(provider, part):
    return "GOTRUE_EXTERNAL_" + provider.upper() + "_" + part


def answer(config, kept):
    """What the page is given: the settings, and the facts it shows with them."""
    api = bare(config.get("API_EXTERNAL_URL", "")).rstrip("/")
    return {
        "values": state(config, kept),
        "callback": api + "/callback" if api else "",
        # What an application that signs people in through this project asks for.
        "oauth": {
            "issuer": api,
            "discovery": api + "/.well-known/oauth-authorization-server",
            "openid": api + "/.well-known/openid-configuration",
            "authorize": api + "/oauth/authorize",
            "token": api + "/oauth/token",
            "userinfo": api + "/oauth/userinfo",
            "keys": api + "/.well-known/jwks.json",
            "register": api + "/oauth/clients/register",
        }
        if api
        else {},
        "hooks": list(HOOKS),
        # A list, so the page keeps this order.
        "providers": [[key, name] for key, name in PROVIDERS.items()],
        "subjects": {key: default for key, (_, default) in SUBJECTS.items()},
        "mailFields": MAIL_FIELDS,
        "limits": {
            key: [kind[1], kind[2]]
            for key, (_, _, _, kind, _) in SETTINGS.items()
            if isinstance(kind, tuple)
        },
    }


def read(root, project):
    path = directory(root, project)
    return answer(project_settings(path), own(path))


def planned(config, kept, wanted):
    """The lines to write for what is wanted, and the names of what changes.

    Returns the new `.env` lines, the whole new auth.env, and the labels.
    """
    if not isinstance(wanted, dict):
        raise SigninIssue("Send the settings to change.")
    now = state(config, kept)
    env, mine, labels = {}, dict(kept), []

    def put(where, name, text):
        if where == ENV:
            env[name] = quoted(text or "")
        elif text is None or text == "":
            mine.pop(name, None)
        else:
            mine[name] = text

    after = dict(now)
    mail = wanted.get("mail", now["mail"])
    for key, value in wanted.items():
        if key.startswith("mail") and key != "mail" and mail is False:
            continue
        if key in SETTINGS:
            label, where, name, kind, _ = SETTINGS[key]
            value = checked(key, value)
            if key == "siteUrl" and not value:
                raise SigninIssue("The site URL cannot be empty.")
            if value != now[key]:
                labels.append(label)
                after[key] = value
                put(where, name, stored(kind, value))
        elif key == "mail":
            if not isinstance(value, bool):
                raise SigninIssue("The mail server must be on or off.")
            if value != now["mail"]:
                labels.append("mail server " + ("on" if value else "off"))
            after["mail"] = value
        elif key == "mailPassword":
            if not isinstance(value, str) or len(value) > 1024 or re.search(
                r"[\x00-\x1f\x7f]", value
            ):
                raise SigninIssue("The mail server password must be one line.")
            if value:
                labels.append("mail server password")
                env["SMTP_PASS"] = quoted(value)
                after["hasMailPassword"] = True
        elif key == "passwordCharacters":
            if value not in CHARACTERS:
                raise SigninIssue("Choose one of the listed password requirements.")
            if value != now[key]:
                labels.append("password requirements")
                after[key] = value
                put(OWN, "GOTRUE_PASSWORD_REQUIRED_CHARACTERS", CHARACTERS[value])
        elif key == "limitByAddress":
            if not isinstance(value, bool):
                raise SigninIssue("Limits by address must be on or off.")
            if value != now[key]:
                labels.append("limits by address " + ("on" if value else "off"))
                after[key] = value
                put(OWN, "GOTRUE_RATE_LIMIT_HEADER", ADDRESS_HEADER if value else None)
        elif key == "totp":
            if value not in ("enabled", "verify", "disabled"):
                raise SigninIssue("Choose how authenticator apps are used.")
            if value != now[key]:
                labels.append("authenticator apps " + value)
                after[key] = value
                put(OWN, "GOTRUE_MFA_TOTP_ENROLL_ENABLED", stored("on", value == "enabled"))
                put(OWN, "GOTRUE_MFA_TOTP_VERIFY_ENABLED", stored("on", value != "disabled"))
        elif key == "providers":
            after["providers"] = provided(now["providers"], value, mine, labels)
        elif key == "hooks":
            after["hooks"] = hooked(now["hooks"], value, mine, labels)
        elif key == "captchaProvider":
            if value not in CAPTCHAS:
                raise SigninIssue("Choose hCaptcha or Turnstile.")
            if value != now[key]:
                labels.append("CAPTCHA provider")
                after[key] = value
        elif key == "captchaSecret":
            if not isinstance(value, str) or len(value) > 500 or re.search(
                r"[\x00-\x1f\x7f]", value
            ):
                raise SigninIssue("The CAPTCHA secret must be one line.")
            if value.strip():
                labels.append("CAPTCHA secret")
                mine["GOTRUE_SECURITY_CAPTCHA_SECRET"] = value.strip()
                after["hasCaptchaSecret"] = True
        else:
            raise SigninIssue(f"“{str(key)[:40]}” is not a sign-in setting.")

    if after["mail"]:
        for key, what in (("mailHost", "host"), ("mailFrom", "sender address")):
            if not after[key]:
                raise SigninIssue(f"The mail server needs a {what}.")
        if not now["mail"]:
            # Nothing of the template's stand-in is carried over.
            env.setdefault("SMTP_PORT", str(after["mailPort"]))
            env.setdefault("SMTP_USER", quoted(after["mailUser"]))
            env.setdefault("SMTP_SENDER_NAME", quoted(after["mailName"]))
            env.setdefault("SMTP_PASS", "")
    elif now["mail"]:
        # Back to the stand-in, which sends nothing.
        env |= {"SMTP_HOST": NO_MAIL[1], "SMTP_USER": "", "SMTP_PASS": ""}
        after["hasMailPassword"] = False
    others_on = any(one["enabled"] for one in after["providers"].values())
    others_were_on = any(one["enabled"] for one in now["providers"].values())
    from .public import project_template

    if (
        project_template()
        and others_on
        and not after["confirmEmail"]
        and (not others_were_on or now["confirmEmail"])
    ):
        # Once projects are on the internet: with confirmation off, anyone
        # can sign up with someone else's address, and the sign-in service
        # joins that account to the owner's when they later sign in with
        # Google or the like.
        raise SigninIssue(
            "Turn on email confirmation before sign-in with other services. "
            "Without it, someone could sign up first with another person's "
            "email address and keep a way into their account once that person "
            "signs in with the service."
        )
    if after["confirmEmail"] and not after["mail"]:
        raise SigninIssue(
            "Email confirmation needs a mail server. Set one under Emails first: "
            "without it the confirmation email is never sent and nobody new "
            "could sign in."
        )
    if after["captcha"]:
        if not after["hasCaptchaSecret"]:
            raise SigninIssue(
                "CAPTCHA protection needs the secret key from hCaptcha or Turnstile. "
                "Without it the sign-in service does not start."
            )
        mine["GOTRUE_SECURITY_CAPTCHA_PROVIDER"] = after["captchaProvider"]
    elif after["hasCaptchaSecret"]:
        # Off, but remembered with its secret for when it is switched on again.
        mine["GOTRUE_SECURITY_CAPTCHA_PROVIDER"] = after["captchaProvider"]
    else:
        mine.pop("GOTRUE_SECURITY_CAPTCHA_PROVIDER", None)
    if after["oauthDynamic"] and not after["oauthServer"]:
        raise SigninIssue("Dynamic registration needs the OAuth server to be on.")
    if after["oauthServer"]:
        # Written out, so the page people are sent to is the one shown here.
        mine["GOTRUE_OAUTH_SERVER_AUTHORIZATION_PATH"] = after["oauthConsentPath"]
    if after["passkeys"]:
        if not (after["passkeyName"] and after["passkeyDomain"] and after["passkeyOrigins"]):
            raise SigninIssue(
                "Passkeys need an application name, a domain and at least one origin."
            )
        domain = after["passkeyDomain"].lower()
        for origin in after["passkeyOrigins"]:
            found = ORIGIN.fullmatch(origin)
            host = found[2].lower() if found else ""
            if host != domain and not host.endswith("." + domain):
                raise SigninIssue(
                    f"{origin} is not on {domain}. A passkey only works on the "
                    "domain it names and that domain's subdomains."
                )
    return env, mine, labels


def provided(now, wanted, mine, labels):
    """Sign-in through other services: check what is wanted and set it in the
    lines for auth.env."""
    if not isinstance(wanted, dict):
        raise SigninIssue("Send the providers to change.")
    after = {key: dict(value) for key, value in now.items()}
    for key, change in wanted.items():
        if key not in PROVIDERS or not isinstance(change, dict):
            raise SigninIssue("That provider is not one Velte sets up.")
        name, one, changed = PROVIDERS[key], after[key], False
        if "clientId" in change:
            client = change["clientId"]
            if not isinstance(client, str) or (
                client.strip() and not CLIENT.fullmatch(client.strip())
            ):
                raise SigninIssue(f"The {name} client ID is not in a form it can be.")
            changed |= client.strip() != one["clientId"]
            one["clientId"] = client.strip()
        if change.get("secret"):
            secret = change["secret"]
            if not isinstance(secret, str) or len(secret) > 2000 or re.search(
                r"[\x00-\x1f\x7f]", secret
            ):
                raise SigninIssue(f"The {name} client secret must be one line.")
            mine[external(key, "SECRET")] = secret
            one["hasSecret"] = changed = True
        if "enabled" in change:
            if not isinstance(change["enabled"], bool):
                raise SigninIssue(f"{name} must be on or off.")
            changed |= change["enabled"] != one["enabled"]
            one["enabled"] = change["enabled"]
        if not one["enabled"] and not one["clientId"] and one["hasSecret"]:
            # Emptying the client ID of a provider that is off forgets its secret.
            mine.pop(external(key, "SECRET"), None)
            one["hasSecret"], changed = False, True
        if one["enabled"] and not (one["clientId"] and one["hasSecret"]):
            raise SigninIssue(
                f"{name} needs its client ID and client secret before it can be on."
            )
        if not changed:
            continue
        labels.append(name + " sign-in")
        if one["clientId"]:
            mine[external(key, "CLIENT_ID")] = one["clientId"]
        else:
            mine.pop(external(key, "CLIENT_ID"), None)
        if one["enabled"]:
            mine[external(key, "ENABLED")] = "true"
        else:
            mine.pop(external(key, "ENABLED"), None)
    return after


def hooked(now, wanted, mine, labels):
    """Hooks: check what is wanted and set it in the lines for auth.env."""
    if not isinstance(wanted, dict):
        raise SigninIssue("Send the hooks to change.")
    after = {key: dict(value) for key, value in now.items()}
    for key, change in wanted.items():
        if key not in HOOKS or not isinstance(change, dict):
            raise SigninIssue("That is not a hook the sign-in service has.")
        name, one, changed = HOOKS[key][1], after[key], False
        said = name[0].upper() + name[1:]
        if "uri" in change:
            uri = change["uri"]
            if not isinstance(uri, str):
                raise SigninIssue(f"{said}: say what it calls.")
            uri = uri.strip()
            if uri and not (
                HOOK_FUNCTION.fullmatch(uri)
                or (len(uri) <= 500 and HOOK_ADDRESS.fullmatch(uri))
            ):
                raise SigninIssue(
                    f"{said}: it calls a function in this project's database or "
                    "an address beginning https://."
                )
            changed |= uri != one["uri"]
            one["uri"] = uri
        if change.get("secret"):
            secret = change["secret"]
            if not isinstance(secret, str) or not HOOK_SECRET.fullmatch(secret.strip()):
                raise SigninIssue(
                    f"{said}: the secret must look like v1,whsec_ followed by "
                    "letters and digits. Generate one on this page."
                )
            mine[hook(key, "SECRETS")] = secret.strip()
            one["hasSecret"] = changed = True
        if "enabled" in change:
            if not isinstance(change["enabled"], bool):
                raise SigninIssue(f"{said} must be on or off.")
            changed |= change["enabled"] != one["enabled"]
            one["enabled"] = change["enabled"]
        web = bool(one["uri"]) and not HOOK_FUNCTION.fullmatch(one["uri"])
        if one["hasSecret"] and not web:
            # A function in the database is not called with a secret.
            mine.pop(hook(key, "SECRETS"), None)
            one["hasSecret"], changed = False, True
        if one["enabled"] and not one["uri"]:
            raise SigninIssue(f"{said} needs something to call before it can be on.")
        if one["enabled"] and web and not one["hasSecret"]:
            raise SigninIssue(
                f"{said} needs a secret: the address it calls uses it to check "
                "that the call came from this project."
            )
        if not changed:
            continue
        labels.append(name)
        if one["uri"]:
            mine[hook(key, "URI")] = one["uri"]
        else:
            mine.pop(hook(key, "URI"), None)
        if one["enabled"]:
            mine[hook(key, "ENABLED")] = "true"
        else:
            mine.pop(hook(key, "ENABLED"), None)
    return after


FUNCTION_STATE = """\
select case
  when to_regprocedure(format('%I.%I(jsonb)', :'s', :'f')) is null then 'missing'
  when not has_schema_privilege('supabase_auth_admin', :'s', 'usage') then 'schema'
  when not has_function_privilege(
    'supabase_auth_admin', to_regprocedure(format('%I.%I(jsonb)', :'s', :'f')), 'execute'
  ) then 'function'
  else 'ok'
end;
"""


def function_state(path, project, schema, name):
    """Whether the sign-in service could call this function now: "ok",
    "missing", or "schema" or "function" for the permission it lacks."""
    out = compose(
        path,
        project,
        ["exec", "-T", "-e", "PGOPTIONS=-c default_transaction_read_only=on", "db"]
        + ["psql", "-XAtw", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "postgres"]
        + ["-v", "s=" + schema, "-v", "f=" + name, "-f", "-"],
        data=FUNCTION_STATE.encode("utf8"),
        timeout=30,
        error="The project's database could not be asked about the function.",
    )
    return out.decode("utf8", "replace").strip()


def callable_hooks(path, project, before, mine):
    """Refuse a hook whose function the sign-in service could not call. With
    such a hook on, every sign-in fails until it is put right."""
    for key, (_, name) in HOOKS.items():
        uri = mine.get(hook(key, "URI"), "")
        found = HOOK_FUNCTION.fullmatch(uri)
        if not found or not mine.get(hook(key, "ENABLED")):
            continue
        if uri == before.get(hook(key, "URI")) and before.get(hook(key, "ENABLED")):
            continue
        schema, function = found[1], found[2]
        said = name[0].upper() + name[1:]
        answer = function_state(path, project, schema, function)
        if answer == "missing":
            raise SigninIssue(
                f"{said}: this project's database has no function "
                f"{schema}.{function}(event jsonb). Create it first, in the SQL Editor."
            )
        if answer in ("schema", "function"):
            raise SigninIssue(
                f"{said}: the sign-in service is not allowed to call "
                f"{schema}.{function} yet. Run the two grant statements shown "
                "on this page in the SQL Editor, then save again."
            )
        if answer != "ok":
            raise SigninIssue(f"{said}: the database did not say whether it can be called.")


DEFAULTS_FILE = ".velte-signin-defaults"


def public_defaults(path):
    """Once, when projects are given a public address (VELTE_PROJECT_URL):
    turn on the sign-in service's limits by address, which are off in the
    template. A project's later choice is kept. Returns whether auth.env
    changed."""
    from .public import project_template

    marker = Path(path) / DEFAULTS_FILE
    if not project_template() or marker.exists():
        return False
    values = own(path)
    changed = not values.get("GOTRUE_RATE_LIMIT_HEADER")
    if changed:
        values["GOTRUE_RATE_LIMIT_HEADER"] = ADDRESS_HEADER
        write_own(path, values)
    marker.write_text("limits by address\n", encoding="utf8")
    return changed


def wire(path):
    """Have the sign-in service read auth.env. Returns whether the project's
    service file changed."""
    file = Path(path) / "compose.yml"
    spec = yaml.safe_load(file.read_text(encoding="utf8"))
    service = ((spec or {}).get("services") or {}).get("auth")
    if not isinstance(service, dict):
        raise SigninIssue("This project has no sign-in service to change.")
    files = service.get("env_file") or []
    if isinstance(files, str):
        files = [files]
    if OWN_FILE in files:
        return False
    service["env_file"] = [*files, OWN_FILE]
    file.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf8")
    return True


def restart(path, project):
    # The service's log starts again with it. Keep what it says of where
    # recent sign-ins came from, for the audit trail.
    from . import authdata

    authdata.keep(path, project, compose)
    compose(
        path,
        project,
        ["up", "-d", "--no-deps", "--wait", "--wait-timeout", "90", "auth"],
        timeout=180,
        error="The sign-in service did not start.",
    )


# Settings that decide where people's sign-in links, codes and tokens are
# sent. Only a workspace owner changes them: a developer could otherwise have
# every user's password-reset link delivered to their own server.
OWNERS_ONLY = frozenset(
    {"hooks", "mail", "mailHost", "mailPort", "mailUser", "mailPassword",
     "mailFrom", "mailName", "siteUrl", "redirectUrls"}
)


def owners_only(config, kept, wanted, planned_now):
    """Refuse a change a developer asked for that touches OWNERS_ONLY. The
    page sends what is on the form, so a value sent unchanged is fine: the
    change is planned again without those keys, and must come out the same."""
    rest = {key: value for key, value in wanted.items() if key not in OWNERS_ONLY}
    if len(rest) == len(wanted):
        return
    try:
        same = planned(config, kept, rest)[:2] == planned_now[:2]
    except SigninIssue:
        same = False
    if not same:
        raise SigninIssue(
            "The mail server, auth hooks, site URL and redirect URLs decide where "
            "people's sign-in links go, so only a workspace owner changes them."
        )


# GoTrue reads custom message bodies over HTTP. Only the configured console
# origin is used, never an address or filesystem path supplied by the editor.
def body_file(path, key):
    return path / ("mail-" + SUBJECTS[key][0].lower() + ".html")


def template_key(key):
    return "GOTRUE_MAILER_TEMPLATES_" + SUBJECTS[key][0]


def mail_source(root, project, key, token, origin):
    """Serve only the current static source. Never render a message with user data."""
    if not origin or key not in SUBJECTS or not re.fullmatch("[0-9a-f]{48}", token):
        return None
    path = directory(root, project)
    link = origin + "/auth-mail/" + project["ref"] + "/" + key + "/" + token
    if not secrets.compare_digest(own(path).get(template_key(key), "").encode(), link.encode()):
        return None
    try:
        source = body_file(path, key).read_text(encoding="utf8")
    except (OSError, UnicodeError):
        return None
    # A concurrent edit may have revoked the URL while this request was reading.
    return source if own(path).get(template_key(key)) == link else None


def mail_editor(root, project, origin, owner):
    """Only owners see editable source. An externally managed template stays external."""
    if not origin or not owner:
        return {}
    path = directory(root, project)
    kept = own(path)
    templates = {}
    for key in SUBJECTS:
        existing = kept.get(template_key(key))
        if existing:
            source = mail_source(root, project, key, existing.rsplit("/", 1)[-1], origin)
            if source is None:
                continue
            templates[key] = source
        else:
            templates[key] = ""
    return templates


def prepare_body(root, project, owner, origin, change, mine, labels):
    if not owner or not origin or not origin.startswith("https://"):
        raise SigninIssue("Only owners on a hosted Velte console can edit message bodies.")
    if not isinstance(change, dict):
        raise SigninIssue("Choose an email template.")
    key, body = change.get("key"), change.get("body")
    if not isinstance(key, str) or key not in SUBJECTS or not isinstance(body, str):
        raise SigninIssue("Choose an email template and enter its HTML.")
    current = mail_editor(root, project, origin, owner)
    if key not in current:
        raise SigninIssue("This template is managed outside Velte.")
    body = body.strip()
    if body == current[key]:
        return None
    if re.search(r"[\x00\ud800-\udfff]", body) or len(body.encode("utf8")) > 32768:
        raise SigninIssue("Use up to 32 KB of HTML for this message.")
    # Restrict the editor to data substitutions. No executable template actions.
    allowed = "|".join(MAIL_FIELDS[key])
    remainder = re.sub(r"{{\s*\.(" + allowed + r")\s*}}", "", body)
    if "{{" in remainder or "}}" in remainder:
        raise SigninIssue("Use the template variables provided by the editor.")
    if body and "Token" in MAIL_FIELDS[key]:
        required = "Token" if key == "subjectReauth" else "(ConfirmationURL|Token|TokenHash)"
        if not re.search(r"{{\s*\." + required + r"\s*}}", body):
            raise SigninIssue("Include a verification link or code so the recipient can continue.")
    if body:
        mine[template_key(key)] = (
            origin + "/auth-mail/" + project["ref"] + "/" + key + "/" + secrets.token_hex(24)
        )
    else:
        mine.pop(template_key(key), None)
    labels.append("email body for " + SUBJECTS[key][0].lower().replace("_", " "))
    return body_file(directory(root, project), key), body


def apply(root, project, wanted, *, owner=True, template_origin=None):
    """Change the settings and start the sign-in service again with them.

    Returns what the page is given afterwards and the names of what changed.
    People who are signed in stay signed in; for a few seconds nobody can sign
    in or renew a session.
    """
    path = directory(root, project)
    with guard:
        lock = locks.setdefault(project["ref"], threading.Lock())
    if not lock.acquire(blocking=False):
        raise SigninIssue("Another change to this project's sign-in settings is under way.")
    try:
        config, kept = project_settings(path), own(path)
        template = None
        if isinstance(wanted, dict) and "template" in wanted:
            wanted = dict(wanted)
            template = wanted.pop("template")
            if template is None:
                raise SigninIssue("Choose an email template.")
        env, mine, labels = planned(config, kept, wanted)
        if not owner:
            owners_only(config, kept, wanted, (env, mine))
        body = prepare_body(root, project, owner, template_origin, template, mine, labels) if template is not None else None
        callback = bare(config.get("API_EXTERNAL_URL", "")).rstrip("/") + "/callback"
        for key in PROVIDERS:
            if mine.get(external(key, "ENABLED")):
                mine[external(key, "REDIRECT_URI")] = callback
            else:
                mine.pop(external(key, "REDIRECT_URI"), None)
        if not labels:
            return answer(config, kept), []
        callable_hooks(path, project, kept, mine)
        files = [path / ".env", path / OWN_FILE, path / "compose.yml"]
        if body:
            files.append(body[0])
        before = [f.read_bytes() if f.is_file() else None for f in files]
        try:
            if body:
                file, html = body
                if html:
                    draft = file.with_suffix(".html.new")
                    draft.write_text(html, encoding="utf8", newline="\n")
                    draft.chmod(0o600)
                    draft.replace(file)
                else:
                    file.unlink(missing_ok=True)
            if env:
                write_settings(path, env)
            write_own(path, mine)
            wire(path)
            restart(path, project)
        except (ProvisionError, OSError, yaml.YAMLError) as exc:
            for file, data in zip(files, before):
                if data is None:
                    file.unlink(missing_ok=True)
                else:
                    file.write_bytes(data)
            try:
                restart(path, project)
            except ProvisionError:
                raise SigninIssue(
                    "The sign-in service did not start with these settings, and it "
                    "did not start with the earlier ones either. The earlier "
                    "settings are back in the project's files: pause and resume "
                    "the project to start it."
                ) from exc
            raise SigninIssue(
                "The sign-in service did not start with these settings, so the "
                "earlier ones are back in place and it is running with them."
            ) from exc
        return answer(project_settings(path), own(path)), labels
    finally:
        lock.release()
