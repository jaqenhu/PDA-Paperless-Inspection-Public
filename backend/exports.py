"""XLSX exports. Strings are explicitly typed to keep user data inert."""

import calendar
import io
import re
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .catalog import require
from .db import rows
from .reporting import query, standard


def sheet(book, title, head, records):
    name = re.sub(r"[\\/*?:\[\]]", "_", title).strip("'")[:31] or "明细"
    base = name
    index = 1
    while name.lower() in {x.lower() for x in book.sheetnames}:
        index += 1
        name = base[:26] + "_" + str(index)
    ws = book.create_sheet(name)
    ws.freeze_panes = "C2"
    ws.sheet_view.showGridLines = False
    widths = [max(13, len(str(x)) * 2 + 3) for x in head]
    require(len(head) <= 16384, "导出列数过多，请缩小范围")
    heading = Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
    warning = Font(name="微软雅黑", size=10, color="B71B33")
    normal = Font(name="微软雅黑", size=10, color="162742")
    blue, stripe, white = (
        PatternFill("solid", fgColor=c) for c in ("1555F5", "F2F6FE", "FFFFFF")
    )
    align = Alignment(vertical="center", wrap_text=True)
    for n, record in enumerate([head, *records], 1):
        for col, value in enumerate(record, 1):
            if isinstance(value, str):
                value = re.sub(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]", "", value)
            c = ws.cell(n, col, value)
            if isinstance(value, str):
                c.data_type = "s"
            c.font = heading if n == 1 else warning if value == "异常" else normal
            c.fill = blue if n == 1 else stripe if n % 2 == 0 else white
            c.alignment = align
            widths[col - 1] = max(widths[col - 1], min(48, len(str(value)) * 2 + 3))
        ws.row_dimensions[n].height = 30 if n == 1 else 34
    ws.auto_filter.ref = ws.dimensions
    for col, width in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(col)].width = width


def item_row(i):
    return [
        i["code"],
        i["group"],
        i["label"],
        i["type"],
        i["unit"],
        standard(i),
        i["required"],
        i["scale"],
        "、".join(i["options"]),
        i["instructions"],
        i["na"],
        i["unavailable"],
        i["reason"],
        i["voice"],
        i["count"],
        i["length"],
        i.get("image", ""),
    ]


ITEMS = [
    "字段编码",
    "分组",
    "检查项",
    "类型",
    "单位",
    "判定标准",
    "必填",
    "小数位",
    "选项",
    "检查方法",
    "允许不适用",
    "允许无法检测",
    "原因必填",
    "语音",
    "图片上限",
    "字数限制",
    "参考图编号",
]


def archives(db, w, book):
    ds = rows(db, "SELECT * FROM devices WHERE workshop=:w ORDER BY code", w=w)
    sheet(
        book,
        "设备台账",
        [
            "设备号",
            "名称",
            "工序",
            "产线",
            "位置",
            "项目",
            "状态",
            "负责人",
            "二维码标识",
        ],
        [
            [
                d["code"],
                d["name"],
                d["process"],
                d["line"],
                d["location"],
                d["project"],
                d["state"],
                d["attrs"].get("owner"),
                str(d["qr"]),
            ]
            for d in ds
        ],
    )
    ps = rows(
        db,
        "SELECT * FROM catalog WHERE workshop=:w AND kind='project' ORDER BY code",
        w=w,
    )
    sheet(
        book,
        "项目档案",
        ["项目号", "名称", "启用", "修订", "属性"],
        [[p["code"], p["name"], p["enabled"], p["rev"], str(p["attrs"])] for p in ps],
    )
    templates = rows(
        db,
        """SELECT t.*,r.content FROM templates t LEFT JOIN releases r USING(workshop,process,version)
        WHERE t.workshop=:w ORDER BY t.process""",
        w=w,
    )
    out = []
    for t in templates:
        for version, form in [
            (t["version"], t["content"]),
            ("草稿 " + str(t["rev"]), t["draft"]),
        ]:
            if not form:
                continue
            for project, items in [("基础", form["base"]), *form["variants"].items()]:
                for i in items or form["base"]:
                    out.append(
                        [
                            t["process"],
                            version,
                            project,
                            items is None,
                            form["generic"],
                            *item_row(i),
                        ]
                    )
    sheet(
        book, "模板配置", ["工序", "版本", "项目", "继承基础", "允许通用", *ITEMS], out
    )
    return len(ds) + len(ps) + len(out)


