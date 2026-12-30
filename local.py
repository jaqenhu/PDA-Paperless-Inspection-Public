"""Manage the local Windows development cluster without connecting to production."""

import os
import secrets
import subprocess
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent
LOCAL = ROOT / ".local"
BIN = ROOT / "node_modules/@embedded-postgres/windows-x64/native/bin"
PORT = 55438
DATA = LOCAL / "pg"
KEY = LOCAL / "pg.password"


def url(env):
    if env not in ("development", "test"):
        raise ValueError("Only isolated development databases are supported")
    return f"postgresql+psycopg://inspection:{KEY.read_text().strip()}@127.0.0.1:{PORT}/inspection_{env}"


def pg(tool, *args):
    return subprocess.run([BIN / (tool + ".exe"), *args], check=True)


def start():
    LOCAL.mkdir(exist_ok=True)
    if not KEY.exists():
        KEY.write_text(secrets.token_urlsafe(32))
    if not (DATA / "PG_VERSION").exists():
        pg(
            "initdb",
            "-D",
            DATA,
            "-U",
            "inspection",
            "--pwfile",
            KEY,
            "--auth=scram-sha-256",
            "-E",
            "UTF8",
            "--locale=C",
        )
    if subprocess.run(
        [BIN / "pg_ctl.exe", "-D", DATA, "status"], check=False, stdout=subprocess.DEVNULL
    ).returncode:
        pg(
            "pg_ctl",
            "-D",
            DATA,
            "-l",
            LOCAL / "postgres.log",
            "-o",
            f"-h 127.0.0.1 -p {PORT}",
            "-w",
            "start",
        )
    with psycopg.connect(
        dbname="postgres",
        user="inspection",
        password=KEY.read_text().strip(),
        host="127.0.0.1",
        port=PORT,
        autocommit=True,
    ) as conn:
        for name in ["inspection_development", "inspection_test"]:
            if not conn.execute(
                "select 1 from pg_database where datname=%s", (name,)
            ).fetchone():
                conn.execute(f"CREATE DATABASE {name}")


if __name__ == "__main__":
    os.chdir(ROOT)
    if sys.argv[1:] == ["stop"]:
        pg("pg_ctl", "-D", DATA, "-w", "stop")
    else:
        start()
        if sys.argv[1:] == ["serve"]:
            os.environ["INSPECTION_ENV"] = "development"
            os.environ.pop("INSPECTION_URL", None)
            from backend.bootstrap import initialize

            initialize()
            import uvicorn

            uvicorn.run(
                "backend.api:app", host="127.0.0.1", port=8126, access_log=False
            )
