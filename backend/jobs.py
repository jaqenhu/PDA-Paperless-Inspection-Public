"""Scheduled jobs entry point. One lock holder runs per job per database.

Usage: ``python -m backend.jobs [tasks|backup|cleanup]``. Runs the same backend
package as the web service; no separate deployment artefact is required.
"""

import json
import sys
from datetime import UTC, datetime

from sqlalchemy import text

from .db import engine, one, rows, run
from .schedule import generate

JOBS = ("tasks", "backup", "cleanup")


def claim(db, name):
    """Advisory lock per job name. Returns False when another holder is active."""
    got = one(
        db,
        "SELECT pg_try_advisory_xact_lock(hashtext(:name)) AS got",
        name="inspection-job:" + name,
    )
    return bool(got["got"]) if got else False


def record(name, started, ok, detail, owner=""):
    with engine.begin() as db:
        run(
            db,
            """INSERT INTO jobs(name,started,finished,duration,ok,detail,owner)
            VALUES(:name,:started,clock_timestamp(),
            extract(epoch from (clock_timestamp()-:started)),
            :ok,:detail,:owner)""",
            name=name,
            started=started,
            ok=ok,
            detail=detail[:400],
            owner=owner,
        )


def run_tasks(now):
    """Generate task windows and roll missed checks forward, per workshop."""
    from .catalog import lock

    made = 0
    with engine.begin() as db:
        shops = [r["id"] for r in rows(db, "SELECT id FROM workshops")]
        for shop in shops:
            lock(db, shop)
            before = one(db, "SELECT count(*) n FROM tasks WHERE workshop=:w", w=shop)[
                "n"
            ]
            generate(db, shop, now)
            made += (
                one(db, "SELECT count(*) n FROM tasks WHERE workshop=:w", w=shop)["n"]
                - before
            )
    return f"{len(shops)} 车间 · 新增任务 {made}"


def run_backup(now):
    """Register a daily restore point in one transaction."""
    from .backup import create

    with engine.begin() as db:
        run(db, "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        if not policy(db)["daily"]:
            return "每日备份已关闭"
        if one(
            db,
            """SELECT 1 FROM backups WHERE ok AND kind='daily'
          AND (started AT TIME ZONE 'Asia/Shanghai')::date =
              (CAST(:now AS timestamptz) AT TIME ZONE 'Asia/Shanghai')::date""",
            now=now,
        ):
            return "今日已有每日恢复点"
        result = create(db, "daily", "jobs")
    return f"{result['label']} · {result['bytes']} 字节 · {result['seconds']} 秒"


def policy(db):
    return one(
        db,
        """SELECT coalesce(max((backup->>'keep')::int),30) AS keep,
        coalesce(bool_or((backup->>'daily')::boolean),true) AS daily FROM settings""",
    )


def run_cleanup(now):
    """Drop expired import previews only. Business history is never pruned."""
    with engine.begin() as db:
        removed = db.execute(
            text("DELETE FROM import_previews WHERE expires<:now"), {"now": now}
        ).rowcount
        run(
            db,
            """DELETE FROM backups WHERE ok AND id IN (SELECT id FROM backups
            WHERE ok ORDER BY started DESC,id DESC OFFSET :keep)""",
            keep=policy(db)["keep"],
        )
    return f"清理过期预览 {removed} 条"


RUNNERS = {"tasks": run_tasks, "backup": run_backup, "cleanup": run_cleanup}


def execute(name):
    """Run one job under its lock and always record the outcome."""
    if name not in RUNNERS:
        raise SystemExit(f"未知作业：{name}。可选 {'/'.join(JOBS)}")
    now = datetime.now(UTC)
    with engine.begin() as db:
        if not claim(db, name):
            return {"name": name, "ok": True, "detail": "已有实例运行，本次跳过"}
        try:
            detail = RUNNERS[name](now)
        except Exception as exc:
            record(name, now, False, type(exc).__name__)
            raise
        record(name, now, True, detail)
        return {"name": name, "ok": True, "detail": detail}


def daily():
    """Run every job once, used by a scheduler and by the daily job entry."""
    results = []
    for name in JOBS:
        try:
            results.append(execute(name))
        except Exception as exc:  # noqa: BLE001 - isolate scheduler failures
            results.append({"name": name, "ok": False, "error": type(exc).__name__})
    return results


if __name__ == "__main__":
    requested = sys.argv[1:] or list(JOBS)
    for item in requested:
        print(json.dumps(execute(item), ensure_ascii=False))
