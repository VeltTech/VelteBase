"""Exercise the real Waitress server and worker against a deliberately offline engine."""

import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time

import requests
from sqlalchemy import select

from tests.postgres_pair import free_port
from velte.runtime import BASE
from velte.store import Store, projects


def main():
    with tempfile.TemporaryDirectory(prefix="velte-startup-") as folder:
        root = Path(folder)
        secret = secrets.token_hex(16)
        store = Store(root)
        store.add_user("owner@example.test", secret, "Velte", "owner")
        store.db.dispose()
        port = free_port()
        env = dict(os.environ)
        for name in ("VELTE_CATALOG_URL", "DOCKER_CONTEXT", "DOCKER_TLS_VERIFY"):
            env.pop(name, None)
        # A reserved invalid Docker endpoint. Never touch actual Docker or a user catalog.
        env.update(VELTE_STATE=folder, DOCKER_HOST="tcp://127.0.0.1:0")
        url = f"http://127.0.0.1:{port}"
        client = requests.Session()
        client.trust_env = False
        server = subprocess.Popen(
            [sys.executable, "manage.py", "serve", "--port", str(port)],
            cwd=BASE,
            env=env,
        )
        try:
            for _ in range(80):
                if server.poll() is not None:
                    raise RuntimeError("Console failed to start.")
                try:
                    if client.get(url, timeout=2).status_code == 200:
                        break
                except requests.RequestException:
                    pass
                time.sleep(0.25)
            else:
                raise RuntimeError("Did not receive the built console.")
            client.post(
                url + "/api/login",
                json={"email": "owner@example.test", "password": secret},
                timeout=6,
            ).raise_for_status()
            headers = {
                "X-CSRF-Token": client.get(url + "/api/session", timeout=5).json()[
                    "csrf"
                ],
                "Idempotency-Key": secrets.token_hex(10),
            }
            data = client.get(url + "/api/overview", timeout=16).json()
            assert (
                data["host"]["worker"]
                and not data["host"]["docker"]
                and not data["projects"]
            )
            result = client.post(
                url + "/api/projects",
                headers=headers,
                json={"name": "Recovery"},
                timeout=5,
            )
            assert result.status_code == 202
            time.sleep(2)
            item = client.get(
                url + "/api/projects/" + result.json()["ref"], timeout=16
            ).json()
            assert (
                item["state"] == "queued"
                and item["position"] == 1
                and item["host"]["reason"]
            )
        finally:
            client.close()
            server.terminate()
            server.wait(timeout=10)
        store = Store(root)
        with store.db.connect() as con:
            assert con.execute(select(projects.c.name, projects.c.state)).all() == [
                ("Recovery", "queued")
            ]
        store.db.dispose()
        print(
            "Waitress and worker started, no demos created, offline request preserved after shutdown."
        )


if __name__ == "__main__":
    main()
