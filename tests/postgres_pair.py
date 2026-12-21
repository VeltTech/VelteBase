"""Check generated credentials and data separation on two real native PostgreSQL 18 instances.
Run as a regular user with PG_BIN set or with initdb and pg_ctl in PATH."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import psycopg

from velte.runtime import project_env


def binary(name):
    folder = os.environ.get("PG_BIN")
    return str(Path(folder) / name) if folder else shutil.which(name) or name


def initialise(project):
    folder, name, index = project
    folder.mkdir(mode=0o700)
    config = dict(
        line.split("=", 1)
        for line in project_env(
            "", {"id": index, "ref": name, "name": name}
        ).splitlines()
    )
    pwfile = folder / "initial-password"
    pwfile.write_text(config["POSTGRES_PASSWORD"], encoding="ascii")
    pwfile.chmod(0o600)
    try:
        subprocess.run(
            [
                binary("initdb"),
                "-D",
                str(folder / "data"),
                "-U",
                "pilot",
                "-A",
                "scram-sha-256",
                "--pwfile",
                str(pwfile),
                "--encoding=UTF8",
                "--locale=C",
                "--no-sync",
                "-c",
                "max_connections=12",
                "-c",
                "shared_buffers=1MB",
            ],
            check=True,
            timeout=400,
            stdout=subprocess.DEVNULL,
        )
    finally:
        pwfile.unlink()
    return folder, name, config["POSTGRES_PASSWORD"]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    with (
        tempfile.TemporaryDirectory(prefix="velte-pair-") as tmp,
        ExitStack() as cleanup,
    ):
        fixtures = [
            (Path(tmp) / name, name, i)
            for i, name in enumerate(["gallery", "fleet"], 1)
        ]
        with ThreadPoolExecutor(max_workers=2) as pool:
            instances = list(pool.map(initialise, fixtures))
        connections = []
        for folder, name, password in instances:
            port = free_port()
            ctl = [binary("pg_ctl"), "-D", str(folder / "data"), "-w"]
            subprocess.run(
                [
                    *ctl,
                    "-l",
                    str(folder / "postgres.log"),
                    "-o",
                    f"-h 127.0.0.1 -p {port}",
                    "start",
                ],
                check=True,
            )
            cleanup.callback(subprocess.run, [*ctl, "-m", "fast", "stop"], check=True)
            kwargs = dict(
                host="127.0.0.1",
                port=port,
                dbname="postgres",
                user="pilot",
                password=password,
                connect_timeout=4,
                autocommit=True,
            )
            with psycopg.connect(**kwargs) as db:
                db.execute("create table project_marker(name text primary key)")
                db.execute("insert into project_marker values(%s)", (name,))
            connections.append(kwargs)
        for i, settings in enumerate(connections):
            with psycopg.connect(**settings) as db:
                assert db.execute("select name from project_marker").fetchall() == [
                    (instances[i][1],)
                ]
            foreign = {**settings, "password": connections[1 - i]["password"]}
            try:
                with psycopg.connect(**foreign):
                    raise AssertionError("The other project's credential was accepted.")
            except psycopg.OperationalError as exc:
                if "password authentication failed" not in str(exc).lower():
                    raise
        print(
            "Two independent PostgreSQL instances kept distinct rows and rejected the other project's database credential in both directions."
        )


if __name__ == "__main__":
    main()
