"""Strict, bounded import of standard S2 workbooks."""

import base64
import io
import re
from zipfile import ZipFile

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import ValidationError

from .catalog import (
    Entity,
    Form,
    Item,
    check_form,
    encode,
    require,
    save_form,
    usable,
    validate_entity,
    validate_item,
    write_entity,
)
from .db import one, run

SCHEMAS = {
    "people": (
        "人员",
        ["账号", "姓名", "角色", "主责工序"],
        ["staff01", "示例员工", "巡检员", "压花"],
    ),
    "project": (
        "项目",
        ["项目编号", "项目名称", "委托方", "产品型号"],
        ["NEW-X", "示例项目", "示例单位", "A-01"],
    ),
    "device": (
        "设备",
        [
            "设备编号",
            "设备名称",
            "工序编码",
            "位置",
            "产线编码",
            "项目编号",
            "设备状态",
            "型号",
            "厂家",
            "负责人",
            "备注",
        ],
        [
            "TEST-001",
            "测试设备",
            "YH",
            "A区",
            "L1",
            "X",
            "在用",
            "T1",
            "示例",
            "巡检员A",
            "",
        ],
    ),
    "form": (
        "模板",
        [
            "工序编码",
            "项目编号",
            "分组",
            "字段编码",
            "名称",
            "类型",
            "单位",
            "下限",
            "上限",
            "必填",
            "选项",
            "顺序",
            "小数位",
            "异常选项",
        ],
        [
            "YH",
            "",
            "运行参数",
            "pressure",
            "设备气压",
            "数值",
            "MPa",
            "0.40",
            "0.60",
            "是",
            "",
            1,
            2,
            "",
        ],
    ),
}
ROLES = {"管理员": "admin", "巡检员": "inspector", "只读用户": "viewer"}


class CellError(ValueError):
    def __init__(self, col, message):
        self.col = col
        super().__init__(message)


def workbook(kind):
    require(kind in SCHEMAS, "未知模板")
    title, headers, example = SCHEMAS[kind]
    book = Workbook()
    sheet = book.active
    sheet.title = title
    sheet.append(headers)
    sheet.append(example)
    for j, c in enumerate(sheet[1], 1):
        c.font = Font(color="FFFFFF", bold=True)
        c.fill = PatternFill("solid", fgColor="1555F5")
        sheet.column_dimensions[get_column_letter(j)].width = 20
        if j <= 2:
            sheet.cell(2, j).number_format = "@"
    sheet.freeze_panes = "A2"
    help_sheet = book.create_sheet("填写说明")
    help_sheet.column_dimensions["A"].width = 108
    for line in [
        "第 2 行为示例，导入前请替换。仅导入首张工作表，保留表头，不使用公式或合并单元格。",
        "编号使用文本，避免丢失前导零。已有档案不会覆盖。每次最多 500 行，人员 50 行。",
        "设备状态填在用、停机、维修或报废。填写项目需有已发布的对应模板。角色填管理员、巡检员、只读用户。",
        "模板按工序及项目分组。项目编号空白代表基础模板。导入替换对应组的草稿，保留其他组和已发布版本。",
        "选项与异常选项以 | 分隔。必填使用是或否。数值上下限可单边留空。小数位为 0 至 8。",
    ]:
        help_sheet.append([line])
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


def parse_sheet(kind, raw):
    title, headers, _ = SCHEMAS[kind]
    try:
        require(len(raw) <= 4_000_000, "文件过大")
        content = base64.b64decode(raw, validate=True)
        with ZipFile(io.BytesIO(content)) as z:
            require(
                len(z.infolist()) < 100
                and sum(i.file_size for i in z.infolist()) <= 16_000_000
                and not any(
                    "vbaProject" in n or "externalLinks" in n for n in z.namelist()
                ),
                "文件含外部链接、宏或超出容量",
            )
        book = load_workbook(io.BytesIO(content), read_only=True, keep_links=False)
        sheet = book.worksheets[0]
        require(
            sheet.title == title
            and sheet.max_column == len(headers)
            and sheet.max_row <= 501,
            "请使用标准模板，最多 500 行",
        )
        lines = list(sheet.rows)
        actual = [c.value for c in lines[0]]
        # Accept the original project template without relaxing other columns.
        if kind == "project" and actual[2] == "客户":
            actual[2] = headers[2]
        require(actual == headers, "表头与标准模板不一致")
        for line in lines:
            for c in line:
                if c.data_type in ["f", "e"]:
                    raise HTTPException(422, f"{title} {c.coordinate} 禁止公式或错误值")
        return [
            [str(c.value).strip() if c.value is not None else "" for c in line]
            for line in lines[1:]
        ]
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "无法读取，请上传标准 xlsx 文件") from exc


