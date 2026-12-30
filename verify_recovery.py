"""Local preflight. Resets inspection_test only, with random disposable recovery databases."""
# Use only disposable test data: this check resets inspection_test.

import base64
import io
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

os.environ["INSPECTION_ENV"] = "test"
sys.path.insert(0, str(Path(__file__).resolve().parent / "tests"))

from alembic import command
from alembic.config import Config
from openpyxl import load_workbook
from PIL import Image
from sqlalchemy import create_engine
from test_s1 import login
from test_s2 import device, reset_catalog
from test_s3 import call
from test_s5 import api, sample

from backend import archive, backup
from backend.catalog import QR_BASE
from backend.db import engine, one, run
from backend.exports import workbook
from backend.reporting import Query


@contextmanager
def fresh():
    name = "inspection_restore_" + uuid4().hex
    target = create_engine(engine.url.set(database=name))
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.exec_driver_sql("CREATE DATABASE " + name)
        try:
            yield target
        finally:
            target.dispose()
            conn.exec_driver_sql("DROP DATABASE " + name)


def config(target):
    cfg = Config("alembic.ini")
    cfg.attributes["target_engine"] = target
    return cfg


def migration():
    with fresh() as target:
        cfg = config(target)
        command.upgrade(cfg, "005_operations")
        with target.begin() as db:
            run(db, "INSERT INTO workshops VALUES('Z','验证')")
            run(db, "INSERT INTO settings(workshop) VALUES('Z')")
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "005_operations")
        command.upgrade(cfg, "head")
        with target.begin() as db:
            assert (
                one(db, "SELECT backup FROM settings WHERE workshop='Z'")["backup"]
                == {}
            )
    print("PASS isolated 005 -> 007 -> 005 -> 007")


def seed_bulk(db):
    run(
        db,
        """WITH base AS (
      SELECT i.*, r.result FROM inspections i JOIN revisions r ON i.id=r.record
      WHERE i.device='YH-002' LIMIT 1
    ), inserted AS (
      INSERT INTO inspections(workshop,device,inspector,actor,snapshot,submitted,
      calendar_day,production,qualifying,receipt,fingerprint)
      SELECT workshop,device,inspector,actor,snapshot,submitted,calendar_day,production,
      qualifying,gen_random_uuid(),fingerprint FROM base CROSS JOIN generate_series(1,2000)
      RETURNING id, submitted, actor
    ) INSERT INTO revisions(record,rev,at,actor,reason,result)
      SELECT id,1,submitted,actor,'压测',(SELECT result FROM base) FROM inserted""",
    )


def mixed(admin):
    photo = io.BytesIO()
    with Image.open("fixtures/press.png") as pic:
        pic.thumbnail((320, 320))
        pic.convert("RGB").save(photo, "JPEG")
    raw = base64.b64encode(photo.getvalue()).decode()
    devices = [
        QR_BASE + device(admin, code + "-001")["qr"]
        for code in ["YH", "JB", "TH", "ZZ"]
    ]
    clients = [
        login(name)
        for name in (
            "admin",
            "inspect",
            "shift",
            "admin",
            "view",
            "admin",
            "view",
            "admin",
        )
    ]

    def worker(index):
        c = clients[index]
        times = []
        kind = "submit" if index < 4 else "list" if index < 7 else "export"
        for n in range(3 if index == 7 else 15):
            start = time.perf_counter()
            if index < 4:
                data = devices[index]
                ctx = call(c, "scan", {"data": data})
                answers = {
                    "pressure": {"value": "0.61"},
                    "sound": {"value": "正常"},
                    "temp" if index == 0 else "hold": {
                        "value": "65" if index == 0 else "6"
                    },
                }
                if n % 3 == 0:
                    answers["photo"] = {"value": [raw]}
                body = {
                    "data": data,
                    "receipt": str(uuid4()),
                    "context": ctx["context"],
                    "repeat": ctx["repeat"],
                    "answers": answers,
                }
                result = call(c, "submit", body)
                assert result["id"] and call(c, "receipt/" + body["receipt"]) == result
                if not n:
                    assert call(c, "submit", body) == result
            elif index < 7:
                assert api(c, "reports/records", {"size": 100})["total"] >= 2000
            else:
                r = c.post(
                    "ops/export/D",
                    json={"devices": ["YH-001", "JB-001", "TH-001", "ZZ-001"]},
                )
                assert (
                    r.status_code == 200
                    and load_workbook(io.BytesIO(r.content), read_only=True).sheetnames
                )
            times.append(round((time.perf_counter() - start) * 1000, 2))
        return kind, times

    metrics = {}
    with ThreadPoolExecutor(8) as pool:
        for kind, times in pool.map(worker, range(8)):
            metrics.setdefault(kind, []).extend(times)
    for kind, times in metrics.items():
        print(
            kind,
            len(times),
            "p95/ms",
            sorted(times)[int((len(times) - 1) * 0.95 + 0.95)],
        )
    Path(".local/s6-load.json").write_text(json.dumps(metrics))


