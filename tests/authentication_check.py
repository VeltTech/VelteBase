"""Check the built Authentication pages with Chromium and a temporary project.

Run python -m tests.authentication_check after building ui. Use VELTE_SHOTS for
optional screenshots. Only the service restart, health and external data sources
are simulated. Changes go through the console API to the fixture's project files.
"""

import os
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from sqlalchemy import select
from werkzeug.serving import make_server

from tests.studio_window_check import Quiet
from tests.test_signin import Base
from velte import signin
from velte.public import Public
from velte.store import grants, users
from velte.web import app_for


SITE = "https://app.example.test"
URLS = [
    "http://localhost:5188/account",
    "http://localhost:5188/account/reset",
    "https://app.example.test/account",
    "https://app.example.test/account/reset",
    "https://app.example.test/admin/profile",
]
PAGES = [
    "OAuth Apps", "Emails", "Sign In / Providers", "Passkeys", "OAuth Server",
    "Sessions", "Rate Limits", "Multi-Factor", "URL Configuration",
    "Attack Protection", "Auth Hooks", "Audit Logs", "Performance",
]


def check(page, db, home):
    errors, posts = [], []

    def capture(request):
        if request.method == "POST" and request.url.endswith("/authentication"):
            posts.append(request.post_data_json["values"])

    def stored():
        return signin.read(db.store.root, db.project)["values"]

    def shot(name):
        if os.getenv("VELTE_SHOTS"):
            dest = Path(os.environ["VELTE_SHOTS"])
            dest.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=dest / ("auth-" + name + ".png"), animations="disabled")

    def button(title):
        return page.get_by_role("button", name=title, exact=True)

    def visit(title):
        nav.get_by_role("link", name=title, exact=True).click()
        heading = {"Sessions": "User Sessions", "Multi-Factor": "Multi-Factor Authentication (MFA)"}.get(title, title)
        expect(page.get_by_role("heading", level=1, name=heading, exact=True)).to_be_visible()
        expect(nav.locator('[aria-current="page"]')).to_contain_text(title)

    def confirm(text="Save and restart"):
        dialog.get_by_role("button", name=text, exact=True).click()
        expect(dialog).to_be_hidden()

    page.set_default_timeout(6000)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", capture)
    page.goto(home)
    page.get_by_label("Email address").fill("owner@example.test")
    page.get_by_label("Password", exact=True).fill(db.password)
    button("Sign in").click()
    expect(page.get_by_role("navigation", name="Workspace")).to_be_visible()
    page.mouse.move(1070, 85)
    page.goto(home + "/project?ref=" + db.ref + "&view=auth&page=urls")
    nav = page.get_by_role("navigation", name="Authentication", exact=True)
    site = page.get_by_role("textbox", name="Site URL", exact=True)
    dialog = page.get_by_role("dialog")
    add = dialog.get_by_label("Redirect URLs", exact=True)
    expect(site).to_have_value(SITE)
    expect(nav.get_by_role("button", name="Users")).to_be_enabled()
    expect(nav.get_by_role("button", name="Policies")).to_be_enabled()
    expect(page.get_by_text("Total URLs: 5")).to_be_visible()
    expect(button("Save changes")).to_be_disabled()
    shot("urls")
    button("Docs").click()
    expect(dialog).to_contain_text("How authentication URLs work")
    page.keyboard.press("Escape")
    visit("Sign In / Providers")
    signup = page.get_by_role("switch", name="Allow new users to sign up")
    signup.click()
    expect(signup).not_to_be_checked()
    visit("URL Configuration")
    site.fill("https://*.example.test")
    expect(button("Save changes")).to_be_disabled()
    expect(page.locator("#site-url").get_by_role("alert")).to_contain_text("wildcards")
    new_site = "https://shop.example.test"
    site.fill(new_site)
    button("Save changes").click()
    button("Cancel").click()
    assert not posts

    button("Add URL").click()
    extra = ["https://*.example.test/**", "com.example.app://callback"]
    for bad in (URLS[0], "https://**", "https:///reset", "http://localhost:70000",
                extra[0] + "\n" + extra[0], "https://user@test.example"):
        add.fill(bad)
        expect(dialog.get_by_role("alert")).to_be_visible()
        expect(button("Save and restart")).to_be_disabled()
    add.fill("\n".join(extra))
    shot("add")
    confirm()
    assert posts == [{"redirectUrls": URLS + extra}]
    assert stored()["siteUrl"] == SITE and stored()["signups"]
    expect(site).to_have_value(new_site)
    edited = "https://other.example.test/return"
    button("Edit " + extra[0]).click()
    dialog.get_by_label("Redirect URL", exact=True).fill(edited)
    confirm()
    assert stored()["redirectUrls"] == URLS + [edited, extra[1]]
    for item in (edited, extra[1]):
        page.get_by_role("checkbox", name="Select " + item, exact=True).check()
    button("Remove selected").click()
    confirm("Remove and restart")
    assert stored()["redirectUrls"] == URLS
    button("Save changes").click()
    confirm()
    assert posts[-1] == {"siteUrl": new_site} and stored()["siteUrl"] == new_site
    visit("Sign In / Providers")
    expect(signup).not_to_be_checked()
    button("Save changes").click()
    confirm()
    expect(button("Save changes")).to_be_disabled()
    assert posts[-1] == {"signups": False} and not stored()["signups"]
    visit("URL Configuration")
    page.reload()
    expect(site).to_have_value(new_site)
    expect(page.get_by_text("Total URLs: 5")).to_be_visible()
    button("Remove " + URLS[-1]).click()
    confirm("Remove and restart")
    page.get_by_role("checkbox", name="Select " + URLS[0], exact=True).check()
    button("Select all").click()
    button("Remove selected").click()
    confirm("Remove and restart")
    assert stored()["redirectUrls"] == []
    expect(page.get_by_text("Total URLs: 0")).to_be_visible()

    # A failed service start must preserve both the old files and the open draft.
    db.started.clear()
    db.broken = True
    button("Add URL").click()
    add.fill("\n".join(URLS))
    button("Save and restart").click()
    expect(dialog.get_by_role("alert")).to_be_visible()
    expect(add).to_have_value("\n".join(URLS))
    assert stored()["redirectUrls"] == []
    db.broken = False
    confirm()
    assert stored()["redirectUrls"] == URLS
    page.reload()
    expect(site).to_have_value(new_site)
    # An invalid field in another tab must neither block nor contaminate a save.
    visit("Performance")
    duration = page.get_by_role("textbox", name="Longest request", exact=True)
    request_card = page.locator("#requests")
    duration.fill("121")
    expect(request_card.get_by_role("button", name="Save changes")).to_be_disabled()
    visit("Multi-Factor")
    mfa_save = page.locator("#totp").get_by_role("button", name="Save changes")
    page.get_by_role("combobox", name="TOTP (App Authenticator)").select_option("verify")
    mfa_save.click()
    confirm()
    expect(mfa_save).to_be_disabled()
    assert posts[-1] == {"totp": "verify"} and stored()["totp"] == "verify"
    visit("Performance")
    expect(duration).to_have_value("121")
    button("Discard").click()
    expect(duration).to_have_value("10")
    duration.fill("15")
    request_card.get_by_role("button", name="Save changes").click()
    confirm()
    expect(request_card.get_by_role("button", name="Save changes")).to_be_disabled()
    assert posts[-1] == {"requestSeconds": 15} and stored()["requestSeconds"] == 15
    page.reload()
    expect(duration).to_have_value("15")


    # Provider settings use a drawer and a separate restart confirmation.
    page.set_viewport_size({"width": 1707, "height": 902})
    visit("Sign In / Providers")
    page.locator(".auth-provider").filter(has_text="Email").first.click()
    expect(dialog.get_by_role("switch", name="Enable email provider")).to_be_checked()
    shot("email-panel")
    otp = dialog.get_by_role("textbox", name="Email OTP length")
    otp.fill("11")
    expect(button("Save changes")).to_be_disabled()
    otp.fill("7.5")
    expect(button("Save changes")).to_be_disabled()
    otp.fill("8")
    button("Save changes").click()
    button("Save and restart").click()
    expect(page.locator(".auth-sheet")).to_be_hidden()
    assert posts[-1] == {"otpLength": 8} and stored()["otpLength"] == 8
    button("Third-Party Auth").click()
    page.locator(".auth-provider").filter(has_text="GitHub").click()
    expect(dialog).to_contain_text("Callback URL")
    dialog.get_by_role("switch").click()
    expect(button("Save changes")).to_be_disabled()
    dialog.get_by_label("Client ID").fill("fixture-client")
    dialog.get_by_label("Client Secret").fill("fixture-secret")
    expect(button("Save changes")).to_be_enabled()
    shot("github-panel")
    button("Cancel").click()
    expect(dialog).to_be_hidden()
    assert not stored()["providers"]["github"]["enabled"]

    visit("Emails")
    button("Set up SMTP").click()
    page.get_by_role("switch", name="Enable custom SMTP").click()
    expect(page.get_by_label("Sender email address")).to_be_visible()
    shot("smtp")
    button("Discard").click()
    button("Templates").click()
    page.locator(".mail-option").filter(has_text="Reset password").locator("button").first.click()
    subject = page.get_by_role("textbox", name="Subject", exact=True)
    subject.fill("Reset your account password")
    source = page.get_by_label("Body", exact=True)
    expect(source).to_be_editable()
    source.fill("<h2>Account recovery</h2><p>Code</p>")
    expect(button("Save changes")).to_be_disabled()
    button("{{ .Token }}").click()
    expect(button("Save changes")).to_be_enabled()
    html = "<h2>Account recovery</h2><p>Your code is {{ .Token }}</p>"
    source.fill(html)
    button("Preview").click()
    expect(page.locator(".mail-preview")).to_contain_text("Your code is 123456")
    shot("preview")
    button("Save changes").click()
    confirm()
    assert posts[-1] == {"subjectRecovery": "Reset your account password",
                         "template": {"key": "subjectRecovery", "body": html}}
    assert signin.body_file(db.path, "subjectRecovery").read_text(encoding="utf8") == html
    page.reload()
    page.locator(".mail-option").filter(has_text="Reset password").locator("button").first.click()
    expect(source).to_have_value(html)
    expect(subject).to_have_value("Reset your account password")
    button("Cancel").click()
    expect(page.locator("#security-emails")).to_be_visible()
    page.get_by_role("switch", name="Password changed").click()
    button("Save changes").click()
    confirm()
    assert posts[-1] == {"notifyPassword": True} and stored()["notifyPassword"]

    visit("Sessions")
    session = page.get_by_role("textbox", name="Time-box user sessions")
    session.fill("2")
    page.get_by_role("textbox", name="Access token expiry time").fill("1800")
    page.locator("#tokens").get_by_role("button", name="Save changes").click()
    confirm()
    assert posts[-1] == {"accessTokenSeconds": 1800} and stored()["sessionSeconds"] == 0
    expect(session).to_have_value("2")
    button("Discard").click()

    visit("Passkeys")
    page.get_by_role("switch", name="Enable Passkey authentication").click()
    page.get_by_label("Application name", exact=True).fill("Test App")
    page.get_by_label("Relying party ID", exact=True).fill("example.test")
    page.get_by_label("Allowed origins", exact=True).fill(SITE)
    button("Save changes").click()
    confirm()
    assert stored()["passkeys"] and stored()["passkeyOrigins"] == [SITE]

    visit("OAuth Server")
    enable = page.get_by_role("switch", name="Enable the Velte OAuth Server")
    enable.click()
    dynamic = page.get_by_role("switch", name="Allow dynamic registration")
    dynamic.click()
    button("Save changes").click()
    confirm()
    assert stored()["oauthServer"] and stored()["oauthDynamic"]
    enable.click()
    expect(page.get_by_text("Turning off OAuth Server", exact=False)).to_be_visible()
    button("Save changes").click()
    confirm()
    assert posts[-1] == {"oauthServer": False, "oauthDynamic": False}
    assert not stored()["oauthServer"] and not stored()["oauthDynamic"]

    visit("Rate Limits")
    page.get_by_label("Rate limit for Web3 sign-ups and sign-ins").fill("24")
    expect(page.get_by_text("288 requests per hour", exact=True)).to_be_visible()
    page.locator("#limits").get_by_role("button", name="Save changes").click()
    confirm()
    assert posts[-1] == {"web3Per5": 24} and stored()["web3Per5"] == 24

    visit("Attack Protection")
    button("Configure in email provider").click()
    expect(dialog.get_by_role("switch", name="Prevent use of leaked passwords")).to_be_visible()
    button("Cancel").click()
    page.get_by_role("switch", name="Enable CAPTCHA protection").click()
    page.get_by_label("Provider", exact=True).select_option("turnstile")
    page.get_by_label("Secret key", exact=True).fill("captcha-example")
    button("Save changes").click()
    confirm()
    assert stored()["captcha"] and stored()["hasCaptchaSecret"]
    expect(page.get_by_label("Secret key", exact=True)).to_have_value("")

    visit("Auth Hooks")
    button("Add a new hook").click()
    shot("choose-hook")
    dialog.get_by_text("Before user created", exact=True).click()
    expect(page.get_by_placeholder("my_hook")).to_be_visible()
    page.get_by_placeholder("my_hook").fill("before_signup")
    expect(button("Save changes")).to_be_enabled()
    shot("hook-editor")
    button("Discard").click()
    visit("OAuth Apps")
    search = page.get_by_role("searchbox", name="Search OAuth apps")
    expect(page.locator(".oauth-open")).to_have_count(2)
    search.fill("mobile")
    expect(page.locator(".oauth-open")).to_have_text("Mobile")
    search.fill("")
    page.get_by_label("Client Type", exact=True).select_option("confidential")
    expect(page.locator(".oauth-open")).to_have_text("Website")
    page.get_by_label("Client Type", exact=True).select_option("")
    page.get_by_label("Registration Type", exact=True).select_option("dynamic")
    button("Mobile").click()
    expect(page.locator(".oauth-grid")).to_contain_text("com.example.app://callback")
    page.get_by_label("Registration Type", exact=True).select_option("")
    button("Name").click()
    expect(page.locator(".oauth-open")).to_have_text(["Website", "Mobile"])

    for width, theme in [(1707, "dark"), (1440, "light"), (390, "dark")]:
        page.set_viewport_size({"width": width, "height": 875})
        page.emulate_media(color_scheme=theme)
        for name in PAGES:
            visit(name)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, name)
            if width in (1707, 390):
                shot(name.lower().replace(" / ", "-").replace(" ", "-") + str(width))
            if name in ("URL Configuration", "Sign In / Providers"):
                shot(("urls" if name.startswith("URL") else "providers") + str(width))
    visit("Sign In / Providers")
    page.locator(".auth-provider").filter(has_text="Email").first.click()
    expect(dialog.get_by_label("Email OTP length")).to_have_value("8")
    assert dialog.evaluate("node => node.scrollWidth <= node.clientWidth")
    button("Cancel").click()
    assert not errors, errors


