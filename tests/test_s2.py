import base64
import io
import os
from zipfile import ZipFile

import pytest
import zxingcpp
from openpyxl import load_workbook
from PIL import Image

os.environ["INSPECTION_ENV"] = "test"
from test_s1 import login

from backend.bootstrap import initialize
from backend.db import engine, run
from backend.demo import seed


@pytest.fixture()
def c():
    reset_catalog()
    return login()


def reset_catalog():
    if engine.url.database != "inspection_test":
        raise RuntimeError("Use test database only")
    with engine.begin() as db:
        run(
            db,
            "TRUNCATE inspections,revisions,findings,schedules,pauses,tasks,catalog,devices,assignments,templates,releases,import_previews,catalog_images,users,terminals,sessions,audit_events",
        )
    initialize()
    with engine.begin() as db:
        seed(db)
        run(db, "UPDATE settings SET options='{}'")


def post(c, path, payload, status=200):
    r = c.post("catalog/" + path, json=payload)
    assert r.status_code == status, r.text[:250]
    return r.json()


def data(c):
    return c.get("catalog").json()


def device(c, code="YH-001"):
    return next(d for d in data(c)["devices"] if d["code"] == code)


def update(c, **args):
    d = device(c)
    d.pop("qr")
    post(c, "entity", {**d, "kind": "device", **args})


def test_qr(c):
    pic = c.get("catalog/qr/YH-001").content
    qr = zxingcpp.read_barcode(Image.open(io.BytesIO(pic)).convert("RGB")).text
    assert qr.endswith(device(c)["qr"]) and "压花" not in qr
    update(c, location="新位置")
    assert pic == c.get("catalog/qr/YH-001").content
    assert (
        post(login("shift"), "resolve", {"data": qr})["device"]["location"] == "新位置"
    )
    post(login("other"), "resolve", {"data": qr}, 404)
    post(c, "resolve", {"data": "https://external.invalid/x"}, 422)
    update(c, state="停机")
    post(c, "resolve", {"data": qr}, 422)
    z = ZipFile(
        io.BytesIO(c.post("catalog/zip", json={"codes": ["YH-001", "YH-002"]}).content)
    )
    assert len(z.namelist()) == 2
    assert z.read("YH-001.png") == pic


def test_switch(c):
    for mode, keys, target in [
        ("设备", ["YH-001"], "Y"),
        ("产线", ["L1"], "X"),
        ("工序", ["YH"], "Y"),
    ]:
        body = {"mode": mode, "keys": keys, "project": target}
        first = post(c, "switch", body)
        update(c, location="B区")
        post(c, "switch", dict(body, token=first["token"]), 409)
        token = post(c, "switch", body)["token"]
        post(c, "switch", dict(body, token=token))
        assert device(c)["project"] == target
    assert data(c)["history"][0]["actor"] == "admin"
    body = {"mode": "设备", "keys": ["YH-001", "YH-002"], "project": "BAD"}
    post(c, "switch", dict(body, token=post(c, "switch", body)["token"]), 422)
    assert device(c)["project"] == "Y"


def test_versions(c):
    t = next(r for r in data(c)["templates"] if r["process"] == "YH")
    form = t["draft"]
    qr = zxingcpp.read_barcode(
        Image.open(io.BytesIO(c.get("catalog/qr/YH-001").content)).convert("RGB")
    ).text
    form["base"][0]["high"] = "0.75"
    body = {"process": "YH", "form": form, "rev": 1}
    post(c, "form", body)
    assert post(c, "resolve", {"data": qr})["items"][0]["high"] == "0.60"
    post(c, "form", body, 409)
    post(c, "form", dict(body, rev=2, publish=True))
    assert post(c, "resolve", {"data": qr})["items"][0]["high"] == "0.75"
    assert post(c, "form", dict(body, rev=3, publish=True, restore=1))["version"] == 3
    assert post(c, "resolve", {"data": qr})["items"][0]["high"] == "0.60"
    assert c.get("catalog/version/YH/2").json()["content"]["base"][0]["high"] == "0.75"
    form["base"][0]["high"] = "0.12"
    post(c, "form", dict(body, rev=4, publish=True), 422)


def test_generic_requires_explicit_release(c):
    post(
        c,
        "entity",
        {
            "kind": "device",
            "code": "GEN",
            "name": "样机",
            "process": "YH",
            "location": "A",
        },
    )
    image = Image.open(io.BytesIO(c.get("catalog/qr/GEN").content))
    scan = {"data": zxingcpp.read_barcode(image.convert("RGB")).text}
    post(c, "resolve", {"data": scan["data"][:-36] + "0" * 36}, 404)
    post(c, "resolve", scan, 422)
    form = next(t["draft"] for t in data(c)["templates"] if t["process"] == "YH")
    form["generic"] = True
    post(c, "form", {"process": "YH", "form": form, "rev": 1})
    post(c, "resolve", scan, 422)
    post(c, "form", {"process": "YH", "form": form, "rev": 2, "publish": True})
    assert post(c, "resolve", scan)["items"] == form["base"]


def test_scope(c):
    assert login("view").get("catalog").status_code == 403
    assert login("other").get("catalog/qr/YH-001").status_code == 404
    post(login("other"), "shop", {"code": "W9", "name": "跨区", "login": "sample"}, 403)
    assert login("inspect").get("catalog").status_code == 403
    pic = post(
        c,
        "image",
        {"data": base64.b64encode(c.get("catalog/qr/YH-001").content).decode()},
    )
    assert c.get("catalog/image/" + pic["id"]).headers["content-type"] == "image/jpeg"
    assert login("other").get("catalog/image/" + pic["id"]).status_code == 404


@pytest.mark.parametrize("kind", ["project", "people", "device", "form"])
def test_excel(c, kind):
    raw = c.get("catalog/sample/" + kind).content
    result = post(c, "preview/" + kind, {"data": base64.b64encode(raw).decode()})
    assert not result["errors"], result
    if kind == "device":
        assert "TEST-001" not in str(data(c))
    post(c, "confirm/" + result["token"], {})
    post(c, "confirm/" + result["token"], {}, 409)
    if kind != "form":
        assert post(c, "preview/" + kind, {"data": base64.b64encode(raw).decode()})[
            "errors"
        ]


def test_excel_errors(c):
    b = load_workbook(io.BytesIO(c.get("catalog/sample/form").content))
    s = b.active
    s["G2"] = "未知单位"
    s.append(["YH", "", "参数", "p2", "气压", "数值", "MPa", "2", "1", "是", "", 2, 2])
    s.append(["YH", "", "参数", "p3", "正常", "单选", "", "", "", "是", "", 3, 2])
    buf = io.BytesIO()
    b.save(buf)
    r = post(c, "preview/form", {"data": base64.b64encode(buf.getvalue()).decode()})
    assert not r["token"] and all(x in str(r["errors"]) for x in ["G2", "I3", "K4"]), r
