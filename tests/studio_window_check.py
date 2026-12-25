"""Exercise the exported console and Studio handoff under two HTTPS origins.

Run with python -m tests.studio_window_check after building ui. Playwright
intercepts every request. The real console, temporary store, gateway branding
and ticket handler run locally. Only the upstream Studio page is simulated.
"""

import re
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from deploy import project_sites
from tests.test_studio_gate import BACKEND, DOMAIN, StudioGate, via_proxy
from velte.public import Public
from velte.web import app_for

HOME = "https://" + DOMAIN


def check(browser, db, script):
    db.app = app_for(db.store, public_address=Public(HOME, DOMAIN, 1))
    client, _ = db.console()
    ref = db.ref
    origin = "https://" + ref + "-studio." + DOMAIN
    gateway = db.app.test_client()
    script = script.replace("VELTE_PROJECT_REF", ref)
    for before, after in project_sites.studio_filters(HOME):
        assert script.count(before) == 1, before
        script = script.replace(before, after)
    entries = []
    problems = []

    def serve(route):
        request = route.request
        url = urlsplit(request.url)
        if url.hostname == DOMAIN:
            headers = via_proxy()
            if request.method == "POST":
                headers["Content-Type"] = "application/json"
                headers["X-CSRF-Token"] = request.headers.get("x-csrf-token", "")
            if url.path.startswith("/api/notifications"):
                route.fulfill(json={"notifications": [], "unread": 0})
                return
            response = client.open(url.path, base_url=BACKEND, headers=headers,
                                   method=request.method, data=request.post_data,
                                   query_string=url.query)
            result = {name: value for name, value in response.headers
                      if name.lower() in ("content-security-policy", "content-type",
                                          "x-content-type-options", "referrer-policy")}
            route.fulfill(status=response.status_code, headers=result, body=response.data)
            response.close()
        elif request.url.startswith(origin + "/velte-studio/enter?"):
            query = parse_qs(url.query)
            entries.append(query["rail"][0])
            response = gateway.get("/studio-gate/enter", base_url=BACKEND,
                                   headers=db.nginx, query_string=url.query)
            assert response.location == origin + query["to"][0]
            assert db.check(gateway).status_code == 204
            # Serve the redirection as a document so Playwright intercepts
            # the subsequent request as well. Only copy the UI preference.
            route.fulfill(content_type="text/html",
                          headers={"Set-Cookie": response.headers.getlist("Set-Cookie")[1]},
                          body='<script>location.replace("' + response.location + '")</script>')
        elif request.url.startswith(origin + "/project/default/"):
            assert db.check(gateway).status_code == 204
            route.fulfill(
                headers={"X-Frame-Options": "SAMEORIGIN",
                         "Content-Security-Policy": "frame-ancestors 'self' " + HOME},
                content_type="text/html",
                body=('<!doctype html><head><script>' + script + '</script></head><body>'
                      '<a href="/project/default/settings/api-keys">Project keys</a>'
                      '<a href="' + HOME + '/">Projects</a>'
                      '<button id="change">Change mode</button>'
                      '<script>document.querySelector("#change").onclick = () => {'
                      'localStorage.setItem("supabase-sidebar-behavior", JSON.stringify("expandable"));'
                      'document.body.append("Changed"); }</script></body>'),
            )
        else:
            problems.append("Unexpected destination " + url.hostname + url.path)
            route.abort()

    page = browser.new_page()
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda msg: problems.append(msg.text) if msg.type == "error" else None)
    page.route("**/*", serve)
    project = HOME + "/project?ref=" + ref
    page.goto(project + "&view=keys")
    nav = page.get_by_role("navigation", name="Project", exact=True)
    nav.get_by_role("button", name="Sidebar options").click()
    page.get_by_role("button", name="Expanded", exact=True).click()
    nav.get_by_role("button", name="Database", exact=True).click()
    target = HOME + "/studio?ref=" + ref + "&tool=database"
    expect(page).to_have_url(target)
    frame = page.frame_locator("iframe")
    expect(frame.get_by_text("Project keys")).to_be_visible()
    expect(page.get_by_text("Opening Studio…")).to_be_hidden()
    assert page.frames[1].url == origin + "/project/default/database/tables"
    assert page.frames[1].evaluate('JSON.parse(localStorage.getItem("supabase-sidebar-behavior"))') == "open"
    # An unrelated window and a bad destination must both be ignored.
    page.evaluate('window.postMessage({type:"velte:rail", mode:"compact"}, location.origin)')
    page.frames[1].evaluate('href => parent.postMessage({type:"velte:navigate", href}, "*")',
                            HOME + "/project?ref=" + "a" * 20)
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
    expect(page).to_have_url(HOME + "/")
    expect(page.get_by_role("navigation", name="Workspace")).to_have_css("width", "48px")
    page.close()
    assert not problems, problems


def run(script):
    db = StudioGate()
    db.setUp()
    try:
        with patch("velte.web.project_template", return_value="https://{ref}." + DOMAIN), \
             patch("velte.web.report", return_value=dict(live="ready", available=True, services=[],
                                                        healthy=11, total=11, reason=None)), \
             patch("velte.web.host_status", return_value=(dict(docker=True, worker=True, template=True), None)), \
             patch("velte.web.project_settings", return_value={"ANON_KEY": "anon", "DASHBOARD_USERNAME": "demo",
                                                             "DASHBOARD_PASSWORD": "demo"}), \
             sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            check(browser, db, script)
            browser.close()
    finally:
        db.doCleanups()
    print("Cross-origin Studio handoff, navigation and all three sidebar modes passed.")


if __name__ == "__main__":
    run((Path(__file__).parents[1] / "runtime/studio-brand.js").read_text(encoding="utf8"))