def check_read_only(page, db, home, role):
    email = role + "@example.test"
    db.store.add_user(email, db.password, "Test", role)
    with db.store.db.begin() as con:
        member = con.scalar(select(users.c.id).where(users.c.email == email))
        con.execute(grants.insert().values(project=db.project["id"], member=member))
    page.goto(home)
    page.get_by_label("Email address").fill(email)
    page.get_by_label("Password", exact=True).fill(db.password)
    page.get_by_role("button", name="Sign in", exact=True).click()
    expect(page.get_by_role("navigation", name="Workspace")).to_be_visible()
    page.goto(home + "/project?ref=" + db.ref + "&view=auth&page=urls")
    expect(page.get_by_role("textbox", name="Site URL", exact=True)).to_be_disabled()
    expect(page.get_by_role("button", name="Add URL")).to_be_disabled()
    expect(page.get_by_role("checkbox").first).to_be_disabled()
    expect(page.locator(".auth-url-actions")).to_have_count(0)
    nav = page.get_by_role("navigation", name="Authentication", exact=True)
    nav.get_by_role("link", name="Emails", exact=True).click()
    page.locator(".mail-option").filter(has_text="Reset password").locator("button").first.click()
    source = page.get_by_label("Body", exact=True)
    expect(source).not_to_be_editable()
    assert "Account recovery" not in source.input_value()
    page.get_by_role("button", name="SMTP Settings", exact=True).click()
    expect(page.get_by_role("switch", name="Enable custom SMTP")).to_be_disabled()


