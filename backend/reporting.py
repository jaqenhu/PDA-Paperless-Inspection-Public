"""The reporting query is shared by the PC lists and XLSX writer."""

from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from .catalog import require
from .db import BUSINESS_ROW, one, rows
from .schedule import generate, state, summary


class Query(BaseModel):
    start: date | None = None
    end: date | None = None
    natural: bool = False
    devices: list[str] = Field(default=[], max_length=500)
    search: str = ""
    process: str = ""
    project: str = ""
    actor: str = ""
    shift: str = ""
    status: str = ""
    page: int = Field(default=1, ge=1)
    size: int = Field(default=20, ge=1, le=100)

    def args(self, w):
        require(
            not (self.start and self.end and self.start > self.end),
            "开始日期不能晚于结束日期",
        )
        return dict(
            self.model_dump(),
            w=w,
            empty=not self.devices,
            search="%"
            + self.search.strip()
            .replace("!", "!!")
            .replace("%", "!%")
            .replace("_", "!_")
            + "%",
        )


def time_text(v, zone):
    at = datetime.fromisoformat(v) if isinstance(v, str) else v
    return at.astimezone(ZoneInfo(zone)).strftime("%Y-%m-%d %H:%M:%S")


def standard(i):
    limits = []
    if i.get("low"):
        limits.append(("≥" if i["incLow"] else ">") + i["low"])
    if i.get("high"):
        limits.append(("≤" if i["incHigh"] else "<") + i["high"])
    if limits:
        return " 且 ".join(limits) + " " + i["unit"]
    if i.get("abnormal"):
        return "异常选项：" + "、".join(i["abnormal"])
    return i.get("instructions") or "仅记录"


def direction(i, v):
    if i["type"] == "数值":
        for key, label in (("high", "高于上限"), ("low", "低于下限")):
            if i[key]:
                delta = Decimal(str(v)) - Decimal(i[key])
                if delta > 0 if key == "high" else delta < 0:
                    return f"{label} {abs(delta)} {i['unit']}"
        return "边界不含等值"
    return "命中异常选项"


def show(v):
    return "、".join(v) if isinstance(v, list) else v


def fieldkey(i):
    return "|".join([i["code"], i["type"], i["unit"]])


def flatten(s, answers):
    out = {}
    for i in s["items"]:
        if i["type"] in ("参考图", "说明"):
            continue
        a = answers.get(i["code"], {})
        value = show(a.get("value", ""))
        if a.get("status"):
            value = a["status"] + (" · " + a["reason"] if a.get("reason") else "")
        elif i["type"] == "图片" and value != "":
            value = str(value) + " 张"
        out[fieldkey(i)] = value
    return out


FILTER = f"""
  {BUSINESS_ROW} AND i.workshop=:w AND (:empty OR i.device=ANY(CAST(:devices AS text[])))
  AND (i.device ILIKE :search ESCAPE '!' OR i.snapshot->>'name' ILIKE :search ESCAPE '!')
  AND (:process='' OR i.snapshot->>'process'=:process)
  AND (:project='' OR i.snapshot->>'project'=:project)
  AND (:actor='' OR i.actor=:actor OR i.inspector::text=:actor)
  AND (:shift='' OR i.snapshot->>'shift'=:shift)
"""


def column(i):
    return {
        "key": fieldkey(i),
        "code": i["code"],
        "label": i["label"],
        "unit": i["unit"],
        "type": i["type"],
    }


