"""Canonical field contract. Submitted decimal values are strings."""

import base64
import io
import re
from datetime import datetime
from decimal import Decimal

from fastapi import HTTPException
from PIL import Image

from .catalog import require


def check_photo(raw, limit=2048):
    require(isinstance(raw, str) and len(raw) < 2_800_000, "单张照片不得超过 2 MB")
    try:
        img = base64.b64decode(raw, validate=True)
        with Image.open(io.BytesIO(img), formats=["JPEG", "PNG"]) as pic:
            require(
                pic.width * pic.height <= 12_000_000 and len(img) <= limit * 1024,
                "照片过大",
            )
            pic.verify()
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, "照片无效") from exc


def check(i, v):
    kind = i["type"]
    if kind == "图片":
        require(isinstance(v, list) and len(v) <= i["count"], "照片数量无效")
        for raw in v:
            check_photo(raw, i.get("maxKb", 2048))
        return False
    if kind in ("单选", "多选", "下拉"):
        choices = v if kind == "多选" else [v]
        require(
            isinstance(choices, list)
            and all(x in i["options"] for x in choices)
            and len(set(choices)) == len(choices),
            "选项无效",
        )
        return bool(set(choices) & set(i["abnormal"]))
    require(isinstance(v, str) and v.strip(), "格式错误")
    if kind == "数值":
        require(
            re.fullmatch(r"-?[0-9]{1,14}(\.[0-9]+)?", v)
            and len(v.partition(".")[2]) <= i["scale"],
            "数值格式或精度错误",
        )
        x = Decimal(v)
        for k, inclusive, sign in [("low", "incLow", 1), ("high", "incHigh", -1)]:
            if i[k]:
                delta = (x - Decimal(i[k])) * sign
                if delta < 0 or (not i[inclusive] and delta == 0):
                    return True
    elif kind == "日期时间":
        try:
            datetime.strptime(v, "%Y-%m-%dT%H:%M")
        except ValueError as exc:
            raise HTTPException(422, "日期时间无效") from exc
    else:
        require(len(v) <= i["length"], "文本过长")
    return False


def judge(items, answers):
    values = {}
    faults = {}
    count = 0
    missing = False
    for i in items:
        if i["type"] in ("说明", "参考图"):
            continue
        key = i["code"]
        a = answers.get(key, {})
        require(
            isinstance(a, dict) and not set(a) - {"value", "status", "reason"},
            "字段格式错误",
        )
        v = a.get("value")
        status = a.get("status", "")
        if status:
            require(
                (status == "不适用" and i["na"])
                or (status == "无法检测" and i["unavailable"]),
                i["label"] + "不允许该状态",
            )
            reason = a.get("reason", "")
            require(
                v is None
                and isinstance(reason, str)
                and len(reason) <= 500
                and (not i["reason"] or reason.strip()),
                i["label"] + "请填写原因",
            )
            missing |= status == "无法检测"
            values[key] = {"status": status, "reason": reason}
        elif v is None or v == [] or (isinstance(v, str) and not v.strip()):
            require(not i["required"], i["label"] + "未填写")
            values[key] = {}
        else:
            try:
                abnormal = check(i, v)
            except HTTPException as exc:
                raise HTTPException(422, i["label"] + " · " + exc.detail) from exc
            if i["type"] == "多选":
                v = sorted(v)
            if abnormal:
                faults[key] = v
            values[key] = {"value": v}
            count += 1
    require(not set(answers) - values.keys(), "存在未定义字段")
    status = (
        "异常"
        if faults
        else "待核对"
        if not count
        else "含未检测项"
        if missing
        else "正常"
    )
    return {
        "values": values,
        "faults": faults,
        "status": status,
        "qualifying": bool(count),
    }