def run():
    db = Base()
    db.setUp()
    try:
        db.change(siteUrl=SITE, redirectUrls=URLS)
        with (
            patch("velte.web.report", return_value=dict(live="ready", available=True, services=[],
                                                       healthy=11, total=11, reason=None)),
            patch("velte.web.host_status", return_value=(dict(docker=True, worker=True, template=True), None)),
            patch("velte.web.authdata.apps", return_value={"on": True, "most": 100, "apps": [
                dict(id="example-id-1", name="Mobile", kind="public", registered="dynamic",
                     created="2026-12-01T00:00:00Z", redirects=["com.example.app://callback"]),
                dict(id="example-id-2", name="Website", kind="confidential", registered="manual",
                     created="2026-12-02T00:00:00Z", redirects=[SITE + "/callback"]),
            ]}),
            patch("velte.web.authdata.audit", return_value={"entries": [], "total": 0, "most": 100}),
            make_server("127.0.0.1", 0, app_for(
                db.store, public_address=Public("https://console.example.test", "console.example.test", 1)
            ), request_handler=Quiet, threaded=True) as server,
            sync_playwright() as playwright,
        ):
            browser = playwright.chromium.launch()
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                page = browser.new_page(viewport={"width": 2048, "height": 1136}, color_scheme="dark")
                home = "http://127.0.0.1:" + str(server.server_port)
                check(page, db, home)
                page.close()
                for role in ("developer", "viewer"):
                    page = browser.new_page()
                    check_read_only(page, db, home, role)
                    page.close()
                print("Authentication navigation, edits, validation, rollback, retry and roles passed.")
            finally:
                browser.close()
                server.shutdown()
                thread.join()
    finally:
        db.doCleanups()


if __name__ == "__main__":
    run()
