"""Keeps one nginx site per Velte project on a server, with its own certificate.

Run as root by the velte-project-sites timer that deploy/vps-deploy.sh
installs, with VELTE_STATE, VELTE_PROJECT_URL and VELTE_PUBLIC_URL set. Each
project's address (VELTE_PROJECT_URL with the project's reference) passes
only the paths applications use to that project's gateway on 127.0.0.1.
Studio has an address of its own beside it (the reference followed by
-studio), never the applications' one: that one serves uploaded files and
Edge Functions, and a page there must not be able to act as Studio. nginx asks
the console before each Studio request whether the browser is signed in to it
(velte/studiogate.py); until the console has made the key for that, Studio's
address answers 404. The database ports are never served here.

Writes only /etc/nginx/sites-available/velte-projects and its link, and a
reload follows only a passing `nginx -t`. A certificate is asked for once per
new name, from Let's Encrypt over http, and a failed name waits an hour.
"""

import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
SITE = Path("/etc/nginx/sites-available/velte-projects")
LINK = Path("/etc/nginx/sites-enabled/velte-projects")
ACME = Path("/var/www/velte-acme")
WAITS = Path("/var/lib/velte-project-sites")
LIVE = Path("/etc/letsencrypt/live")
API = "rest|auth|storage|realtime|functions|graphql"
CONSOLE = "127.0.0.1:%s" % os.environ.get("VELTE_CONSOLE_PORT", "7340")
# Studio's script links to the console at this computer's port 7340; through
# the domain those links go to the console's own address instead.
HOME_LINE = 'home = "http://" + location.hostname + ":7340";'
REF = re.compile(r"[a-z0-9]{20}")


def projects(state):
    """(reference, gateway port) for every project in the catalogue."""
    sys.path.insert(0, str(APP))
    from velte.runtime import ports

    db = sqlite3.connect("file:%s?mode=ro" % (state / "console.db"), uri=True, timeout=10)
    try:
        rows = db.execute("select id, ref from projects order by id").fetchall()
    finally:
        db.close()
    return [(ref, ports(pid)[0]) for pid, ref in rows if REF.fullmatch(ref or "")]


def host(template, ref):
    return template.removeprefix("https://").replace("{ref}", ref)


def studio_host(name, ref):
    """Studio's address beside a project's: <ref>-studio in place of <ref>."""
    return name.replace(ref, ref + "-studio", 1)


def studio_filters(console):
    """Adapt the branding script already installed in running gateways.

    The matching lines are kept in sync with runtime/studio-brand.js by tests.
    Only Studio HTML passes through these filters. No project restart is needed.
    """
    bridge = (APP / "runtime/studio-bridge.js").read_text(encoding="utf8")
    bridge = " ".join(line.strip() for line in bridge.splitlines())
    # Single-quoted nginx sub_filter replacement, with no variable expansion.
    if len(bridge.encode()) > 3500 or any(c in bridge for c in ("'", "$", "\\", "//", "</")):
        raise ValueError("Unsafe Studio bridge for nginx")
    marker = 'var BEHAVIOR = "supabase-sidebar-behavior";'
    yield HOME_LINE, f'home = "{console}";'
    yield marker, marker + " " + bridge
    yield "behavior = kept;", "behavior = kept; if (velteShare(kept)) return;"
    for target in ("PROJECTS", "moved(location.pathname)", "connecting(location.search)"):
        yield f"location.replace({target});", f"velteReturn({target});"


# Self-hosted Studio sends "frame-ancestors 'none';" and the gateway adds
# "frame-ancestors 'self'". nginx can combine them into a comma-separated
# policy list. Only treat a list made entirely of these directives as replaceable.
_FRAME_ONLY = r"frame-ancestors\s+'(?:none|self)'\s*;?\s*"
STUDIO_FRAME_POLICIES = rf"^\s*{_FRAME_ONLY}(?:,\s*{_FRAME_ONLY})*$"


