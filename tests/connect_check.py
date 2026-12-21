"""Open the Connect screen in Chromium and use it the way a person would:
copy every example with its own copy button and run each one against the
project.

    python -m tests.connect_check [REF]

REF is the project to use; leave it out when there is only one. The project
must be Ready, with Docker running. The check only reads from the project.
It never signs in as a real member and never starts, stops or changes
anything: it serves a stand-in copy of the console, with its own catalog, a
generated test owner and no worker, that points at the project's running
services. Keys and passwords are never printed.

Needs Playwright with Chromium, the built interface in ui/out (`npm run
build` in the ui folder), Node.js with npm, and a network connection the
first time, when the database drivers the screen names are installed. The
AgentX part is checked against AgentX itself when `agentx_dev` can be
imported, and says so when it cannot.

Set VELTE_STATE to use a state folder other than .velte, and VELTE_SHOTS to
a folder to also save a screenshot of each part. Installed packages are kept
in the system's temporary folder, under velte-connect-check, and reused.
"""

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from threading import Thread

from playwright.sync_api import sync_playwright
from sqlalchemy import text
from werkzeug.serving import WSGIRequestHandler, make_server

from velte.runtime import BASE, ports, settings
from velte.store import Store
from velte.web import SITE, app_for

if not (SITE / "index.html").is_file():
    raise SystemExit("Build the interface first: run `npm run build` in ui/.")


class Quiet(WSGIRequestHandler):
    def log(self, *a):
        pass


class StandIn:
    """A throwaway copy of the console for one real project: its own catalog,
    a generated test owner and no worker, so it cannot start, stop or change
    the project."""

    def __init__(self, ref, real, pid, name):
        self.temp = temp = Path(tempfile.mkdtemp(prefix="velte-connect-"))
        self.store = Store(temp)
        self.password = secrets.token_hex(16)
        self.email = "owner@example.test"
        self.store.add_user(self.email, self.password, "Velte", "owner")
        with self.store.db.connect() as con:
            member = dict(con.execute(text("select * from members")).mappings().first())
        self.store.create(member, name, "stand-in")
        with self.store.db.begin() as con:
            con.execute(text("delete from project_events"))
            # The creator's grant names the row by its id: take it away while
            # the id changes, and give it back after.
            con.execute(text("delete from project_grants"))
            con.execute(
                text("update projects set id=:p, ref=:r, state='ready' where id=1"),
                {"r": ref, "p": pid},
            )
            con.execute(
                text("insert into project_grants (project, member) values (:p, :m)"),
                {"p": pid, "m": member["id"]},
            )
            con.execute(
                text(
                    "insert into project_events (project, time, message) "
                    "values (:p, :t, 'All project service checks passed')"
                ),
                {"p": pid, "t": datetime.now(timezone.utc).isoformat(timespec="seconds")},
            )
        target = temp / "projects" / ref
        (target / "volumes/api").mkdir(parents=True)
        for item in (".env", "compose.yml", ".velte-gateway", "volumes/api/kong.yml"):
            if (real / "projects" / ref / item).is_file():
                shutil.copy(real / "projects" / ref / item, target / item)
        self.server = make_server(
            "127.0.0.1", 0, app_for(self.store), threaded=True, request_handler=Quiet
        )
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.home = "http://127.0.0.1:%d" % self.server.server_port
        self.overview = self.home + "/project?ref=" + ref

    def sign_in(self, page):
        page.goto(self.home)
        page.get_by_label("Email address").fill(self.email)
        page.get_by_label("Password", exact=True).fill(self.password)
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.get_by_role("banner").get_by_role("button", name="Sign out").wait_for()

    def close(self):
        self.server.shutdown()
        self.store.db.dispose()
        shutil.rmtree(self.temp, ignore_errors=True)


real = Path(os.environ.get("VELTE_STATE", BASE / ".velte")).resolve()
catalog = Store(real)
with catalog.db.connect() as con:
    found = [dict(row) for row in con.execute(text("select id, ref, name, state from projects")).mappings()]
catalog.db.dispose()
wanted = sys.argv[1] if len(sys.argv) > 1 else None
found = [p for p in found if wanted in (None, p["ref"])]
if len(found) != 1:
    raise SystemExit(
        "No project with that reference." if wanted
        else "Name the project to use: python -m tests.connect_check REF"
        if found
        else "There is no project to check yet."
    )
if found[0]["state"] != "ready":
    raise SystemExit("The project must be Ready; it is %s." % found[0]["state"])