def workbook(db, w, q, mode):
    book = Workbook()
    book.remove(book.active)
    if mode == "F":
        count = archives(db, w, book)
    else:
        if mode in ("A", "B"):
            require(
                q.start
                and q.end
                and q.start.strftime("%Y%m") == q.end.strftime("%Y%m")
                and q.start.day == 1
                and q.end.day == calendar.monthrange(q.start.year, q.start.month)[1],
                "请选择完整月份",
            )
            require(mode != "A" or len(q.devices) == 1, "请选择一台设备")
        if mode == "C":
            require(q.process, "请选择工序")
        report = query(db, w, q, issues=mode == "E", export=True)
        records = report["rows"]
        count = len(records)
        if mode == "E":
            sheet(
                book,
                "异常处理",
                [
                    "异常号",
                    "记录号",
                    "发现时间",
                    "设备",
                    "工序",
                    "项目",
                    "人员",
                    "项目名称",
                    "实测值",
                    "单位",
                    "标准",
                    "现场说明",
                    "状态",
                    "处理人",
                    "处理时间",
                    "处理说明",
                    "模板版本",
                    "发现修订",
                    "撤销修订",
                ],
                [
                    [
                        r[k]
                        for k in (
                            "fid",
                            "id",
                            "time",
                            "device",
                            "processName",
                            "project",
                            "actor",
                            "label",
                            "value",
                            "unit",
                            "standard",
                            "description",
                            "status",
                            "handled_by",
                            "handled",
                            "note",
                            "version",
                            "opened",
                            "retired",
                        )
                    ]
                    for r in records
                ],
            )
        else:
            groups = {}
            if mode in ("A", "B"):
                for d in q.devices:
                    require(
                        rows(
                            db,
                            "SELECT code FROM devices WHERE code=:d AND workshop=:w",
                            d=d,
                            w=w,
                        ),
                        "设备不在授权范围",
                        403,
                    )
                    groups[d] = []
                for r in records:
                    groups.setdefault(r["device"], []).append(r)
                require(len(groups) <= 500, "请分批导出，每次最多 500 台")
            if not groups:
                groups["工序汇总" if mode == "C" else "巡检流水"] = records
            for name, group in groups.items():
                keys = {k for r in group for k in r["values"]}
                fields = [f for f in report["fields"] if f["key"] in keys]
                labels = [
                    f["label"] + (" (" + f["unit"] + ")" if f["unit"] else "")
                    for f in fields
                ]
                labels = [
                    l
                    if labels.count(l) == 1
                    else l + " · " + f["code"] + " " + f["type"]
                    for l, f in zip(labels, fields, strict=True)
                ]
                out = []
                for r in group:
                    vals = []
                    for f in fields:
                        v = r["values"].get(f["key"], "—")
                        if (
                            f["type"] == "数值"
                            and re.fullmatch(r"-?[0-9]+(?:[.][0-9]+)?", v)
                            and len(v.replace(".", "").lstrip("-")) <= 15
                        ):
                            v = Decimal(v)
                        vals.append(v)
                    out.append(
                        [
                            r[k]
                            for k in (
                                "id",
                                "device",
                                "name",
                                "time",
                                "production",
                                "shift",
                                "processName",
                                "project",
                                "actor",
                                "version",
                                "rev",
                                "status",
                                "repeat_of",
                                "substitute",
                                "location",
                            )
                        ]
                        + vals
                    )
                sheet(
                    book,
                    name,
                    [
                        "记录号",
                        "设备号",
                        "名称",
                        "采集时间",
                        "生产日",
                        "班次",
                        "工序",
                        "项目",
                        "巡检人",
                        "模板版本",
                        "修订",
                        "判定",
                        "复查原单",
                        "代检",
                        "位置",
                        *labels,
                    ],
                    out,
                )
            sheet(
                book,
                "当次标准",
                ["记录号", "工序", "项目", "版本", *ITEMS],
                [
                    [r["id"], r["process"], r["project"], r["version"], *item_row(i)]
                    for r in records
                    for i in r["items"]
                ],
            )
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue(), count
