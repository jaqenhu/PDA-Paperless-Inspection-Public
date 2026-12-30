"""Smoke test, shipped only in the verification image."""
# Run inside the verification image with the application already running.

import base64
import http.cookiejar
import json
import secrets
import urllib.error
import urllib.request

from backend.db import ENV, engine, one, passwords, run

if ENV != "verification" or engine.url.database != "inspection_verify":
    raise RuntimeError("Verification database required")
secret = secrets.token_urlsafe()
with engine.begin() as db:
    run(db, "INSERT INTO workshops VALUES ('V1','验收车间') ON CONFLICT DO NOTHING")
    run(db, "INSERT INTO settings(workshop) VALUES ('V1') ON CONFLICT DO NOTHING")
    run(
        db,
        """INSERT INTO users(login,name,role,workshop,password_hash,must_change)
        VALUES ('verify','验收员','viewer','V1',:pw,false)
        ON CONFLICT(login) DO UPDATE SET password_hash=excluded.password_hash""",
        pw=passwords.hash(secret),
    )
    print("schema:", one(db, "SELECT version_num FROM alembic_version")["version_num"])
client = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
)


def request(path, body=None):
    req = urllib.request.Request(
        "http://127.0.0.1:8000" + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", "X-Inspection": "1"},
    )
    try:
        with client.open(req, timeout=5) as res:
            return res.status, res.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


assert b"/assets/" in request("/")[1]
assert request("/api/v1/login", {"login": "verify", "password": secret})[0] == 200
assert json.loads(request("/api/v1/workspace")[1])["self"]["role"] == "viewer"
assert request("/api/v1/ops/export/F", {})[0] == 403
assert request("/api/v1/settings", {"idle_minutes": 10})[0] == 403
assert request("/api/v1/logout", {})[0] == 200
assert request("/api/v1/me")[0] == 401
print("PASS static assets, PostgreSQL, login, permission denial, logout")

with engine.begin() as db:
    run(
        db,
        """INSERT INTO users(login,name,role,workshop,password_hash,must_change)
        VALUES ('verifyadmin','验证管理','admin','V1',:pw,false)
        ON CONFLICT(login) DO UPDATE SET password_hash=excluded.password_hash""",
        pw=passwords.hash(secret),
    )
assert request("/api/v1/login", {"login": "verifyadmin", "password": secret})[0] == 200


def catalog(path="", body=None):
    status, content = request("/api/v1/catalog" + path, body)
    assert status == 200, (path, status, content[:150])
    return json.loads(content)


state = catalog()
if not state["devices"]:
    for kind, code, name in [
        ("process", "YH", "压花"),
        ("project", "X", "项目 X"),
        ("project", "Y", "项目 Y"),
    ]:
        if not any(x["code"] == code for x in state["catalog"]):
            catalog("/entity", {"kind": kind, "code": code, "name": name})
    if not state["templates"]:
        sample = request("/api/v1/catalog/sample/form")[1]
        report = catalog("/preview/form", {"data": base64.b64encode(sample).decode()})
        assert report["rows"][0][4] == "设备气压" and not report["errors"]
        catalog("/confirm/" + report["token"], {})
    t = catalog()["templates"][0]
    draft = t["draft"]
    draft["variants"] = {"X": None, "Y": [dict(draft["base"][0], high="0.75")]}
    catalog("/form", {"process": "YH", "form": draft, "rev": t["rev"], "publish": True})
    catalog(
        "/entity",
        {
            "kind": "device",
            "code": "CHECK-001",
            "name": "自动压花机",
            "process": "YH",
            "project": "X",
            "location": "一车间",
        },
    )
entity = catalog()["devices"][0]
assert entity["name"] == "自动压花机"
for k in ("people", "form", "project", "device"):
    assert request("/api/v1/catalog/sample/" + k)[1].startswith(b"PK")
assert request("/api/v1/catalog/qr/CHECK-001")[1].startswith(b"\x89PNG")
change = {
    "mode": "设备",
    "keys": ["CHECK-001"],
    "project": "Y" if entity["project"] == "X" else "X",
}
token = catalog("/switch", change)["token"]
catalog("/switch", dict(change, token=token))
from backend.catalog import QR_BASE

resolved = catalog("/resolve", {"data": QR_BASE + entity["qr"]})
assert resolved["items"][0]["high"] == ("0.75" if change["project"] == "Y" else "0.60")
assert request("/api/v1/logout", {})[0] == 200
print("PASS S2 catalog, Chinese XLSX, published forms, stable QR and changeover")
assert request("/api/v1/login", {"login": "verifyadmin", "password": secret})[0] == 200
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo


def inspect_call(path, body=None):
    code, raw = request("/api/v1/inspection/" + path, body)
    assert code == 200, (path, code, raw[:170])
    return json.loads(raw)


if not inspect_call("overview")["plans"]:
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    inspect_call(
        "plan?publish=true", {"process": "YH", "effective": today, "mode": "每日"}
    )
ctx = inspect_call("scan", {"data": QR_BASE + entity["qr"]})
key = str(uuid4())
field = ctx["snapshot"]["items"][0]["code"]
payload = {
    "receipt": key,
    "context": ctx["context"],
    "data": QR_BASE + entity["qr"],
    "repeat": ctx["repeat"],
    "answers": {field: {"value": "0.90"}},
}
ack = inspect_call("submit", payload)
assert ack == inspect_call("submit", payload) == inspect_call("receipt/" + key)
path = "records/" + str(ack["id"])
assert inspect_call(path)["findings"]
inspect_call(
    path + "/edit",
    {"answers": {field: {"value": "0.50"}}, "reason": "复测更正", "rev": 1},
)
detail = inspect_call(path)
assert detail["rev"] == 2 and detail["findings"][0]["retired"] == 2
report = inspect_call("overview")
assert report["records"][0]["status"] == "正常"
assert report["stats"]["done"] >= 1 and ctx["snapshot"]["task"]
assert "samples" not in report
from datetime import datetime
from io import BytesIO
from zoneinfo import ZoneInfo

from openpyxl import load_workbook

today = str(datetime.now(ZoneInfo("Asia/Shanghai")).date())
dates = {"start": today, "end": today, "natural": True}
assert json.loads(request("/api/v1/ops/reports/dashboard", dates)[1])["records"]
assert request("/api/v1/ops/reports/issues", dates)[0] == 200
for mode in ("D", "F"):
    status, content = request("/api/v1/ops/export/" + mode, dates)
    assert status == 200 and load_workbook(BytesIO(content)).sheetnames
assert request("/api/v1/ops/backup", {})[0] == 200
from backend import jobs

assert all(jobs.execute(job)["ok"] for job in jobs.JOBS)
assert json.loads(request("/api/v1/ops/backups")[1])["points"]
print("PASS S6 manual backup, jobs and listing")
print("PASS S5 dashboard, findings, XLSX D/F and viewer export denial")
assert request("/api/v1/logout", {})[0] == 200
print("PASS S3 scan, inspection, receipt, correction, finding, history and schedule")

from backend.db import digest

key = secrets.token_urlsafe(32)
with engine.begin() as db:
    run(
        db,
        """INSERT INTO terminals(label,key_hash,workshop) VALUES ('VERIFY-PDA',:key,'V1')
        ON CONFLICT(label) DO UPDATE SET enabled=true,key_hash=excluded.key_hash""",
        key=digest(key),
    )
assert (
    request(
        "/api/v1/login",
        {
            "login": "verifyadmin",
            "password": secret,
            "client": "pda",
            "terminal_key": key,
        },
    )[0]
    == 200
)
tid = json.loads(request("/api/v1/me")[1])["terminal_id"]
assert tid and "plans" not in inspect_call("overview")
opened = inspect_call("scan", {"data": payload["data"]})
assert opened["snapshot"]["terminal"] == tid
payload.update(receipt=str(uuid4()), context=opened["context"], repeat=opened["repeat"])
result = inspect_call("submit", payload)
assert inspect_call("receipt/" + payload["receipt"]) == result
with engine.begin() as db:
    run(db, "UPDATE terminals SET enabled=false WHERE id=:id", id=tid)
assert request("/api/v1/inspection/overview")[0] == 401
print("PASS S4 terminal binding, scan, repeat, receipt and revocation")

from tempfile import TemporaryDirectory

from sqlalchemy import create_engine

from backend import archive

target = "inspection_restore_" + uuid4().hex
with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
    conn.exec_driver_sql("CREATE DATABASE " + target)
    recovered = create_engine(engine.url.set(database=target))
    try:
        with TemporaryDirectory() as folder:
            file = archive.export(folder)
            restored = archive.restore(file["path"], file["sha256"], recovered)
            assert restored["inspections"] and restored["revisions"]
            print("PASS S6 Linux standalone restore", restored)
    finally:
        recovered.dispose()
        conn.exec_driver_sql("DROP DATABASE " + target)