ref, pid, name = found[0]["ref"], found[0]["id"], found[0]["name"]
work = Path(tempfile.gettempdir()) / "velte-connect-check"
shots = Path(os.environ["VELTE_SHOTS"]) if os.environ.get("VELTE_SHOTS") else None
if shots:
    shots.mkdir(parents=True, exist_ok=True)


def picture(surface, file, **more):
    if shots:
        surface.screenshot(path=str(shots / file), **more)


cfg = settings(real / "projects" / ref)
SECRETS = [v for k, v in cfg.items() if v and len(v) >= 12 and re.search("KEY|SECRET|PASSWORD|TOKEN|JWT", k)]
gate, session_port, transaction_port = ports(pid)
studio = "http://127.0.0.1:%d" % gate
problems = []
VENV = work / "venv" / ("Scripts" if os.name == "nt" else "bin")
EXE = ".exe" if os.name == "nt" else ""


def check(ok, what):
    for s in SECRETS:
        what = what.replace(s, "<hidden>")
    print(("  ok  " if ok else "  !!  ") + what[:260], flush=True)
    if not ok:
        problems.append(what)


def run(command, folder, timeout=240):
    """Run a command as the screen shows it, in the work folder's own Python
    and Node. Returns exit code and output."""
    parts = command.strip()
    if parts.startswith("pip "):
        parts = '"%s" %s' % (VENV / ("pip" + EXE), parts[4:])
    elif parts.startswith("python "):
        parts = '"%s" %s' % (VENV / ("python" + EXE), parts[7:])
    answer = subprocess.run(parts, cwd=folder, shell=True, capture_output=True, timeout=timeout)
    return answer.returncode, answer.stdout.decode("utf8", "replace").strip(), answer.stderr.decode("utf8", "replace").strip()