def inspect(db, w, kind, lines, member):
    title, headers, _ = SCHEMAS[kind]
    seen = set()
    data = []
    errors = []
    forms = {}
    for n, row in enumerate(lines, 2):
        if not any(row):
            continue
        code, name = row[:2]
        try:
            key = tuple(row[:2] + [row[3]]) if kind == "form" else code
            if key in seen:
                raise CellError(4 if kind == "form" else 1, "编号重复")
            seen.add(key)
            if kind == "people":
                if row[2] not in ROLES:
                    raise CellError(3, "角色无效")
                if one(db, "SELECT login FROM users WHERE login=:l", l=code):
                    raise CellError(1, "账号已存在")
                data.append(
                    member(
                        login=code, name=name, role=ROLES[row[2]], duty=row[3]
                    ).model_dump()
                )
            elif kind == "form":
                usable(db, w, "process", code)
                if name:
                    usable(db, w, "project", name)
                if row[9] not in ["是", "否"]:
                    raise CellError(10, "请填写是或否")
                if not re.fullmatch(r"[1-9]\d{0,3}", row[11]):
                    raise CellError(12, "请填写正整数")
                item = Item(
                    group=row[2],
                    code=row[3],
                    label=row[4],
                    type=row[5],
                    unit=row[6],
                    low=row[7],
                    high=row[8],
                    required=row[9] == "是",
                    options=row[10].split("|") if row[10] else [],
                    scale=row[12] or 2,
                    abnormal=row[13].split("|") if row[13] else [],
                )
                validate_item(item)
                group = forms.setdefault(code, {}).setdefault(name, {})
                if row[11] in group:
                    raise CellError(12, "顺序重复")
                group[row[11]] = item.model_dump()
            else:
                e = Entity(
                    kind=kind,
                    code=code,
                    name=name,
                    **(
                        {"attrs": {"customer": row[2], "model": row[3]}}
                        if kind == "project"
                        else {
                            "process": row[2],
                            "location": row[3],
                            "line": row[4],
                            "project": row[5],
                            "state": row[6] or "在用",
                            "attrs": dict(
                                zip(
                                    ["model", "maker", "owner", "notes"],
                                    row[7:],
                                    strict=True,
                                )
                            ),
                        }
                    ),
                )
                validate_entity(db, w, e)
                data.append(e.model_dump())
        except (CellError, HTTPException, ValidationError) as exc:
            if isinstance(exc, CellError):
                col, msg = exc.col, str(exc)
            elif isinstance(exc, ValidationError):
                field = exc.errors()[0]["loc"][0]
                col = {
                    "code": 4 if kind == "form" else 1,
                    "name": 2,
                    "state": 7,
                    "label": 5,
                    "group": 3,
                    "scale": 13,
                }.get(field, 1)
                msg = "格式错误或缺少必填内容"
            else:
                msg = exc.detail
                fields = (
                    {
                        "工序": 1,
                        "项目": 2,
                        "单位": 7,
                        "上限": 9,
                        "下限": 8,
                        "类型": 6,
                        "选项": 11,
                        "必填": 10,
                        "参考图": 6,
                    }
                    if kind == "form"
                    else {"工序": 3, "产线": 5, "项目": 6, "位置": 4, "模板": 6}
                )
                col = next((v for k, v in fields.items() if k in msg), 1)
            errors.append(
                f"{title} · {get_column_letter(col)}{n} {headers[col - 1]} · {msg}"
            )
    for process, groups in forms.items():
        current = one(
            db,
            "SELECT rev,draft FROM templates WHERE workshop=:w AND process=:p",
            w=w,
            p=process,
        )
        form = (
            current["draft"]
            if current
            else {"base": [], "variants": {}, "generic": False}
        )
        for project, group in groups.items():
            items = [group[k] for k in sorted(group, key=int)]
            if project:
                form["variants"][project] = items
            else:
                form["base"] = items
        try:
            check_form(db, w, Form.model_validate(form))
        except HTTPException as exc:
            errors.append(f"{title} · {process} · {exc.detail}")
        data.append(
            {"process": process, "rev": current["rev"] if current else 0, "form": form}
        )
    if kind == "people" and len(data) > 50:
        errors.append("人员每批最多 50 人")
    if not data and not errors:
        errors.append("文件为空")
    return data, errors


def preview(db, user, kind, raw, member):
    require(kind in SCHEMAS, "未知类型")
    lines = parse_sheet(kind, raw)
    data, errors = inspect(db, user["workshop"], kind, lines, member)
    run(db, "DELETE FROM import_previews WHERE expires<now()")
    token = None
    if not errors:
        token = one(
            db,
            """INSERT INTO import_previews(owner_id,workshop,kind,payload)
        VALUES(:u,:w,:k,CAST(:d AS jsonb)) RETURNING id""",
            u=user["id"],
            w=user["workshop"],
            k=kind,
            d=encode(data),
        )["id"]
    return {
        "token": token,
        "errors": errors,
        "headers": SCHEMAS[kind][1],
        "rows": [r for r in lines if any(r)],
        "updates": [d["process"] for d in data if kind == "form" and d["rev"]],
    }


def confirm(db, user, token, member, members):
    w = user["workshop"]
    p = one(
        db,
        """DELETE FROM import_previews WHERE id=:id AND owner_id=:u AND workshop=:w AND expires>now()
       RETURNING kind,payload""",
        id=token,
        u=user["id"],
        w=w,
    )
    require(p, "预检不存在或已过期，请重新上传", 409)
    if p["kind"] == "people":
        return members([member(**m) for m in p["payload"]], user, db)
    for entry in p["payload"]:
        if p["kind"] == "form":
            form = Form.model_validate(entry["form"])
            check_form(db, w, form)
            save_form(db, w, entry["process"], form, entry["rev"], user["login"])
        else:
            write_entity(db, w, Entity(**entry), user["login"])
    return {"ok": True}
