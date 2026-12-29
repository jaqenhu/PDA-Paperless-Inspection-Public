"""Synthetic data only. Do not reapply after initial seed."""

from pathlib import Path

from .catalog import Entity, Form, save_form, write_entity
from .db import one


def seed(db):
    w = "W1"
    if one(db, "SELECT 1 FROM catalog WHERE workshop=:w", w=w):
        return

    def add(kind, code, name, **attrs):
        write_entity(db, w, Entity(kind=kind, code=code, name=name, **attrs), "admin")

    for code in "XYZ":
        add("project", code, "项目 " + code)
    lines = [
        ("YH", "压花", "自动压花机"),
        ("TH", "贴合", "自动贴合机"),
        ("JB", "检包", "自动检包机"),
        ("ZZ", "组装", "自动组装机"),
    ]
    for i, (code, name, machine) in enumerate(lines, 1):
        add("line", "L" + str(i), str(i) + "号" + name + "线")
        add("process", code, name)
        base = [
            {
                "code": "pressure",
                "label": "设备气压",
                "type": "数值",
                "unit": "MPa",
                "low": "0.40",
                "high": "0.60",
                "voice": True,
            },
            {
                "code": "hold",
                "label": "保压时间",
                "type": "数值",
                "unit": "s",
                "low": "5",
                "high": "8",
                "scale": 0,
                "voice": True,
            },
            {
                "code": "sound",
                "label": "设备异响",
                "type": "单选",
                "options": ["正常", "异常"],
                "abnormal": ["异常"],
            },
            {
                "code": "note",
                "label": "异常说明",
                "type": "长文本",
                "required": False,
                "voice": True,
            },
            {"code": "photo", "label": "现场照片", "type": "图片", "required": False},
        ]
        y = [
            dict(base[0], low="0.50", high="0.70"),
            {
                "code": "temp",
                "label": "温度",
                "type": "数值",
                "unit": "℃",
                "low": "60",
                "high": "80",
            },
            *base[2:],
        ]
        save_form(
            db,
            w,
            code,
            Form(base=base, variants={"X": None, "Y": y, "Z": None}),
            0,
            "admin",
            True,
        )
        for n in (1, 2):
            attrs = {"owner": "巡检员A" if n == 1 else "巡检员B"}
            if code == "YH" and n == 1:
                attrs["photo"] = str(
                    one(
                        db,
                        "INSERT INTO catalog_images(workshop,content,mime) VALUES('W1',:pic,'image/png') RETURNING id",
                        pic=Path("fixtures/press.png").read_bytes(),
                    )["id"]
                )
            add(
                "device",
                f"{code}-{n:03}",
                machine,
                process=code,
                line="L" + str(i),
                location="A区" if n == 1 else "B区",
                state="停机" if n == 2 and i % 2 == 0 else "在用",
                project="X" if n == 1 else "Y",
                attrs=attrs,
            )