def render(sites, certified, gate=None):
    """The nginx file for these (host, port, reference) sites. Https is served
    only for the hosts in `certified`; until then the host answers Let's
    Encrypt. gate is (key, console address) once Studio can be opened here."""
    if not sites:
        return ""
    names = " ".join(n for h, _, r in sites for n in (h, studio_host(h, r)))
    parts = [
        "# Velte projects. Written by deploy/project_sites.py: edits are replaced.\n"
        "server {\n"
        "    listen 80;\n"
        "    listen [::]:80;\n"
        f"    server_name {names};\n"
        "    location /.well-known/acme-challenge/ {\n"
        f"        root {ACME.as_posix()};\n"
        "    }\n"
        "    location / {\n"
        "        return 301 https://$host$request_uri;\n"
        "    }\n"
        "}\n"
    ]
    if gate and certified:
        console = gate[1]
        if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", console):
            raise ValueError("Invalid Studio console origin")
        # Retain any other upstream policy verbatim. Browsers enforce every
        # policy, so an unknown framing restriction must fail closed.
        parts.append(
            "\nmap $upstream_http_content_security_policy $velte_studio_extra_csp {\n"
            "    default $upstream_http_content_security_policy;\n"
            f'    "~*{STUDIO_FRAME_POLICIES}" "";\n'
            "}\n"
        )
        # Studio checks that a change comes from its own page, which it knows
        # as http://<host>; the browser says https://<host>. Any other site
        # still differs from the host Studio compares it with.
        parts.append(
            "\nmap $http_origin $velte_origin {\n"
            "    ~^https://(?<velte_origin_host>[^/]+)$ http://$velte_origin_host;\n"
            "    default $http_origin;\n"
            "}\n"
        )
    for name, port, ref in sites:
        if name not in certified:
            continue
        tls = (
            "    listen 443 ssl;\n"
            "    listen [::]:443 ssl;\n"
            f"    ssl_certificate {LIVE.as_posix()}/{name}/fullchain.pem;\n"
            f"    ssl_certificate_key {LIVE.as_posix()}/{name}/privkey.pem;\n"
            "    include /etc/letsencrypt/options-ssl-nginx.conf;\n"
            "    ssl_dhparam /etc/letsencrypt/ssl-dhparams.pem;\n"
            "    client_max_body_size 100m;\n"
        )
        parts.append(
            "\nserver {\n"
            f"    server_name {name};\n"
            + tls
            + f"    location ~ ^/({API})/v1/ {{\n"
            f"        proxy_pass http://127.0.0.1:{port};\n"
            "        proxy_http_version 1.1;\n"
            "        proxy_set_header Host $host;\n"
            "        proxy_set_header X-Forwarded-For $remote_addr;\n"
            "        proxy_set_header X-Forwarded-Proto https;\n"
            "        proxy_set_header X-Forwarded-Host $host;\n"
            "        proxy_set_header Upgrade $http_upgrade;\n"
            "        proxy_set_header Connection $connection_upgrade;\n"
            "        proxy_read_timeout 3600s;\n"
            "    }\n"
            "    location / {\n"
            "        return 404;\n"
            "    }\n"
            "}\n"
        )
        studio = "    location / {\n        return 404;\n    }\n"
        if gate:
            studio = studio_locations(studio_host(name, ref), port, ref, *gate)
        parts.append(
            "\nserver {\n"
            f"    server_name {studio_host(name, ref)};\n"
            + tls
            + studio
            + "}\n"
        )
    return "".join(parts)


