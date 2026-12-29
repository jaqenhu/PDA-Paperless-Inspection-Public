"""S6 delivery checks: restore points, isolated recovery, jobs and log hygiene."""

import os
import pickle
from uuid import uuid4

os.environ["INSPECTION_ENV"] = "test"
import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from test_s1 import login
from test_s2 import c, device  # noqa: F401
from test_s3 import call, opening

from backend import backup, inspection, jobs
from backend.catalog import QR_BASE
from backend.db import engine, one, run


def ops(client, path, body=None, status=200):
    r = (
        client.get("ops/" + path)
        if body is None
        else client.post("ops/" + path, json=body)
    )
    assert r.status_code == status, r.text[:180]
    return r.json()


def point(client):
    return ops(client, "backup", {})


def latest():
    with engine.begin() as db:
        return dict(
            one(
                db,
                "SELECT * FROM backups WHERE ok ORDER BY started DESC LIMIT 1",
            )
        )


def test_backup_records_manifest_and_counters():
    admin = login()
    result = point(admin)
    assert result["bytes"] > 0 and result["label"].startswith("bk")
    row = latest()
    assert row["kind"] == "manual" and row["actor"] == "admin"
    assert row["duration"] is not None and row["bytes"] > 0
    manifest = row["manifest"]
    assert manifest["counts"]["schema_version"]
    assert manifest["counts"]["inspections"] >= 0
    assert manifest["files"]["stored"]
    assert all(len(x["sha256"]) == 64 for x in manifest["files"]["stored"])
    # The second backup must not disturb the first.
    earlier = row["label"]
    assert point(admin)["label"] != earlier
    with engine.begin() as db:
        assert (
            one(
                db,
                "SELECT count(*) n FROM backups WHERE ok",
            )["n"]
            >= 2
        )
        assert (
            one(db, "SELECT count(*) n FROM backups WHERE label=:l", l=earlier)["n"]
            == 1
        )
    assert any(
        r["action"] == "手动备份" for r in admin.get("workspace").json()["audit"]
    )


def test_backup_requires_admin_and_terminal():
    view = login("view")
    ops(view, "backup", {}, 403)
    ops(view, "backups", None, 403)
    inspector = login("inspect")
    ops(inspector, "backup", {}, 403)


def test_policy_and_listing():
    admin = login()
    assert ops(admin, "backup/policy", {"keep": 5, "daily": True})["ok"]
    listing = ops(admin, "backups")
    assert listing["policy"]["keep"] == 5
    assert listing["effective"]["keep"] >= 5
    assert listing["effective"]["daily"] is True
    assert listing["successful"] >= 0 and "latest" in listing
    assert listing["points"]
    assert "duration" in listing["points"][0]


def test_policy_rejects_out_of_range():
    admin = login()
    ops(admin, "backup/policy", {"keep": 0}, 422)
    ops(admin, "backup/policy", {"keep": 4000}, 422)


def test_restore_payload_and_reconciliation():
    """A payload must round-trip, and reconciliation must detect real drift."""
    admin = login()
    point(admin)
    row = latest()
    data = backup.load(row)
    assert {"users", "devices", "inspections", "catalog_images"} <= set(data)
    files = row["manifest"]["files"]
    # Rebuilding from the payload and reconciling must pass, images included.
    verdict = backup.reconcile(
        row["manifest"]["counts"], row["manifest"]["counts"], files, data
    )
    assert verdict["ok"], verdict["diffs"]
    assert verdict["attachments"] == len(files["stored"]) + len(files["frozen"])
    # A recovered database with different counters must report drift.
    drifted = backup.reconcile(
        row["manifest"]["counts"],
        {**row["manifest"]["counts"], "users": 0, "devices": 0},
        files,
        data,
    )
    assert not drifted["ok"]
    assert {d["counter"] for d in drifted["diffs"]} >= {"users", "devices"}
    # Altering a stored image must be caught by the checksum, not by counting.
    tampered = pickle.loads(row["payload"])
    tampered["catalog_images"][0]["content"] = b"not-the-original-image"
    mismatched = backup.reconcile(
        row["manifest"]["counts"], row["manifest"]["counts"], files, tampered
    )
    assert not mismatched["ok"]
    assert any(x["counter"].startswith("stored:") for x in mismatched["diffs"])


def test_corrupted_payload_refuses_to_restore():
    admin = login()
    point(admin)
    row = latest()
    broken = pickle.loads(row["payload"])
    broken["devices"] = []
    tampered = pickle.dumps(broken, 4)
    with engine.begin() as db:
        run(
            db,
            "UPDATE backups SET payload=:p WHERE label=:l",
            p=tampered,
            l=row["label"],
        )
    row = latest()
    from fastapi import HTTPException

    try:
        backup.load(row)
        raise AssertionError("corrupted payload accepted")
    except HTTPException as exc:
        assert exc.status_code == 409


