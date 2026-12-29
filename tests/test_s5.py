import os
from datetime import UTC, datetime, timedelta
from io import BytesIO
from uuid import uuid4

from openpyxl import load_workbook

os.environ["INSPECTION_ENV"] = "test"
from test_s1 import login
from test_s2 import c, device, post, reset_catalog  # noqa: F401
from test_s3 import call

from backend import inspection
from backend.catalog import QR_BASE
from backend.db import engine, run

MONTH = {"start": "2026-12-01", "end": "2026-12-31"}


def api(a, path, body, status=200):
    r = a.post("ops/" + path, json=body)
    assert r.status_code == status, r.text[:120]
    return r.json()


def export(a, mode, q):
    r = a.post("ops/export/" + mode, json=q)
    assert r.status_code == 200, r.text[:130]
    return load_workbook(BytesIO(r.content))


def submit(a, b, code, pressure, note=""):
    scan = {"data": QR_BASE + device(a, code)["qr"]}
    ctx = call(b, "scan", scan)
    extra = (
        {"hold": {"value": "6"}}
        if ctx["snapshot"]["project"] == "X"
        else {"temp": {"value": "65"}}
    )
    return call(
        b,
        "submit",
        dict(
            scan,
            receipt=str(uuid4()),
            context=ctx["context"],
            repeat=ctx["repeat"],
            answers={
                "pressure": {"value": pressure},
                "sound": {"value": "正常"},
                "note": {"value": note},
                **extra,
            },
        ),
    )


def sample(a, large=False):
    b = login("inspect")
    old = inspection.clock
    try:
        now = datetime(2026, 11, 30, 4, tzinfo=UTC)
        inspection.clock = lambda: now
        submit(a, b, "YH-001", "0.65")
        now = datetime(2026, 12, 25, 0, tzinfo=UTC)
        with engine.begin() as db:
            run(db, "update devices set active_since='2026-11-01' where workshop='W1'")
        for process in ["YH", "TH", "JB", "ZZ"] if large else ["YH"]:
            call(
                a,
                "plan?publish=true",
                {
                    "mode": "固定间隔",
                    "minutes": 240,
                    "process": process,
                    "effective": "2026-12-25",
                },
            )
        submit(a, b, "YH-001", "0.45", "=1+2")
        change = {"mode": "设备", "keys": ["YH-001"], "project": "Y"}
        post(a, "switch", dict(change, token=post(a, "switch", change)["token"]))
        now += timedelta(hours=1)
        submit(a, b, "YH-001", "0.75", "气压偏高，请复核调压阀")
        submit(a, b, "YH-002", "0.55")
        if large:
            for n, code in enumerate(
                [
                    "TH-001",
                    "JB-001",
                    "YH-001",
                    "ZZ-001",
                    "YH-001",
                    "YH-001",
                    "YH-001",
                    "YH-001",
                ]
            ):
                now += timedelta(minutes=32)
                submit(
                    a,
                    b if n % 2 else a,
                    code,
                    ["0.65", "0.38", "0.56", "0.52", "0.58", "0.65", "0.72", "0.54"][n],
                )
    finally:
        inspection.clock = old


def test_operations(c):  # noqa: F811
    sample(c)
    other = login("other")
    assert not api(other, "reports/records", {})["total"]
    api(login("inspect"), "reports/records", {}, 403)
    report = api(c, "reports/records", dict(MONTH, devices=["YH-001"]))
    assert report["total"] == 2
    assert len(report["fields"]) == 6
    for page in (1, 2, 3):
        part = api(
            c, "reports/records", dict(MONTH, devices=["YH-001"], size=1, page=page)
        )
        assert part["fields"] == report["fields"] and part["total"] == 2
        assert part["rows"] == report["rows"][page - 1 : page]
    assert (
        api(
            c,
            "reports/records",
            dict(
                MONTH,
                project="Y",
                actor="巡检员A",
                process="YH",
                search="001",
                status="异常",
            ),
        )["total"]
        == 1
    )
    assert api(c, "reports/records", {"end": "2026-11-30"})["total"] == 1
    assert (
        api(c, "reports/records", dict(MONTH, natural=True, size=1, page=2))["rows"][0][
            "status"
        ]
        == "异常"
    )
    board = api(c, "reports/dashboard", MONTH)
    assert board["pending"]["total"] == 2 and board["abnormal"] == ["YH-001"]
    issue = board["pending"]["rows"][0]
    call(c, "handle/" + str(issue["fid"]), {"reason": "复测通过"})
    assert api(c, "reports/dashboard", MONTH)["pending"]["total"] == 1
    assert (
        api(c, "reports/issues", {"status": "已处理"})["rows"][0]["note"] == "复测通过"
    )
    assert len(c.get("ops/pulse").json()["ids"]) == 1


