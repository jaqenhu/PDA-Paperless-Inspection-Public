import base64
import os

os.environ["INSPECTION_ENV"] = "test"
from test_s1 import login
from test_s2 import c  # noqa: F401
from test_s3 import call, opening


def test_pda_handover(c):  # noqa: F811
    key = c.post("terminals", json={"label": "SHOP-04"}).json()["secret"]
    first = login("inspect", client="pda", terminal_key=key)
    tid = first.get("me").json()["terminal_id"]
    body = opening(c, first)
    photo = base64.b64encode(c.get("catalog/qr/YH-001").content).decode()
    body["answers"]["photo"] = {"value": ["invalid"]}
    call(first, "submit", body, 422)
    body["answers"]["photo"] = {"value": [photo]}
    ack = call(first, "submit", body)
    assert call(first, "submit", body) == ack
    path = "records/" + str(ack["id"])
    assert photo in str(call(first, path)) and photo not in str(call(first, "overview"))
    second = login("admin", client="pda", terminal_key=key)
    call(first, path, status=401)
    call(second, path, status=404)
    call(second, "receipt/" + body["receipt"], status=404)
    overview = call(second, "overview")
    assert (
        not overview["records"]
        and "samples" not in overview
        and "plans" not in overview
    )
    assert call(c, path)["rev"] == 1
    c.post("terminals/" + tid + "/disable").raise_for_status()
    call(second, "overview", status=401)