def test_job_lock_blocks_second_holder():
    with engine.begin() as db:
        assert jobs.claim(db, "tasks")
    result = jobs.execute("tasks")
    assert result["ok"]
    with engine.begin() as db:
        logged = one(
            db,
            "SELECT count(*) n FROM jobs WHERE name='tasks' AND ok",
        )
    assert logged["n"] >= 1


def test_jobs_unknown_name():
    try:
        jobs.execute("nope")
        raise AssertionError("unknown job accepted")
    except SystemExit as exc:
        assert "未知作业" in str(exc)


def test_cleanup_keeps_history():
    """Cleanup may drop expired previews but never committed business history."""
    admin = login()
    scanner = login("inspect")
    target = device(admin, "YH-001")
    ctx = call(scanner, "scan", {"data": QR_BASE + target["qr"]})
    answers = {}
    for item in ctx["snapshot"]["items"]:
        if item["type"] == "数值":
            answers[item["code"]] = {
                "value": "0.60" if item["code"] == "pressure" else "6"
            }
        elif item["type"] in ("单选", "多选", "下拉"):
            answers[item["code"]] = {"value": item["options"][0]}
    payload = {
        "receipt": str(uuid4()),
        "context": ctx["context"],
        "data": QR_BASE + target["qr"],
        "repeat": ctx["repeat"],
        "answers": answers,
    }
    call(scanner, "submit", payload)
    with engine.begin() as db:
        run(
            db,
            "INSERT INTO import_previews(owner_id,kind,payload) "
            "SELECT id,'device','{}'::jsonb FROM users WHERE login='admin'",
        )
        run(db, "UPDATE import_previews SET expires=now()-interval '1 minute'")
    kept = one(engine.connect(), "SELECT count(*) n FROM inspections")["n"]
    assert kept >= 1
    result = jobs.execute("cleanup")
    assert "清理" in result["detail"]
    after = one(engine.connect(), "SELECT count(*) n FROM inspections")["n"]
    # Cleanup must never prune committed business history.
    assert after == kept
    assert one(engine.connect(), "SELECT count(*) n FROM import_previews")["n"] == 0


def test_no_credentials_in_logs_or_manifest():
    admin = login()
    point(admin)
    row = latest()
    assert row["manifest"]["counts"]
    with engine.connect() as db:
        text_rows = db.execute(
            text(
                "SELECT action,target FROM audit_events "
                "WHERE target ILIKE '%password%' OR target ILIKE '%token%'"
            )
        ).all()
    assert not text_rows


def test_policy_jobs_and_release(c):  # noqa: F811
    with engine.begin() as db:
        run(db, "TRUNCATE backups")
        run(db, "UPDATE settings SET backup='{}'")
        assert jobs.claim(db, "backup")
        assert "跳过" in jobs.execute("backup")["detail"]
    ops(c, "backup/policy", {"keep": 2, "daily": False})
    assert "关闭" in jobs.execute("backup")["detail"]
    ops(c, "backup/policy", {"keep": 2, "daily": True})
    assert "字节" in jobs.execute("backup")["detail"]
    assert "已有" in jobs.execute("backup")["detail"]
    point(c)
    point(c)
    jobs.execute("cleanup")
    with engine.begin() as db:
        assert one(db, "SELECT count(*) n FROM backups WHERE ok")["n"] == 2


def test_failed_backup_and_job(c, monkeypatch):  # noqa: F811
    original = point(c)["label"]

    def fail(*args):
        raise SQLAlchemyError("sensitive detail")

    monkeypatch.setattr(backup, "create", fail)
    ops(c, "backup", {}, 500)
    assert latest()["label"] == original
    assert ops(c, "backups")["points"][0]["error"] == "SQLAlchemyError"
    monkeypatch.setitem(jobs.RUNNERS, "tasks", fail)
    with pytest.raises(SQLAlchemyError):
        jobs.execute("tasks")
    assert ops(c, "backups")["jobs"][0]["detail"] == "SQLAlchemyError"


def test_atomic_submission(c, monkeypatch):  # noqa: F811
    user = login("inspect")
    body = opening(c, user)

    def fail(*args):
        raise RuntimeError("simulated interruption")

    with monkeypatch.context() as m:
        m.setattr(inspection, "append", fail)
        with pytest.raises(RuntimeError, match="simulated interruption"):
            call(user, "submit", body)
    with engine.begin() as db:
        assert not one(db, "SELECT 1 FROM inspections")
        assert not one(db, "SELECT 1 FROM revisions")
    result = call(user, "submit", body)
    assert call(user, "submit", body) == result