def report(db):
    data, count = workbook(
        db, "W1", Query(start="2026-11-30", end="2026-12-31", devices=["YH-001"]), "D"
    )
    assert count >= 3
    return [list(sheet.values) for sheet in load_workbook(io.BytesIO(data))]


def rehearse():
    with engine.begin() as db:
        run(db, "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        source = backup.counts(db)
        assert source["inspections"] == 2064
        expected = report(db)
        point = backup.create(db, "manual", "rehearsal")
        row = one(db, "SELECT * FROM backups WHERE label=:l", l=point["label"])
        assert len(row["manifest"]["files"]["frozen"]) == 20
    print("source", source, "internal", point)
    with fresh() as target:
        command.upgrade(config(target), "head")
        backup.apply(target, backup.load(row))
        with target.begin() as db:
            verdict = backup.reconcile(
                source,
                backup.counts(db),
                row["manifest"]["files"],
                backup.snapshot_tables(db),
            )
            assert verdict["ok"] and report(db) == expected
            print("PASS internal", verdict)
    with TemporaryDirectory(dir=".local") as folder, fresh() as target:
        start = time.perf_counter()
        file = archive.export(folder)
        print(
            "archive",
            file["bytes"],
            "bytes",
            round(time.perf_counter() - start, 3),
            "s",
        )
        path = Path(file["path"])
        try:
            archive.export(path)
        except FileExistsError:
            pass
        else:
            raise AssertionError("unwritable target")
        try:
            archive.restore(path, "0" * 64, target)
        except ValueError:
            pass
        else:
            raise AssertionError("bad digest accepted")
        start = time.perf_counter()
        assert archive.restore(path, file["sha256"], target) == source
        print(
            "PASS restored",
            len(archive.SAVED),
            "tables",
            round(time.perf_counter() - start, 3),
            "s",
        )
        try:
            archive.restore(path, file["sha256"], target)
        except ValueError:
            pass
        else:
            raise AssertionError("existing database accepted")
        with target.begin() as db:
            assert report(db) == expected
            assert not one(db, "SELECT 1 FROM sessions")
            assert one(
                db,
                "SELECT nextval('inspections_id_seq') > max(id) AS valid FROM inspections",
            )["valid"]
            img = one(
                db,
                "SELECT result->'values'->'photo'->'value'->>0 AS photo FROM revisions WHERE result->'values'->'photo'->'value'->>0 IS NOT NULL LIMIT 1",
            )
            with Image.open(io.BytesIO(base64.b64decode(img["photo"]))) as pic:
                pic.verify()
            run(db, "INSERT INTO jobs(name,started,ok) VALUES('check',now(),true)")
        print(
            "PASS digest, invalid path, nonempty guard, session exclusion, cross-month XLSX, image and sequence"
        )


if __name__ == "__main__":
    if engine.url.database != "inspection_test" or engine.url.host != "127.0.0.1":
        raise SystemExit("Requires isolated local test DB")
    migration()
    reset_catalog()
    admin = login()
    sample(admin)
    with engine.begin() as db:
        seed_bulk(db)
    mixed(admin)
    rehearse()
