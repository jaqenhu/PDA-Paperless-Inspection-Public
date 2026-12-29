"""Scoped PC operations, export authorization and notification snapshots."""

import asyncio
import base64
import io
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Response
from fastapi.responses import StreamingResponse
from PIL import Image
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .catalog import encode, lock, require
from .db import BUSINESS_ROW, engine, one, rows, run
from .exports import workbook
from .reporting import Query, dashboard, query


class Options(BaseModel):
    company: str = Field(default="", max_length=50)
    title: str = Field(default="设备巡检", min_length=1, max_length=18)
    logo: str = Field(default="", max_length=1400000)
    minutes: int = Field(default=10, ge=1, le=120)
    photos: int = Field(default=20, ge=1, le=20)
    photoKb: int = Field(default=2048, ge=64, le=2048)
    voice: bool = False


class Grant(BaseModel):
    login: str
    enabled: bool


def pulse(db, w):
    return dict(
        one(
            db,
            f"""SELECT coalesce(json_agg(f.id ORDER BY f.id) FILTER (WHERE retired IS NULL AND handled_at IS NULL),'[]') ids,
        count(*) total,count(retired) retired,count(handled_at) handled FROM findings f JOIN inspections i ON f.record=i.id WHERE {BUSINESS_ROW} AND i.workshop=:w""",
            w=w,
        )
    )


def snapshot(sid, w):
    with engine.connect() as db:
        if not one(
            db,
            """SELECT 1 FROM sessions s JOIN users u ON s.user_id=u.id JOIN settings c ON c.workshop=u.workshop
        WHERE s.id=:sid AND u.workshop=:w AND u.enabled AND u.role IN ('admin','viewer') AND s.revoked_at IS NULL
        AND s.created_at>now()-interval '12 hours' AND s.last_seen>now()-c.idle_minutes*interval '1 minute'""",
            sid=sid,
            w=w,
        ):
            return None
        return pulse(db, w)


def register(app, transaction, identity, admin, log):
    router = APIRouter(prefix="/api/v1/ops")

    def pc(user=Depends(identity)):
        require(
            not user["terminal_id"] and user["role"] in ("admin", "viewer"),
            "无管理端查看权限",
            403,
        )
        return user

    view = Depends(pc)
    manager = Depends(admin)
    tx = Depends(transaction, scope="function")

    @router.get("/filters")
    def filters(u=view, db=tx):
        w = u["workshop"]
        return {
            "devices": rows(
                db,
                "SELECT code,name,process FROM devices WHERE workshop=:w ORDER BY code",
                w=w,
            ),
            "catalog": rows(
                db,
                "SELECT kind,code,name FROM catalog WHERE workshop=:w AND kind IN ('process','project') ORDER BY code",
                w=w,
            ),
            "users": rows(
                db,
                "SELECT id,name,login,role,can_export FROM users WHERE workshop=:w ORDER BY login",
                w=w,
            ),
            "shifts": [
                r["name"]
                for r in rows(
                    db,
                    f"SELECT DISTINCT snapshot->>'shift' name FROM inspections i WHERE {BUSINESS_ROW} AND workshop=:w",
                    w=w,
                )
            ],
        }

    @router.post("/reports/{kind}")
    def reports(
        kind: Literal["records", "issues", "dashboard"], q: Query, u=view, db=tx
    ):
        w = u["workshop"]
        if kind == "dashboard":
            require(q.start and q.end and q.start <= q.end, "请选择日期范围")
            lock(db, w)
            return dashboard(db, w, q, datetime.now(UTC))
        return query(db, w, q, kind == "issues")

    @router.post("/export/{mode}")
    def export(mode: Literal["A", "B", "C", "D", "E", "F"], q: Query, u=view, db=tx):
        require(u["role"] == "admin" or u["can_export"], "导出权限未开启", 403)
        content, count = workbook(db, u["workshop"], q, mode)
        log(
            db,
            u,
            "导出 Excel " + mode,
            f"{count} 条 · {q.start or '起始'} 至 {q.end or '当前'}",
        )
        return Response(
            content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="inspection-{mode}.xlsx"'
            },
        )

    @router.post("/grant")
    def grant(p: Grant, u=manager, db=tx):
        require(
            one(
                db,
                "UPDATE users SET can_export=:v WHERE workshop=:w AND login=:l AND role='viewer' RETURNING id",
                v=p.enabled,
                w=u["workshop"],
                l=p.login,
            ),
            "请选择同车间只读用户",
        )
        log(db, u, "授权导出" if p.enabled else "撤销导出", p.login)
        return {"ok": True}

    @router.post("/settings")
    def settings(p: Options, u=manager, db=tx):
        require(p.title.strip(), "系统名不能为空")
        data = p.model_dump()
        if p.logo and p.logo != u["options"].get("logo"):
            try:
                with Image.open(
                    io.BytesIO(base64.b64decode(p.logo, validate=True)),
                    formats=["PNG", "JPEG"],
                ) as im:
                    require(im.width * im.height <= 4000000, "图片过大")
                    im.thumbnail((180, 180))
                    buf = io.BytesIO()
                    im.convert("RGBA").save(buf, "PNG")
                    data["logo"] = base64.b64encode(buf.getvalue()).decode()
            except (ValueError, OSError, Image.DecompressionBombError) as exc:
                from fastapi import HTTPException

                raise HTTPException(422, "请使用 PNG 或 JPEG") from exc
        w = u["workshop"]
        lock(db, w)
        old = one(db, "SELECT options FROM settings WHERE workshop=:w", w=w)["options"]
        run(
            db,
            "UPDATE settings SET options=CAST(:value AS jsonb) WHERE workshop=:w",
            value=encode(data),
            w=w,
        )
        changes = [
            k if k == "logo" else f"{k}={v}" for k, v in data.items() if old.get(k) != v
        ]
        log(db, u, "更新车间设置", "、".join(changes))
        return {"ok": True}

    @router.get("/pulse")
    def poll(u=view, db=tx):
        return pulse(db, u["workshop"])

    @router.get("/events")
    def events(u=view):
        async def stream():
            prev = None
            while True:
                msg = await run_in_threadpool(snapshot, u["session_id"], u["workshop"])
                if msg is None:
                    yield "event: locked\ndata: {}\n\n"
                    break
                yield (
                    ("data: " + encode(msg) + "\n\n")
                    if msg != prev
                    else ": keepalive\n\n"
                )
                prev = msg
                await asyncio.sleep(2)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"X-Accel-Buffering": "no"},
        )

    app.include_router(router)
