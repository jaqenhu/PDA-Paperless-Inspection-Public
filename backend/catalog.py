"""Workshop-scoped catalog. All writers take the workshop lock before checking revisions."""

import json
import os
import re
import uuid
from decimal import Decimal
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .db import one, rows, run

QR_BASE = (
    os.getenv("INSPECTION_QR_BASE", "https://inspection.test").rstrip("/") + "/device/"
)
UNITS = [
    "MPa",
    "kPa",
    "Pa",
    "bar",
    "psi",
    "N",
    "kN",
    "N·m",
    "kg",
    "g",
    "mg",
    "t",
    "℃",
    "°C",
    "°F",
    "%",
    "mm",
    "cm",
    "m",
    "μm",
    "s",
    "ms",
    "min",
    "h",
    "V",
    "A",
    "W",
    "kW",
    "Hz",
    "rpm",
    "r/min",
    "L",
    "L/min",
    "m/s",
    "m/min",
    "dB",
    "次",
    "个",
    "件",
]
TYPES = [
    "数值",
    "单选",
    "多选",
    "下拉",
    "短文本",
    "长文本",
    "日期时间",
    "图片",
    "说明",
    "参考图",
]
CODE = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$"


def require(value, msg, status=422):
    if not value:
        raise HTTPException(status, msg)


def encode(data):
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, default=str, allow_nan=False
    )


def lock(db, shop):
    one(db, "SELECT id FROM workshops WHERE id=:w FOR UPDATE", w=shop)


