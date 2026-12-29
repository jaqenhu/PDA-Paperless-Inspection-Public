import os

os.environ["INSPECTION_ENV"] = "test"
import secrets

import pytest
from fastapi.testclient import TestClient

from backend.api import app
from backend.bootstrap import initialize
from backend.db import engine, run

assert engine.url.database == "inspection_test"
keys = initialize()


@pytest.fixture(autouse=True)
def fixtures():
    with engine.begin() as db:
        run(db, "TRUNCATE users,terminals,sessions,audit_events")
        run(db, "UPDATE settings SET idle_minutes=30")
    initialize()


def client():
    return TestClient(
        app, base_url="http://testserver/api/v1/", headers={"X-Inspection": "1"}
    )


def login(name="admin", **extra):
    c = client()
    res = c.post("login", json={"login": name, "password": keys[name], **extra})
    assert res.status_code == 200, res.text
    return c


def test_roles():
    assert TestClient(app).get("/healthz").json() == {"status": "ok"}
    c = login("view")
    assert "people" not in c.get("workspace").json()
    assert c.post("settings", json={"idle_minutes": 5}).status_code == 403
    a = login()
    assert any(not r["ok"] for r in a.get("workspace").json()["audit"])
    assert a.post("logout").is_success
    assert a.get("workspace").status_code == 401


def test_scope():
    a = login()
    b = login("other")
    uid = b.get("me").json()["id"]
    assert "other" not in a.get("workspace").text
    assert a.post(f"users/{uid}/disable").status_code == 403
    assert b.get("me").is_success


def test_disable_and_revoke():
    a = login()
    c = login("inspect")
    info = c.get("me").json()
    assert a.post("sessions/" + info["session_id"] + "/revoke").is_success
    assert c.get("me").status_code == 401
    c = login("inspect")
    assert a.post("users/" + info["id"] + "/disable").is_success
    assert c.get("me").status_code == 401
    assert (
        c.post(
            "login", json={"login": "inspect", "password": keys["inspect"]}
        ).status_code
        == 401
    )


def test_terminal():
    a = login()
    assert (
        client()
        .post(
            "login",
            json={"login": "inspect", "password": keys["inspect"], "client": "pda"},
        )
        .status_code
        == 403
    )
    k = a.post("terminals", json={"label": "TEST-02"}).json()["secret"]
    p = login("inspect", client="pda", terminal_key=k)
    t = p.get("me").json()["terminal_id"]
    q = login("shift", client="pda", terminal_key=k)
    assert p.get("me").status_code == 401
    assert a.post("terminals/" + t + "/disable").is_success
    assert q.get("me").status_code == 401
    assert a.post("terminals/" + t + "/unbind").is_success
    assert a.post("terminals/" + t + "/enable").status_code == 400
    assert k not in a.get("workspace").text


def test_batch():
    a = login()
    m = {"name": "试用", "login": "demo", "role": "viewer"}
    assert a.post("users", json=[m, m]).status_code == 409
    pw = a.post("users", json=[m]).json()["secret"].split()[1]
    c = client()
    assert c.post("login", json={"login": "demo", "password": pw}).is_success
    assert c.get("workspace").status_code == 403
    assert c.post("password", json={"password": secrets.token_urlsafe()}).is_success
    assert c.get("workspace").is_success
    assert pw not in a.get("workspace").text


def test_idle():
    c = login()
    assert c.post("settings", json={"idle_minutes": 2}).is_success
    with engine.begin() as db:
        run(db, "UPDATE sessions SET last_seen=now()-interval '3 minutes'")
    assert c.get("me").status_code == 401


def test_csrf_and_errors():
    assert TestClient(app).post("/api/v1/logout").status_code == 403
    c = client()
    assert (
        c.post("login", json={"login": "admin", "password": "invalid"}).status_code
        == 401
    )
    secret = secrets.token_urlsafe()
    assert secret not in c.post("login", json={"password": secret}).text
    assert c.get("me").status_code == 401
