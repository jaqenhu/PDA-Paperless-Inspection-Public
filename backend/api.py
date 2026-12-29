import secrets
from typing import Literal
from uuid import UUID

from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from local import ROOT

from .backup import register as register_backup
from .db import ENV, digest, engine, one, passwords, rows, run
from .inspection import register as register_inspections
from .operations import register as register_operations
from .s2 import register as register_catalog

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
if ENV != "production":
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )
BASE = "/api/v1"
COOKIE = f"inspection_{ENV}_sid"
dummy = passwords.hash(secrets.token_urlsafe())


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method not in ("GET", "HEAD") and (
        request.headers.get("x-inspection") != "1"
        or request.headers.get("sec-fetch-site") == "cross-site"
    ):
        return JSONResponse({"detail": "请求来源无效"}, 403)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'"
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "请检查字段格式、长度和必填项"}, 422)


@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return JSONResponse({"detail": "编号重复或数据冲突，未保存任何更改"}, 409)


def transaction(request: Request):
    with engine.begin() as db:
        if request.url.path.rstrip("/") == BASE + "/ops/backup":
            run(db, "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        yield db


def log(db, user, action, target="", ok=True):
    run(
        db,
        """INSERT INTO audit_events(actor,workshop,action,target,ok)
        VALUES (:actor,:shop,:action,:target,:ok)""",
        actor=user["login"],
        shop=user["workshop"],
        action=action,
        target=target,
        ok=ok,
    )


def deny(user, reason="无操作权限", status=403, target=""):
    # Persist denial separately from the rolled-back request.
    with engine.begin() as audit:
        log(audit, user, reason, target, False)
    raise HTTPException(status, reason)


def identity(request: Request, db=Depends(transaction, scope="function")):
    user = one(
        db,
        """SELECT u.*, r.name AS role_name, w.name AS shop_name,
        s.id AS session_id, s.terminal_id, cfg.idle_minutes,cfg.options
        FROM sessions s JOIN users u ON u.id=s.user_id JOIN roles r ON r.id=u.role
        JOIN workshops w ON w.id=u.workshop JOIN settings cfg ON cfg.workshop=w.id
        LEFT JOIN terminals t ON t.id=s.terminal_id
        WHERE s.token_hash=:key AND u.enabled AND s.revoked_at IS NULL
        AND (s.terminal_id IS NULL OR (t.enabled AND t.workshop=u.workshop))
        AND s.last_seen > now()-cfg.idle_minutes*interval '1 minute'
        AND s.created_at > now()-interval '12 hours' FOR UPDATE OF s""",
        key=digest(request.cookies.get(COOKIE, "")),
    )
    if not user:
        raise HTTPException(401, "请重新登录")
    if user["must_change"] and request.url.path not in (
        BASE + "/password",
        BASE + "/logout",
        BASE + "/me",
    ):
        deny(user, "请先更新初始密码")
    if request.url.path not in (BASE + "/ops/events", BASE + "/ops/pulse"):
        run(
            db,
            "UPDATE sessions SET last_seen=now() WHERE id=:id",
            id=user["session_id"],
        )
    return user


def admin(user=Depends(identity)):
    if user["role"] != "admin" or user["terminal_id"]:
        deny(user)
    return user


def public(user):
    return {
        k: user[k]
        for k in (
            "id",
            "login",
            "name",
            "role",
            "role_name",
            "workshop",
            "shop_name",
            "duty",
            "idle_minutes",
            "must_change",
            "manage_shops",
            "options",
            "can_export",
            "session_id",
            "terminal_id",
        )
    }


class Credentials(BaseModel):
    login: str = Field(pattern=r"^[A-Za-z0-9_.-]{2,32}$")
    password: str = Field(min_length=1, max_length=128)
    client: Literal["web", "pda"] = "web"
    terminal_key: str = Field(default="", max_length=128)


@app.post(BASE + "/login")
def login(
    data: Credentials,
    request: Request,
    response: Response,
    db=Depends(transaction, scope="function"),
):
    user = one(db, "SELECT * FROM users WHERE login=:login", login=data.login)
    actor = user or {"login": data.login, "workshop": None}
    count = one(
        db,
        """SELECT count(*) AS n FROM audit_events WHERE actor=:name
        AND NOT ok AND action='登录失败' AND at>now()-interval '5 minutes'""",
        name=data.login,
    )
    if count["n"] >= 8:
        raise HTTPException(429, "尝试过于频繁，请稍后再试")
    try:
        passwords.verify(user["password_hash"] if user else dummy, data.password)
    except VerifyMismatchError:
        deny(actor, "登录失败", 401)
    if not user or not user["enabled"]:
        deny(actor, "登录失败", 401)
    terminal = None
    if data.client == "pda":
        terminal = one(
            db,
            """SELECT id FROM terminals WHERE enabled AND workshop=:shop
            AND key_hash=:key""",
            shop=user["workshop"],
            key=digest(data.terminal_key),
        )
        if not terminal or user["role"] == "viewer":
            deny(user, "终端或账号未授权")
    token = secrets.token_urlsafe(32)
    tid = terminal["id"] if terminal else None
    run(
        db,
        """UPDATE sessions SET revoked_at=now() WHERE revoked_at IS NULL AND
        (token_hash=:old OR terminal_id=:tid)""",
        old=digest(request.cookies.get(COOKIE, "")),
        tid=tid,
    )
    run(
        db,
        "INSERT INTO sessions(token_hash,user_id,terminal_id) VALUES(:key,:uid,:tid)",
        key=digest(token),
        uid=user["id"],
        tid=tid,
    )
    log(db, user, "登录", data.client)
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        secure=ENV == "production",
        samesite="strict",
        max_age=43200,
        path=BASE,
    )
    return {"ok": True}


