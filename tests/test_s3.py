import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException

os.environ["INSPECTION_ENV"] = "test"
from test_s1 import login
from test_s2 import c, data, device, post  # noqa: F401

from backend import inspection
from backend.catalog import QR_BASE, Item
from backend.db import engine, one, run
from backend.judge import judge
from backend.schedule import summary


def call(client, path, body=None, status=200):
    url = "inspection/" + path
    r = client.get(url) if body is None else client.post(url, json=body)
    assert r.status_code == status, r.text[:180]
    return r.json()


def opening(admin, user):
    scan = {"data": QR_BASE + device(admin)["qr"]}
    ctx = call(user, "scan", scan)
    return {
        **scan,
        "receipt": str(uuid4()),
        "context": ctx["context"],
        "answers": {
            "pressure": {"value": "0.61"},
            "hold": {"value": "6"},
            "sound": {"value": "正常"},
        },
    }


@pytest.fixture()
def world(c, monkeypatch):  # noqa: F811
    now = [datetime(2035, 1, 31, 3, 59, 59, tzinfo=UTC)]
    monkeypatch.setattr(inspection, "clock", lambda: now[0])
    return c, login("inspect"), now


def test_race(world):
    a, b, _ = world
    call(
        a,
        "plan?publish=true",
        {"mode": "每日", "effective": "2035-01-31", "process": "YH"},
    )
    x, y = opening(a, a), opening(a, b)
    with ThreadPoolExecutor(2) as pool:
        responses = list(
            pool.map(lambda p: call(p[0], "submit", p[1]), [(a, x), (b, y)])
        )
    i = int("id" in responses[1])
    actor, first, other, second = (a, x, b, y) if i == 0 else (b, y, a, x)
    ack = responses[i]
    assert (
        call(actor, "receipt/" + first["receipt"])
        == ack
        == call(actor, "submit", first)
    )
    assert responses[1 - i]["duplicate"] == ack["id"]
    call(actor, "submit", {**first, "answers": {}}, 409)
    call(other, "submit", {**second, "repeat": ack["id"]})
    assert call(a, "overview")["stats"]["done"] == 1
    with engine.begin() as db:
        assert tuple(
            one(
                db, "SELECT count(*) n,count(distinct task) t FROM inspections"
            ).values()
        ) == (2, 1)


def test_corrections(world):
    a, b, now = world
    body = opening(a, b)
    assert call(a, "overview")["stats"]["rate"] is None
    rec = call(b, "submit", body)["id"]
    path = f"records/{rec}"
    call(login("shift"), path, status=404)
    call(login("other"), path, status=404)
    issue = call(a, path)["findings"][0]
    call(a, "handle/" + str(issue["id"]), {"reason": "已检查"})
    now[0] += timedelta(seconds=599)
    edit = {"reason": "误录", "answers": body["answers"], "rev": 1}
    edit["answers"]["note"] = {"value": "说明"}
    call(b, path + "/edit", edit)
    assert len(call(a, path)["findings"]) == 1
    call(b, path + "/edit", edit, 409)
    now[0] += timedelta(seconds=1)
    edit["rev"] = 2
    edit["answers"]["pressure"]["value"] = "0.70"
    call(b, path + "/edit", edit, 403)
    call(a, path + "/edit", edit)
    issues = call(a, path)["findings"]
    assert (
        issues[0]["note"] and issues[0]["retired"] == 3 and not issues[1]["handled_at"]
    )
    edit["answers"]["pressure"]["value"] = "0.50"
    call(a, path + "/edit", dict(edit, rev=3))
    result = call(a, path)
    assert len(result["revisions"]) == 4 and result["findings"][1]["retired"] == 4
    assert len(call(a, "overview")["records"]) == 1


def test_change(world):
    a, b, _ = world
    old = opening(a, b)
    for p in ["Y", "X"]:
        body = {"mode": "设备", "keys": ["YH-001"], "project": p}
        post(a, "switch", dict(body, token=post(a, "switch", body)["token"]))
        assert call(b, "submit", old)["current"]["snapshot"]["project"] == p
    fresh = opening(a, b)
    t = next(t for t in data(a)["templates"] if t["process"] == "YH")
    post(a, "form", {"process": "YH", "form": t["draft"], "rev": 1, "publish": True})
    assert call(b, "submit", fresh)["current"]["snapshot"]["version"] == 2
    assert not call(a, "overview")["records"]