def forward(port):
    """Pass connections made to a free port on to this one, as the far end of
    a tunnel from another device does. Returns the listening socket."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()

    def pipe(a, b):
        try:
            while data := a.recv(65536):
                b.sendall(data)
        except OSError:
            pass
        finally:
            for each in (a, b):
                try:
                    each.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def serve():
        while True:
            try:
                near, _ = server.accept()
            except OSError:
                return
            far = socket.create_connection(("127.0.0.1", port))
            Thread(target=pipe, args=(near, far), daemon=True).start()
            Thread(target=pipe, args=(far, near), daemon=True).start()

    Thread(target=serve, daemon=True).start()
    return server


def answers(host, port):
    probe = socket.socket()
    probe.settimeout(3)
    try:
        probe.connect((host, port))
        return True
    except OSError:
        return False
    finally:
        probe.close()


def fresh(folder):
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    return folder


if not (VENV / ("python" + EXE)).exists():
    work.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "venv", str(work / "venv")], check=True)
js = work / "js"
if not (js / "package.json").exists():
    js.mkdir(parents=True, exist_ok=True)
    (js / "package.json").write_text('{"name": "connect-check", "private": true, "type": "module"}')
py = work / "py"
py.mkdir(exist_ok=True)
installed = set()

mirror = StandIn(ref, real, pid, name)
try:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 1000})
        context.grant_permissions(["clipboard-read", "clipboard-write"], origin=mirror.home)
        page = context.new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "status of 40" not in m.text else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        mirror.sign_in(page)
        page.goto(mirror.overview)
        page.locator(".header-connect").click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("tab", name="Overview").wait_for()

        def arrive(start, seconds=30):
            """Wait until the page is at an address that starts like this. A
            navigation that another one replaces on the way is not an error."""
            for _ in range(seconds * 5):
                if page.url.startswith(start):
                    return
                page.wait_for_timeout(200)
            check(False, "the page reached %s within %d seconds (it is at %s)" % (start, seconds, page.url))

        def copied(sample):
            box = dialog.locator('[data-sample="%s"]' % sample).first
            box.get_by_role("button").first.click()
            page.wait_for_timeout(150)
            return page.evaluate("navigator.clipboard.readText()")

        def shown(sample):
            return dialog.locator('[data-sample="%s"] code' % sample).first.inner_text()

        def pick(group, option):
            dialog.get_by_role("radiogroup", name=group).get_by_role("radio", name=option, exact=True).click()
            page.wait_for_timeout(120)

        print("The screen")
        tabs = dialog.get_by_role("tab").all_inner_texts()
        check(tabs == ["Overview", "App code", "Database", "AgentX"], "four parts: %s" % tabs)
        facts = dialog.locator("dl").first.inner_text()
        check(all(word in facts for word in ("Project URL", "Publishable key", "Client key (anon)")) and "http://127.0.0.1:%d" % gate in facts, "Overview lists the project's address and its keys")
        check(not any(s in dialog.inner_text() for s in SECRETS if s != cfg.get("ANON_KEY")), "the publishable key is shortened on screen, and no secret is shown")
        choices = dialog.locator(".pool-choices button")
        words = choices.all_inner_texts()
        check(len(words) == 2 and "Session pooler" in words[0] and "127.0.0.1:%d" % session_port in words[0] and "Transaction pooler" in words[1] and "127.0.0.1:%d" % transaction_port in words[1], "it offers both poolers with their ports (%d and %d)" % (session_port, transaction_port))
        page.wait_for_timeout(400)
        picture(page, "connect-keys.png")

        def chosen(group):
            return dialog.get_by_role("radiogroup", name=group).get_by_role("radio", checked=True).inner_text()

        choices.nth(1).click()
        dialog.get_by_role("radiogroup", name="Pooler").wait_for()
        check(dialog.get_by_role("tab", selected=True).inner_text() == "Database" and chosen("Pooler") == "Transaction pooler" and chosen("Connect with") == "Address", "the Transaction pooler shortcut opens Database on that pooler")
        dialog.get_by_role("tab", name="Overview").click()
        choices.nth(0).click()
        dialog.get_by_role("radiogroup", name="Pooler").wait_for()
        check(chosen("Pooler") == "Session pooler", "the Session pooler shortcut opens Database on that pooler")
        for label, view in (("API Keys", "keys"), ("JWT Keys", "signing")):
            dialog.get_by_role("tab", name="Overview").click()
            dialog.get_by_role("button", name=label).click()
            page.wait_for_url(mirror.overview + "&view=" + view, timeout=15000)
            page.wait_for_timeout(500)
            check(page.get_by_role("dialog").count() == 0, "%s closes the screen and opens that page of the project" % label)
            page.goto(mirror.overview)
            page.locator(".header-connect").click()
            dialog.get_by_role("tab", name="Overview").wait_for()

        print("App code, each example copied from the screen and run")
        dialog.get_by_role("tab", name="App code").click()
        dialog.get_by_role("radiogroup", name="Language").wait_for()
        page.wait_for_timeout(1500)  # the project's tables arrive
        tables = dialog.locator("select option").all_inner_texts()
        check(len(tables) >= 1, "the examples can use the project's own tables: %d offered" % len(tables))
        told = page.evaluate("fetch('/api/projects/%s/connect', {credentials: 'same-origin'}).then(r => r.json())" % ref)
        closed = [t["name"] for t in told["tables"] if not t["open"]]
        unguarded = [t["name"] for t in told["tables"] if t["open"] and not t["rowSecurity"]]
        check(dialog.locator("select").input_value() not in closed or len(closed) == len(tables), "it starts on a table the app's key may read (%d of %d are closed to it)" % (len(closed), len(tables)))
        picture(page, "connect-app.png")
        seen_words = []
        for language, way in (("JavaScript", "Client library"), ("JavaScript", "No library"), ("Python", "Client library"), ("Python", "No library")):
            pick("Language", language)
            pick("How to connect", way)
            folder = fresh((js if language == "JavaScript" else py) / "app")
            if language == "JavaScript":
                shutil.copy(js / "package.json", folder / "package.json")
            seen_words.append(dialog.inner_text())
            check(not any(s in dialog.inner_text() for s in SECRETS if s != cfg.get("ANON_KEY")) and cfg.get("SUPABASE_PUBLISHABLE_KEY", "~") not in dialog.locator('[data-sample] code').all_inner_texts().__str__(), "%s, %s: the key is shortened on screen" % (language, way))
            if way == "Client library":
                install = copied("Terminal")
                if install not in installed:
                    code, out, err = run(install, js if language == "JavaScript" else py, timeout=600)
                    check(code == 0, "%s: `%s` installs (%s)" % (language, install, "ok" if code == 0 else err[-200:]))
                    installed.add(install)
                (folder / ".env").write_text(copied(".env") + "\n", encoding="utf8")
            file = "app.mjs" if language == "JavaScript" else "app.py"
            for table in tables:
                if len(tables) > 1:
                    dialog.locator("select").select_option(table)
                    page.wait_for_timeout(120)
                source = copied(file)
                check(("%s" % table) in source and "todos" not in source.replace(table, ""), "%s, %s: the code names the table %s" % (language, way, table)) if table == tables[0] else None
                (folder / file).write_text(source + "\n", encoding="utf8")
                command = dialog.locator('[data-sample="Terminal"] code').last.inner_text()
                code, out, err = run(command, folder)
                note = dialog.locator("ol > li").last.inner_text()
                if table in closed:
                    check(code != 0 and "permission denied" in (err + out) and "closed to the app's key" in note, "%s, %s, table %s: closed to the app's key, the screen says so beforehand and the code is refused as it says" % (language, way, table))
                    continue
                good = code == 0 and out.startswith("[") and out.endswith("]")
                check(good, "%s, %s, table %s: `%s` runs and prints %s" % (language, way, table, command, ("an empty list (%s)" % ("the table is empty" if table in unguarded else "its policies let this key read no rows") if out == "[]" else "rows") if good else "an error: " + (err or out)[-300:]))
                if good and table in unguarded:
                    # No row security: every row is readable, so an empty list
                    # only means there are no rows. The screen warns instead.
                    check("row security off" in note, "   and the screen warned beforehand that its row security is off")
                elif good and out == "[]":
                    check("empty list" in note, "   and the screen said beforehand that it would be an empty list")
            # The same code with a wrong key must be refused: the key is what lets it in.
            target = folder / ".env" if way == "Client library" else folder / file
            text = target.read_text(encoding="utf8")
            key = cfg.get("SUPABASE_PUBLISHABLE_KEY") or cfg["ANON_KEY"]
            check(key in text, "%s, %s: the copied text carries the full key" % (language, way))
            target.write_text(text.replace(key, key[:-6] + "abcdef"), encoding="utf8")
            code, out, err = run(command, folder)
            check(code != 0, "%s, %s: with a wrong key the same code is refused" % (language, way))
        words = "\n".join(seen_words)
        lines = sorted(set(l.strip() for l in words.splitlines() if "upabase" in l or "SUPABASE" in l))
        check(lines == [], "the upstream name appears nowhere in the app code, the install lines included: %s" % lines)
        check(re.search(r"npm install http://127\.0\.0\.1:\d+/sdk/velte-client-[\d.]+\.tgz", words) is not None and 'from "velte-client"' in words, "JavaScript installs and imports Velte's own package, served by this console")
        check(re.search(r"pip install http://127\.0\.0\.1:\d+/sdk/velte_client-[\d.]+-py3-none-any\.whl", words) is not None and "from velte_client import create_client, load_env" in words, "Python installs and imports Velte's own package, served by this console")
        pick("How to connect", "No library")
        check("upabase" not in dialog.inner_text(), "the no-library examples do not mention it at all")

        print("Database, each example copied from the screen and run")
        dialog.get_by_role("tab", name="Database").click()
        dialog.get_by_role("radiogroup", name="Pooler").wait_for()
        URI = "Connection URI"
        include = dialog.get_by_role("button", name="Include database password")
        show = dialog.get_by_role("button", name="Show the password")
        status = dialog.locator(".credential-options [role=status]")

        def with_password():
            """Start the 90 seconds again, so a copy made next carries it."""
            if show.count():
                dialog.get_by_role("button", name="Exclude from copies").click()
            include.click()
            show.wait_for()

        check("[YOUR-PASSWORD]" in shown(URI) and "Replace [YOUR-PASSWORD]" in status.inner_text(), "before the password is included, the address shows where it goes and the screen says so")
        for pool, port in (("Session pooler", session_port), ("Transaction pooler", transaction_port)):
            pick("Pooler", pool)
            fields, said = {}, {}
            for row in dialog.locator("dl.db-fields > div").all():
                button = row.get_by_role("button")
                label = button.get_attribute("aria-label")
                button.click()
                page.wait_for_timeout(120)
                field = row.locator("dt").inner_text()
                fields[field] = (row.locator("dd code").inner_text(), page.evaluate("navigator.clipboard.readText()"))
                said[field] = (label, page.locator("[data-toasts]").inner_text().strip().splitlines()[-1].strip())
            want = {"Host": "127.0.0.1", "Port": str(port), "Database": "postgres", "Username": "postgres." + ref}
            check({k: v[0] for k, v in fields.items()} == want and all(a == b for a, b in fields.values()), "%s: host, port, database and username are shown, and each copies as shown" % pool)
            names = {"Host": "database host", "Port": "database port", "Database": "database name", "Username": "database username"}
            check(said == {k: ("Copy the " + v, "Copied the " + v) for k, v in names.items()}, "%s: each copy button and its message names what it copies: %s" % (pool, sorted(v[1] for v in said.values())))
        pick("Pooler", "Session pooler")
        include.click()
        show.wait_for()
        check(cfg["POSTGRES_PASSWORD"] not in dialog.inner_text() and "••••" in shown(URI) and "Copies include your password" in status.inner_text(), "once included, the password is shown as dots and the screen says copies carry it")
        show.click()
        check(cfg["POSTGRES_PASSWORD"] in dialog.locator(".credential-options code").inner_text(), "Show the password shows it")
        dialog.get_by_role("button", name="Hide the password").click()
        check(cfg["POSTGRES_PASSWORD"] not in dialog.inner_text(), "Hide the password hides it again")
        picture(page, "connect-database.png")
        for pool, port in (("Session pooler", session_port), ("Transaction pooler", transaction_port)):
            pick("Pooler", pool)
            pick("Connect with", "Address")
            with_password()
            address = copied(URI)
            check(address.startswith("postgresql://postgres.%s:" % ref) and address.endswith("@127.0.0.1:%d/postgres" % port) and "[YOUR-PASSWORD]" not in address, "%s: the address uses this project's user and port %d, with the password in place" % (pool, port))
            pick("Connect with", "psql")
            check(copied("Terminal") == 'psql "%s"' % address, "%s: the psql command is that same address" % pool)
            for client, file in (("Python", "app.py"), ("Node.js", "app.mjs"), ("SQLAlchemy", "app.py")):
                pick("Connect with", client)
                base = js if file.endswith("mjs") else py
                folder = fresh(base / "db")
                if base is js:
                    shutil.copy(js / "package.json", folder / "package.json")
                install = dialog.locator('[data-sample="Terminal"] code').first.inner_text()
                if install not in installed:
                    code, out, err = run(install, base, timeout=600)
                    check(code == 0, "%s: `%s` installs (%s)" % (client, install, "ok" if code == 0 else err[-200:]))
                    installed.add(install)
                with_password()  # an install can outlast the 90 seconds
                env = copied(".env")
                check(env == "DATABASE_URL=" + address, "%s, %s: the settings file holds the same address" % (pool, client))
                (folder / ".env").write_text(env + "\n", encoding="utf8")
                (folder / file).write_text(copied(file) + "\n", encoding="utf8")
                command = dialog.locator('[data-sample="Terminal"] code').last.inner_text()
                code, out, err = run(command, folder)
                check(code == 0 and re.search(r"20\d\d", out) is not None, "%s, %s: `%s` connects and prints the database's clock%s" % (pool, client, command, "" if code == 0 else ": " + (err or out)[-300:]))
                if pool == "Session pooler":
                    (folder / ".env").write_text(env.replace(":" + address.split(":")[2].split("@")[0] + "@", ":not-the-password@") + "\n", encoding="utf8")
                    code, out, err = run(command, folder)
                    check(code != 0, "%s, %s: a wrong password is refused" % (pool, client))

        print("Database, from another device")
        other = dialog.locator("details", has_text="Connecting from another device?")
        TUNNEL = "Terminal on the other device"
        check(not dialog.locator('[data-sample="%s"]' % TUNNEL).is_visible(), "the part about another device is closed until it is asked for")
        other.locator("summary").click()
        own = sorted({i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)} - {"127.0.0.1"})
        said = other.inner_text()
        if own:
            reached = [(host, port) for host in own for port in (gate, session_port, transaction_port) if answers(host, port)]
            check("listens on this computer only" in said and not reached and all(answers("127.0.0.1", port) for port in (gate, session_port, transaction_port)), "as it says, the project's three ports answer on this computer only: none of its %d network addresses reaches them" % len(own))
        else:
            print("      (this computer has no network address to try the ports on)")
        for pool, port in (("Session pooler", session_port), ("Transaction pooler", transaction_port)):
            pick("Pooler", pool)
            pick("Connect with", "Address")
            command = copied(TUNNEL)
            check(command == "ssh -N -L %d:127.0.0.1:%d [USER]@[THIS-COMPUTER]" % (port, port) and shown(TUNNEL) == command and ("port %d" % port) in other.inner_text(), "%s: the tunnel command forwards port %d to this computer, and copies as shown" % (pool, port))
            check(cfg["POSTGRES_PASSWORD"] not in command and not any(s in other.inner_text() for s in SECRETS), "%s: nothing secret is in it" % pool)
            # What the tunnel's far end does: a connection made elsewhere
            # arrives at the pooler from this computer. The screen's own
            # Python example is run through such a forwarded port.
            pick("Connect with", "Python")
            with_password()
            env, source = copied(".env"), copied("app.py")
            run_it = dialog.locator('[data-sample="Terminal"] code').last.inner_text()
            server = forward(port)
            far = server.getsockname()[1]
            through = env.replace("@127.0.0.1:%d/" % port, "@127.0.0.1:%d/" % far)
            folder = fresh(py / "db")
            (folder / "app.py").write_text(source + "\n", encoding="utf8")
            (folder / ".env").write_text(through + "\n", encoding="utf8")
            code, out, err = run(run_it, folder)
            check(through != env and code == 0 and re.search(r"20\d\d", out) is not None, "%s: through a forwarded port, the same username, database and password connect and print the database's clock%s" % (pool, "" if code == 0 else ": " + (err or out)[-300:]))
            (folder / ".env").write_text(through.replace(":" + through.split(":")[2].split("@")[0] + "@", ":not-the-password@") + "\n", encoding="utf8")
            code, out, err = run(run_it, folder)
            check(code != 0, "%s: through it, a wrong password is still refused" % pool)
            server.close()
        pick("Pooler", "Session pooler")
        pick("Connect with", "Address")
        page.wait_for_timeout(300)
        picture(page, "connect-database-device.png")

        print("Database, how the password is forgotten")
        pick("Connect with", "Address")
        with_password()
        dialog.get_by_role("button", name="Exclude from copies").click()
        check("[YOUR-PASSWORD]" in copied(URI) and include.count() == 1, "Exclude from copies takes it out of what is copied")
        with_password()
        dialog.get_by_role("tab", name="App code").click()
        dialog.get_by_role("tab", name="Database").click()
        dialog.get_by_role("radiogroup", name="Pooler").wait_for()
        check(include.count() == 1 and "[YOUR-PASSWORD]" in copied(URI), "leaving the Database part forgets the password")
        with_password()
        page.wait_for_timeout(80000)
        still = show.count() == 1 and "[YOUR-PASSWORD]" not in copied(URI)
        page.wait_for_timeout(12000)
        check(still and include.count() == 1 and "[YOUR-PASSWORD]" in copied(URI), "left alone, the password is still there after 80 seconds and forgotten after 92")

        print("Database, opened by its own address")
        page.goto(mirror.overview + "&connect=database&pool=transaction")
        dialog.get_by_role("radiogroup", name="Pooler").wait_for()
        check(dialog.get_by_role("tab", selected=True).inner_text() == "Database" and chosen("Pooler") == "Transaction pooler" and (":%d/postgres" % transaction_port) in shown(URI), "the address for the Transaction pooler opens Database on it")
        page.goto(mirror.overview + "&connect=database&pool=session")
        dialog.get_by_role("radiogroup", name="Pooler").wait_for()
        check(chosen("Pooler") == "Session pooler" and (":%d/postgres" % session_port) in shown(URI), "and the one for the Session pooler opens it on that")
        # Escape closes the dialog once the dialog has the keyboard, and the
        # address is cleaned a moment later: wait for each, not a fixed time.
        page.wait_for_function("document.querySelector('[role=dialog]')?.contains(document.activeElement)", timeout=5000)
        page.keyboard.press("Escape")
        try:
            page.wait_for_url(mirror.overview, timeout=5000)
            page.get_by_role("dialog").wait_for(state="detached", timeout=5000)  # it fades out
        except Exception:
            pass
        check(page.url == mirror.overview and page.get_by_role("dialog").count() == 0, "closing it takes both extras out of the address (%s, %d open)" % (page.url.replace(mirror.overview, "") or "clean", page.get_by_role("dialog").count()))
        page.locator(".header-connect").click()
        dialog.get_by_role("tab", name="Overview").wait_for()

        print("AgentX")
        dialog.get_by_role("tab", name="AgentX").click()
        dialog.get_by_role("heading", name="Give it this project's tools").wait_for()
        page.wait_for_timeout(300)
        picture(page, "connect-agent.png")
        add = dialog.locator('[data-sample="AgentX"] code').nth(0).inner_text()
        skill = dialog.locator('[data-sample="AgentX"] code').nth(1).inner_text()
        check(dialog.locator('[data-sample="Terminal"] code').first.inner_text() == "pip install agentx-dev", "it installs AgentX by its own name")
        rows = dialog.locator("ul").first.locator("li").all_inner_texts()
        check(len(rows) == 7 and sum("Only looks" in r for r in rows) == 6 and sum("Asks you first" in r for r in rows) == 1, "seven tools listed: six only look, one asks first")
        agent_code = copied("agent.py")
        url = mirror.home + "/mcp/" + ref
        check(add.endswith(" " + url) and str(BASE) not in dialog.inner_text(), "the AgentX command names the tools' web address, and nothing names a folder on this computer")
        check("upabase" not in dialog.inner_text(), "nothing in this part names the upstream product")

        def make_key(looking):
            """Make a key on the Connect tab, as a person would, and read it."""
            box = dialog.get_by_label("Looking only")
            box.check() if looking else box.uncheck()
            dialog.get_by_label("Key name").fill("connect check" + (" (looking)" if looking else ""))
            dialog.get_by_role("button", name="Make key").click()
            shown = dialog.get_by_text("Copy the key now").locator("xpath=..")
            shown.wait_for()
            key = shown.locator("span.font-mono").inner_text().strip()
            dialog.get_by_role("button", name="Done").click()
            return key

        full_key, looking_key = make_key(False), make_key(True)
        listed = dialog.get_by_text("Who can use these tools now").locator("xpath=..").inner_text()
        check(full_key.startswith("velte_agent_") and looking_key.startswith("velte_agent_") and "Can change" in listed and "Looks only" in listed, "two keys made on the tab, one that may change and one that only looks")

        # What AgentX itself makes of the command and the skill.
        try:
            from agentx_dev.cli.commands import _words
            from agentx_dev.cli.mcp import ServerConfig, valid_name, tool_kind
            from agentx_dev import MCPClient
            from agentx_dev.Skills import Inspect

            agentx = True
        except ImportError:
            agentx = False
            print("      (agentx_dev is not installed for this Python; what AgentX itself makes of the command and the skill was not checked)")
        if agentx:
            words = _words(add[len("/mcp "):])
            config = ServerConfig(words[1], "http", url=words[2]) if words[0] == "add" and len(words) == 3 else None
            check(config is not None and valid_name(config.name) and config.url == url, "AgentX reads the command as: server %s at %s" % (config and config.name, config and config.url))

            async def tools_of(key):
                client = await MCPClient.connect_http(url, headers={"Authorization": "Bearer " + key})
                try:
                    wrapped = await client.list_tools()
                    raw = (await client._session.list_tools()).tools
                    status = await client._session.call_tool("project_status", {})
                    return [t.name for t in wrapped], {t.name: tool_kind(t) for t in raw}, status.content[0].text
                finally:
                    await client.close()

            def alone(coroutine):
                with ThreadPoolExecutor(1) as pool:
                    return pool.submit(asyncio.run, coroutine).result()

            wrapped, kinds, status = alone(tools_of(full_key))
            check(len(wrapped) == 7, "AgentX's own MCP client connects with the key and gets %d tools" % len(wrapped))
            check(sorted(k for k, v in kinds.items() if v == "read-only") == sorted(set(kinds) - {"apply_sql"}) and kinds["apply_sql"] == "destructive", "AgentX classes six as read-only (run without asking) and apply_sql as destructive (asks first)")
            check('Project "%s"' % name in status and "11 of 11 services are healthy" in status, "a tool called through it answers about this project")
            wrapped, kinds, _ = alone(tools_of(looking_key))
            check("apply_sql" not in wrapped and len(wrapped) == 6, "with the looking-only key AgentX gets six tools and no way to change")

            for _ in range(2):
                dialog.get_by_role("button", name="End").first.click()
                page.wait_for_timeout(800)
            try:
                alone(tools_of(full_key))
                ended = False
            except BaseException:
                ended = True
            check(ended and "No agent is signed in" in dialog.inner_text(), "ending both keys on the tab stops them")

            link = _words(skill[len("/skills install "):])[0]
            check(link == "https://github.com/VeltTech/VelteBase/tree/main/agentx/velte-project", "the skill command points at the skill's folder in Velte's GitHub repository")
            # That folder is this one, as pushed: AgentX's checks run on it here.
            folder = BASE / "agentx" / "velte-project"
            check((folder / "SKILL.md").is_file(), "the skill's folder has a SKILL.md")
            snap = Inspect.snapshot(folder)
            report = Inspect.scan(snap)
            found = [f.shown() for f in getattr(report, "findings", [])]
            check(not found, "AgentX's own safety scan of the skill finds nothing %s" % found[:3])
            head = (folder / "SKILL.md").read_text(encoding="utf8").split("---")[1]
            skill_name = re.search(r"^name: (.+)$", head, re.M).group(1)
            about = re.search(r"^description: (.+)$", head, re.M).group(1)
            check(re.fullmatch(r"[a-z0-9-]{1,64}", skill_name) is not None and len(about) <= 300, "the skill's name and description fit AgentX's rules (%s, %d characters)" % (skill_name, len(about)))

        compile(agent_code, "agent.py", "exec")
        check(re.search(r'connect_http\(\s*"%s",\s*headers=\{"Authorization": "Bearer " \+ os\.environ\["VELTE_AGENT_KEY"\]\}' % re.escape(url), agent_code) is not None, "the Python example is valid Python and connects to the same address with the key from VELTE_AGENT_KEY")

        print("From the database tools")
        page.keyboard.press("Escape")
        new_script = (BASE / "runtime/studio-brand.js").read_text(encoding="utf8").replace("VELTE_PROJECT_REF", ref)

        def swap(route):
            if route.request.resource_type != "document":
                return route.continue_()
            # The browser adds the tools' sign-in itself; a fetch made here has to carry it.
            basic = base64.b64encode(("%s:%s" % (cfg["DASHBOARD_USERNAME"], cfg["DASHBOARD_PASSWORD"])).encode()).decode()
            answer = route.fetch(headers={**route.request.headers, "authorization": "Basic " + basic})
            body = answer.text()
            swapped.append(answer.status)
            fixed, count = re.subn(r"<script>\s*/\* Velte: added to every page.*?</script>", lambda m: "<script>\n" + new_script + "</script>", body, count=1, flags=re.S)
            if not count:
                swapped.append("no script")
            route.fulfill(response=answer, body=fixed if count else body)

        swapped = []
        context.route(studio + "/**", swap)
        page.goto(mirror.overview)
        page.get_by_role("main").get_by_text(re.compile(r"\d+ of \d+ running")).first.wait_for(timeout=30000)
        page.locator(".project-rail .rail-item", has_text="Authentication").click()
        arrive(studio)
        page.wait_for_timeout(5000)
        for query, part, label in (("?showConnect=true&connectTab=direct", "database", "Database"), ("?showConnect=true&connectTab=framework", "app", "App code"), ("?showConnect=true&connectTab=mcp", "agent", "AgentX"), ("?showConnect=true", "app", "App code")):
            page.goto(studio + "/project/default/auth/users" + query)
            arrive(mirror.home)
            page.get_by_role("dialog").get_by_role("tab", name=label).wait_for()
            on = page.get_by_role("dialog").get_by_role("tab", selected=True).inner_text()
            check(page.url == mirror.overview + "&connect=" + part and on == label, "the tools' address %s opens Velte's screen on %s" % (query, on))
        page.keyboard.press("Escape")
        page.wait_for_timeout(800)
        check(page.url == mirror.overview and page.get_by_role("dialog").count() == 0, "closing it leaves the project's page, without the extra in the address")
        page.reload()
        page.wait_for_timeout(1500)
        check(page.get_by_role("dialog").count() == 0, "and it does not reopen on reload")
        # Studio's own Connect button, wherever a page has one.
        page.get_by_role("main").get_by_text(re.compile(r"\d+ of \d+ running")).first.wait_for(timeout=30000)
        page.locator(".project-rail .rail-item", has_text="Database").first.click()
        arrive(studio)
        page.wait_for_timeout(4000)
        page.reload()  # arriving through a redirect skips this test's stand-in; a reload goes through it
        page.wait_for_timeout(7000)
        check(page.evaluate("[...document.scripts].some(s => s.textContent.includes('connectTab'))"), "(this page of the tools carries the new script)")
        button = page.get_by_role("button", name=re.compile(r"^Connect$"))
        if button.count():
            button.first.click()
            arrive(mirror.home)
            check("&connect=" in page.url, "the tools' own Connect button opens Velte's screen (%s)" % page.url.replace(mirror.home, ""))
        else:
            print("      (no Connect button of the tools' own on that page)")
        context.unroute(studio + "/**")
        check(swapped and set(swapped) == {200}, "(the tools' pages in this test carried the new script: %d pages)" % len(swapped))

        print("On a phone")
        phone = browser.new_context(viewport={"width": 375, "height": 812}, has_touch=True, is_mobile=True, device_scale_factor=2)
        view = phone.new_page()
        mirror.sign_in(view)
        for part, label in (("keys", "Overview"), ("app", "App code"), ("database", "Database"), ("agent", "AgentX")):
            view.goto(mirror.overview + "&connect=" + part)
            box = view.get_by_role("dialog")
            box.get_by_role("tab", name=label).wait_for()
            view.wait_for_timeout(1200)
            wide = view.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1")
            inner = box.evaluate("d => d.scrollWidth > d.clientWidth + 1")
            check(not wide and not inner, "%s fits a phone without sideways scrolling" % label)
            if part == "database":
                box.locator("summary", has_text="Connecting from another device?").click()
                box.locator('[data-sample="Terminal on the other device"]').scroll_into_view_if_needed()
                view.wait_for_timeout(400)
                wide = view.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1")
                inner = box.evaluate("d => d.scrollWidth > d.clientWidth + 1")
                check(not wide and not inner, "and still fits with the part about another device open")
                picture(view, "connect-phone-database-device.png")
            picture(view, "connect-phone-%s.png" % part)
        phone.close()

        check(not errors, "no script or content-security errors %s" % [e[:140] for e in errors][:3])
        browser.close()
finally:
    mirror.close()
print("PROBLEMS: %d" % len(problems))
if problems:
    raise SystemExit(1)
