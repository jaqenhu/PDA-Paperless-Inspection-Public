import hashlib
import os

from argon2 import PasswordHasher
from sqlalchemy import create_engine, text

from local import url

# The old recovery drill wrote synthetic rows without a full business snapshot.
# Keep them in the database and backups, but never count them as real inspections.
BUSINESS_ROW = "i.fingerprint <> 'rehearsal'"

ENV = os.getenv("INSPECTION_ENV", "development")
if ENV == "verification":
    from pathlib import Path

    from sqlalchemy.engine import URL

    dsn = URL.create(
        "postgresql+psycopg",
        username="verify",
        host="db",
        database="inspection_verify",
        password=Path("/run/secrets/db_password").read_text().strip(),
    )
elif ENV == "production":
    dsn = os.environ["INSPECTION_URL"]
    if (
        not dsn.startswith("postgresql+psycopg://")
        or "inspection_test" in dsn
        or "inspection_development" in dsn
    ):
        raise RuntimeError("Production requires a separate PostgreSQL database")
else:
    dsn = url(ENV)

engine = create_engine(dsn, pool_pre_ping=True)
passwords = PasswordHasher()


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def run(db, sql, **args):
    return db.execute(text(sql), args)


def one(db, sql, **args):
    return run(db, sql, **args).mappings().first()


def rows(db, sql, **args):
    return run(db, sql, **args).mappings().all()