@app.get(BASE + "/me")
def me(user=Depends(identity)):
    return public(user)


@app.post(BASE + "/logout")
def logout(
    response: Response,
    user=Depends(identity),
    db=Depends(transaction, scope="function"),
):
    run(db, "UPDATE sessions SET revoked_at=now() WHERE id=:id", id=user["session_id"])
    log(db, user, "退出登录")
    response.delete_cookie(COOKIE, path=BASE)
    return {"ok": True}


class Password(BaseModel):
    password: str = Field(min_length=10, max_length=128)


@app.post(BASE + "/password")
def change(
    data: Password, user=Depends(identity), db=Depends(transaction, scope="function")
):
    try:
        passwords.verify(user["password_hash"], data.password)
        raise HTTPException(400, "请使用不同的新密码")
    except VerifyMismatchError:
        pass
    run(
        db,
        "UPDATE users SET password_hash=:pw,must_change=false WHERE id=:uid",
        pw=passwords.hash(data.password),
        uid=user["id"],
    )
    run(
        db,
        "UPDATE sessions SET revoked_at=now() WHERE user_id=:uid AND id<>:sid",
        uid=user["id"],
        sid=user["session_id"],
    )
    log(db, user, "修改密码")
    return {"ok": True}


@app.get(BASE + "/workspace")
def workspace(user=Depends(identity), db=Depends(transaction, scope="function")):
    shop = user["workshop"]
    result = {
        "self": public(user),
        "audit": rows(
            db,
            """SELECT at,actor,action,target,ok FROM audit_events
        WHERE workshop=:shop AND actor=:login ORDER BY at DESC LIMIT 20""",
            shop=shop,
            login=user["login"],
        ),
    }
    if user["role"] != "admin" or user["terminal_id"]:
        return result
    result.update(
        people=rows(
            db,
            """SELECT u.id,login,u.name,r.name AS role,duty,enabled FROM users u JOIN roles r
            ON u.role=r.id WHERE workshop=:shop ORDER BY login""",
            shop=shop,
        ),
        devices=rows(
            db,
            "SELECT id,label,enabled,key_hash LIKE 'unbound:%' AS unbound FROM terminals WHERE workshop=:shop ORDER BY label",
            shop=shop,
        ),
        sessions=rows(
            db,
            """SELECT s.id,u.name,coalesce(t.label,'Web') AS device,s.created_at,s.last_seen
            FROM sessions s JOIN users u ON s.user_id=u.id LEFT JOIN terminals t ON t.id=s.terminal_id
            WHERE u.workshop=:shop AND revoked_at IS NULL AND s.created_at>now()-interval '12 hours'
            AND s.last_seen>now()-:idle*interval '1 minute' ORDER BY last_seen DESC""",
            shop=shop,
            idle=user["idle_minutes"],
        ),
        audit=rows(
            db,
            """SELECT at,actor,action,target,ok FROM audit_events
            WHERE workshop=:shop ORDER BY at DESC LIMIT 100""",
            shop=shop,
        ),
    )
    return result


class Member(BaseModel):
    login: str = Field(pattern=r"^[A-Za-z0-9_.-]{2,32}$")
    name: str = Field(min_length=1, max_length=30)
    role: Literal["admin", "viewer", "inspector"]
    duty: str = Field(default="", max_length=32)