class Entity(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    kind: Literal["project", "line", "process", "device"]
    code: str = Field(pattern=CODE)
    name: str = Field(min_length=1, max_length=80)
    rev: int = 0
    enabled: bool = True
    process: str = ""
    line: str = ""
    location: str = Field(default="", max_length=100)
    project: str = ""
    state: Literal["在用", "停机", "维修", "报废"] = "在用"
    attrs: dict[str, str] = {}


def find(db, w, kind, code):
    return one(
        db,
        "SELECT * FROM catalog WHERE workshop=:w AND kind=:kind AND code=:code",
        w=w,
        kind=kind,
        code=code,
    )


def usable(db, w, kind, code):
    row = find(db, w, kind, code)
    require(
        row and row["enabled"],
        f"未找到已启用的{ {'process': '工序', 'project': '项目', 'line': '产线'}[kind] } {code}",
    )
    return row


def image_ok(db, w, value):
    if value:
        require(
            one(
                db,
                "SELECT 1 FROM catalog_images WHERE workshop=:w AND id::text=:id",
                w=w,
                id=value,
            ),
            "图片不存在或未授权",
        )


def validate_entity(db, w, e):
    require(
        all(len(v) <= 500 for v in e.attrs.values()) and len(e.attrs) <= 12,
        "扩展字段过长",
    )
    if e.kind != "device":
        current = find(db, w, e.kind, e.code)
        if not e.enabled:
            col = {"process": "process", "line": "line", "project": "project"}[e.kind]
            require(
                not one(
                    db,
                    f"SELECT 1 FROM devices WHERE workshop=:w AND {col}=:code AND state!='报废'",
                    w=w,
                    code=e.code,
                ),
                "已关联设备，请先解除关联",
            )
    else:
        current = one(db, "SELECT * FROM devices WHERE code=:code", code=e.code)
        require(not current or current["workshop"] == w, "设备编号已占用", 409)
        require(e.location, "位置不能为空")
        usable(db, w, "process", e.process)
        if e.line:
            usable(db, w, "line", e.line)
        image_ok(db, w, e.attrs.get("photo"))
        if current:
            require(e.project == current["project"], "请通过换产修改当前生产项目")
        if e.project:
            resolve(db, w, e.process, e.project)
    require(
        (current["rev"] if current else 0) == e.rev,
        "编号已存在或数据已变化，请刷新后重试",
        409,
    )


def write_entity(db, w, e, actor):
    validate_entity(db, w, e)
    p = dict(e.model_dump(), w=w)
    p["attrs"] = encode(e.attrs)
    if e.kind == "device":
        if e.rev:
            run(
                db,
                """UPDATE devices SET name=:name,process=:process,line=:line,location=:location,state=:state,
                attrs=CAST(:attrs AS jsonb),rev=rev+1 WHERE workshop=:w AND code=:code""",
                **p,
            )
        else:
            run(
                db,
                """INSERT INTO devices(workshop,code,name,process,line,project,location,state,attrs)
                VALUES(:w,:code,:name,:process,:line,:project,:location,:state,CAST(:attrs AS jsonb))""",
                **p,
            )
            if e.project:
                assign_log(db, w, e.code, "", e.project, actor, "初始", uuid.uuid4())
    else:
        run(
            db,
            """INSERT INTO catalog(workshop,kind,code,name,enabled,attrs)
          VALUES (:w,:kind,:code,:name,:enabled,CAST(:attrs AS jsonb))
          ON CONFLICT(workshop,kind,code) DO UPDATE SET name=excluded.name,enabled=excluded.enabled,
          attrs=excluded.attrs,rev=catalog.rev+1""",
            **p,
        )


def assign_log(db, w, device, old, new, actor, mode, batch):
    run(
        db,
        """INSERT INTO assignments(workshop,device,previous,project,actor,mode,batch)
    VALUES(:w,:d,:old,:new,:actor,:mode,:batch)""",
        w=w,
        d=device,
        old=old,
        new=new,
        actor=actor,
        mode=mode,
        batch=batch,
    )


class Item(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    code: str = Field(pattern=CODE)
    label: str = Field(min_length=1, max_length=60)
    group: str = Field(default="运行参数", min_length=1, max_length=60)
    type: str
    unit: str = ""
    low: str = ""
    high: str = ""
    scale: int = Field(default=2, ge=0, le=8)
    incLow: bool = True
    incHigh: bool = True
    required: bool = True
    voice: bool = False
    na: bool = False
    unavailable: bool = False
    reason: bool = False
    options: list[str] = []
    abnormal: list[str] = []
    instructions: str = Field(default="", max_length=500)
    image: str = ""
    length: int = Field(default=200, ge=1, le=5000)
    count: int = Field(default=3, ge=1, le=20)


def validate_item(i):
    require(i.type in TYPES, "检查类型无效")
    if i.type == "数值":
        require(not i.unit or i.unit in UNITS, "单位不支持")
        for col, val in [("下限", i.low), ("上限", i.high)]:
            if val:
                require(
                    re.fullmatch(r"-?\d{1,14}(\.\d+)?", val)
                    and len(val.partition(".")[2]) <= i.scale,
                    col + "精度或格式错误",
                )
        if i.low and i.high:
            require(
                Decimal(i.low) < Decimal(i.high)
                or (Decimal(i.low) == Decimal(i.high) and i.incLow and i.incHigh),
                "上限与下限范围无效",
            )
    else:
        require(not (i.unit or i.low or i.high), "非数值项不能设置单位或阈值")
    if i.type in ["单选", "多选", "下拉"]:
        require(
            i.options
            and all(i.options)
            and len(set(i.options)) == len(i.options)
            and set(i.abnormal) <= set(i.options),
            "选项不能为空、重复或引用未知选项",
        )
    if i.type == "参考图":
        require(i.image, "参考图不能为空")
    if i.type in ["说明", "参考图"]:
        require(not i.required, "只读项目不能必填")


class Form(BaseModel):
    generic: bool = False
    base: list[Item] = Field(max_length=300)
    variants: dict[str, list[Item] | None] = {}


def check_form(db, w, form):
    kinds = {}
    require("" not in form.variants, "项目编号为空")
    for project, items in [("", form.base), *form.variants.items()]:
        if project:
            usable(db, w, "project", project)
        if items is None:
            continue
        require(
            0 < len(items) <= 300
            and any(i.type not in ["说明", "参考图"] for i in items),
            "每个模板需有 1 至 300 项且包含可填写字段",
        )
        seen = set()
        for n, i in enumerate(items, 1):
            try:
                require(i.code not in seen, "字段编码重复")
                require(
                    kinds.setdefault(i.code, i.type) == i.type,
                    "项目间同一编码类型不一致",
                )
                seen.add(i.code)
                validate_item(i)
                image_ok(db, w, i.image)
            except HTTPException as exc:
                raise HTTPException(
                    422, f"{project or '基础模板'} 第 {n} 行 · {i.label} · {exc.detail}"
                ) from exc


def save_form(db, w, process, form, rev, actor, publish=False, restore=None):
    usable(db, w, "process", process)
    current = one(
        db, "SELECT * FROM templates WHERE workshop=:w AND process=:p", w=w, p=process
    )
    require(
        (current["rev"] if current else 0) == rev, "草稿已有更新，请刷新后重新核对", 409
    )
    if restore:
        previous = one(
            db,
            "SELECT content FROM releases WHERE workshop=:w AND process=:p AND version=:v",
            w=w,
            p=process,
            v=restore,
        )
        require(previous, "版本不存在")
        form = Form.model_validate(previous["content"])
    if publish:
        check_form(db, w, form)
        bound = rows(
            db,
            "SELECT DISTINCT project FROM devices WHERE workshop=:w AND process=:p AND project<>'' AND state!='报废'",
            w=w,
            p=process,
        )
        for item in bound:
            require(
                item["project"] in form.variants,
                "存在未配置的在用项目 " + item["project"],
            )
    content = encode(form.model_dump())
    result = one(
        db,
        """INSERT INTO templates(workshop,process,draft,version) VALUES(:w,:p,CAST(:data AS jsonb),:step)
        ON CONFLICT(workshop,process) DO UPDATE SET draft=excluded.draft,rev=templates.rev+1,version=templates.version+:step
        RETURNING rev,version""",
        w=w,
        p=process,
        data=content,
        step=int(publish),
    )
    if publish:
        run(
            db,
            """INSERT INTO releases(workshop,process,version,content,actor,restored_from)
          VALUES(:w,:p,:v,CAST(:data AS jsonb),:actor,:restore)""",
            w=w,
            p=process,
            v=result["version"],
            data=content,
            actor=actor,
            restore=restore,
        )
    return result


def resolve(db, w, process, project):
    usable(db, w, "process", process)
    if project:
        usable(db, w, "project", project)
    r = one(
        db,
        """SELECT r.version,r.content FROM releases r JOIN templates t USING(workshop,process,version)
        WHERE r.workshop=:w AND r.process=:p""",
        w=w,
        p=process,
    )
    require(r, "工序尚无已发布模板")
    c = r["content"]
    require(
        (project in c["variants"]) if project else c["generic"],
        "未配置适用的项目或通用模板",
    )
    return {"version": r["version"], "items": c["variants"].get(project) or c["base"]}


class SwitchRequest(BaseModel):
    mode: Literal["设备", "工序", "产线"]
    keys: list[str] = Field(min_length=1, max_length=500)
    project: str
    token: str = ""


def switch(db, w, data, actor):
    from .db import digest

    column = {"设备": "code", "工序": "process", "产线": "line"}[data.mode]
    require(all(data.keys), "请选择换产范围")
    result = rows(
        db,
        f"""SELECT code,process,project,rev,state FROM devices
       WHERE workshop=:w AND {column}=ANY(:keys) ORDER BY code FOR UPDATE""",
        w=w,
        keys=data.keys,
    )
    require(
        result and (data.mode != "设备" or len(result) == len(set(data.keys))),
        "所选设备不存在或不在权限范围内",
    )
    changes = []
    for r in result:
        error = ""
        version = None
        try:
            require(r["state"] != "报废", "设备已报废")
            version = resolve(db, w, r["process"], data.project)["version"]
        except HTTPException as exc:
            error = exc.detail
        changes.append(dict(r, version=version, error=error))
    token = digest(encode([w, data.mode, data.project, changes]))
    if data.token:
        require(data.token == token, "设备或模板已变化，请重新预览", 409)
        require(not any(r["error"] for r in changes), "请先解决全部适配问题")
        batch = uuid.uuid4()
        for r in changes:
            if r["project"] == data.project:
                continue
            run(
                db,
                "UPDATE devices SET project=:p,rev=rev+1 WHERE workshop=:w AND code=:c",
                w=w,
                p=data.project,
                c=r["code"],
            )
            assign_log(
                db, w, r["code"], r["project"], data.project, actor, data.mode, batch
            )
    return {"changes": changes, "token": token}