def test_schedule(world):
    a, b, n = world
    base = {
        "mode": "固定间隔",
        "minutes": 60,
        "process": "YH",
        "effective": "2035-01-31",
        "shifts": [
            {"name": "白班", "start": "08:00", "end": "20:00"},
            {"name": "夜班", "start": "20:00", "end": "08:00"},
        ],
    }
    call(a, "plan?publish=true", base)
    old = opening(a, b)
    call(
        a,
        "pause",
        {"device": "YH-002", "reason": "未排产", "until": "2035-01-31T04:01Z"},
    )
    n[0] += timedelta(seconds=1)
    assert "conflict" in call(b, "submit", old)
    tasks = call(a, "overview")["tasks"]
    assert len(tasks) == 4
    assert sum(t["status"] == "豁免" for t in tasks) == 1
    missed = next(t for t in tasks if t["status"] == "漏检")
    old["makeup"] = missed["id"]
    old["context"] = call(b, "scan", old)["context"]
    call(b, "submit", old)
    overview = call(a, "overview")
    assert overview["stats"]["pending"] == 1
    call(a, "resume/" + str(overview["pauses"][0]["id"]), {})
    stats = call(a, "overview")["stats"]
    assert (
        stats["ever"] == 1
        and stats["missed"] == 0
        and stats["done"] == 1
        and stats["pending"] == 2
    )
    for hour in [
        "2035-01-31T23:59+08:00",
        "2035-02-01T02:00+08:00",
        "2035-02-01T08:00+08:00",
    ]:
        n[0] = datetime.fromisoformat(hour).astimezone(UTC)
        call(b, "submit", opening(a, b))
    assert len(call(a, "overview?month=2035-02&natural=true")["records"]) == 2
    assert len(call(a, "overview?month=2035-02")["records"]) == 1
    call(
        a,
        "plan",
        dict(base, mode="固定时点", effective="2035-02-02", points=["23:30", "00:00"]),
        422,
    )
    for mode in ["每日", "固定间隔", "每班", "固定时点"]:
        assert call(
            a,
            "plan",
            dict(base, mode=mode, effective="2035-02-02", points=["10:00", "12:00"]),
        )


def test_real_task_counts(world):
    a, b, now = world
    call(
        a,
        "plan?publish=true",
        {"mode": "固定间隔", "minutes": 60, "process": "YH", "effective": "2035-01-31"},
    )
    # Leave one device in this process so each hour adds one task.
    with engine.begin() as db:
        run(db, "UPDATE devices SET process='TH' WHERE code='YH-002'")
    call(
        a,
        "pause",
        {"device": "YH-001", "reason": "未排产", "until": "2035-01-31T04:00Z"},
    )
    now[0] += timedelta(seconds=1)
    original = opening(a, b)
    first = call(b, "submit", original)
    call(b, "submit", dict(opening(a, b), repeat=first["id"]))
    now[0] += timedelta(hours=3)
    missed = next(t for t in call(a, "overview")["tasks"] if t["status"] == "漏检")
    late = opening(a, b)
    late["makeup"] = missed["id"]
    late["context"] = call(b, "scan", late)["context"]
    call(b, "submit", late)
    call(
        a,
        f"records/{first['id']}/edit",
        {"reason": "复核", "rev": 1, "answers": original["answers"]},
    )
    assert first == call(b, "submit", original)
    result = call(a, "overview")
    assert len(result["records"]) == 3 and len(result["tasks"]) == 5
    assert result["stats"] == {
        "due": 4,
        "done": 2,
        "missed": 1,
        "ever": 2,
        "rate": 50,
        "timely": 25,
        "exempt": 1,
        "pending": 1,
    }


def test_concurrent_revision(world):
    a, b, _ = world
    original = opening(a, b)
    rec = call(b, "submit", original)["id"]
    body = {"reason": "复核", "rev": 1, "answers": original["answers"]}
    with ThreadPoolExecutor(2) as pool:
        statuses = list(
            pool.map(
                lambda user: (
                    user.post(f"inspection/records/{rec}/edit", json=body).status_code
                ),
                [a, b],
            )
        )
    assert sorted(statuses) == [200, 409]
    assert len(call(a, f"records/{rec}")["revisions"]) == 2


def test_stats():
    tasks = [
        {
            "status": s,
            "completed": s in ("按时完成", "已补检"),
            "missed": s in ("已补检", "漏检"),
        }
        for s in ("按时完成", "漏检", "待检", "豁免", "已补检")
    ]
    assert summary(tasks) == {
        "due": 4,
        "done": 2,
        "missed": 1,
        "ever": 2,
        "rate": 50,
        "timely": 25,
        "exempt": 1,
        "pending": 1,
    }


def test_judge():
    item = Item(
        code="n",
        type="数值",
        label="测试",
        low="0.40",
        high="0.60",
        na=True,
        reason=True,
    ).model_dump()

    def result(v):
        return judge([item], {"n": {"value": v}})["status"]

    assert [result(v) for v in ["0.39", "0.40", "0.60", "0.61", "0"]] == [
        "异常",
        "正常",
        "正常",
        "异常",
        "异常",
    ]
    for v in ["0.400", "abc", "", None]:
        with pytest.raises(HTTPException):
            result(v)
    item.update(low="", incHigh=False)
    assert result("0.60") == "异常" and result("0") == "正常"
    item.update(low="0", high="", incLow=False)
    assert result("0") == "异常" and result("1") == "正常"
    with pytest.raises(HTTPException):
        judge([item], {"n": {"status": "不适用"}})
    assert not judge([item], {"n": {"status": "不适用", "reason": "未投产"}})[
        "qualifying"
    ]
