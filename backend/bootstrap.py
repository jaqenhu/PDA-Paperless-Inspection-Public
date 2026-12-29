"""Repeatable local fixtures. Production cannot run this seed."""

import json
import secrets

from alembic import command
from alembic.config import Config

from local import LOCAL

from .db import ENV, digest, engine, passwords, run


def initialize():
    if ENV not in ("test", "development") or engine.url.database != "inspection_" + ENV:
        raise RuntimeError("Local fixtures only")
    command.upgrade(Config("alembic.ini"), "head")
    fixture = LOCAL / (ENV + "-accounts.json")
    people = [
        ("admin", "管理员A", "admin", "W1", None),
        ("inspect", "巡检员A", "inspector", "W1", "压花"),
        ("shift", "巡检员B", "inspector", "W1", "检包"),
        ("view", "只读员A", "viewer", "W1", None),
        ("other", "管理员B", "admin", "W2", None),
    ]
    if not fixture.exists():
        entries = {login: secrets.token_urlsafe(14) for login, *_ in people}
        entries["PDA-01"] = secrets.token_urlsafe(32)
        with fixture.open("x") as file:
            json.dump(entries, file, indent=2)
    entries = json.loads(fixture.read_text())
    with engine.begin() as db:
        run(
            db,
            "INSERT INTO workshops VALUES ('W1','一车间'),('W2','二车间') ON CONFLICT DO NOTHING",
        )
        run(
            db,
            "INSERT INTO settings(workshop) SELECT id FROM workshops ON CONFLICT DO NOTHING",
        )
        for login, name, role, shop, duty in people:
            run(
                db,
                """INSERT INTO users(login,name,role,workshop,duty,password_hash,must_change)
                VALUES (:login,:name,:role,:shop,:duty,:pw,false) ON CONFLICT DO NOTHING""",
                login=login,
                name=name,
                role=role,
                shop=shop,
                duty=duty,
                pw=passwords.hash(entries[login]),
            )
        run(
            db,
            """INSERT INTO terminals(label,workshop,key_hash)
            VALUES ('PDA-01','W1',:key) ON CONFLICT DO NOTHING""",
            key=digest(entries["PDA-01"]),
        )
        run(
            db,
            "UPDATE users SET manage_shops=true WHERE login='admin' AND workshop='W1' AND role='admin'",
        )
        if ENV == "development":
            from .demo import seed

            seed(db)
    return entries


if __name__ == "__main__":
    initialize()
