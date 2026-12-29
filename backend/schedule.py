"""Local-time shifts, immutable schedules and on-demand task generation."""

import itertools
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .catalog import require
from .db import rows, run

DAY = timedelta(days=1)
MIN = timedelta(minutes=1)


class Shift(BaseModel):
    name: str = Field(min_length=1, max_length=32)
    start: time
    end: time


class Plan(BaseModel):
    process: str
    mode: Literal["不排班次任务", "每日", "每班", "固定间隔", "固定时点"]
    zone: str = "Asia/Shanghai"
    effective: date
    shifts: list[Shift] = Field(default=[], max_length=12)
    anchor: time = time(0)
    minutes: int = Field(default=240, ge=5, le=1440)
    points: list[time] = Field(default=[], max_length=48)
    width: int = Field(default=60, ge=1, le=1440)

    def validate_config(self):
        try:
            zone = ZoneInfo(self.zone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise HTTPException(422, "时区无效") from exc
        require(self.mode != "每班" or self.shifts, "请配置班次")
        require(
            len({s.name.strip() for s in self.shifts}) == len(self.shifts), "班次重名"
        )
        for s in self.shifts:
            require(s.name.strip() and s.start != s.end, "班次名称或起止时间错误")
        if self.mode == "固定时点":
            require(self.points, "请指定时点")
        for t in [
            self.anchor,
            *self.points,
            *[v for s in self.shifts for v in (s.start, s.end)],
        ]:
            require(not (t.tzinfo or t.second or t.microsecond), "时间精确到分钟")
        for spans in (
            list(self.shift_windows(self.effective, 3)),
            list(self.windows(self.effective, 3)),
        ):
            spans.sort()
            require(
                all(a[1] <= b[0] for a, b in itertools.pairwise(spans)),
                "班次或任务窗口重叠",
            )
        return zone

    def local(self, day, t):
        return datetime.combine(day, t, ZoneInfo(self.zone))

    def shift_windows(self, day, n):
        for i in range(n):
            for s in self.shifts:
                d = day + i * DAY
                yield (
                    self.local(d, s.start),
                    self.local(d + DAY * (s.end < s.start), s.end),
                    s.name,
                )

    def stamp(self, at):
        d = at.astimezone(ZoneInfo(self.zone)).date()
        for start, end, name in self.shift_windows(d - DAY, 2):
            if start <= at < end:
                return d, start.date(), name
        return d, d, "未排班"

    def windows(self, day, n):
        if self.mode == "每班":
            for start, end, _ in self.shift_windows(day, n):
                yield start, end
        elif self.mode == "固定间隔":
            gap = self.minutes * MIN
            anchor = self.local(self.effective, self.anchor).astimezone(UTC)
            first = self.local(day, time()).astimezone(UTC)
            start = anchor + max(0, -((anchor - first) // gap)) * gap
            while start < self.local(day + n * DAY, time()):
                yield (
                    start.astimezone(ZoneInfo(self.zone)),
                    (start + gap).astimezone(ZoneInfo(self.zone)),
                )
                start += gap
        elif self.mode in ("每日", "固定时点"):
            for i in range(n):
                for point in (
                    [self.anchor] if self.mode == "每日" else sorted(self.points)
                ):
                    start = self.local(day + DAY * i, point)
                    yield (
                        start,
                        start + (DAY if self.mode == "每日" else self.width * MIN),
                    )


def generate(db, w, now):
    """Backfill started windows even after downtime. Future windows are preview-only."""
    plans = rows(
        db,
        """SELECT *,lead(effective) over(partition by process order by effective) until
        FROM schedules WHERE workshop=:w ORDER BY effective""",
        w=w,
    )
    current = {}
    for r in plans:
        if r["effective"] > now:
            continue
        p = Plan(**r["config"])
        current[p.process] = (r["id"], p)
        end = min(now, r["until"] or now)
        devices = rows(
            db,
            """SELECT d.code,d.active_since,max(t.ends) last_end FROM devices d
          LEFT JOIN tasks t ON t.device=d.code WHERE d.workshop=:w AND d.process=:p
          GROUP BY d.code""",
            w=w,
            p=p.process,
        )
        pending = []
        for d in devices:
            lower = max(
                r["effective"], d["active_since"], d["last_end"] or r["effective"]
            )
            if lower > end:
                continue
            first = max(p.effective, lower.astimezone(ZoneInfo(p.zone)).date() - DAY)
            for a, b in p.windows(
                first, (end.astimezone(ZoneInfo(p.zone)).date() - first).days + 1
            ):
                if b <= lower or a > now or (r["until"] and a >= r["until"]):
                    continue
                start = max(a, lower)
                _, prod, shift = p.stamp(a)
                pending.append(
                    {
                        "w": w,
                        "d": d["code"],
                        "p": p.process,
                        "i": r["id"],
                        "a": start,
                        "b": b,
                        "prod": prod,
                        "s": shift,
                    }
                )
        if pending:
            from sqlalchemy import text

            db.execute(
                text("""INSERT INTO tasks(workshop,device,process,plan,starts,ends,production,shift)
             VALUES(:w,:d,:p,:i,:a,:b,:prod,:s) ON CONFLICT(device,starts) DO NOTHING"""),
                pending,
            )
    run(
        db,
        """UPDATE tasks t SET pause=p.id FROM pauses p WHERE t.workshop=:w AND t.device=p.device
        AND t.completed IS NULL AND NOT t.missed AND t.pause IS NULL AND p.starts<t.ends AND p.ends>=t.ends
        AND t.ends<=:now""",
        w=w,
        now=now,
    )
    run(
        db,
        """UPDATE tasks SET missed=true WHERE workshop=:w AND ends<=:now AND pause IS NULL
        AND completed IS NULL AND NOT missed""",
        w=w,
        now=now,
    )
    return current


def state(t, now):
    if t["completed"]:
        return "已补检" if t["completed"] >= t["ends"] else "按时完成"
    if t["pause"]:
        return "豁免"
    if t["ends"] <= now:
        return "漏检"
    return "暂停" if t.get("paused") else "待检"


def summary(tasks):
    due = [t for t in tasks if t["status"] != "豁免"]
    done = sum(bool(t["completed"]) for t in due)
    timely = sum(t["status"] == "按时完成" for t in due)
    return {
        "due": len(due),
        "done": done,
        "missed": sum(t["status"] == "漏检" for t in due),
        "ever": sum(bool(t["missed"]) for t in due),
        "pending": sum(t["status"] == "待检" for t in due),
        "exempt": len(tasks) - len(due),
        "rate": round(done * 100 / len(due), 2) if due else None,
        "timely": round(timely * 100 / len(due), 2) if due else None,
    }
