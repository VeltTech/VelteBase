"""Where the console is reached from when it is served through a domain.

Velte listens on 127.0.0.1 only. To reach it from a domain, put a reverse
proxy that terminates HTTPS in front of it and set:

VELTE_PUBLIC_URL   The console's public address, such as
                   https://console.example.com. Only https is accepted, with
                   no path. Unset, Velte stays a 127.0.0.1-only console.
VELTE_PROXY_HOPS   How many proxies in front of Velte add X-Forwarded-For,
                   -Proto and -Host. Default 1. Velte trusts exactly that many
                   and no more, so a browser cannot claim another address.
"""

import os
import re
from typing import NamedTuple
from urllib.parse import urlsplit


class Public(NamedTuple):
    origin: str  # https://console.example.com[:port]
    hostname: str  # console.example.com
    hops: int


def from_environment(environ=None):
    """The public settings, or None when the console is 127.0.0.1 only.
    A setting that is present but wrong stops Velte from starting, so a typo
    never leaves it half public."""
    environ = os.environ if environ is None else environ
    raw = (environ.get("VELTE_PUBLIC_URL") or "").strip()
    if not raw:
        return None
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError:
        parts = port = None
    if (
        parts is None
        or parts.scheme != "https"
        or not parts.hostname
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
        or parts.username
        or parts.password
        or "*" in parts.hostname
    ):
        raise ValueError(
            "VELTE_PUBLIC_URL must be an https address with no path, "
            "such as https://console.example.com."
        )
    hostname = parts.hostname.lower()
    if hostname in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("VELTE_PUBLIC_URL must be the domain the proxy serves, not this computer.")
    hops = (environ.get("VELTE_PROXY_HOPS") or "1").strip()
    if not hops.isdigit() or not 1 <= int(hops) <= 5:
        raise ValueError("VELTE_PROXY_HOPS must be a whole number from 1 to 5.")
    netloc = hostname if port in (None, 443) else "%s:%d" % (hostname, port)
    if ":" in hostname:
        raise ValueError("Use a domain name in VELTE_PUBLIC_URL, not an IP address.")
    return Public("https://" + netloc, hostname, int(hops))


def project_template(environ=None):
    """VELTE_PROJECT_URL: the public address of every project, with {ref}
    where the project's reference goes, such as https://{ref}.api.example.com.
    None when unset: projects are then reached at http://127.0.0.1:<port>."""
    environ = os.environ if environ is None else environ
    raw = (environ.get("VELTE_PROJECT_URL") or "").strip()
    if not raw:
        return None
    problem = ValueError(
        "VELTE_PROJECT_URL must be an https address with {ref} in its host name "
        "and no path, such as https://{ref}.api.example.com."
    )
    if raw.count("{ref}") != 1:
        raise problem
    sample = raw.replace("{ref}", "a0b1c2d3e4f5a6b7c8d9")
    try:
        parts = urlsplit(sample)
        port = parts.port
    except ValueError:
        raise problem from None
    if (
        parts.scheme != "https"
        or not parts.hostname
        or "a0b1c2d3e4f5a6b7c8d9" not in parts.hostname
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
        or parts.username
        or parts.password
        or not re.fullmatch(r"[a-z0-9.-]+", parts.hostname)
        or parts.hostname.count(".") < 2
    ):
        raise problem
    netloc = parts.hostname if port in (None, 443) else "%s:%d" % (parts.hostname, port)
    return "https://" + netloc.replace("a0b1c2d3e4f5a6b7c8d9", "{ref}")
