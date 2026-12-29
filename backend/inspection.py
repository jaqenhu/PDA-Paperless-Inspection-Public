"""Atomic inspection commands and historical views."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .catalog import QR_BASE, encode, find, lock, require, resolve, usable
from .db import BUSINESS_ROW, ENV, digest, one, rows, run
from .judge import judge
from .schedule import Plan, generate, state, summary


class Scan(BaseModel):
    data: str = Field(max_length=1024)
    makeup: int | None = None


class Submit(Scan):
    context: str
    receipt: UUID
    answers: dict
    repeat: int | None = None
    collected: datetime | None = None


class Revision(BaseModel):
    rev: int
    reason: str = Field(max_length=500)
    answers: dict


class Note(BaseModel):
    reason: str = Field(max_length=500)


class Pause(Note):
    device: str
    until: datetime


def clock():
    return datetime.now(UTC)


def begin(db, u):
    w = u["workshop"]
    lock(db, w)
    now = clock()
    return w, now, generate(db, w, now)


def can_scan(u):
    require(
        u["role"] != "viewer"
        and (u["terminal_id"] or ENV in ("development", "test", "verification")),
        "请使用已授权终端",
        403,
    )


def context(db, u, data, w, now, plans):
    require(data.data.startswith(QR_BASE), "非本系统设备码")
    d = one(
        db,
        """SELECT code,name,process,project,location,state,line,rev FROM devices
        WHERE workshop=:w AND qr::text=:q""",
        w=w,
        q=data.data[len(QR_BASE) :],
    )
    require(d and d["state"] == "在用", "设备不可用或不在本车间")
    code = d["code"]
    form = resolve(db, w, d["process"], d["project"])
    for item in form["items"]:
        if item["type"] == "图片":
            item["count"] = min(item["count"], u["options"].get("photos", 20))
            item["maxKb"] = u["options"].get("photoKb", 2048)
    pid, p = plans.get(
        d["process"],
        (None, Plan(process=d["process"], mode="不排班次任务", effective=now.date())),
    )
    natural, production, shift = p.stamp(now)
    current = one(
        db,
        """SELECT id FROM tasks WHERE device=:d AND starts<=:n AND ends>:n AND process=:process""",
        d=code,
        process=d["process"],
        n=now,
    )
    task = current["id"] if current else None
    if data.makeup is not None:
        require(
            one(
                db,
                "SELECT id FROM tasks WHERE device=:d AND id=:i AND missed AND completed IS NULL AND pause IS NULL AND process=:p",
                d=code,
                i=data.makeup,
                p=d["process"],
            ),
            "补检任务状态已变化",
            409,
        )
        task = data.makeup
    last = one(
        db,
        f"""SELECT i.submitted,i.actor,r.result->>'status' status FROM inspections i JOIN revisions r
        ON i.id=r.record AND i.rev=r.rev WHERE {BUSINESS_ROW} AND device=:d ORDER BY i.id DESC LIMIT 1""",
        d=code,
    )
    duplicate = one(
        db,
        f"""SELECT id FROM inspections i WHERE {BUSINESS_ROW} AND device=:d AND
        (task=:t OR (task IS NULL AND CAST(:t AS bigint) IS NULL AND production=:day))
        ORDER BY id DESC LIMIT 1""",
        d=code,
        t=task,
        day=production,
    )
    process_name = find(db, w, "process", d["process"])["name"]
    snap = dict(
        d,
        **form,
        task=task,
        plan=pid,
        shift=shift,
        natural=natural.isoformat(),
        production=production.isoformat(),
        zone=p.zone,
        processName=process_name,
        voiceEnabled=u["options"].get("voice", False),
        substitute=bool(u["duty"] and u["duty"] not in (process_name, d["process"])),
        terminal=str(u["terminal_id"] or "local"),
        slot=current["id"] if current else None,
    )
    return {
        "snapshot": snap,
        "context": digest(encode([u["id"], snap])),
        "last": last,
        "repeat": duplicate["id"] if duplicate else None,
        "opened": now,
    }


def append(db, rec, rev, reason, actor, now, result):
    run(
        db,
        """INSERT INTO revisions VALUES(:id,:rev,:now,:actor,:why,CAST(:data AS jsonb))""",
        id=rec,
        rev=rev,
        now=now,
        actor=actor,
        why=reason,
        data=encode(result),
    )
    faults = result["faults"].copy()
    for old in rows(
        db, "SELECT * FROM findings WHERE record=:r AND retired IS NULL", r=rec
    ):
        k = old["code"]
        if faults.get(k) == old["value"]:
            faults.pop(k)
        else:
            run(db, "UPDATE findings SET retired=:v WHERE id=:i", v=rev, i=old["id"])
    for k, v in faults.items():
        run(
            db,
            "INSERT INTO findings(record,code,value,opened) VALUES(:r,:k,CAST(:v AS jsonb),:rev)",
            r=rec,
            k=k,
            v=encode(v),
            rev=rev,
        )
    run(
        db,
        f"""UPDATE tasks SET completed=x.first_at,missed=missed OR (x.first_at IS NULL AND ends<=:n)
        FROM (SELECT min(submitted) first_at FROM inspections i WHERE {BUSINESS_ROW} AND qualifying AND task=
           (SELECT task FROM inspections WHERE id=:r)) x
        WHERE id=(SELECT task FROM inspections WHERE id=:r)""",
        r=rec,
        n=now,
    )


def lookup(db, u, key):
    return one(
        db,
        f"""SELECT i.id,submitted,fingerprint,result->>'status' status,(SELECT count(*) FROM jsonb_object_keys(result->'faults')) faults
        FROM inspections i JOIN revisions r ON r.record=i.id AND r.rev=1
        WHERE {BUSINESS_ROW} AND workshop=:w AND inspector=:uid AND receipt=:k""",
        w=u["workshop"],
        uid=u["id"],
        k=key,
    )


def receipt(row):
    return {k: row[k] for k in ("id", "submitted", "status", "faults")}


def accessible(db, u, id):
    r = one(
        db,
        f"SELECT * FROM inspections i WHERE {BUSINESS_ROW} AND id=:i AND workshop=:w",
        i=id,
        w=u["workshop"],
    )
    require(
        r
        and (
            (u["role"] != "inspector" and not u["terminal_id"])
            or r["inspector"] == u["id"]
        ),
        "记录不存在",
        404,
    )
    return r


def register(app, transaction, identity, admin, log):
    router = APIRouter(prefix="/api/v1/inspection")
    session = Depends(identity)
    storage = Depends(transaction, scope="function")
    manager = Depends(admin)

    @router.post("/scan")
    def scan(data: Scan, u=session, db=storage):
        can_scan(u)
        return context(db, u, data, *begin(db, u))

    @router.get("/receipt/{key}")
    def get_receipt(key: UUID, u=session, db=storage):
        row = lookup(db, u, key)
        require(row, "暂无回执", 404)
        return receipt(row)

    @router.post("/submit")
    def submit(data: Submit, u=session, db=storage):
        can_scan(u)
        w, now, plans = begin(db, u)
        fingerprint = digest(encode(data.model_dump()))
        existing = lookup(db, u, data.receipt)
        if existing:
            require(existing["fingerprint"] == fingerprint, "同一请求内容已改变", 409)
            return receipt(existing)
        ctx = context(db, u, data, w, now, plans)
        if ctx["context"] != data.context:
            return {
                "conflict": "设备、项目、模板或周期已变化，请重新核对",
                "current": ctx,
            }
        if data.repeat != ctx["repeat"]:
            return {
                "duplicate": ctx["repeat"],
                "conflict": "本周期已有巡检，是否新增复查？",
            }
        s = ctx["snapshot"]
        result = judge(s["items"], data.answers)
        if data.collected:
            require(
                data.collected.tzinfo and data.collected <= now + timedelta(minutes=5),
                "采集时间无效",
            )
        s["collected"] = data.collected or now
        row = one(
            db,
            """INSERT INTO inspections(workshop,device,inspector,actor,snapshot,submitted,calendar_day,production,
         task,repeat_of,qualifying,receipt,fingerprint) VALUES(:w,:d,:uid,:a,CAST(:s AS jsonb),:n,:nd,:pd,:t,:rep,:q,:key,:f)
         RETURNING id,submitted""",
            w=w,
            d=s["code"],
            uid=u["id"],
            a=u["name"],
            s=encode(s),
            n=now,
            nd=date.fromisoformat(s["natural"]),
            pd=date.fromisoformat(s["production"]),
            t=s["task"],
            rep=data.repeat,
            q=result["qualifying"],
            key=data.receipt,
            f=fingerprint,
        )
        append(db, row["id"], 1, "首次提交", u["login"], now, result)
        log(db, u, "提交巡检", str(row["id"]))
        return receipt(dict(row, status=result["status"], faults=len(result["faults"])))

    @router.get("/records/{id}")
    def detail(id: int, u=session, db=storage):
        r = accessible(db, u, id)
        return {
            "id": id,
            "snapshot": r["snapshot"],
            "actor": r["actor"],
            "submitted": r["submitted"],
            "rev": r["rev"],
            "editable": u["role"] == "admin"
            or (
                u["id"] == r["inspector"]
                and clock()
                < r["submitted"] + timedelta(minutes=u["options"].get("minutes", 10))
            ),
            "revisions": rows(
                db, "SELECT * FROM revisions WHERE record=:i ORDER BY rev DESC", i=id
            ),
            "findings": rows(
                db, "SELECT * FROM findings WHERE record=:i ORDER BY id", i=id
            ),
        }

    @router.post("/records/{id}/edit")
    def edit(id: int, data: Revision, u=session, db=storage):
        require(u["role"] != "viewer" and data.reason.strip(), "更正需有效权限及原因")
        _, now, _ = begin(db, u)
        r = accessible(db, u, id)
        require(
            u["role"] == "admin"
            or now
            < r["submitted"] + timedelta(minutes=u["options"].get("minutes", 10)),
            "已超过更正时限，请联系管理员",
            403,
        )
        require(r["rev"] == data.rev, "记录已更新，请重新核对", 409)
        result = judge(r["snapshot"]["items"], data.answers)
        run(
            db,
            "UPDATE inspections SET rev=rev+1,qualifying=:q WHERE id=:i",
            i=id,
            q=result["qualifying"],
        )
        append(db, id, data.rev + 1, data.reason, u["login"], now, result)
        log(db, u, "更正巡检", str(id))
        return {"id": id, "rev": data.rev + 1}

    @router.post("/handle/{id}")
    def handle(id: int, data: Note, u=manager, db=storage):
        require(data.reason.strip(), "请填写处理说明")
        lock(db, u["workshop"])
        require(
            one(
                db,
                f"""UPDATE findings f SET handled_at=now(),handled_by=:a,note=:why FROM inspections i
          WHERE {BUSINESS_ROW} AND i.id=f.record AND i.workshop=:w AND f.id=:id AND retired IS NULL AND handled_at IS NULL RETURNING f.id""",
                a=u["login"],
                why=data.reason,
                w=u["workshop"],
                id=id,
            ),
            "异常状态已改变",
            409,
        )
        log(db, u, "处理异常", str(id))
        return {"id": id}

    @router.get("/overview")
    def overview(month: str = "", natural: bool = False, u=session, db=storage):
        w, now, plans = begin(db, u)
        require(
            not month
            or (
                len(month) == 7
                and month[:4].isdigit()
                and month[4] == "-"
                and month[5:].isdigit()
            ),
            "月份格式错误",
        )
        records = rows(
            db,
            f"""SELECT i.id,device,i.actor,i.inspector=:uid mine,submitted,calendar_day,production,snapshot-'items' info,repeat_of,i.rev,
          EXISTS(SELECT 1 FROM findings f WHERE f.record=i.id AND retired IS NULL AND handled_at IS NULL) pending,
          r.result->>'status' status FROM inspections i JOIN revisions r ON r.record=i.id AND r.rev=i.rev
          WHERE {BUSINESS_ROW} AND workshop=:w AND (:all OR inspector=:uid) AND (:m='' OR to_char(CASE WHEN :natural THEN calendar_day ELSE production END,'YYYY-MM')=:m)
          ORDER BY i.id DESC""",
            w=w,
            all=u["role"] != "inspector" and not u["terminal_id"],
            uid=u["id"],
            natural=natural,
            m=month,
        )
        tasks = rows(
            db,
            """SELECT t.*,d.name,s.config->'zone' zone,EXISTS(SELECT 1 FROM pauses p WHERE p.device=t.device AND p.starts<=:n AND p.ends>:n) paused
          FROM tasks t JOIN schedules s ON t.plan=s.id JOIN devices d ON t.device=d.code WHERE t.workshop=:w AND (:m='' OR to_char(t.production,'YYYY-MM')=:m)
          ORDER BY ends DESC""",
            w=w,
            n=now,
            m=month,
        )
        tasks = [dict(t, status=state(t, now)) for t in tasks]
        out = {"records": records, "tasks": tasks, "stats": summary(tasks), "now": now}
        for code, (_, plan) in plans.items():
            if u["duty"] in (code, find(db, w, "process", code)["name"]):
                out["dutyShift"] = plan.stamp(now)[2]
                out["zone"] = plan.zone
                break
        if u["role"] == "admin" and not u["terminal_id"]:
            out.update(
                plans=rows(
                    db,
                    "SELECT * FROM schedules WHERE workshop=:w ORDER BY effective DESC",
                    w=w,
                ),
                pauses=rows(
                    db, "SELECT * FROM pauses WHERE workshop=:w AND ends>:n", w=w, n=now
                ),
            )
        if (
            not u["terminal_id"]
            and ENV in ("development", "test")
            and u["role"] != "viewer"
        ):
            out["samples"] = rows(
                db,
                "SELECT code,name,process,:base||qr::text data FROM devices WHERE workshop=:w ORDER BY code",
                base=QR_BASE,
                w=w,
            )
        return out

    @router.post("/plan")
    def plan(data: Plan, publish: bool = False, u=manager, db=storage):
        zone = data.validate_config()
        w, now, _ = begin(db, u)
        usable(db, w, "process", data.process)
        require(data.effective >= now.astimezone(zone).date(), "不能向过去排班")
        at = max(now, data.local(data.effective, datetime.min.time()))
        require(
            not one(
                db,
                "SELECT 1 FROM schedules WHERE workshop=:w AND process=:p AND effective>=:t",
                w=w,
                p=data.process,
                t=at,
            ),
            "已有同日或更晚的计划",
        )
        preview = [
            (max(a, at), b) for a, b in data.windows(data.effective, 4) if b > at
        ][:8]
        if publish:
            run(
                db,
                "INSERT INTO schedules(workshop,process,config,effective,actor) VALUES(:w,:p,CAST(:c AS jsonb),:at,:a)",
                w=w,
                p=data.process,
                c=encode(data.model_dump(mode="json")),
                at=at,
                a=u["login"],
            )
            log(db, u, "发布巡检计划", data.process)
        return preview

    @router.post("/pause")
    def pause(data: Pause, u=manager, db=storage):
        w, now, _ = begin(db, u)
        require(
            data.until.tzinfo and data.until > now and data.reason.strip(),
            "请指定未来恢复时间及暂停原因",
        )
        require(
            one(
                db,
                "SELECT 1 FROM devices WHERE workshop=:w AND code=:d",
                w=w,
                d=data.device,
            )
            and not one(
                db,
                "SELECT 1 FROM pauses WHERE device=:d AND ends>:n",
                d=data.device,
                n=now,
            ),
            "设备无效或已暂停",
        )
        run(
            db,
            "INSERT INTO pauses(workshop,device,starts,ends,reason,actor) VALUES(:w,:d,:n,:e,:r,:a)",
            w=w,
            d=data.device,
            n=now,
            e=data.until,
            r=data.reason,
            a=u["login"],
        )
        log(db, u, "暂停任务", data.device)
        return {"ok": True}

    @router.post("/resume/{id}")
    def resume(id: int, u=manager, db=storage):
        w, now, _ = begin(db, u)
        require(
            one(
                db,
                "UPDATE pauses SET ends=:n,resumed_by=:a WHERE id=:i AND workshop=:w AND ends>:n RETURNING id",
                i=id,
                w=w,
                n=now,
                a=u["login"],
            ),
            "暂停已结束",
        )
        log(db, u, "恢复任务", str(id))
        return {"ok": True}

    app.include_router(router)
