"""Run python -m tests.projects_check against the built UI, using a private fixture."""

import os
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from tests.studio_window_check import Quiet
from tests.test_signin import Base
from velte.web import app_for


def shot(page, name):
    if dest := os.getenv("VELTE_SHOTS"):
        Path(dest).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=Path(dest) / (name + ".png"), animations="disabled")


def check(page, db, home):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(6000)
    page.goto(home)
    page.get_by_label("Email address").fill("owner@example.test")
    page.get_by_label("Password", exact=True).fill(db.password)
    page.get_by_role("button", name="Sign in", exact=True).click()
    main = page.get_by_role("main")
    expect(main.get_by_role("link", name="Trial", exact=False)).to_be_visible()

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    page.keyboard.press("Control+k")
    picker = page.get_by_role("dialog")
    expect(picker.get_by_label("Search workspace")).to_be_visible()
    picker.get_by_label("Search workspace").fill(db.ref)
    expect(picker.get_by_role("button", name="Trial", exact=False)).to_be_visible()
    page.keyboard.press("Escape")
    expect(picker).to_be_hidden()

    # Include real and synthetic projects so the navigation target is real
    # while layout and filtering are exercised without provisioning services.
    samples = [
        ("Trial", "ready"), ("Gallery", "paused"), ("Archive", "paused"),
        ("Research database with a very long project title", "ready"),
        ("Support", "failed"), ("Warehouse", "queued"), ("Analytics", "ready"),
        ("Demo 2", "ready"), ("Demo 10", "paused"), ("Shipping", "paused"),
        ("Client portal", "paused"),
    ]

    state = "online"

    def directory(route):
        if state == "offline":
            route.fulfill(status=503, json={"error": "Temporary outage"})
            return
        projects = [
            dict(ref=db.ref if i == 0 else f"{i:020x}", name=name, state=live, live=live,
                 region="This server", step="Setup failed" if live == "failed" else "",
                 total=11 if live == "ready" else 0, healthy=11 if live == "ready" else 0,
                 position=1 if live == "queued" else None, created=f"2026-11-{i+1:02}T12:00:00Z")
            for i, (name, live) in enumerate(samples)
        ]
        if state == "checking":
            for item in projects:
                if item["state"] == "ready":
                    item.update(live="unknown", total=0, healthy=0)
        route.fulfill(json=dict(projects=projects, host=dict(
            docker=state == "online", dockerStatus="checking" if state == "checking" else None,
            worker=True, template=True, reason=None,
            resources=dict(cpus=2, load=1.25, totalMiB=7936, availableMiB=1850),
        )))

    page.route("**/api/overview", directory)
    page.reload()
    names = main.locator(".picker-name")
    expect(names).to_have_count(len(samples))
    expect(names.first).to_have_text("Analytics")
    expect(main.locator('[data-service-meter] [data-state="healthy"]')).to_have_count(44)
    shot(page, "picker-grid")
    state = "checking"
    button("Refresh").click()
    expect(main.get_by_text("Checking service health…")).to_have_count(4)
    expect(main.get_by_text("Service health unavailable")).to_have_count(0)
    expect(main.locator("[data-service-meter]")).to_have_count(0)
    state = "online"
    expect(main.locator("[data-service-meter]")).to_have_count(4)
    button("Filter by status").click()
    page.get_by_role("menuitemcheckbox", name="Paused", exact=False).click()
    expect(names).to_have_count(5)
    page.get_by_role("menuitemcheckbox", name="Ready", exact=False).click()
    expect(names).to_have_count(9)
    page.keyboard.press("Escape")
    search = main.get_by_role("searchbox")
    search.fill("DEMO")
    expect(names).to_have_text(["Demo 2", "Demo 10"])
    search.fill(db.ref)
    expect(names).to_have_text("Trial")
    state = "offline"
    button("Refresh").click()
    expect(main.get_by_text("Showing the last list Velte sent")).to_be_visible()
    expect(names).to_have_text("Trial")
    expect(main.locator("[data-service-meter]")).to_have_count(0)
    state = "online"
    button("Try again").click()
    expect(main.locator("[data-service-meter]")).to_have_count(1)
    search.fill("")
    button("Filter by status").click()
    page.get_by_role("menuitem", name="All statuses").click()
    expect(names).to_have_count(len(samples))
    page.locator(".picker-sort").click()
    page.get_by_role("menuitem", name="Sort by creation date").click()
    expect(names.first).to_have_text("Client portal")

    for view in ("Grid", "List"):
        button(view + " view").click()
        expect(names.first).to_have_text("Client portal")
        button("Project Trial actions").click()
        settings = page.get_by_role("menuitem", name="Settings", exact=True)
        expect(settings).to_have_attribute("href", "/project?ref=" + db.ref + "&view=settings")
        page.get_by_role("menuitem", name="Copy project ID").click()
        expect(page.get_by_text("Project ID copied").first).to_be_visible()
        assert page.evaluate("navigator.clipboard.readText()") == db.ref
        if view == "List":
            button("Created").click()
            expect(names.first).to_have_text("Trial")
            button("Project").click()
            expect(names.first).to_have_text("Analytics")
            page.evaluate("window.scrollTo(0, 0)")
            shot(page, "picker-list")
    page.reload()
    expect(main.get_by_role("table", name="Projects")).to_be_visible()
    for width, theme in [(1240, "light"), (768, "dark"), (390, "dark"), (320, "light")]:
        page.set_viewport_size({"width": width, "height": 880})
        page.emulate_media(color_scheme=theme)
        for view in ("List", "Grid"):
            button(view + " view").click()
            expect(names).to_have_count(11)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (view, width)
            assert page.locator("#navigation-links").evaluate("e => e.scrollWidth <= e.clientWidth"), width
            shot(page, "picker-" + view + str(width))

    page.set_viewport_size({"width": 1440, "height": 900})
    page.get_by_role("navigation", name="Workspace").get_by_role("link", name="Team", exact=True).click()
    expect(page.locator("#people")).to_be_in_viewport()
    page.go_back()
    expect(names).to_have_count(11)
    button("Project Trial actions").click()
    page.get_by_role("menuitem", name="Settings", exact=True).click()
    expect(page.get_by_role("heading", level=1, name="Project settings")).to_be_visible()
    assert not errors, errors


def run():
    db = Base()
    db.setUp()
    try:
        with (
            patch("velte.web.report", return_value=dict(live="ready", available=True, services=[],
                                                       healthy=11, total=11, reason=None)),
            patch("velte.web.host_status", return_value=(dict(docker=True, worker=True, template=True), None)),
            make_server("127.0.0.1", 0, app_for(db.store), request_handler=Quiet, threaded=True) as server,
            sync_playwright() as playwright,
        ):
            browser = playwright.chromium.launch()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                page = browser.new_page(viewport={"width": 1707, "height": 902}, color_scheme="dark",
                                        permissions=["clipboard-read", "clipboard-write"])
                check(page, db, "http://127.0.0.1:" + str(server.server_port))
                print("Project cards, status filters, sorting, shortcuts, search and layouts passed.")
            finally:
                browser.close()
                server.shutdown()
                thread.join()
    finally:
        db.doCleanups()


if __name__ == "__main__":
    run()