@app.post(BASE + "/users")
def members(
    data: list[Member], user=Depends(admin), db=Depends(transaction, scope="function")
):
    if not 1 <= len(data) <= 50:
        raise HTTPException(400, "每批 1 至 50 人")
    created = []
    for m in data:
        if not m.name.strip():
            raise HTTPException(400, "姓名不能为空")
        password = secrets.token_urlsafe(12)
        run(
            db,
            """INSERT INTO users(login,name,role,duty,password_hash,workshop)
            VALUES (:login,:name,:role,:duty,:pw,:shop)""",
            **m.model_dump(),
            pw=passwords.hash(password),
            shop=user["workshop"],
        )
        log(db, user, "创建账号", m.login)
        created.append(m.login + "  " + password)
    return {"secret": "\n".join(created)}


class Terminal(BaseModel):
    label: str = Field(pattern=r"^[a-zA-Z0-9_-]{2,40}$")


@app.post(BASE + "/terminals")
def register(
    data: Terminal, user=Depends(admin), db=Depends(transaction, scope="function")
):
    key = secrets.token_urlsafe(32)
    run(
        db,
        "INSERT INTO terminals(label,key_hash,workshop) VALUES (:label,:key,:shop)",
        label=data.label,
        key=digest(key),
        shop=user["workshop"],
    )
    log(db, user, "登记终端", data.label)
    return {"secret": key}


register_operations(app, transaction, identity, admin, log)
register_backup(app, transaction, identity, admin, log)
register_inspections(app, transaction, identity, admin, log)
register_catalog(app, transaction, identity, admin, log, members, Member)


@app.post(BASE + "/{resource}/{uid}/{action}")
def update(
    resource: Literal["users", "terminals", "sessions"],
    uid: UUID,
    action: Literal["enable", "disable", "revoke", "unbind"],
    user=Depends(admin),
    db=Depends(transaction, scope="function"),
):
    shop = user["workshop"]
    if resource == "sessions":
        if action != "revoke" or uid == user["session_id"]:
            raise HTTPException(400, "请通过退出登录结束当前会话")
        target = one(
            db,
            """UPDATE sessions SET revoked_at=now() FROM users u
            WHERE sessions.id=:id AND sessions.user_id=u.id AND u.workshop=:shop
            AND revoked_at IS NULL RETURNING u.login""",
            id=uid,
            shop=shop,
        )
        if not target:
            deny(user)
        log(db, user, "强制下线", target["login"])
    else:
        is_person = resource == "users"
        if (
            uid == user["id"]
            or action == "revoke"
            or (is_person and action == "unbind")
        ):
            raise HTTPException(400, "该操作不可用")
        label = "login" if is_person else "label"
        attr = "user_id" if is_person else "terminal_id"
        reset = ",key_hash='unbound:' || id::text" if action == "unbind" else ""
        record = one(
            db,
            f"SELECT * FROM {resource} WHERE id=:id AND workshop=:shop FOR UPDATE",
            id=uid,
            shop=shop,
        )
        if not record:
            deny(user)
        if not is_person and record["key_hash"].startswith("unbound:"):
            raise HTTPException(400, "终端已解绑，请用新编号重新登记")
        run(
            db,
            f"UPDATE {resource} SET enabled=:flag{reset} WHERE id=:id",
            flag=action == "enable",
            id=uid,
        )
        if action != "enable":
            run(
                db,
                f"UPDATE sessions SET revoked_at=now() WHERE {attr}=:id AND revoked_at IS NULL",
                id=uid,
            )
        log(
            db,
            user,
            {"enable": "启用", "disable": "禁用", "unbind": "解绑"}[action],
            record[label],
        )
    return {"ok": True}


class Policy(BaseModel):
    idle_minutes: int = Field(ge=1, le=480)


@app.post(BASE + "/settings")
def policy(
    data: Policy, user=Depends(admin), db=Depends(transaction, scope="function")
):
    run(
        db,
        "UPDATE settings SET idle_minutes=:n WHERE workshop=:shop",
        n=data.idle_minutes,
        shop=user["workshop"],
    )
    log(db, user, "调整闲置时限", f"{user['idle_minutes']} → {data.idle_minutes} 分钟")
    return {"ok": True}


@app.get("/healthz")
def health(db=Depends(transaction, scope="function")):
    run(db, "SELECT workshop FROM settings LIMIT 1")
    return {"status": "ok"}


if (ROOT / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "dist", html=True))
