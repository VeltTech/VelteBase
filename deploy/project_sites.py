"""Keeps one nginx site per Velte project on a server, with its own certificate.

Run as root by the velte-project-sites timer that deploy/vps-deploy.sh
installs, with VELTE_STATE and VELTE_PROJECT_URL set. Each project's address
(VELTE_PROJECT_URL with the project's reference) passes only the paths
applications use to that project's gateway on 127.0.0.1. Studio, the console
and the database ports are never served here.

Writes only /etc/nginx/sites-available/velte-projects and its link, and a
reload follows only a passing `nginx -t`. A certificate is asked for once per
new name, from Let's Encrypt over http, and a failed name waits an hour.
"""

import os
import re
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


def render(sites, certified):
    """The nginx file for these (host, port) pairs. Https is served only for
    the hosts in `certified`; until then the host answers Let's Encrypt."""
    if not sites:
        return ""
    names = " ".join(h for h, _ in sites)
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
    for name, port in sites:
        if name not in certified:
            continue
        parts.append(
            "\nserver {\n"
            "    listen 443 ssl;\n"
            "    listen [::]:443 ssl;\n"
            f"    server_name {name};\n"
            f"    ssl_certificate {LIVE.as_posix()}/{name}/fullchain.pem;\n"
            f"    ssl_certificate_key {LIVE.as_posix()}/{name}/privkey.pem;\n"
            "    include /etc/letsencrypt/options-ssl-nginx.conf;\n"
            "    ssl_dhparam /etc/letsencrypt/ssl-dhparams.pem;\n"
            "    client_max_body_size 100m;\n"
            f"    location ~ ^/({API})/v1/ {{\n"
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
    return "".join(parts)


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, check=False)


def publish(text):
    """Put the file in place and reload, or leave nginx as it was."""
    old = SITE.read_text() if SITE.exists() else None
    if text == (old or ""):
        return True
    if text:
        SITE.write_text(text)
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


def certify(name):
    """Ask for a certificate for one name, at most once an hour."""
    wait = WAITS / name
    if wait.exists() and time.time() - wait.stat().st_mtime < 3600:
        return False
    got = run(
        "certbot", "certonly", "--webroot", "-w", str(ACME), "-d", name,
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
    sites = [(host(template, ref), port) for ref, port in projects(state)]
    certified = {name for name, _ in sites if (LIVE / name / "fullchain.pem").exists()}
    if not publish(render(sites, certified)):
        return 1
    fresh = {name for name, _ in sites if name not in certified and certify(name)}
    if fresh:
        publish(render(sites, certified | fresh))
    return 0


if __name__ == "__main__":
    sys.exit(main())
