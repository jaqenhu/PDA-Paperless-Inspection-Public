"""Loopback TLS preflight. No machine trust-store changes, no production database."""
# Keep certificate trust local to this check.

import os
import secrets
import ssl
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine

os.environ["INSPECTION_ENV"] = "test"
from backend.db import engine
from backend.first_admin import initialize


def probe(target, folder):
    cfg = Config("alembic.ini")
    cfg.attributes["target_engine"] = target
    command.upgrade(cfg, "head")
    pwd = secrets.token_urlsafe()
    with target.begin() as db:
        initialize(db, "V", "验证", "verify", "演练", pwd)
        try:
            initialize(db, "W", "验证", "verify2", "演练", pwd)
        except ValueError:
            pass
        else:
            raise AssertionError("initialization repeated")
    key = folder / "tls.key"
    cert = folder / "tls.pem"
    conf = folder / "openssl.cnf"
    conf.write_text("[req]\ndistinguished_name=dn\n[dn]\n", encoding="ascii")
    subprocess.run(
        [
            "openssl",
            "req",
            "-config",
            str(conf),
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        stderr=subprocess.PIPE,
    )
    env = dict(
        os.environ,
        INSPECTION_ENV="production",
        INSPECTION_URL=target.url.render_as_string(hide_password=False),
    )
    url = "https://127.0.0.1:18127"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.api:app",
            "--host",
            "127.0.0.1",
            "--port",
            "18127",
            "--ssl-keyfile",
            str(key),
            "--ssl-certfile",
            str(cert),
            "--no-access-log",
        ],
        env=env,
    )
    try:
        with httpx.Client(
            base_url=url,
            trust_env=False,
            verify=ssl.create_default_context(cafile=str(cert)),
        ) as c:
            for _ in range(50):
                if proc.poll() is not None:
                    raise RuntimeError("HTTPS service exited")
                try:
                    c.get("/healthz").raise_for_status()
                    break
                except httpx.ConnectError:
                    time.sleep(0.25)
            else:
                raise TimeoutError
            try:
                httpx.get(url + "/healthz", trust_env=False)
            except httpx.ConnectError as err:
                assert "CERTIFICATE_VERIFY_FAILED" in str(err)
            else:
                raise AssertionError("Untrusted certificate accepted")
            response = c.post(
                "/api/v1/login",
                json={"login": "verify", "password": pwd},
                headers={"X-Inspection": "1"},
            )
            response.raise_for_status()
            assert all(
                flag in response.headers["set-cookie"].lower()
                for flag in ("secure", "httponly", "samesite=strict")
            )
            assert c.get("/api/v1/me").json()["login"] == "verify"
            assert c.get("/api/v1/me").json()["must_change"]
            c.post(
                "/api/v1/password",
                json={"password": secrets.token_urlsafe()},
                headers={"X-Inspection": "1"},
            ).raise_for_status()
            assert not c.get("/api/v1/me").json()["must_change"]
            print(
                "PASS local TLS trust, untrusted rejection, production cookies and session"
            )
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    name = "inspection_restore_" + uuid4().hex
    target = create_engine(engine.url.set(database=name))
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql("CREATE DATABASE " + name)
        try:
            with TemporaryDirectory(dir=".local") as folder:
                probe(target, Path(folder))
        finally:
            target.dispose()
            conn.exec_driver_sql("DROP DATABASE " + name + " WITH (FORCE)")
