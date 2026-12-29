"""One-time operator command for an empty, migrated installation."""

import argparse
import re
from getpass import getpass

from .db import ENV, engine, one, passwords, run


def initialize(db, shop, title, login, name, password):
    if not re.fullmatch(r"[A-Za-z0-9_.-]{2,32}", login) or not re.fullmatch(
        r"[A-Za-z0-9_-]{1,32}", shop
    ):
        raise ValueError("账号或车间编号格式不符")
    if not 10 <= len(password) <= 128 or not all(
        0 < len(x.strip()) <= 60 for x in (name, title)
    ):
        raise ValueError("检查名称或口令长度")
    run(db, "LOCK TABLE workshops, users IN SHARE ROW EXCLUSIVE MODE")
    if one(db, "SELECT 1 FROM workshops UNION ALL SELECT 1 FROM users LIMIT 1"):
        raise ValueError("已有车间或账号，拒绝初始化")
    run(db, "INSERT INTO workshops(id,name) VALUES(:s,:t)", s=shop, t=title)
    run(db, "INSERT INTO settings(workshop) VALUES(:s)", s=shop)
    run(
        db,
        """INSERT INTO users(login,name,role,workshop,password_hash,must_change,manage_shops)
        VALUES(:login,:n,'admin',:s,:pw,true,true)""",
        login=login,
        n=name,
        s=shop,
        pw=passwords.hash(password),
    )
    run(
        db,
        """INSERT INTO audit_events(actor,workshop,action,target,ok)
        VALUES(:login,:s,'初始化管理员',:login,true)""",
        login=login,
        s=shop,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("shop", "title", "login", "name"):
        parser.add_argument(arg)
    args = parser.parse_args()
    if ENV != "production":
        parser.error("只在正式配置的全新空库执行")
    secret = getpass("初始口令（首次登录需修改） ")
    if secret != getpass("再次输入 "):
        parser.error("口令不一致")
    with engine.begin() as db:
        initialize(db, **vars(args), password=secret)