def test_excel_all(c):  # noqa: F811
    sample(c)
    book = export(c, "A", dict(MONTH, devices=["YH-001"]))
    assert len(book.worksheets) == 2 and book["当次标准"].max_row == 11
    ws = book.active
    assert ws.max_row == 3
    head = [cell.value for cell in ws[1]]
    assert head.count("设备气压 (MPa)") == 1
    assert ws.cell(2, head.index("温度 (℃)") + 1).value == "—"
    assert ws.cell(3, head.index("保压时间 (s)") + 1).value == "—"
    assert all(cell.data_type != "f" for row in ws for cell in row)
    assert any(cell.value == "=1+2" for cell in ws[2])
    assert len(export(c, "B", MONTH).worksheets) == 3
    assert export(c, "C", dict(MONTH, process="YH")).active.max_row == 4
    assert export(c, "D", dict(MONTH, project="X")).active.max_row == 2
    assert export(c, "E", MONTH).active.max_row == 2
    assert len(export(c, "F", {}).worksheets) == 3
    assert any("导出 Excel" in x["action"] for x in c.get("workspace").json()["audit"])


def test_rehearsal_is_not_business_history(c):  # noqa: F811
    # Old recovery scripts wrote partial snapshots and a real pending finding.
    admin = c
    rec = submit(admin, admin, "YH-001", "0.90")["id"]
    with engine.begin() as db:
        run(db, """UPDATE inspections SET fingerprint='rehearsal',
            snapshot=jsonb_build_object('items',snapshot->'items','shift','演练')
            WHERE id=:id""", id=rec)
        run(db, "UPDATE revisions SET result=result-'values' WHERE record=:id", id=rec)
    assert not api(admin, "reports/records", {})["total"]
    assert not api(admin, "reports/issues", {})["total"]
    assert not api(admin, "reports/dashboard", MONTH)["pending"]["total"]
    assert not admin.get("ops/pulse").json()["ids"]
    assert "演练" not in admin.get("ops/filters").json()["shifts"]
    assert not call(admin, "overview")["records"]
    assert admin.get(f"inspection/records/{rec}").status_code == 404
    scan = call(admin, "scan", {"data": QR_BASE + device(admin)["qr"]})
    assert scan["last"] is None and scan["repeat"] is None
    real = submit(admin, admin, "YH-001", "0.90")["id"]
    assert [x["id"] for x in api(admin, "reports/records", {})["rows"]] == [real]
    assert api(admin, "reports/issues", {})["total"] == 1
    assert export(admin, "D", {}).active.max_row == 2


def test_grants(c):  # noqa: F811
    viewer = login("view")
    api(viewer, "settings", {}, 403)
    api(viewer, "export/D", {}, 403)
    api(c, "grant", {"login": "view", "enabled": True})
    export(viewer, "D", {})
    api(c, "grant", {"login": "view", "enabled": False})
    api(viewer, "export/D", {}, 403)
    api(c, "settings", {"voice": True, "minutes": 1, "photos": 1, "photoKb": 256})
    s = call(c, "scan", {"data": QR_BASE + device(c)["qr"]})["snapshot"]
    assert s["voiceEnabled"] and s["items"][-1]["count"] == 1
    assert login("other").get("me").json()["options"] == {}


if __name__ == "__main__":
    reset_catalog()
    sample(login(), True)
