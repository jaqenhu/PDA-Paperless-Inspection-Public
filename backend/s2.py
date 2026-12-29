import base64
import io
import re
from uuid import UUID
from zipfile import ZipFile

import qrcode
from fastapi import APIRouter, Depends, HTTPException, Response
from PIL import Image
from pydantic import BaseModel, Field

from . import catalog as core
from . import sheets
from .db import one, rows, run


def png(qr):
    image = qrcode.make(core.QR_BASE + str(qr), box_size=10, border=4)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


class Draft(BaseModel):
    process: str
    rev: int
    form: core.Form
    publish: bool = False
    restore: int | None = None


class Payload(BaseModel):
    data: str = Field(max_length=4200000)


class Codes(BaseModel):
    codes: list[str] = Field(min_length=1, max_length=500)


class Shop(BaseModel):
    code: str = Field(pattern=core.CODE)
    name: str = Field(min_length=1, max_length=40)
    login: str = Field(default="", max_length=32)


def register(app, transaction, identity, admin, log, members, member):
    router = APIRouter(prefix="/api/v1/catalog")

    @router.get("")
    def view(user=Depends(admin), db=Depends(transaction, scope="function")):
        w = user["workshop"]
        return {
            "shop": w,
            "name": user["shop_name"],
            "units": core.UNITS,
            "types": core.TYPES,
            "catalog": rows(
                db,
                "SELECT kind,code,name,enabled,attrs,rev FROM catalog WHERE workshop=:w ORDER BY kind,code",
                w=w,
            ),
            "devices": rows(
                db,
                "SELECT code,qr,name,process,line,project,location,state,attrs,rev FROM devices WHERE workshop=:w ORDER BY code",
                w=w,
            ),
            "templates": rows(
                db, "SELECT * FROM templates WHERE workshop=:w ORDER BY process", w=w
            ),
            "history": rows(
                db,
                "SELECT * FROM assignments WHERE workshop=:w ORDER BY id DESC LIMIT 1000",
                w=w,
            ),
            "versions": rows(
                db,
                "SELECT process,version,actor,at,restored_from FROM releases WHERE workshop=:w ORDER BY version DESC",
                w=w,
            ),
        }

    @router.post("/shop")
    def shop(
        data: Shop, user=Depends(admin), db=Depends(transaction, scope="function")
    ):
        core.require(data.name.strip(), "车间名称不能为空")
        if data.code == user["workshop"]:
            run(
                db, "UPDATE workshops SET name=:n WHERE id=:w", n=data.name, w=data.code
            )
        else:
            core.require(
                user["manage_shops"] and data.login,
                "只有系统管理员可新建车间，需指定新管理员",
                403,
            )
            run(db, "INSERT INTO workshops VALUES(:w,:n)", w=data.code, n=data.name)
            run(db, "INSERT INTO settings(workshop) VALUES(:w)", w=data.code)
            core.require(
                re.fullmatch(r"[a-zA-Z0-9_.-]{2,32}", data.login), "账号格式错误"
            )
            log(db, user, "新建车间", data.code)
            return members(
                [member(login=data.login, name="车间管理员", role="admin")],
                dict(user, workshop=data.code),
                db,
            )
        log(db, user, "更新车间", data.code)
        return {"ok": True}

    @router.post("/entity")
    def entity(
        data: core.Entity,
        user=Depends(admin),
        db=Depends(transaction, scope="function"),
    ):
        core.lock(db, user["workshop"])
        core.write_entity(db, user["workshop"], data, user["login"])
        log(
            db,
            user,
            ("编辑" if data.rev else "新建")
            + {"device": "设备", "process": "工序", "project": "项目", "line": "产线"}[
                data.kind
            ],
            data.code,
        )
        return {"ok": True}

    @router.post("/form")
    def form(
        data: Draft, user=Depends(admin), db=Depends(transaction, scope="function")
    ):
        core.lock(db, user["workshop"])
        core.require(not data.restore or data.publish, "回滚必须发布")
        result = core.save_form(
            db,
            user["workshop"],
            data.process,
            data.form,
            data.rev,
            user["login"],
            data.publish,
            data.restore,
        )
        log(
            db,
            user,
            "回滚发布"
            if data.restore
            else ("发布模板" if data.publish else "保存草稿"),
            data.process + " V" + str(result["version"]),
        )
        return result

    @router.get("/version/{process}/{version}")
    def version(
        process: str,
        version: int,
        user=Depends(admin),
        db=Depends(transaction, scope="function"),
    ):
        r = one(
            db,
            "SELECT * FROM releases WHERE workshop=:w AND process=:p AND version=:v",
            w=user["workshop"],
            p=process,
            v=version,
        )
        core.require(r, "版本不存在", 404)
        return r

    @router.post("/switch")
    def change(
        data: core.SwitchRequest,
        user=Depends(admin),
        db=Depends(transaction, scope="function"),
    ):
        core.lock(db, user["workshop"])
        result = core.switch(db, user["workshop"], data, user["login"])
        if data.token:
            log(db, user, "确认换产", data.mode + " → " + (data.project or "通用"))
        return result

    @router.post("/resolve")
    def resolve(
        data: Payload, user=Depends(identity), db=Depends(transaction, scope="function")
    ):
        core.require(user["role"] != "viewer", "无巡检权限", 403)
        core.require(data.data.startswith(core.QR_BASE), "非本系统设备链接")
        row = one(
            db,
            "SELECT * FROM devices WHERE workshop=:w AND qr::text=:q",
            w=user["workshop"],
            q=data.data[len(core.QR_BASE) :],
        )
        core.require(row, "未知设备或无访问权限", 404)
        core.require(row["state"] == "在用", "设备未在用")
        return {
            "device": row,
            **core.resolve(db, user["workshop"], row["process"], row["project"]),
        }

    @router.get("/qr/{code}")
    def qr(code: str, user=Depends(admin), db=Depends(transaction, scope="function")):
        row = one(
            db,
            "SELECT qr FROM devices WHERE workshop=:w AND code=:c",
            w=user["workshop"],
            c=code,
        )
        core.require(row, "设备不存在", 404)
        return Response(png(row["qr"]), media_type="image/png")

    @router.post("/zip")
    def download(
        data: Codes, user=Depends(admin), db=Depends(transaction, scope="function")
    ):
        selected = rows(
            db,
            "SELECT code,qr FROM devices WHERE workshop=:w AND code=ANY(:c)",
            w=user["workshop"],
            c=data.codes,
        )
        core.require(len(selected) == len(data.codes), "请重新选择设备")
        buf = io.BytesIO()
        with ZipFile(buf, "w") as z:
            for row in selected:
                z.writestr(row["code"] + ".png", png(row["qr"]))
        log(db, user, "批量下载二维码", str(len(selected)))
        return Response(buf.getvalue(), media_type="application/zip")

    @router.post("/image")
    def upload(
        data: Payload, user=Depends(admin), db=Depends(transaction, scope="function")
    ):
        try:
            raw = base64.b64decode(data.data, validate=True)
            with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as img:
                core.require(img.width * img.height <= 12000000, "图片像素过大")
                img.thumbnail((1400, 1400))
                buf = io.BytesIO()
                img.convert("RGB").save(buf, format="JPEG", quality=88)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise HTTPException(422, "图片格式不支持") from exc
        return one(
            db,
            "INSERT INTO catalog_images(workshop,content,mime) VALUES(:w,:d,'image/jpeg') RETURNING id",
            w=user["workshop"],
            d=buf.getvalue(),
        )

    @router.get("/image/{key}")
    def photo(
        key: UUID, user=Depends(identity), db=Depends(transaction, scope="function")
    ):
        row = one(
            db,
            "SELECT * FROM catalog_images WHERE workshop=:w AND id=:id",
            w=user["workshop"],
            id=key,
        )
        core.require(row, "图片不存在", 404)
        return Response(row["content"], media_type=row["mime"])

    @router.get("/sample/{kind}")
    def sample(kind: str, user=Depends(admin)):
        return Response(
            sheets.workbook(kind),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{kind}.xlsx"'},
        )

    @router.post("/preview/{kind}")
    def preview(
        kind: str,
        data: Payload,
        user=Depends(admin),
        db=Depends(transaction, scope="function"),
    ):
        return sheets.preview(db, user, kind, data.data, member)

    @router.post("/confirm/{token}")
    def confirm(
        token: UUID, user=Depends(admin), db=Depends(transaction, scope="function")
    ):
        core.lock(db, user["workshop"])
        result = sheets.confirm(db, user, token, member, members)
        log(db, user, "确认 Excel 导入", str(token))
        return result

    app.include_router(router)
