"""Drive the real console in Chromium, the way a person would.

Needs Playwright with Chromium, and the built interface in ui/out
(`npm run build` in the ui folder). Docker is not needed: the worker is
replaced by a stand-in that reports the same steps a real build reports.

Set VELTE_SHOTS to a folder to also save a screenshot of every screen.
"""

import base64
from datetime import datetime, timedelta, timezone
import json
import html
import os
from pathlib import Path
import re
import secrets
import tempfile
from threading import Event, Thread
from urllib.parse import parse_qs

from playwright.sync_api import expect, sync_playwright
from sqlalchemy import select
from werkzeug.serving import WSGIRequestHandler, make_server

from velte.runtime import GATEWAY_REVISION, ProvisionError, directory, work_once
from velte.store import Store, projects
from velte import pooling, web, health
from velte.web import SITE, app_for

if not (SITE / "index.html").is_file():
    raise SystemExit("Build the interface first: run `npm run build` in ui/.")

STEPS = [
    "Checking the local Docker engine",
    "Configuring the isolated Supabase project",
    "Starting project containers",
    "Applying database and storage policies",
    "Verifying authentication, SQL, storage, realtime and functions",
]
shots = os.environ.get("VELTE_SHOTS")


def shot(page, name):
    if shots:
        Path(shots).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(shots) / (name + ".png")), full_page=True)


def no_sideways_scroll(page, where):
    assert page.evaluate(
        "document.documentElement.scrollWidth <= innerWidth"
    ), "The page scrolls sideways on a phone: " + where


def check_project_controls(context, url, problems):
    """Default ports, key readiness and audit pagination, with local responses."""
    tab = context.new_page()
    tab.on("pageerror", lambda e: problems.append(str(e)))
    main = tab.get_by_role("main")

    def project(route):
        response = route.fetch()
        data = response.json()
        data["connection"]["url"] = endpoint
        route.fulfill(json=data)

    def protection(route):
        data = route.fetch().json()
        data["protection"]["keys"]["ready"] = True
        data["protection"]["switchedOn"] = True
        route.fulfill(json=data)

    tab.route("**/api/projects/*", project)
    for endpoint, port in (("https://project.example.test", 443), ("http://project.example.test", 80)):
        tab.goto(url)
        expect(main.get_by_role("button", name=f"API port {port}", exact=True)).to_be_visible()
    tab.route("**/api/projects/*/backups", protection)
    tab.goto(url + "&view=backups")
    expect(main.get_by_role("button", name="Back up now")).to_be_enabled()
    expect(main.get_by_role("button", name="Set up recovery key")).to_have_count(0)

    def audit(route):
        older = "before=" in route.request.url
        entry = dict(id=str(older), at="2026-10-10T12:00:00Z", actor="demo@example.test",
                     action="logout" if older else "login", address="127.0.0.1")
        route.fulfill(json={"entries": [entry], "total": 2})

    tab.route("**/api/projects/*/authentication", lambda route: route.fulfill(
        json=web.signin.answer({}, {})
    ))
    tab.route("**/api/projects/*/authentication/audit?*", audit)
    tab.goto(url + "&view=auth&page=audit")
    entries = main.locator("#audit-entries")
    expect(entries).to_contain_text("Showing 1 of 2")
    entries.get_by_role("button", name="Show older").click()
    expect(entries).to_contain_text("Showing 2 of 2")
    entries.get_by_role("button", name="Refresh").click()
    expect(entries).to_contain_text("Showing 1 of 2")
    tab.close()


def check_clone_progress(context, url, cloud, problems):
    """Follow a job from a second tab, without starting a real transfer."""
    tab = context.new_page()
    tab.on("pageerror", lambda e: problems.append(str(e)))
    tab.emulate_media(color_scheme="light")
    plan = dict(source=cloud, version=17, schemas=["public", "finance"],
                tables=12, sequences=2, users=3, buckets=2, files=45)
    job = dict(kind="database", state="checking", source=cloud, plan=None,
               progress=dict(phase="connect"), error=None, needs=None,
               startedAt=datetime.now().timestamp()-30, lines=["Destination checked"])
    decisions = []
    offline = False

    def answer(route):
        if offline:
            return route.fulfill(status=503, json={"error": "Temporary interruption"})
        if route.request.method == "POST":
            assert route.request.url.endswith("/import/decision")
            decisions.append(route.request.post_data_json)
            job.update(state="copying", progress=dict(phase="schema"))
            job["lines"].append("Reading application definitions from the same snapshot as the data...")
        route.fulfill(json=dict(job=job, certificate=True, fileCopier=True))

    tab.route("**/api/projects/*/import**", answer)
    tab.goto(url)
    main = tab.get_by_role("main")
    steps = main.get_by_role("list", name="Database copy steps")
    summary = main.get_by_role("region", name="Database copy progress")
    log = main.get_by_role("list", name="Transfer log")

    def at(index, status="active"):
        current = steps.locator('[aria-current="step"]')
        expect(current).to_have_attribute("data-step", str(index), timeout=8000)
        expect(current).to_have_attribute("data-status", status, timeout=8000)
        expect(steps.locator('[data-status="done"]')).to_have_count(index-1)
        expect(main.locator("svg.activity")).to_have_count(int(status == "active"))
        expect(summary.get_by_role("progressbar")).to_have_attribute("aria-valuenow", str(index-1))

    at(1)
    expect(main.get_by_label("Connection string", exact=True)).to_have_count(0)
    expect(steps.locator("[data-step]")).to_have_count(8)
    job.update(progress=dict(phase="inspect"))
    at(2)
    job.update(state="review", progress=dict(phase="review"), plan=plan)
    at(3, "waiting")
    assert not decisions
    tab.set_viewport_size({"width": 390, "height": 844})
    no_sideways_scroll(tab, "import approval")
    shot(tab, "07-clone-review-phone")
    main.get_by_role("button", name="Copy the database", exact=True).click()
    at(4)
    assert decisions == [{"copy": True}]
    # The entire checklist should fit after the longer approval form closes.
    assert summary.bounding_box()["y"] >= 48
    expect(steps.locator('[data-step="8"]')).to_be_in_viewport(ratio=1)
    # One step is open at a time: the others are a single line each.
    assert steps.locator('[data-step="1"]').bounding_box()["height"] < 40
    assert steps.locator('[aria-current="step"]').bounding_box()["height"] > 50
    job.update(progress=dict(phase="rows", completed=4, total=12))
    job["lines"].append("Copied 'public.contacts' (100 rows)")
    at(5)
    expect(steps).to_contain_text("4 of 12 application tables copied")
    no_sideways_scroll(tab, "live database copy")
    shot(tab, "07-clone-phone")
    tab.set_viewport_size({"width": 1440, "height": 960})
    tab.reload()
    at(5)
    # The log is open, in the order things happened, without the importer's quoting.
    expect(log).to_contain_text("Reading application definitions")
    copied = log.get_by_role("listitem").last
    expect(copied).to_contain_text("Copied public.contacts")
    expect(copied).to_contain_text("100 rows")
    expect(log).not_to_contain_text("'")
    # A step that counts its work moves the bar by its own share.
    moved = summary.get_by_role("progressbar").locator("span").evaluate("(el) => getComputedStyle(el).translate")
    assert moved.startswith("-45.8"), moved
    main.get_by_text("Transfer log", exact=True).click()
    expect(log).to_be_hidden()
    main.get_by_text("Transfer log", exact=True).click()
    expect(log).to_be_visible()
    tab.evaluate("window.scrollTo(0,0)")
    shot(tab, "07-clone-desktop")
    offline = True
    at(5, "waiting")
    offline = False
    job.update(progress=dict(phase="rules"))
    at(6)
    job.update(progress=dict(phase="verify", completed=8, total=15))
    at(7)
    expect(steps).to_contain_text("8 of 15 tables verified")
    job.update(state="failed", error="Verification failed.")
    at(7, "failed")
    expect(steps).to_contain_text("Verification failed.")
    expect(main.get_by_label("Connection string", exact=True)).to_be_visible()
    job.update(state="copying", error=None, progress=dict(phase="commit"))
    tab.reload()
    at(8)
    job.update(state="done", finishedAt=datetime.now().timestamp())
    main.get_by_text("Database copy complete", exact=True).click()
    expect(steps.locator('[data-status="done"]')).to_have_count(8)
    expect(main.locator("svg.activity")).to_have_count(0)
    # The running pre-upgrade importer has only broad states and log lines.
    del job["progress"], job["startedAt"], job["finishedAt"]
    job["lines"].pop()
    job.update(state="copying")
    tab.reload()
    at(3)
    expect(steps.locator("[data-step]")).to_have_count(4)
    job["lines"].append("Copied 'public.contacts' (100 rows)")
    at(4)
    assert decisions == [{"copy": True}]
    tab.close()


def check_storage_progress(context, url, cloud, problems):
    tab = context.new_page()
    tab.on("pageerror", lambda e: problems.append(str(e)))
    job = dict(kind="files", state="copying", source=cloud, plan=None,
               progress=dict(phase="buckets"), lines=[], needs=None, error=None)
    tab.route("**/api/projects/*/import", lambda route: route.fulfill(json={"job": job, "buckets": 2}))
    tab.goto(url)
    steps = tab.get_by_role("list", name="Storage copy steps")
    expect(steps.locator('[data-step="1"] svg.activity')).to_have_count(1)
    job.update(progress=dict(phase="files", completed=1, total=2))
    expect(steps).to_contain_text("1 of 2 buckets checked")
    expect(steps.locator('[data-step="2"] svg.activity')).to_have_count(1)
    tab.set_viewport_size({"width":390,"height":844})
    no_sideways_scroll(tab, "storage checklist")
    shot(tab, "07-storage-progress")
    job.update(progress=dict(phase="record"))
    expect(steps.locator('[data-step="3"] svg.activity')).to_have_count(1)
    expect(steps.locator('[data-status="done"]')).to_have_count(2)
    tab.close()


