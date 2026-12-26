"""Test the exported console behind real nginx on two loopback HTTPS hosts.

Build ui, install Chromium for Playwright, then run python -m tests.studio_window_check.
Set VELTE_TEST_NGINX to a binary with auth_request and sub_filter if not on PATH.
Only the upstream Studio UI and service health are simulated. No live project,
network service, persistent browser profile or system certificate store is used.
"""

import base64
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import WSGIRequestHandler, make_server, make_ssl_devcert
from werkzeug.wrappers import Response

from deploy import project_sites
from tests.test_studio_gate import DOMAIN, StudioGate
from velte import signin
from velte.public import Public
from velte.web import app_for


class Quiet(WSGIRequestHandler):
    def log_request(self, *args, **kwargs):
        pass  # Keep even the temporary test tickets out of logs.


@contextmanager
def proxy(db, script):
    nginx = os.getenv("VELTE_TEST_NGINX") or shutil.which("nginx")
    if not nginx:
        raise RuntimeError("Set VELTE_TEST_NGINX to the nginx executable")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    home = f"https://{DOMAIN}:{port}"
    name = f"{db.ref}.{DOMAIN}"
    origin = f"https://{project_sites.studio_host(name, db.ref)}:{port}"
    template = "https://{ref}." + DOMAIN + ":" + str(port)
    with patch("velte.web.project_template", return_value=template):
        app = app_for(db.store, public_address=Public(home, DOMAIN, 1))
    script = script.replace("VELTE_PROJECT_REF", db.ref)
    html = (
        '<!doctype html><head><script>' + script + '</script></head><body>'
        '<a href="/project/default/settings/api-keys">Project keys</a>'
        '<a href="' + home + '/">Projects</a>'
        '<nav aria-label="Sidebar"><ul>'
        '<li><span><span>Manage</span></span><div>'
        '<a href="/project/default/auth/users"><span>Users</span></a></div></li>'
        '<li><span><span>Configuration</span></span><div>'
        '<a href="/project/default/database/policies"><span>Policies</span></a></div></li>'
        '</ul></nav>'
        '<button id="change">Change mode</button>'
        '<script>document.querySelector("#change").onclick = () => {'
        'localStorage.setItem("supabase-sidebar-behavior", JSON.stringify("expandable"));'
        'document.body.append("Changed"); }</script></body>'
    )

    def upstream(environ, start_response):
        if environ["PATH_INFO"].startswith("/project/default/"):
            assert environ.get("HTTP_AUTHORIZATION", "").startswith("Basic ")
            # Studio supplies one policy and the running gateway appends another.
            # Feed the original response to nginx, never a pre-approved header.
            response = Response(html, mimetype="text/html", headers=[
                ("X-Frame-Options", "SAMEORIGIN"),
                ("Content-Security-Policy", "frame-ancestors 'none';"),
                ("Content-Security-Policy", "frame-ancestors 'self'"),
            ])
            return response(environ, start_response)
        return app(environ, start_response)

    with tempfile.TemporaryDirectory() as tmp, make_server(
        "127.0.0.1", 0, upstream, request_handler=Quiet, threaded=True
    ) as backend:
        root = Path(tmp)
        for folder in ("logs", "temp"):
            (root / folder).mkdir()
        cert, _ = make_ssl_devcert(str(root / "local"), host=DOMAIN)
        pub = x509.load_pem_x509_certificate(Path(cert).read_bytes()).public_key()
        der = pub.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
        pin = base64.b64encode(hashlib.sha256(der).digest()).decode()
        address = "127.0.0.1:" + str(backend.server_port)
        with patch.object(project_sites, "CONSOLE", address):
            sites = project_sites.render([(name, backend.server_port, db.ref)], {name}, (db.key, home))
        # Keep the production maps and both vhosts. Only replace the public
        # listeners, ACME and system certificate paths with the local equivalents.
        sites = sites[sites.index("\nmap "):]
        sites = re.sub(r"    listen 443 ssl;.*?    client_max_body_size 100m;",
                       f"    listen 127.0.0.1:{port} ssl;", sites, flags=re.S)
        assert sites.count(f"listen 127.0.0.1:{port} ssl;") == 2 and "/etc/" not in sites
        config = f"""master_process off;
daemon off;
error_log stderr;
events {{}}
http {{
    access_log off;
    server_names_hash_bucket_size 128;
    ssl_certificate local.crt;
    ssl_certificate_key local.key;
    map $http_upgrade $connection_upgrade {{ default upgrade; "" close; }}
    server {{
        listen 127.0.0.1:{port} ssl;
        server_name {DOMAIN};
        location / {{
            proxy_set_header Host $http_host;
            proxy_set_header X-Forwarded-Host $http_host;
            proxy_set_header X-Forwarded-Proto https;
            proxy_set_header X-Forwarded-For $remote_addr;
            proxy_pass http://{address};
        }}
    }}
    server {{
        listen 127.0.0.1:{port} ssl;
        server_name other.{DOMAIN};
        location / {{
            default_type text/html;
            return 200 '<iframe src="{origin}/project/default/editor"></iframe>';
        }}
    }}
    {sites}
}}
"""
        (root / "nginx.conf").write_text(config, encoding="utf8")
        command = [nginx, "-p", root.as_posix() + "/", "-c", "nginx.conf"]
        options = dict(cwd=tmp, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        subprocess.run(command + ["-t"], check=True, **options)
        thread = threading.Thread(target=backend.serve_forever, daemon=True)
        thread.start()
        server = subprocess.Popen(command, **options)
        try:
            for _ in range(100):
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                        break
                except OSError:
                    if server.poll() is not None:
                        raise RuntimeError("nginx exited before serving Studio")
                    time.sleep(0.05)
            else:
                raise RuntimeError("nginx did not start")
            yield home, origin, pin
        finally:
            server.terminate()
            server.wait(timeout=5)
            backend.shutdown()
            thread.join(timeout=5)


def check(browser, db, home, origin):
    ref = db.ref
    entries = []
    problems = []
    context = browser.new_context()
    page = context.new_page()
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda msg: problems.append(msg.text) if msg.type == "error" else None)
    page.goto(home)
    page.get_by_label("Email address").fill("owner@example.test")
    page.get_by_label("Password", exact=True).fill(db.secret)
    page.get_by_role("button", name="Sign in", exact=True).click()
    expect(page.get_by_role("navigation", name="Workspace")).to_be_visible()
    problems.clear()  # initial signed-out session

    documents = []

    def observe(response):
        if response.url.startswith(origin + "/velte-studio/enter?"):
            entries.append(parse_qs(urlsplit(response.url).query)["rail"][0])
        if response.url.startswith(origin + "/") and response.request.is_navigation_request():
            documents.append((response.status, response.headers))

    page.on("response", observe)
    project = home + "/project?ref=" + ref
    page.goto(project + "&view=keys")
    nav = page.get_by_role("navigation", name="Project", exact=True)
    nav.get_by_role("button", name="Sidebar options").click()
    page.get_by_role("button", name="Expanded", exact=True).click()
    nav.get_by_role("button", name="Database", exact=True).click()
    target = home + "/studio?ref=" + ref + "&tool=database"
    expect(page).to_have_url(target)
    frame = page.frame_locator("iframe")
    try:
        expect(frame.get_by_text("Project keys")).to_be_visible()
    except AssertionError:
        if problems:
            raise AssertionError(problems) from None
        raise
    expect(page.get_by_text("Opening Studio…")).to_be_hidden()
    assert page.frames[1].url == origin + "/project/default/database/tables"
    assert page.frames[1].evaluate('JSON.parse(localStorage.getItem("supabase-sidebar-behavior"))') == "open"
    # An unrelated window and a bad destination must both be ignored.
    page.evaluate('window.postMessage({type:"velte:rail", mode:"compact"}, location.origin)')
    page.frames[1].evaluate('href => parent.postMessage({type:"velte:navigate", href}, "*")',
                            home + "/project?ref=" + "a" * 20)
    page.wait_for_timeout(100)
    expect(page).to_have_url(target)
    assert page.evaluate('localStorage.getItem("velte-rail")') == "wide"
    frame.get_by_role("button", name="Change mode").click()
    for _ in range(50):
        if page.evaluate('localStorage.getItem("velte-rail")') == "hover":
            break
        page.wait_for_timeout(40)
    else:
        raise AssertionError("Studio did not send its sidebar preference")
    page.reload()
    expect(frame.get_by_text("Project keys")).to_be_visible()
    assert entries == ["wide", "hover"]
    assert page.frames[1].evaluate('JSON.parse(localStorage.getItem("supabase-sidebar-behavior"))') == "expandable"
    frame.get_by_text("Project keys").click()
    expect(page).to_have_url(project + "&view=keys")
    page.wait_for_load_state()
    expect(nav).to_have_class(re.compile("rail-hover"))
    nav.get_by_role("button", name="Sidebar options").click()
    page.get_by_role("button", name="Collapsed", exact=True).click()
    nav.get_by_role("button", name="SQL Editor", exact=True).click()
    expect(frame.get_by_text("Projects", exact=True)).to_be_visible()
    assert entries == ["wide", "hover", "compact"]
    assert page.frames[1].url == origin + "/project/default/sql/new"
    assert page.frames[1].evaluate('JSON.parse(localStorage.getItem("supabase-sidebar-behavior"))') == "closed"
    frame.get_by_text("Projects", exact=True).click()
    expect(page).to_have_url(home + "/")
    expect(page.get_by_role("navigation", name="Workspace")).to_have_css("width", "48px")
    # Follow the two cross-app destinations from the Authentication menu,
    # including the link back to URL Configuration inserted into Studio.
    urls = project + "&view=auth&page=urls"
    page.route("**/api/projects/*/authentication",
               lambda route: route.fulfill(json=signin.answer({}, {})))
    page.goto(urls)
    auth = page.get_by_role("navigation", name="Authentication", exact=True)
    auth.get_by_role("button", name="Users", exact=True).click()
    studio_menu = frame.get_by_role("navigation", name="Sidebar")
    expect(studio_menu.get_by_role("link")).to_have_count(15)
    assert page.frames[1].url == origin + "/project/default/auth/users"
    for key in ("passkeys", "oauth", "hooks"):
        link = studio_menu.locator(f"[data-velte-auth={key}]")
        assert link.evaluate('a => getComputedStyle(a, "::after").content') == '"BETA"'
    studio_menu.get_by_role("link", name="URL Configuration", exact=True).click()
    expect(page).to_have_url(urls)
    expect(page.get_by_role("textbox", name="Site URL")).to_be_visible()
    auth.get_by_role("button", name="Policies", exact=True).click()
    expect(frame.get_by_text("Project keys")).to_be_visible()
    assert page.frames[1].url == origin + "/project/default/database/policies"
    assert not problems, problems
    assert [status for status, _ in documents] == [302, 200] * 5
    for status, headers in documents:
        policy = headers["content-security-policy"]
        assert "frame-ancestors " + home in policy, policy
        assert policy.count("frame-ancestors") == 1, policy
        assert "x-frame-options" not in headers
        if status == 200:
            assert policy == "frame-ancestors " + home

    # Even an authenticated browser must reject embedding by a sibling site.
    other = context.new_page()
    sibling = home.replace("https://", "https://other.")

    def refused(message):
        return "frame-ancestors " + home in message.text and "blocked" in message.text

    with other.expect_event("console", predicate=refused, timeout=6000):
        other.goto(sibling)
    context.close()


def run(script):
    db = StudioGate()
    db.setUp()
    try:
        with patch("velte.web.report", return_value=dict(live="ready", available=True, services=[],
                                                        healthy=11, total=11, reason=None)), \
             patch("velte.web.host_status", return_value=(dict(docker=True, worker=True, template=True), None)), \
             patch("velte.web.project_settings", return_value={"ANON_KEY": "anon", "DASHBOARD_USERNAME": "demo",
                                                             "DASHBOARD_PASSWORD": "demo"}), \
             proxy(db, script) as (home, origin, pin), sync_playwright() as playwright:
            # Only the ephemeral local certificate is trusted in this test browser.
            browser = playwright.chromium.launch(args=[
                "--host-resolver-rules=MAP *.example.test 127.0.0.1",
                "--ignore-certificate-errors-spki-list=" + pin,
            ])
            try:
                check(browser, db, home, origin)
            finally:
                browser.close()
    finally:
        db.doCleanups()
    print("Studio handoff, navigation and sidebar passed. Unrelated frame blocked.")


if __name__ == "__main__":
    run((Path(__file__).parents[1] / "runtime/studio-brand.js").read_text(encoding="utf8"))