def studio_locations(name, port, ref, key, console):
    """Studio behind the console's sign-in: /velte-studio/enter takes the
    console's one-use ticket, and every other request is let through only
    when the console says the browser's Studio sign-in holds."""
    ask = (
        f"        proxy_set_header Host {CONSOLE};\n"
        f"        proxy_set_header X-Velte-Gate {key};\n"
        f"        proxy_set_header X-Velte-Project {ref};\n"
        '        proxy_set_header X-Forwarded-For "";\n'
        '        proxy_set_header X-Forwarded-Proto "";\n'
        '        proxy_set_header X-Forwarded-Host "";\n'
    )
    return (
        "    location = /velte-studio/enter {\n"
        f"        proxy_pass http://{CONSOLE}/studio-gate/enter$is_args$args;\n"
        + ask
        + '        proxy_set_header Cookie "";\n'
        "    }\n"
        "    location = /velte-studio/check {\n"
        "        internal;\n"
        f"        proxy_pass http://{CONSOLE}/studio-gate/check;\n"
        "        proxy_pass_request_body off;\n"
        '        proxy_set_header Content-Length "";\n'
        + ask
        + "    }\n"
        # Browsers fetch the icon and the manifest without the sign-in
        # cookie. The gateway answers both itself; they never reach Studio.
        "    location ~ ^/(favicon\\.ico|favicon/manifest\\.json)$ {\n"
        f"        proxy_pass http://127.0.0.1:{port};\n"
        "        proxy_set_header Host $host;\n"
        "    }\n"
        "    location @velte_sign_in {\n"
        f"        return 302 {console}/project?ref={ref};\n"
        "    }\n"
        "    location / {\n"
        "        auth_request /velte-studio/check;\n"
        "        auth_request_set $velte_studio $upstream_http_x_velte_authorization;\n"
        "        error_page 401 = @velte_sign_in;\n"
        f"        proxy_pass http://127.0.0.1:{port};\n"
        "        proxy_http_version 1.1;\n"
        "        proxy_set_header Host $host;\n"
        "        proxy_set_header Authorization $velte_studio;\n"
        "        proxy_set_header Origin $velte_origin;\n"
        # Studio refuses anything that says it came through a proxy; this
        # one is let through only after the console said yes.
        '        proxy_set_header X-Forwarded-For "";\n'
        '        proxy_set_header Forwarded "";\n'
        '        proxy_set_header Accept-Encoding "";\n'
        "        proxy_set_header Upgrade $http_upgrade;\n"
        "        proxy_set_header Connection $connection_upgrade;\n"
        "        proxy_read_timeout 3600s;\n"
        # The authenticated Studio host alone accepts the exact console
        # origin. Neither the project API nor the console itself is frameable
        # through this location. An empty extra policy sends no header.
        "        proxy_hide_header X-Frame-Options;\n"
        "        proxy_hide_header Content-Security-Policy;\n"
        f'        add_header Content-Security-Policy "frame-ancestors {console}" always;\n'
        "        add_header Content-Security-Policy $velte_studio_extra_csp always;\n"
        + "".join(
            f"        sub_filter '{before}' '{after}';\n"
            for before, after in studio_filters(console)
        )
        + "        sub_filter_once on;\n"
        "    }\n"
    )


def gate(state):
    """(key, console address) once the console has made the key, else None."""
    console = (os.environ.get("VELTE_PUBLIC_URL") or "").strip().rstrip("/")
    key = state / "studio-gate.key"
    if not console.startswith("https://") or not key.exists():
        return None
    text = key.read_text().strip()
    return (text, console) if re.fullmatch(r"[A-Za-z0-9_-]{32,}", text) else None


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, check=False)


def publish(text):
    """Put the file in place and reload, or leave nginx as it was."""
    old = SITE.read_text() if SITE.exists() else None
    if text == (old or ""):
        return True
    if text:
        SITE.write_text(text)
        SITE.chmod(0o600)  # it holds the key the console checks
        if not LINK.exists():
            LINK.symlink_to(SITE)
    else:
        LINK.unlink(missing_ok=True)
        SITE.unlink(missing_ok=True)
    test = run("nginx", "-t")
    if test.returncode:
        print("nginx refused the project sites; the previous file is kept:\n" + test.stderr)
        if old is None:
            LINK.unlink(missing_ok=True)
            SITE.unlink(missing_ok=True)
        else:
            SITE.write_text(old)
        return False
    run("systemctl", "reload", "nginx")
    print("project sites updated")
    return True


def certify(name, ref):
    """Ask for one certificate for a project's address and its Studio's, at
    most once an hour."""
    wait = WAITS / name
    if wait.exists() and time.time() - wait.stat().st_mtime < 3600:
        return False
    try:
        socket.getaddrinfo(name, 443)
    except OSError:
        print("waiting for %s to be in DNS" % name)
        return False
    got = run(
        "certbot", "certonly", "--webroot", "-w", str(ACME), "--cert-name", name,
        "-d", name, "-d", studio_host(name, ref),
        "--non-interactive", "--agree-tos", "--register-unsafely-without-email",
    )
    if got.returncode:
        wait.touch()
        print("no certificate yet for %s; next try in an hour" % name)
        return False
    wait.unlink(missing_ok=True)
    print("certificate issued for " + name)
    return True


def main():
    template = os.environ["VELTE_PROJECT_URL"]
    state = Path(os.environ["VELTE_STATE"])
    ACME.mkdir(parents=True, exist_ok=True)
    WAITS.mkdir(parents=True, exist_ok=True)
    sites = [(host(template, ref), port, ref) for ref, port in projects(state)]
    certified = {name for name, _, _ in sites if (LIVE / name / "fullchain.pem").exists()}
    studio = gate(state)
    if not publish(render(sites, certified, studio)):
        return 1
    fresh = {name for name, _, ref in sites if name not in certified and certify(name, ref)}
    if fresh:
        publish(render(sites, certified | fresh, studio))
    return 0


if __name__ == "__main__":
    sys.exit(main())