with tempfile.TemporaryDirectory() as folder:
    store = Store(Path(folder))
    password = secrets.token_hex(16)
    store.add_user("owner@example.test", password, "Velte", "owner")
    store.add_user("viewer@example.test", password, "Velte", "viewer")

    class Quiet(WSGIRequestHandler):
        def log(self, *args):
            pass

    engine = {}
    docker_available = True
    docker_delayed = False
    worker_active = True

    def snapshot(**kwargs):
        if docker_delayed and kwargs.get("background"):
            raise health.PendingDocker((0, 1800000000, engine))
        if not docker_available:
            raise ProvisionError("Docker is unavailable. Start Docker Desktop with the Linux engine.")
        return engine

    def fixture_readings(root, ref, minutes):
        from velte.metrics import aggregate
        end = 1800000000
        samples = [(end - i*60, "rest", 200) for i in range(60) for _ in range(1 + i%4)]
        samples.extend([(end - 120, "storage", 201), (end - 600, "auth", 401)])
        if quiet_period:
            samples = []
        return dict(end=end, limited=False, traffic=aggregate(samples, minutes, end),
                    resources=dict(cpu=2.3, ram=13.4, bytes=100000000, connections=8, capacity=80,
                                   pool=dict(connected=3, active=1, lastQuery=end-15)))

    quiet_period = False
    pool_record = "02:03:45.029 request_id=fixture-request-42 region=local [info] "
    log_events = [
        ("supavisor", "info", pool_record + "Sent 204 in 729µs"),
        ("supavisor", "info", pool_record + "HEAD /api/health"),
        ("storage", "error", '{"msg":"Object unavailable","req":{"method":"GET","url":"/object/archive"},"status":500,"duration_ms":12,"user":{"id":"user-27","email":"example@example.test"},"trace_id":"demo-trace"}'),
        ("kong", "info", "[notice] 1#0: start worker process 1407"),
        ("db", "warning", "Statement timeout " + "x" * 3982),
        ("db", "info", json.dumps({
            "event_message": "statement: CREATE TABLE IF NOT EXISTS releases (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), title text NOT NULL, published boolean NOT NULL DEFAULT false, created_at timestamptz NOT NULL DEFAULT now())",
            "metadata": [{"parsed": [{"error_severity": "LOG", "sql_state_code": "00000",
                "database_name": "postgres", "user_name": "report_writer", "session_id": "abcd.987",
                "process_id": 138, "command_tag": "CREATE TABLE", "transaction_id": 547}]}],
        })),
        ("db", "info", "2026-12-15 08:01:04 UTC [201] web@postgres LOG:  statement: SELECT now()"),
        ("kong", "info", '{"message":"GET /storage/v1/object/archive","status":401,"trace_id":"demo-trace"}'),
        ("kong", "info", '127.0.0.1 - - [time] "GET /auth/v1/user HTTP/1.1" 200 20'),
    ]
    logged_at = datetime.now(timezone.utc) - timedelta(seconds=5)
    live_lines = []
    log_read = Event()

    def publish_log(message):
        live_lines.insert(0, dict(service="db", level="info", text=message,
                                  at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")))

    def fixture_logs(self, service="", minutes=60, problems=False, search="", limit=300, checks=False):
        log_read.set()
        labels = {"supavisor": "Connection pooler", "storage": "Storage",
                  "kong": "API gateway", "db": "Database"}
        def stamp(i):
            dt = logged_at - timedelta(seconds=30 * (5 if i == 6 else i))
            return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"02810000{9-i}Z"
        rows = [
            dict(service=name, level=level, text=text, at=stamp(i))
            for i, (name, level, text) in enumerate(log_events)
            if (not service or service == name) and (not problems or level != "info")
            and search.lower() in text.lower()
        ]
        # Velte leaves the pooler's health checks out unless they are asked for.
        hidden = 0 if checks else sum(1 for row in rows if row["text"].startswith(pool_record))
        rows = [row for row in rows if checks or not row["text"].startswith(pool_record)]
        rows = [line for line in live_lines
                if (not service or service == line["service"]) and not problems
                and search.lower() in line["text"].lower()] + rows
        return dict(services=[dict(name=k, label=v) for k, v in labels.items()],
                    lines=rows[:limit], cut=False, searched=0, unread=[], checksHidden=hidden)

    web.host_resources = lambda: dict(cpus=2, load=1.25, availableMiB=1850, totalMiB=7936)
    web.readings = fixture_readings
    web.Agent.recent_logs = fixture_logs
    health.docker_snapshot = snapshot
    health.worker_online = lambda root: worker_active

    server = make_server(
        "127.0.0.1", 0, app_for(store), threaded=True, request_handler=Quiet
    )
    serving = Thread(target=server.serve_forever, daemon=True)
    serving.start()
    home = "http://127.0.0.1:" + str(server.server_port)
    hold, reached = Event(), Event()
    policies, checks = Event(), Event()

    # A stand-in for a project's Studio. Like the real one, it refuses anyone
    # who does not present the project's own generated sign-in.
    studio_password = secrets.token_hex(12)

    def studio_app(environ, start_response):
        given = environ.get("HTTP_AUTHORIZATION", "")
        wanted = "Basic " + base64.b64encode(
            ("studio-fixture:" + studio_password).encode()
        ).decode()
        if not secrets.compare_digest(given, wanted):
            start_response(
                "401 Unauthorized",
                [("WWW-Authenticate", 'Basic realm="studio"'), ("Content-Length", "0")],
            )
            return [b""]
        if environ.get("PATH_INFO") == "/velte-open":
            # The gateway's sign-in route: pass the browser on to the page it
            # asked for, at an address that carries no sign-in.
            to = parse_qs(environ.get("QUERY_STRING", "")).get("to", ["/"])[0]
            start_response(
                "302 Found",
                [
                    ("Location", "http://" + environ["HTTP_HOST"] + to),
                    ("Content-Length", "0"),
                ],
            )
            return [b""]
        body = (
            "<!doctype html><title>Studio</title><h1>Fixture Studio</h1><p>"
            + html.escape(environ.get("PATH_INFO", ""))
            + "</p><p id=requests>Checking requests</p>"
            # Like the real Studio, the page asks its own server for data. A
            # browser refuses that when the page's address holds a sign-in.
            + "<script>(async () => { let said = 'Requests work'; "
            + "try { await fetch('/ping'); } catch { said = 'Requests refused'; } "
            + "document.getElementById('requests').textContent = said; })()</script>"
        ).encode()
        start_response(
            "200 OK",
            [("Content-Type", "text/html"), ("Content-Length", str(len(body)))],
        )
        return [body]

    pooler = {"default_pool_size": 20, "default_max_clients": 200}

    def fixture_pooler(path, project, args, *, data=None, **kwargs):
        """Answers the way a project's connection pooler does."""
        asked = data.decode()
        if 'request = "PUT"' in asked:
            line = next(l for l in asked.splitlines() if l.startswith("data = "))
            pooler.update(json.loads(json.loads(line[7:]))["tenant"])
        return json.dumps({"data": pooler}).encode()

    pooling.compose = fixture_pooler

    studio = make_server("127.0.0.1", 0, studio_app, threaded=True, request_handler=Quiet)
    Thread(target=studio.serve_forever, daemon=True).start()
    gateway = "http://127.0.0.1:" + str(studio.server_port)
    web.url = lambda project: gateway  # the project's address, for this run
    web.public_url = lambda project: gateway  # and the one people are shown

    def build(store, project):
        """Hold successive stages so the UI must move its active indicator."""
        for index, message in enumerate(STEPS):
            store.transition(project["id"], "provisioning", message)
            if index == 2:
                reached.set()
                hold.wait(50)
            if index == 3:
                policies.wait(20)
            if index == 4:
                checks.wait(20)
        target = directory(store.root, project)
        target.mkdir(parents=True, exist_ok=True)
        (target / ".env").write_text(
            "ANON_KEY=" + "fixture".ljust(60, "k") + "\n"
            "SUPABASE_PUBLISHABLE_KEY=fixture-public-for-tests-only\n"
            "SUPABASE_SECRET_KEY=fixture-private-for-tests-only\n"
            "DASHBOARD_USERNAME=studio-fixture\n"
            "DASHBOARD_PASSWORD=" + studio_password + "\n"
            "SERVICE_ROLE_KEY=test\nJWT_SECRET=test\nPOSTGRES_PASSWORD=test\n"
            "REGION=local\nS3_PROTOCOL_ACCESS_KEY_ID=fixture-s3-id\n"
            "S3_PROTOCOL_ACCESS_KEY_SECRET=fixture-s3-secret-for-tests-only\n"
        )
        engine[project["ref"]] = dict.fromkeys(
            "db auth rest realtime storage functions kong supavisor studio meta imgproxy".split(),
            "healthy",
        )
        (target / "compose.yml").write_text("services:\n" + "".join(
            f"  {name}: {{}}\n" for name in engine[project["ref"]]
        ))
        # Its gateway has the sign-in route, as every started project does.
        (target / "volumes/api").mkdir(parents=True, exist_ok=True)
        (target / "volumes/api/kong.yml").write_text("  - name: velte-open\n")
        (target / ".velte-gateway").write_text(GATEWAY_REVISION)

    def broken(store, project):
        store.transition(project["id"], "provisioning", STEPS[0])
        raise ProvisionError(
            "Docker engine unavailable. Start Docker Desktop or grant this "
            "worker engine access, then retry."
        )

    def work(runner=build, pauser=lambda s, p: None):
        while work_once(store, runner, pauser):
            pass

    problems = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            context = browser.new_context(
                viewport={"width": 1240, "height": 820},
                permissions=["clipboard-read", "clipboard-write"],
                color_scheme="dark",
            )
            page = context.new_page()
            # Anything the security policy blocks shows up as a console error.
            page.on(
                "console",
                lambda m: problems.append(m.text) if m.type == "error" else None,
            )
            page.on("pageerror", lambda e: problems.append(str(e)))
            main = page.get_by_role("main")
            nav = page.get_by_role("navigation")
            def toast(text):
                return page.get_by_role("status").filter(has_text=text).first

            try:
                # Signing in: a wrong password explains itself, the right one works.
                page.goto(home)
                shot(page, "01-sign-in")
                page.get_by_label("Email address").fill("owner@example.test")
                page.get_by_label("Password", exact=True).fill("not-the-password")
                page.get_by_role("button", name="Sign in", exact=True).click()
                expect(page.locator("#sign-in-error")).to_contain_text("incorrect")
                problems.clear()  # the 401 above is expected
                page.get_by_label("Password", exact=True).fill(password)
                page.get_by_role("button", name="Sign in", exact=True).click()
                expect(page.get_by_role("heading", name="No projects yet")).to_be_visible()
                shot(page, "02-projects-empty")

                # The same footer menu serves workspace and project pages.
                def sidebar(label):
                    nav.get_by_role("button", name="Sidebar options").click()
                    options = page.get_by_role("group", name="Sidebar behaviour")
                    expect(options.locator("[aria-pressed=true]")).to_have_count(1)
                    options.get_by_role("button", name=label, exact=True).click()
                    page.mouse.move(600, 300)
                    expect(options).to_be_hidden()

                sidebar("Expanded")
                expect(nav).to_have_css("width", "208px")
                sidebar("Collapsed")
                page.reload()
                expect(nav).to_have_css("width", "48px")
                nav.hover()
                expect(nav).to_have_css("width", "48px")
                sidebar("Expand on hover")
                expect(nav).to_have_css("width", "48px")
                left = main.bounding_box()["x"]
                nav.hover()
                expect(nav).to_have_css("width", "208px")
                assert main.bounding_box()["x"] == left
                shot(page, "02b-projects-hover")
                page.mouse.move(600, 300)
                expect(nav).to_have_css("width", "48px")

                # Creating a project opens its page and shows live setup progress.
                page.get_by_role("button", name="New project").first.click()
                shot(page, "03-new-project")
                page.get_by_role("button", name="Create project").click()
                expect(page.get_by_text("Give the project a name.")).to_be_visible()
                page.get_by_label("Project name").fill("Gallery Demo")
                page.get_by_role("button", name="Create project").click()
                expect(page.get_by_role("heading", name="Gallery Demo")).to_be_visible()
                expect(page).to_have_url(re.compile(r"/project\?ref=[0-9a-f]{20}$"))
                expect(nav).to_have_class(re.compile("rail-hover"))
                sidebar("Expanded")
                expect(nav).to_have_css("width", "208px")
                expect(main.get_by_text("Waiting for the worker…")).to_be_visible()
                stages = main.get_by_role("list", name="Project setup steps")
                expect(stages.locator('[data-status="pending"]')).to_have_count(6)
                expect(main.locator("svg.activity")).to_have_count(0)
                shot(page, "04-project-queued")
                worker_active = False
                expect(main.get_by_text("Project worker offline")).to_be_visible(timeout=7500)
                expect(main.get_by_text("python manage.py worker")).to_be_visible()
                worker_active = True
                docker_available = False
                expect(main.get_by_text("Waiting for Docker")).to_be_visible(timeout=7500)
                shot(page, "04b-docker-offline")
                docker_available = True
                building = Thread(target=work, daemon=True)
                building.start()
                assert reached.wait(20)
                expect(main.get_by_text("Setting up your project…")).to_be_visible()
                expect(main.get_by_text("Step 4 of 6")).to_be_visible()
                expect(page.get_by_role("progressbar")).to_have_attribute(
                    "aria-valuenow", "3"
                )
                expect(main.get_by_text("Elapsed")).to_be_visible()
                expect(main.get_by_text("Not needed this time")).to_be_visible()
                def expect_step(step):
                    expect(stages.locator('[aria-current="step"]')).to_have_attribute("data-step", str(step), timeout=7500)
                    expect(stages.locator('[data-status="active"] svg.activity')).to_have_count(1)
                    expect(main.locator("svg.activity")).to_have_count(1)
                    expect(stages.locator('[data-status="pending"]')).to_have_count(6-step)
                    expect(page.get_by_role("progressbar")).to_have_attribute("aria-valuenow", str(step-1))
                expect_step(4)
                expect(stages.locator('[data-step="2"]')).to_have_attribute("data-status","skipped")
                expect(main.get_by_role("heading",name="Setup steps")).to_have_count(1)
                shot(page, "05-project-setting-up")
                page.set_viewport_size({"width": 390, "height": 730})
                page.emulate_media(color_scheme="light")
                no_sideways_scroll(page, "live setup")
                assert stages.locator('[data-step="6"]').bounding_box()["y"] < 730
                shot(page, "05b-setup-mobile")
                pin = main.get_by_role("button", name="Pin setup progress")
                expect(pin).to_have_attribute("aria-pressed","true")
                summary = main.get_by_role("region", name="Setup summary")
                page.evaluate("window.scrollTo(0,430)")
                assert abs(summary.bounding_box()["y"]-48) <= 1
                pin.click()
                expect(pin).to_have_attribute("aria-pressed","false")
                assert summary.bounding_box()["y"] < 0
                page.evaluate("window.scrollTo(0,0)")
                pin.click()
                page.set_viewport_size({"width": 1680, "height": 970})
                shot(page, "05c-setup-wide")
                worker_active = False
                expect(stages.locator('[data-step="4"]')).to_have_attribute("data-status","waiting", timeout=7500)
                expect(main.locator("svg.activity")).to_have_count(0)
                worker_active = True
                expect(stages.locator('[data-step="4"]')).to_have_attribute("data-status","active", timeout=7500)
                hold.set()
                expect_step(5)
                policies.set()
                expect_step(6)
                shot(page, "05d-setup-checks")
                # A new project created from Import data opens the same live
                # setup view and returns to the wizard when the checks finish.
                importing = context.new_page()
                importing.goto(page.url + "&view=import")
                expect(importing.locator('[data-step="6"][data-status="active"] svg.activity')).to_be_visible()
                expect(importing.get_by_label("Connection string", exact=True)).to_have_count(0)
                page.set_viewport_size({"width":1240,"height":820})
                page.emulate_media(color_scheme="dark")
                checks.set()
                building.join(20)
                expect(importing.get_by_label("Connection string", exact=True)).to_be_visible(timeout=10000)
                expect(importing.get_by_text("Setup complete", exact=True)).to_be_visible()
                importing.close()
                page.bring_to_front()
                healthy = main.get_by_text("Healthy", exact=True).first
                expect(healthy).to_be_visible(timeout=10000)
                expect(page).to_have_title(re.compile("Gallery Demo"))
                expect(main.get_by_text("Setup complete", exact=True)).to_be_visible()
                main.get_by_text("Setup complete", exact=True).click()
                expect(stages.locator('[data-status="done"]')).to_have_count(5)
                expect(stages.locator('[data-status="skipped"]')).to_have_count(1)
                expect(stages.locator("svg.activity")).to_have_count(0)
                shot(page,"05e-setup-complete")
                main.get_by_role("button",name="Dismiss setup summary").click()

                # A Ready project shows its address, and copying works.
                expect(main.get_by_text(gateway).first).to_be_visible()
                page.get_by_role("button", name="Copy the project URL").click()
                expect(toast("Copied the project URL")).to_be_visible()
                assert page.evaluate("navigator.clipboard.readText()") == gateway
                expect(
                    main.get_by_text("11 of 11 healthy", exact=True)
                ).to_be_visible()
                strip = main.get_by_role("group", name="Service health", exact=True)
                expect(strip.locator('[data-state="healthy"]')).to_have_count(11)
                expect(main.locator('[data-service-meter] [data-state="healthy"]')).to_have_count(11)
                expect(main.get_by_text("152",exact=True)).to_be_visible()
                coverage = main.get_by_role("link", name=re.compile("^Backups & Recovery"))
                expect(coverage).to_contain_text("Set up a recovery key")
                expect(coverage).to_be_in_viewport()
                shot(page, "06-project-ready")
                check_project_controls(context, page.url, problems)
                page.bring_to_front()
                coverage.click()
                expect(main.get_by_role("button", name="Set up recovery key")).to_be_visible()
                expect(main.get_by_role("button", name="Back up now")).to_have_count(0)
                page.set_viewport_size({"width": 390, "height": 844})
                no_sideways_scroll(page, "first backup setup")
                expect(main.get_by_role("button", name="Set up recovery key")).to_be_in_viewport()
                shot(page, "06-key-setup")
                page.go_back()
                expect(coverage).to_be_in_viewport()
                page.set_viewport_size({"width":2048, "height":1088})
                page.emulate_media(color_scheme="light")
                shot(page, "06-wide")
                main.get_by_label("Request time range").select_option("15")
                expect(main.get_by_text("152",exact=True)).to_have_count(0)
                expect(main.get_by_text("42",exact=True)).to_be_visible()
                main.get_by_label("Request time range").select_option("60")
                main.get_by_label("Network view").click()
                expect(main.get_by_text("Project network")).to_be_visible()
                main.get_by_label("Database view").click()
                page.keyboard.press("Control+k")
                expect(page.get_by_role("dialog")).to_contain_text("Search workspace")
                page.keyboard.press("Escape")
                page.set_viewport_size({"width":1240,"height":820})
                page.emulate_media(color_scheme="dark")
                strip.get_by_role("link", name="Database · Healthy", exact=True).click()
                expect(page).to_have_url(re.compile("#service-db$"))
                page.go_back()
                main.get_by_role("button", name="Refresh status").scroll_into_view_if_needed()
                stack = next(iter(engine.values()))
                stack["auth"] = "unhealthy"
                main.get_by_role("button", name="Refresh status").click()
                expect(strip.locator('[data-state="healthy"]')).to_have_count(10)
                expect(strip.get_by_role("link", name="Auth · Unhealthy", exact=True)).to_be_visible()
                stack["auth"] = "healthy"
                docker_available = False
                main.get_by_role("button", name="Refresh status").click()
                expect(main.get_by_text("Service health is unverified")).to_be_visible()
                expect(page.get_by_role("button", name="Connect", exact=True)).to_have_count(0)
                expect(nav.get_by_role("button", name=re.compile("^Table Editor"))).to_be_disabled()
                expect(main.get_by_text("Database running")).to_have_count(0)
                docker_available = True
                main.get_by_role("button", name="Refresh status").click()
                expect(main.get_by_text("11 of 11 healthy")).to_be_visible()

                # A delayed reading keeps the last service bars and says when they were read.
                docker_delayed = True
                main.get_by_role("button", name="Refresh status").click()
                expect(main.get_by_text("Rechecking Docker.", exact=False)).to_be_visible()
                expect(strip.locator('[data-state="healthy"]')).to_have_count(11)
                expect(main.get_by_text("Service health is unverified")).to_have_count(0)
                docker_delayed = False
                main.get_by_role("button", name="Refresh status").click()
                expect(main.get_by_text("Rechecking Docker.", exact=False)).to_have_count(0)

                # Connect holds everything an application needs.
                page.get_by_role("button", name="Connect", exact=True).click()
                dialog = page.get_by_role("dialog")
                expect(dialog).to_contain_text("Connect to Gallery Demo")
                expect(dialog).to_contain_text("It is not a page to open in a browser")
                dialog.get_by_role("button", name="Copy the client key").click()
                assert page.evaluate("navigator.clipboard.readText()").startswith("fixture")
                shot(page, "07-connect")
                # Code for an application, the database and an AI agent, in
                # Velte's own words.
                dialog.get_by_role("tab", name="App code").click()
                expect(dialog).to_contain_text("const velte = createClient(")
                # The library is Velte's own, installed from this console.
                expect(dialog).to_contain_text("/sdk/velte-client-")
                expect(dialog).to_contain_text('from "velte-client"')
                expect(dialog).not_to_contain_text("upabase")
                dialog.get_by_role("radio", name="Python", exact=True).first.click()
                expect(dialog).to_contain_text("/sdk/velte_client-")
                expect(dialog).to_contain_text("from velte_client import create_client, load_env")
                expect(dialog).not_to_contain_text("upabase")
                dialog.get_by_role("radio", name="No library").click()
                expect(dialog).not_to_contain_text("upabase")
                dialog.get_by_role("tab", name="Database").click()
                expect(dialog).to_contain_text("[YOUR-PASSWORD]")
                # Storage through S3: address, region and key ID shown, the
                # secret only when an owner asks.
                dialog.get_by_role("tab", name="Storage (S3)").click()
                expect(dialog).to_contain_text("/storage/v1/s3")
                expect(dialog).to_contain_text("fixture-s3-id")
                expect(dialog).not_to_contain_text("fixture-s3-secret-for-tests-only")
                shot(page, "07-connect-s3")
                dialog.get_by_role("button", name="Show the S3 secret access key").click()
                expect(dialog).to_contain_text("fixture-s3-secret-for-tests-only")
                dialog.get_by_role("button", name="Hide the S3 secret access key").click()
                expect(dialog).not_to_contain_text("fixture-s3-secret-for-tests-only")
                dialog.get_by_role("tab", name="AgentX").click()
                expect(dialog).to_contain_text("/mcp add velte-gallery-demo http")
                expect(dialog).to_contain_text("Asks you first")
                shot(page, "07-connect-agent")
                page.keyboard.press("Escape")
                expect(dialog).to_have_count(0)

                # Both shortcuts select their own database mode. These are
                # credentials in a temporary test project only.
                for mode, port in (("Session", "24001"), ("Transaction", "24002")):
                    main.get_by_role("link", name=mode + " pooler").click()
                    expect(dialog.get_by_role("tab", name="Database")).to_have_attribute("aria-selected", "true")
                    expect(dialog.get_by_role("radio", name=mode + " pooler")).to_be_checked()
                    expect(dialog).to_contain_text(":" + port + "/postgres")
                    expect(dialog).to_contain_text("[YOUR-PASSWORD]")
                    if mode == "Session":
                        shot(page, "07b-connection")
                        dialog.get_by_role("button", name="Include database password").click()
                        expect(dialog).not_to_contain_text("[YOUR-PASSWORD]")
                        expect(dialog).not_to_contain_text(":test@")
                        dialog.get_by_role("button", name="Copy the database address").click()
                        assert ":test@127.0.0.1:24001/postgres" in page.evaluate("navigator.clipboard.readText()")
                        dialog.get_by_role("tab", name="Overview").click()
                        dialog.get_by_role("button", name=re.compile("^Transaction pooler")).click()
                        expect(dialog).to_contain_text("[YOUR-PASSWORD]")
                    page.keyboard.press("Escape")
                    expect(dialog).to_have_count(0)
                    expect(page).not_to_have_url(re.compile("connect="))

                # Storage's S3 page, as Supabase lays it out: its own menu,
                # the connection, then the access key, hidden until asked.
                page.goto(page.url.split("&")[0] + "&view=storage&page=s3")
                expect(main.get_by_role("heading", name="S3 Configuration", level=1)).to_be_visible()
                storage = main.get_by_role("navigation", name="Storage")
                expect(storage.get_by_role("group", name="Manage")).to_contain_text("Files")
                expect(storage.get_by_role("link", name="S3")).to_have_attribute("aria-current", "page")
                expect(main.get_by_role("heading", name="Connection")).to_be_visible()
                expect(main).to_contain_text("/storage/v1/s3")
                expect(main).to_contain_text("fixture-s3-id")
                expect(main).not_to_contain_text("fixture-s3-secret-for-tests-only")
                no_sideways_scroll(page, "the S3 page")
                shot(page, "07c-storage-s3")
                nav.get_by_role("link", name="API Keys", exact=True).click()
                expect(main.get_by_role("heading", name="API Keys", level=1)).to_be_visible()
                expect(main).not_to_contain_text("fixture-private-for-tests-only")
                shot(page, "07c-api-keys")
                main.get_by_role("button", name="Show the secret key").click()
                expect(main).to_contain_text("fixture-private-for-tests-only")
                main.get_by_role("button", name="Hide the secret key").click()
                expect(main).not_to_contain_text("fixture-private-for-tests-only")
                main.get_by_role("button", name="Replace secret key").click()
                # Replacing asks how long the current key keeps working.
                expect(dialog.get_by_role("radio", name="24 hours")).to_be_checked()
                expect(dialog).to_contain_text("The current key keeps working until")
                dialog.get_by_role("button", name="Keep the current key").click()
                expect(dialog).to_have_count(0)
                # A further key can be made to end by itself.
                main.get_by_role("button", name="Add a publishable key").click()
                expect(dialog.get_by_role("radio", name="1 hour")).to_be_checked()
                expect(dialog).to_contain_text("Stops working")
                dialog.locator("label").filter(has_text=re.compile("^No end date$")).click()
                expect(dialog).to_contain_text("The key works until you end or remove it.")
                shot(page, "07d-add-key")
                dialog.get_by_role("button", name="Cancel").click()
                expect(dialog).to_have_count(0)
                page.get_by_role("button", name="Connect", exact=True).click()
                dialog.get_by_role("button", name="JWT Keys").click()
                expect(main.get_by_role("heading", name="JWT Keys", level=1)).to_be_visible()
                nav.get_by_role("link", name="Project Overview").click()
                expect(healthy).to_be_visible()

                # Only the validated address should survive a clipboard paste.
                page.get_by_role("button", name="Connect", exact=True).click()
                dialog.get_by_role("button", name="Import data", exact=True).click()
                expect(main.get_by_role("heading", name="Import data")).to_be_visible()
                expect(nav.get_by_role("link", name="Import data")).to_have_attribute("aria-current", "page")
                uri = main.get_by_label("Connection string", exact=True)
                review = main.get_by_role("button", name="Use this address")
                cloud = "abcdefghijklmnopqrst"
                template = f"postgresql://postgres.{cloud}:[YOUR-PASSWORD]@aws-0-ca-central-1.pooler.supabase.com:5432/postgres"
                leaked = []
                def guard_source(request):
                    if any(x in request.url + (request.post_data or "") for x in (cloud, "fixture-cloud-password")):
                        leaked.append("source leaked")
                page.on("request", guard_source)
                for bad, hint in (
                    (template.replace("5432", "5433"), "port 5432"),
                    (template + "?hostaddr=127.0.0.1", "overrides the connection"),
                    (f"https://{cloud}.supabase.co.other.test", "Use your project URL"),
                    (f"https://{cloud}.supabase.co/?apikey=fixture-cloud-password", "Use your project URL"),
                    (template.replace("supabase.com", "supabase.com.untrusted.test"), "shared session pooler"),
                ):
                    uri.fill(bad)
                    review.click()
                    expect(main).to_contain_text(hint)
                    expect(uri).to_have_value("")
                    expect(main.locator("pre")).to_have_count(0)
                command = main.locator("pre")
                change = main.get_by_role("button", name="Change source")
                # Reproduce pasting an application's populated connection string,
                # including special characters and driver-specific options.
                populated = template.replace("[YOUR-PASSWORD]", "fixture-cloud-password%23%40!@abc")
                page.evaluate("text => navigator.clipboard.writeText(text)", populated+"?sslmode=require&connection_limit=3")
                uri.focus()
                page.keyboard.press("Control+v")
                expect(uri).to_have_value(template.replace(":[YOUR-PASSWORD]", ""))
                expect(main).to_contain_text("Password removed locally")
                shot(page, "07-import-sanitized")
                review.click()
                expect(main).to_contain_text("Password removed in this browser")
                # A remote console never exposes server paths or local commands.
                expect(main.get_by_label("Cloud database password")).to_be_visible()
                expect(main.get_by_role("button", name="Check the source")).to_be_visible()
                expect(main.get_by_text("Run it from PowerShell instead")).to_have_count(0)
                expect(main).to_contain_text("aws-0-ca-central-1.pooler.supabase.com:5432/postgres")
                assert "fixture-cloud-password" not in page.content()
                assert "sslmode" not in page.content() and "connection_limit" not in page.content()
                shot(page, "07-import-reviewed")
                change.click()
                expect(uri).to_have_value("")
                # Typing, autofill and paste must lead to the same safe review.
                uri.fill(populated.replace("5432","6543")+"?pgbouncer=true")
                review.click()
                expect(main).to_contain_text("This import uses port 5432")
                expect(main.get_by_label("Cloud database password")).to_be_visible()
                assert "fixture-cloud-password" not in page.content()
                expect(main).to_contain_text("Password removed in this browser")
                change.click()
                uri.fill(f'NEXT_PUBLIC_SUPABASE_URL="https://{cloud}.supabase.co/"')
                review.click()
                expect(main).to_contain_text("from your project URL")
                expect(main).to_contain_text(f"db.{cloud}.supabase.co:5432/postgres")
                expect(main.get_by_label("Cloud database password")).to_be_visible()
                change.click()
                uri.fill(template)
                review.click()
                expect(command).to_have_count(0)
                expect(main).not_to_contain_text("Password removed")
                expect(main.get_by_label("Cloud database password")).to_be_visible()
                expect(main).to_contain_text("aws-0-ca-central-1.pooler.supabase.com:5432/postgres")
                expect(main).not_to_contain_text("fixture-cloud-password")
                shot(page, "07-import")
                main.get_by_role("button", name="New project").click()
                dialog.get_by_role("button", name="Cancel").click()
                main.get_by_role("button", name="Change source").click()
                uri.fill(f"postgres://postgres:[YOUR-DATABASE-PASSWORD]@db.{cloud}.supabase.co:5432/postgres")
                review.click()
                expect(main.get_by_label("Cloud database password")).to_be_visible()
                page.set_viewport_size({"width":390,"height":844})
                no_sideways_scroll(page, "import wizard")
                shot(page, "07-import-phone")
                page.set_viewport_size({"width":1240,"height":820})
                page.remove_listener("request", guard_source)
                assert not leaked
                check_clone_progress(context, page.url, cloud, problems)
                page.bring_to_front()
                # Simulate the local command finishing, with just the same
                # redacted audit records the console would see in real use.
                with store.db.begin() as con:
                    pid = con.scalar(select(projects.c.id).where(projects.c.ref == next(iter(engine))))
                    store.log(con, pid, f"Database imported from {cloud}. Verified 105 application rows and 3 Supabase Auth accounts.")
                # The rows still link to the cloud's files. The counts stand in
                # for the project's tables here; tools/relink_check.py runs the
                # change itself against a real Postgres.
                left = {"rows": 1024}

                def answer_links(route):
                    if route.request.method == "POST":
                        left["rows"] = 0
                        route.fulfill(json={"rows": 1024, "changed": []})
                        return
                    places = [
                        {"schema": "public", "table": "products", "column": "image", "rows": 1000, "signed": 0},
                        {"schema": "auth", "table": "users", "column": "raw_user_meta_data", "rows": 24, "signed": 2},
                    ] if left["rows"] else []
                    route.fulfill(json={
                        "source": cloud, "from": f"https://{cloud}.supabase.co/storage/v1/",
                        "to": "http://127.0.0.1:4392/storage/v1/", "places": places, "rows": left["rows"],
                    })

                page.route("**/api/projects/*/import/links", answer_links)
                page.reload()
                expect(main).to_contain_text("Verified 105 application rows and 3 Auth accounts.")
                step_links = main.locator("section#step-links")
                expect(step_links).to_contain_text("1,024 values in 2 columns")
                expect(step_links).to_contain_text("public.products")
                expect(step_links).to_contain_text("Copy the storage files first")
                expect(step_links.get_by_role("button", name=re.compile("^Update"))).to_have_count(0)
                region = main.get_by_label("Cloud S3 region")
                region.fill("invalid; value")
                expect(main).to_contain_text("Use the region listed")
                expect(command).to_have_count(0)
                region.fill("ca-central-1")
                expect(main.get_by_label("S3 access key ID")).to_be_visible()
                expect(main.get_by_role("button", name="Copy the files")).to_be_visible()
                expect(command).to_have_count(0)
                shot(page, "07-storage-import")
                check_storage_progress(context, page.url, cloud, problems)
                page.bring_to_front()
                with store.db.begin() as con:
                    store.log(con, pid, f"Storage copied and verified for 1 bucket from {cloud}. Verified 5 files.")
                page.reload()
                expect(main).to_contain_text("Storage copied and verified")
                expect(command).to_have_count(0)
                expect(step_links).to_contain_text("2 values are signed links")
                step_links.scroll_into_view_if_needed()
                shot(page, "07-import-links")
                step_links.get_by_role("button", name="Update 1,024 links").click()
                expect(dialog.get_by_role("heading", name="Update 1,024 links?")).to_be_visible()
                expect(dialog).to_contain_text("triggers and webhooks do not run")
                dialog.get_by_role("button", name="Update links").click()
                expect(dialog).to_have_count(0)
                expect(step_links).to_contain_text("Updated 1,024 links. No cloud file links remain.")
                expect(page.get_by_role("navigation", name="Import steps")).to_contain_text("Nothing points at the cloud")
                title = main.get_by_role("heading", name="Import verified")
                expect(title).to_be_visible()
                expect(main.locator("dl div").filter(has_text="Files verified").locator("dd")).to_have_text("5")
                expect(main).not_to_contain_text("Rows copied from the cloud still hold")
                expect(main.get_by_role("button", name="New project")).to_have_count(0)
                expect(main.get_by_role("link", name="Set up recovery key")).to_be_visible()
                guide = page.get_by_role("navigation", name="Import steps")
                assert guide.evaluate("el => el.parentElement.scrollWidth <= el.parentElement.clientWidth")
                stage = main.locator("#step-after")
                check = stage.get_by_role("checkbox", name="Sign-in and recovery")
                check.check()
                expect(stage).to_contain_text("1 of 6 checked")
                page.reload()
                expect(check).to_be_checked()
                for item in stage.get_by_role("checkbox").all():
                    if not item.is_checked():
                        item.check()
                        expect(item).to_be_checked()
                expect(stage).to_contain_text("6 of 6 checked")
                expect(guide.locator('[data-stage="step-after"]')).to_have_attribute("data-status", "done")
                check.uncheck()
                expect(stage).to_contain_text("5 of 6 checked")
                page.reload()
                expect(check).not_to_be_checked()
                expect(stage).to_contain_text("5 of 6 checked")
                for width in (360, 390, 768, 1024, 1440):
                    page.set_viewport_size({"width": width, "height": 844})
                    page.evaluate("window.scrollTo(0,0)")
                    no_sideways_scroll(page, "import results")
                    expect(main.get_by_role("button", name="Connect your app")).to_be_in_viewport()
                    expect(main.get_by_role("link", name="Open dashboard")).to_be_in_viewport()
                    if width in (390, 1440):
                        shot(page, "07-import-complete-" + str(width))
                main.get_by_role("button", name="Connect your app").click()
                expect(dialog).to_contain_text("Connect to Gallery Demo")
                page.keyboard.press("Escape")
                expect(dialog).to_have_count(0)
                # A previously completed import cannot turn green if the
                # current scan fails. The user can retry without copying again.
                retry = context.new_page()
                retry.on("pageerror", lambda e: problems.append(str(e)))
                retry.route("**/api/projects/*/import/links", answer_links)
                retry.route("**/api/projects/*/import/links", lambda route: route.fulfill(
                    status=503, json={"error": "Link check unavailable"}
                ), times=1)
                retry.goto(page.url)
                retry_main = retry.get_by_role("main")
                expect(retry_main).to_contain_text("The tables could not be read")
                expect(retry_main.get_by_role("heading", name="Import verified")).to_have_count(0)
                expect(retry_main.locator("#step-after input")).to_have_count(0)
                retry_main.locator("#step-links").get_by_role("button", name="Try again").click()
                expect(retry_main.get_by_role("heading", name="Import verified")).to_be_visible()
                expect(retry_main.locator("#step-after")).to_contain_text("5 of 6 checked")
                retry.close()
                page.bring_to_front()
                page.unroute("**/api/projects/*/import/links")
                nav.get_by_role("link", name="Project Overview").click()
                expect(healthy).to_be_visible()

                # A quiet API chart and a busy service log can both be accurate.
                quiet_period = True
                main.get_by_label("Request time range").select_option("15")
                expect(main.get_by_text("No API calls recorded in this period.")).to_be_visible()
                pool = main.get_by_role("group", name="SQL pooler activity")
                expect(pool).to_contain_text("3 open connections")
                expect(pool).to_contain_text("1 active")
                expect(pool).to_contain_text("Last query on an open connection")
                expect(main.get_by_text("No API requests", exact=True)).to_have_count(4)
                shot(page, "07d-quiet")
                quiet_period = False
                main.get_by_role("link", name="View service logs").click()
                expect(main.get_by_label("Time", exact=True)).to_have_value("15")
                table = main.get_by_role("table", name="Log entries")
                logs = table.locator("button.log-message")
                panel = main.get_by_role("region", name="Log details")
                # The pooler's health checks are left out until asked for.
                expect(logs).to_have_count(7)
                expect(logs.first).to_contain_text("Object unavailable")
                show_checks = main.get_by_role("checkbox", name="Show pooler health checks (2 lines left out)")
                show_checks.check()
                show_checks = main.get_by_role("checkbox", name="Show pooler health checks")
                expect(logs).to_have_count(9)
                expect(logs.first).to_contain_text("Sent 204")
                # A new redirect can complete an existing 401 on refresh. Do
                # not reclassify unrelated, stale or unmatched challenges.
                def gateway_event(offset, path, code, client="10.0.0.2"):
                    stamp = (logged_at + timedelta(seconds=offset)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
                    text = f'{client} - - [time] "GET {path} HTTP/1.1" {code} 19 "-" "Chrome"'
                    return dict(at=stamp, service="kong", level="info", text=text)

                target = "/velte-open?to=%2Fproject%2Fdefault"
                live_lines[:] = [gateway_event(0, target, 401)]
                refresh_logs = main.get_by_role("button", name="Refresh logs")
                refresh_logs.click()
                expect(table.locator('tr[data-level="warning"]').filter(has_text=target)).to_have_count(1)
                live_lines[:0] = [
                    gateway_event(1, target, 302),
                    gateway_event(1, "/auth/v1/user", 401),
                    gateway_event(0, target, 401, "10.0.0.3"),
                    gateway_event(-4, target, 401),
                ]
                refresh_logs.click()
                matched = table.locator('tr[data-level="info"]').filter(has_text="Studio sign-in completed")
                expect(matched).to_have_count(1)
                expect(matched).to_contain_text("401")
                expect(table.locator('tr[data-level="warning"]').filter(has_text=target)).to_have_count(2)
                expect(table.locator('tr[data-level="warning"]').filter(has_text="/auth/v1/user")).to_have_count(1)
                live_lines.clear()
                refresh_logs.click()
                expect(logs).to_have_count(9)
                show_checks.uncheck()
                expect(logs).to_have_count(7)
                expect(main).to_contain_text("7 lines")
                expect(logs.first).to_contain_text("Object unavailable")
                logs.first.click()
                expect(panel).to_contain_text("1 of 7")
                expect(panel).to_contain_text("Object unavailable")
                panel.get_by_role("button", name="Close log details").click()
                show_checks.check()
                expect(logs).to_have_count(9)
                shot(page, "07e-logs")
                start_live = main.get_by_role("button", name="Start live logs")
                pause_live = main.get_by_role("button", name="Pause live logs")
                start_live.click()
                logs.first.click()
                expect(dialog).to_have_count(0)
                expect(pause_live).to_have_attribute("aria-pressed", "true")
                expect(panel).to_contain_text("Live")
                expect(panel).to_contain_text("Pooler health check")
                expect(panel.locator("dd").get_by_text("204", exact=True)).to_be_visible()
                expect(panel.get_by_text("729µs", exact=True)).to_be_visible()
                panel.get_by_role("button", name="Attributes").click()
                expect(panel).to_contain_text("028100009Z")
                panel.get_by_role("button", name="Copy the request ID").click()
                assert page.evaluate("navigator.clipboard.readText()") == "fixture-request-42"
                panel.get_by_role("tab", name="Raw JSON").click()
                panel.get_by_role("button", name="Copy the raw message").click()
                assert page.evaluate("navigator.clipboard.readText()") == log_events[0][2]
                panel.get_by_role("tab", name="Timeline").click()
                panel.get_by_role("button", name="HEAD /api/health").click()
                panel.get_by_role("tab", name="Overview").click()
                expect(panel.get_by_text("HEAD", exact=True)).to_be_visible()
                expect(panel.get_by_text("/api/health", exact=True)).to_be_visible()
                page.keyboard.press("ArrowUp")
                expect(panel).to_contain_text("1 of 9")
                page.keyboard.press("Shift+ArrowDown")
                expect(panel).to_contain_text("2 selected")
                panel.get_by_role("button", name="Copy the selected logs").click()
                assert len(json.loads(page.evaluate("navigator.clipboard.readText()"))) == 2
                page.keyboard.press("ArrowUp")
                shot(page, "07f-detail")
                panel.get_by_role("button", name="Filter by request").click()
                expect(panel).to_have_count(0)
                expect(logs).to_have_count(2)
                pause_live.click()
                main.get_by_role("button", name="Clear filters").click()
                expect(logs).to_have_count(9)

                # Start and resume fetch immediately. A subsequent event must
                # actually arrive on the next poll while the same log is open.
                database_filter = main.get_by_role("checkbox", name=re.compile("^Database "))
                database_filter.check()
                expect(logs).to_have_count(3)
                logs.nth(1).click()
                panel.get_by_role("tab", name="Raw JSON").click()
                publish_log("statement: SELECT 'initial refresh'")
                start_live.click()
                expect(logs.first).to_contain_text("initial refresh", timeout=3500)
                expect(logs).to_have_count(4)
                first_read = main.locator(".log-live-clock").inner_text()
                publish_log("statement: SELECT 'arrived during live polling'")
                expect(logs.first).to_contain_text("arrived during live polling", timeout=9500)
                expect(main.locator(".log-live-clock")).not_to_have_text(first_read)
                expect(logs).to_have_count(5)
                expect(panel.locator("pre")).to_contain_text("CREATE TABLE")
                expect(panel).to_contain_text("4 of 5")
                expect(database_filter).to_be_checked()
                shot(page, "07-live")
                pause_live.click()
                log_read.clear()
                publish_log("statement: SELECT 'while paused'")
                assert not log_read.wait(5.6), "Log reads continued while paused"
                expect(logs).to_have_count(5)
                start_live.click()
                expect(logs.first).to_contain_text("while paused", timeout=3500)
                expect(logs).to_have_count(6)
                expect(panel).to_contain_text("5 of 6")
                expect(panel.locator("pre")).to_contain_text("CREATE TABLE")
                pause_live.click()
                panel.get_by_role("button", name="Close log details").click()
                live_lines.clear()
                main.get_by_role("button", name="Clear filters").click()
                expect(logs).to_have_count(9)

                chart = main.get_by_role("group", name="Loaded events by time")
                latest = chart.locator("button:enabled").last
                latest.click()
                expect(latest).to_have_attribute("aria-pressed", "true")
                expect(logs.first).to_contain_text("Sent 204")
                assert 0 < logs.count() < 9
                latest.click()
                expect(logs).to_have_count(9)

                # Sort the same second at nanosecond precision, then retain the
                # selected entry while reordering the table.
                table.get_by_role("button", name="Sort by Date").click()
                expect(logs.first).to_contain_text("/auth/v1/user")
                expect(logs.nth(2)).to_contain_text("SELECT now()")
                main.get_by_role("button", name="Sort logs").click()
                page.get_by_role("menuitem", name="Errors first").click()
                expect(logs.first).to_contain_text("Object unavailable")
                table.get_by_role("button", name="Sort by Date").click()
                expect(logs.first).to_contain_text("Sent 204")
                main.get_by_role("button", name="Columns", exact=True).click()
                page.get_by_role("menuitemcheckbox", name="Method").click()
                page.keyboard.press("Escape")
                expect(table.get_by_role("button", name="Sort by Method")).to_be_visible()
                main.get_by_role("button", name="Reset filters and order").click()
                # A full reset leaves the pooler's checks out again.
                expect(logs).to_have_count(7)
                show_checks.check()
                expect(logs).to_have_count(9)
                page.emulate_media(color_scheme="light")
                page.set_viewport_size({"width":1690,"height":940})
                logs.nth(5).click()
                expect(panel).to_contain_text("Statement")
                expect(panel.locator("dd").get_by_text("00000",exact=True)).to_be_visible()
                expect(panel).to_contain_text("SQLSTATE")
                def bottom_layout():
                    box = panel.bounding_box()
                    above = main.locator(".log-scroll").bounding_box()
                    assert box["y"] >= above["y"] + above["height"] - 1
                    assert abs(box["x"] - above["x"]) <= 1 and abs(box["width"] - above["width"]) <= 1
                    assert box["height"] > 168

                separator = main.get_by_role("separator", name="Resize log details")

                def drag_up(pixels):
                    top = panel.bounding_box()["y"]
                    rect = separator.bounding_box()
                    x = rect["x"] + rect["width"] / 2
                    y = rect["y"] + rect["height"] / 2
                    page.mouse.move(x, y)
                    page.mouse.down()
                    page.mouse.move(x, y - pixels, steps=5)
                    page.mouse.up()
                    assert abs(top - panel.bounding_box()["y"] - pixels) <= 10
                    bottom_layout()

                bottom_layout()
                expect(logs.nth(5)).to_be_in_viewport()
                shot(page, "07h-statement")
                panel.get_by_role("button", name="Session", exact=True).click()
                expect(panel).to_contain_text("report_writer")
                panel.get_by_role("button", name="Transaction", exact=True).click()
                expect(panel).to_contain_text("547")
                panel.get_by_role("tab", name="Raw JSON").click()
                expect(panel.locator("pre")).to_contain_text('"sql_state_code": "00000"')
                panel.get_by_role("tab", name="User").click()
                expect(panel).to_contain_text("No signed-in user recorded")
                panel.get_by_role("tab", name="Timeline").click()
                expect(panel).to_contain_text("No related logs")
                panel.get_by_role("tab", name="Overview").click()
                table.get_by_role("button", name="Sort by Date").click()
                expect(panel).to_contain_text("4 of 9")
                expect(panel).to_contain_text("CREATE TABLE")
                prior = panel.bounding_box()["height"]
                separator.focus()
                page.keyboard.press("ArrowUp")
                assert panel.bounding_box()["height"] > prior
                drag_up(44)
                panel.get_by_role("button", name="Dock side").click()
                page.get_by_role("menuitem",name="Dock to right").click()
                assert panel.bounding_box()["x"] > main.locator(".log-scroll").bounding_box()["x"] + 200
                expect(separator).to_have_attribute("aria-orientation", "vertical")
                panel.get_by_role("button", name="Dock side").click()
                page.get_by_role("menuitem",name="Dock to bottom").click()
                bottom_layout()
                panel.get_by_role("button", name="Actions for SQLSTATE").click()
                page.get_by_role("menuitem", name="Filter equals",exact=True).click()
                expect(logs).to_have_count(1)
                expect(logs.first).to_contain_text("CREATE TABLE")
                main.get_by_role("button", name="Reset filters and order").click()
                expect(logs).to_have_count(7)
                show_checks.check()
                expect(logs).to_have_count(9)
                main.get_by_role("checkbox", name=re.compile("^Database ")).check()
                expect(logs).to_have_count(3)
                main.get_by_role("checkbox", name=re.compile("^API gateway ")).check()
                expect(logs).to_have_count(6)
                main.get_by_role("button", name="Clear filters").click()
                expect(logs).to_have_count(9)
                main.get_by_role("checkbox", name=re.compile("^Warning ")).check()
                expect(logs).to_have_count(2)
                main.get_by_role("button", name="Clear filters").click()
                expect(logs).to_have_count(9)
                page.set_viewport_size({"width": 390, "height": 844})
                no_sideways_scroll(page, "service logs")
                logs.nth(2).focus()
                page.keyboard.press("Enter")
                expect(panel.locator("dd").get_by_text("500", exact=True)).to_be_visible()
                expect(panel.get_by_text("12 ms", exact=True)).to_be_visible()
                expect(panel.get_by_text("/object/archive", exact=True)).to_be_visible()
                no_sideways_scroll(page, "log details")
                expect(panel.get_by_role("button", name="Close log details")).to_be_in_viewport()
                bottom_layout()
                shot(page, "07g-detail-phone")
                drag_up(34)
                expect(logs.nth(2)).to_be_in_viewport()
                panel.get_by_role("tab", name="User").click()
                expect(panel).to_contain_text("user-27")
                panel.get_by_role("tab", name="Timeline").click()
                expect(panel).to_contain_text("/storage/v1/object/archive")
                panel.get_by_role("tab", name="Overview").click()
                panel.get_by_role("button", name="Next log").click()
                expect(panel).to_contain_text("start worker process")
                panel.get_by_role("button", name="Next log").click()
                expect(panel).to_contain_text("4,000 characters")
                assert panel.get_by_role("tabpanel").evaluate("el => el.scrollWidth <= el.clientWidth")
                table.locator("tbody tr").last.locator("time").click()
                expect(panel).to_contain_text("9 of 9")
                page.keyboard.press("ArrowUp")
                expect(panel).to_contain_text("8 of 9")
                expect(logs.nth(7)).to_be_in_viewport()
                page.keyboard.press("Escape")
                expect(panel).to_have_count(0)
                page.set_viewport_size({"width": 1240, "height": 820})
                page.emulate_media(color_scheme="dark")
                nav.get_by_role("link", name="Project Overview").click()
                expect(healthy).to_be_visible()

                # Every tile on the overview leads somewhere.
                main.get_by_role("link", name=re.compile("^Status")).click()
                expect(page).to_have_url(re.compile("#services$"))
                main.get_by_role("button", name=re.compile("^API port")).click()
                expect(dialog).to_contain_text("Connect to Gallery Demo")
                page.keyboard.press("Escape")
                expect(dialog).to_have_count(0)
                main.get_by_role("link", name=re.compile("^Full test")).click()
                expect(page.get_by_role("heading", name="Activity", level=1)).to_be_visible()
                page.go_back()
                main.get_by_role("link", name=re.compile("^Region")).click()
                expect(
                    page.get_by_role("heading", name="Project settings", level=1)
                ).to_be_visible()
                page.go_back()
                expect(healthy).to_be_visible()

                # Hold the server reply. Feedback must appear on the click itself.
                held = []
                studio_path = "**/api/projects/*/studio"
                page.route(studio_path, lambda route: held.append(route))
                tables = nav.get_by_role("button", name=re.compile("^Table Editor"))
                with page.expect_request(studio_path):
                    tables.click()
                expect(tables).to_have_attribute("aria-busy", "true")
                expect(tables.locator("svg.activity")).to_be_visible()
                expect(toast("Opening Table Editor")).to_be_visible()
                tables.click()
                shot(page, "09-opening-table-editor")
                assert len(held) == 1, "Repeated clicks must share a single sign-in"
                held[0].fulfill(status=409, json={"error": "Studio is still starting."})
                expect(toast("Studio is still starting.")).to_be_visible()
                expect(tables).not_to_have_attribute("aria-busy", "true")
                expect(toast("Opening Table Editor")).to_have_count(0)
                problems[:] = [problem for problem in problems if "409" not in problem]
                # Navigating away cancels a slow handoff, even when activated by keyboard.
                with page.expect_request(studio_path):
                    tables.press("Enter")
                expect(toast("Opening Table Editor")).to_be_visible()
                nav.get_by_role("link", name=re.compile("^Logs")).click()
                expect(toast("Opening Table Editor")).to_have_count(0)
                held[-1].fulfill(json={"open": gateway + "/velte-studio/enter"})
                page.unroute(studio_path)
                expect(page).to_have_url(re.compile("view=logs"))
                page.go_back()
                expect(healthy).to_be_visible()

                # Database tools open Studio in this same tab, already signed
                # in: nobody is asked for a second password, no tab is added,
                # and the browser's Back button returns to the console.
                overview = page.url
                for control, where in (
                    (lambda: nav.get_by_role("button", name=re.compile("^Table Editor")), "/project/default/editor"),
                    (lambda: nav.get_by_role("button", name=re.compile("^SQL Editor")), "/project/default/sql/new"),
                    (lambda: main.get_by_role("button", name="Open Table Editor", exact=True), "/project/default/editor"),
                    (lambda: main.get_by_role("button", name=re.compile("^Primary Database")), "/project/default/database/tables"),
                    (lambda: nav.get_by_role("button", name=re.compile("^Advisors")), "/project/default/advisors/security"),
                    (lambda: nav.get_by_role("button", name=re.compile("^Authentication")), "/project/default/auth/users"),
                ):
                    control().click()
                    # The address is clean: no sign-in left in it.
                    expect(page).to_have_url(gateway + where)
                    expect(page.get_by_role("heading", name="Fixture Studio")).to_be_visible()
                    # Studio's own requests must work: its page may never run
                    # on an address that carries the sign-in.
                    expect(page.get_by_text("Requests work")).to_be_visible()
                    assert len(context.pages) == 1, "Tools must not open another tab"
                    page.go_back()
                    expect(page).to_have_url(overview)
                    expect(healthy).to_be_visible()

                # A project whose gateway has not been updated yet has no
                # sign-in route. Its tools use one Studio tab instead, and
                # Studio's requests still work there.
                marker = (
                    Path(folder)
                    / "projects"
                    / re.search("ref=([0-9a-f]+)", overview).group(1)
                    / ".velte-gateway"
                )
                marker.unlink()
                page.reload()
                expect(healthy).to_be_visible()
                with context.expect_page() as opened:
                    nav.get_by_role("button", name=re.compile("^Table Editor")).click()
                tool = opened.value
                expect(tool.get_by_text("/project/default/editor")).to_be_visible()
                expect(tool.get_by_text("Requests work")).to_be_visible()
                page.bring_to_front()
                nav.get_by_role("button", name=re.compile("^SQL Editor")).click()
                expect(tool.get_by_text("/project/default/sql/new")).to_be_visible()
                assert len(context.pages) == 2, "Tools should reuse one Studio tab"
                tool.close()
                page.bring_to_front()
                marker.write_text(GATEWAY_REVISION)
                page.reload()
                expect(healthy).to_be_visible()
                sample = main.get_by_role("link", name=re.compile("^Sample app"))
                assert re.search(r"^/demo\?ref=[0-9a-f]{20}$", sample.get_attribute("href"))

                # Project settings: details, the Studio sign-in as a fallback,
                # and pausing, which asks first.
                nav.get_by_role("link", name="Project settings").click()
                expect(
                    page.get_by_role("heading", name="Project settings", level=1)
                ).to_be_visible()
                expect(page).to_have_url(re.compile(r"view=settings$"))
                page.get_by_role("button", name="Show Studio sign-in").click()
                expect(main.get_by_text("studio-fixture")).to_be_visible()
                page.get_by_role("button", name="Show the password").click()
                expect(main.get_by_text(studio_password)).to_be_visible()
                page.get_by_role("button", name="Hide sign-in").click()
                expect(main.get_by_text("studio-fixture")).to_have_count(0)
                # Database connections: the pooler's limits, changed after a
                # question, since saving closes the connections it has open.
                limits = main.get_by_role("region", name="Database connections")
                expect(limits.get_by_label("Pool size")).to_have_value("20")
                expect(limits.get_by_label("Client connection limit")).to_have_value("200")
                keep = limits.get_by_role("button", name="Save settings")
                expect(keep).to_be_disabled()
                limits.get_by_label("Pool size").fill("31")
                expect(limits.get_by_text("Enter 5 to 30")).to_be_visible()
                expect(keep).to_be_disabled()
                limits.get_by_label("Pool size").fill("25")
                keep.click()
                expect(page.get_by_role("dialog")).to_contain_text(
                    "closes the database connections it has open"
                )
                page.get_by_role("dialog").get_by_role(
                    "button", name="Save and reconnect"
                ).click()
                expect(toast("Connection settings saved")).to_be_visible()
                assert pooler == {"default_pool_size": 25, "default_max_clients": 200}
                expect(limits.get_by_label("Pool size")).to_have_value("25")
                expect(keep).to_be_disabled()
                shot(page, "08-project-settings")
                main.get_by_role("button", name="Pause project").click()
                expect(page.get_by_role("dialog")).to_contain_text("Pause Gallery Demo?")
                shot(page, "09-pause-confirm")
                page.get_by_role("dialog").get_by_role(
                    "button", name="Pause project"
                ).click()
                expect(toast("Pause requested")).to_be_visible()
                nav.get_by_role("link", name="Project overview").click()
                expect(main.get_by_role("heading", name="Pausing…")).to_be_visible()
                expect(
                    nav.get_by_role("button", name=re.compile("^Table Editor"))
                ).to_have_attribute("aria-disabled", "true")
                work()
                expect(
                    main.get_by_role("heading", name="This project is paused")
                ).to_be_visible(timeout=10000)
                expect(main.get_by_role("link", name=re.compile("^Sample app"))).to_have_count(0)
                expect(page.get_by_role("button", name="Connect", exact=True)).to_have_count(0)
                shot(page, "10-project-paused")
                main.get_by_role("button", name="Resume project").click()
                expect(toast("Start requested")).to_be_visible()
                work()
                expect(healthy).to_be_visible(timeout=10000)

                # Activity keeps the whole story. It is one of the settings pages.
                nav.get_by_role("link", name="Project settings").click()
                nav.get_by_role("link", name="Activity").click()
                expect(page.get_by_role("heading", name="Activity", level=1)).to_be_visible()
                expect(main.get_by_text("Pause requested")).to_be_visible()
                expect(main.get_by_text("Project requested")).to_be_visible()
                shot(page, "11-project-activity")

                # A failed build names the step, the reason and what to try.
                page.get_by_role("banner").get_by_role("link", name="All projects").click()
                page.get_by_role("button", name="New project").click()
                page.get_by_label("Project name").fill("Fleet Demo")
                page.get_by_role("button", name="Create project").click()
                expect(page.get_by_role("heading", name="Fleet Demo")).to_be_visible()
                work(broken)
                expect(
                    main.get_by_role(
                        "heading", name="Setup stopped at step 1: Check the Docker engine"
                    )
                ).to_be_visible(timeout=10000)
                expect(main.get_by_text("Start Docker Desktop and wait")).to_be_visible()
                expect(stages.locator('[data-status="failed"]')).to_have_attribute("data-step","1")
                expect(stages.locator("svg.activity")).to_have_count(0)
                shot(page, "12-project-failed")
                page.get_by_role("button", name="Retry provisioning").click()
                expect(toast("Retry requested")).to_be_visible()
                expect(main.get_by_text("Waiting for the worker…")).to_be_visible()
                expect(stages.locator('[data-status="pending"]')).to_have_count(6)
                work(broken)

                # The list summarises, searches and filters.
                page.get_by_role("banner").get_by_role("link", name="All projects").click()
                expect(main.get_by_text("2 projects: 1 ready, 1 failed.")).to_be_visible()
                expect(main.get_by_role("link", name=re.compile("Fleet Demo"))).to_be_visible()
                expect(main.locator('[data-service-meter] [data-state="healthy"]')).to_have_count(11)
                expect(main.get_by_text("1 min load 1.25")).to_be_visible()
                assert "11 of 11 services healthy" in main.inner_text()
                assert "0 of 11 services healthy" not in main.inner_text()
                shot(page, "13-projects")
                docker_delayed = True
                main.get_by_role("button", name="Refresh", exact=True).click()
                expect(main.get_by_text("Retrying…", exact=True)).to_be_visible()
                expect(main.get_by_text("11 of 11 services healthy")).to_be_visible()
                expect(main.get_by_text("Project operations are unavailable")).to_have_count(0)
                shot(page, "13a-services-delayed")
                docker_delayed = False
                docker_available = False
                main.get_by_role("button", name="Refresh", exact=True).click()
                expect(main.get_by_text("Project operations are unavailable")).to_be_visible()
                expect(main.get_by_text("Unverified", exact=True)).to_be_visible()
                expect(main.get_by_text("11 of 11 services healthy")).to_have_count(0)
                shot(page, "13b-services-unavailable")
                docker_available = True
                main.get_by_role("button", name="Refresh", exact=True).click()
                expect(main.get_by_text("11 of 11 services healthy")).to_be_visible()
                page.get_by_role("searchbox").fill("Fleet")
                expect(main.get_by_role("link", name=re.compile("Gallery Demo"))).to_have_count(0)
                page.get_by_role("searchbox").fill("zzz")
                expect(
                    main.get_by_role("heading", name="No projects match that search")
                ).to_be_visible()
                page.get_by_role("button", name="Clear search and filter").click()
                main.get_by_role("button", name="Filter by status").click()
                page.get_by_role("menuitemcheckbox", name=re.compile("^Failed")).click()
                page.keyboard.press("Escape")
                expect(main.get_by_role("link", name=re.compile("Gallery Demo"))).to_have_count(0)
                expect(main.get_by_role("link", name=re.compile("Fleet Demo"))).to_be_visible()
                main.get_by_role("button", name="Filter by status").click()
                page.get_by_role("menuitem", name="All statuses").click()
                expect(main.get_by_role("link", name=re.compile("Gallery Demo"))).to_be_visible()

                # The guide, settings and the not-found page read well and link up.
                nav.get_by_role("link", name="Guide", exact=True).click()
                expect(page.get_by_role("heading", name="Guide", level=1)).to_be_visible()
                expect(
                    main.get_by_role("heading", name="What happens during setup")
                ).to_be_visible()
                shot(page, "14-guide")
                # Studio's documentation links arrive here naming a section,
                # and every section they name exists.
                brand = (Path(__file__).parents[1] / "runtime/studio-brand.js").read_text(
                    encoding="utf8"
                )
                named = sorted(set(re.findall(r'"/[^"]+", "([a-z-]+)"\]', brand)))
                assert len(named) >= 8, named
                for section in named:
                    assert page.locator("section#" + section).count() == 1, section
                page.goto(home + "/guide#files")
                expect(
                    main.get_by_role("heading", name="Files", exact=True)
                ).to_be_in_viewport()
                shot(page, "14b-guide-topic")
                # The import guide is part of the application. The Import page
                # links to it and to nothing outside, and the contents mark
                # the section a link opened.
                page.goto(home + "/guide#import")
                expect(
                    main.get_by_role("heading", name="Importing from a cloud project")
                ).to_be_in_viewport()
                expect(
                    page.get_by_role("navigation", name="On this page").locator("[aria-current]")
                ).to_have_text("Importing from a cloud project")
                for section in ("import", "import-files", "import-after"):
                    assert page.locator("section#" + section).count() == 1, section
                assert main.locator("section[id^=import] a[href^=http]").count() == 0
                importing = (
                    Path(__file__).parents[1] / "ui/src/components/project/import-data.tsx"
                ).read_text(encoding="utf8")
                assert 'href="/guide#import"' in importing
                assert 'href="/guide#import-after"' in importing
                assert "supabase.com/docs" not in importing
                shot(page, "14c-guide-import")
                page.goto(home + "/guide#files")
                main.get_by_role("link", name="When a project fails").click()
                expect(page).to_have_url(re.compile("#failed$"))
                nav.get_by_role("link", name="Settings", exact=True).click()
                expect(
                    page.get_by_role("heading", name="Workspace settings")
                ).to_be_visible()
                # Back and forward keep working after a jump within a page.
                page.go_back()
                expect(page.get_by_role("heading", name="Guide", level=1)).to_be_visible()
                page.go_forward()
                expect(
                    page.get_by_role("heading", name="Workspace settings")
                ).to_be_visible()
                expect(main.get_by_text("owner@example.test").first).to_be_visible()
                expect(main.get_by_text("Your role", exact=True)).to_be_visible()
                # Owners manage members here, with no terminal command.
                people = main.get_by_role("list", name="Members")
                expect(people.get_by_text("owner@example.test")).to_be_visible()
                expect(main.get_by_role("button", name="Add member")).to_be_visible()
                expect(main.get_by_text("manage.py")).to_have_count(0)
                shot(page, "15-settings")
                page.goto(home + "/somewhere-else")
                expect(
                    page.get_by_role("heading", name="There is no page at this address")
                ).to_be_visible()
                problems.clear()  # the 404 above is expected
                page.get_by_role("link", name="Go to projects").click()
                expect(page.get_by_role("heading", name="Projects", level=1)).to_be_visible()

                # The sample app opens for a Ready project, on its own page,
                # and offers a test account so no password has to be invented.
                main.get_by_role("link", name=re.compile("Gallery Demo")).click()
                with context.expect_page() as opened:
                    main.get_by_role("link", name=re.compile("^Sample app")).click()
                app = opened.value
                app.on(
                    "console",
                    lambda m: problems.append(m.text) if m.type == "error" else None,
                )
                expect(
                    app.get_by_role("heading", name="Gallery Demo sample app")
                ).to_be_visible()
                expect(
                    app.get_by_role("button", name="Start with a test account")
                ).to_be_visible()
                shot(app, "16-sample-app")
                app.close()

                # Going back in the browser returns to the list, not a blank page.
                page.go_back()
                expect(page.get_by_role("heading", name="Projects", level=1)).to_be_visible()
                expect(main.get_by_role("link", name=re.compile("Gallery Demo"))).to_be_visible()

                # A phone-sized screen never scrolls sideways, in light or dark.
                page.set_viewport_size({"width": 390, "height": 844})
                page.emulate_media(color_scheme="light")
                for label, heading in (
                    ("Guide", "Guide"),
                    ("Settings", "Workspace settings"),
                    ("Projects", "Projects"),
                ):
                    nav.get_by_role("link", name=label, exact=True).click()
                    expect(page.get_by_role("heading", name=heading, level=1)).to_be_visible()
                    no_sideways_scroll(page, label)
                    shot(page, "17-phone-" + label.lower())
                main.get_by_role("link", name=re.compile("Gallery Demo")).click()
                expect(healthy).to_be_visible()
                no_sideways_scroll(page, "a Ready project")
                expect(main.get_by_text("11 of 11 running")).to_be_visible()
                page.get_by_role("button", name="Connect", exact=True).click()
                dialog.get_by_role("button", name=re.compile("^Session pooler")).click()
                expect(dialog).to_contain_text("[YOUR-PASSWORD]")
                assert dialog.evaluate("el => el.scrollWidth <= el.clientWidth")
                shot(page, "18a-phone-connect")
                page.keyboard.press("Escape")
                expect(dialog).to_have_count(0)
                menu = nav.get_by_role("button", name="Project menu")
                menu.click()
                expect(nav.get_by_role("link", name="Project settings")).to_be_visible()
                no_sideways_scroll(page, "phone project menu")
                shot(page, "18b-phone-menu")
                menu.click()
                page.emulate_media(color_scheme="dark")
                shot(page, "18-phone-project")
                page.emulate_media(color_scheme="light")
                shot(page, "19-phone-light-project")
                page.set_viewport_size({"width": 1240, "height": 820})
                shot(page, "20-desktop-light-project")
                page.emulate_media(color_scheme="dark")

                # Viewers can look, but are not offered anything they cannot do.
                # Signing out is on the account page, behind the round button.
                page.get_by_role("banner").get_by_role("link", name=re.compile("account")).click()
                page.get_by_role("banner").get_by_role("button", name="Sign out").click()
                expect(page.get_by_role("button", name="Sign in", exact=True)).to_be_visible()
                page.get_by_label("Email address").fill("viewer@example.test")
                page.get_by_label("Password", exact=True).fill(password)
                page.get_by_role("button", name="Sign in", exact=True).click()
                expect(page.get_by_role("heading", name="No projects yet")).to_be_visible()
                expect(page.get_by_role("button", name="New project")).to_have_count(0)
                nav.get_by_role("link", name="Settings", exact=True).click()
                changed = secrets.token_hex(18)
                page.get_by_label("Current password", exact=True).fill(password)
                page.get_by_label("New password", exact=True).fill(changed)
                page.get_by_label("Confirm new password", exact=True).fill(changed)
                page.get_by_role("button", name="Update password", exact=True).click()
                expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
                page.get_by_label("Email address").fill("viewer@example.test")
                page.get_by_label("Password", exact=True).fill(changed)
                page.get_by_role("button", name="Sign in", exact=True).click()
                expect(page.get_by_role("heading", name="Workspace settings")).to_be_visible()
                page.get_by_role("banner").get_by_role("button", name="Sign out").click()
                expect(page.get_by_role("button", name="Sign in", exact=True)).to_be_visible()
                problems = [p for p in problems if "401" not in p]
            except BaseException:
                # Keep a picture of the screen the failed step was looking at.
                shot(page, "failure")
                raise
            browser.close()
        assert not problems, "The browser reported errors:\n" + "\n".join(problems)
        print("Console workflow passed on desktop and phone, in light and dark.")
    finally:
        hold.set()
        policies.set()
        checks.set()
        server.shutdown()
        studio.shutdown()
        serving.join()
        store.db.dispose()