def query(db, w, q, issues=False, export=False):
    args = q.args(w)
    day = "i.calendar_day" if q.natural else "i.production"
    order = "(i.snapshot->>'collected')::timestamptz,i.id"
    if issues:
        day = "(r.at AT TIME ZONE (i.snapshot->>'zone'))::date"
        order = "r.at DESC,f.id DESC"
    status = (
        "CASE WHEN f.retired IS NOT NULL THEN '更正撤销' WHEN f.handled_at IS NULL THEN '待处理' ELSE '已处理' END"
        if issues
        else "r.result->>'status'"
    )
    join = "JOIN findings f ON f.record=i.id" if issues else ""
    rev = "f.opened" if issues else "i.rev"
    cols = (
        "f.id fid,f.code,f.value,f.handled_at,f.handled_by,f.note,f.opened,f.retired,r.at,"
        if issues
        else ""
    )
    where = (
        FILTER
        + f""" AND (CAST(:start AS date) IS NULL OR {day}>=:start)
       AND (CAST(:end AS date) IS NULL OR {day}<=:end) AND (:status='' OR {status}=:status)"""
    )
    source = f"FROM inspections i {join} JOIN revisions r ON r.record=i.id AND r.rev={rev} WHERE {where}"
    fields = {}
    pagination = ""
    if not export:
        # Collect headers across the selection so switching pages never shifts project columns.
        totals = one(
            db, f"SELECT count(*) n,count(DISTINCT i.device) devices {source}", **args
        )
        if not issues:
            templates = rows(
                db,
                f"""SELECT i.snapshot->'items' items {source}
                GROUP BY i.snapshot->'items' ORDER BY min(i.id)""",
                **args,
            )
            for template in templates:
                for item in template["items"]:
                    if item["type"] not in ("参考图", "说明"):
                        fields[fieldkey(item)] = column(item)
        pagination = " LIMIT :size OFFSET :offset"
        args["offset"] = (q.page - 1) * q.size
    # Photo payloads never leave PostgreSQL in aggregate reports.
    records = rows(
        db,
        f"""SELECT i.id,i.device,i.actor,i.rev,i.production,i.calendar_day,i.submitted,i.snapshot,i.repeat_of,
        {cols} {status} status,
        (SELECT jsonb_object_agg(k,CASE WHEN jsonb_typeof(a->'value')='array' AND EXISTS(
        SELECT 1 FROM jsonb_array_elements(i.snapshot->'items') it WHERE it->>'code'=k AND it->>'type'='图片')
        THEN jsonb_build_object('value',jsonb_array_length(a->'value')) ELSE a END)
        FROM jsonb_each(r.result->'values') vals(k,a)) answers
        {source} ORDER BY {order}{pagination}""",
        **args,
    )
    result = []
    for rec in records:
        x = dict(rec)
        s = x.pop("snapshot")
        answers = x.pop("answers") or {}
        x.update(
            name=s["name"],
            project=s["project"],
            process=s["process"],
            processName=s["processName"],
            shift=s["shift"],
            version=s["version"],
            time=time_text(s["collected"], s["zone"]),
            substitute=s["substitute"],
            location=s["location"],
        )
        if issues:
            i = next(it for it in s["items"] if it["code"] == x["code"])
            x.update(
                label=i["label"],
                unit=i["unit"],
                standard=standard(i),
                value=show(x["value"]),
                direction=direction(i, x["value"]),
                time=time_text(x["at"], s["zone"]),
                description=" · ".join(
                    str(answers[it["code"]]["value"])
                    for it in s["items"]
                    if it["type"] in ("短文本", "长文本")
                    and answers.get(it["code"], {}).get("value")
                ),
                handled=time_text(x["handled_at"], s["zone"])
                if x["handled_at"]
                else "",
            )
        else:
            if export:
                for i in s["items"]:
                    if i["type"] not in ("参考图", "说明"):
                        fields[fieldkey(i)] = column(i)
            x["values"] = flatten(s, answers)
            if export:
                x["items"] = s["items"]
        result.append(x)
    return {
        "total": len(result) if export else totals["n"],
        "devices": len({r["device"] for r in result}) if export else totals["devices"],
        "rows": result,
        "fields": list(fields.values()),
    }


def dashboard(db, w, q, now):
    generate(db, w, now)
    args = q.args(w)
    day = "i.calendar_day" if q.natural else "i.production"
    rec = rows(
        db,
        f"""SELECT i.id,i.device,i.inspector,i.actor,i.snapshot->>'processName' process,
        r.result->>'status' status,i.submitted FROM inspections i JOIN revisions r ON r.record=i.id AND r.rev=i.rev
        WHERE {FILTER} AND {day} BETWEEN :start AND :end ORDER BY i.id DESC""",
        **args,
    )
    day = (
        "(t.starts AT TIME ZONE (s.config->>'zone'))::date"
        if q.natural
        else "t.production"
    )
    tasks = rows(
        db,
        f"""SELECT t.*,c.name, s.config->>'zone' zone,
            EXISTS(SELECT 1 FROM pauses p WHERE p.device=t.device AND p.starts<=:now AND p.ends>:now) paused
        FROM tasks t JOIN schedules s ON s.id=t.plan JOIN catalog c ON c.workshop=t.workshop AND c.kind='process' AND c.code=t.process
        WHERE t.workshop=:w AND {day} BETWEEN :start AND :end ORDER BY t.starts""",
        now=now,
        **args,
    )
    tasks = [dict(t, status=state(t, now)) for t in tasks]
    count = summary(tasks)
    unique = {r["device"] for r in rec if r["status"] == "异常"}
    people = Counter((r["inspector"], r["actor"]) for r in rec)
    byprocess = Counter(r["process"] for r in rec)
    grouped = {t["name"] for t in tasks} | set(byprocess)
    devices = rows(
        db, "SELECT code,name,state FROM devices WHERE workshop=:w ORDER BY code", w=w
    )
    return {
        "stats": count,
        "tasks": tasks,
        "records": rec,
        "devices": devices,
        "abnormal": sorted(unique),
        "pending": query(db, w, Query(status="待处理", size=5), True),
        "people": [
            {"id": uid, "name": name, "count": n}
            for (uid, name), n in people.most_common()
        ],
        "processes": [
            dict(
                name=name,
                count=byprocess[name],
                **summary([t for t in tasks if t["name"] == name]),
            )
            for name in sorted(grouped)
        ],
        "now": now,
    }
