"""Standalone PostgreSQL COPY archive. Never deserialize database pickles from files."""

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from .backup import TABLES, counts, reset_sequences
from .db import engine, one, run

# Expired authentication and unfinished uploads must not reappear after recovery.
SAVED = tuple(t for t in TABLES if t not in ("sessions", "import_previews"))
ORDER = {
    "catalog": "workshop,kind,code",
    "templates": "workshop,process",
    "releases": "workshop,process,version",
    "revisions": "record,rev",
}


def table_digest(db, name, output=None):
    order = ORDER.get(name, "1")
    digest = hashlib.sha256()
    with (
        db.connection.driver_connection.cursor() as cur,
        cur.copy(
            f"COPY (SELECT * FROM {name} ORDER BY {order}) TO STDOUT (FORMAT BINARY)"
        ) as stream,
    ):
        for chunk in stream:
            digest.update(chunk)
            if output is not None:
                output.write(chunk)
    return digest.hexdigest()


def export(folder, source=engine):
    folder = Path(folder)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest = folder / f"inspection-{uuid4().hex}.pib"
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
        path = Path(tmp.name)
    try:
        with (
            source.begin() as db,
            ZipFile(path, "w", ZIP_DEFLATED, compresslevel=3) as z,
        ):
            run(db, "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            info = {
                "format": 1,
                "counts": counts(db),
                "tables": {},
                "at": one(db, "SELECT now() AS at")["at"].isoformat(),
            }
            for name in SAVED:
                with z.open(name, "w", force_zip64=True) as out:
                    info["tables"][name] = table_digest(db, name, out)
            z.writestr("manifest.json", json.dumps(info))
        with path.open("rb+") as f:
            os.fsync(f.fileno())
            sha = hashlib.file_digest(f, "sha256").hexdigest()
        with ZipFile(path) as z:
            if z.testzip() is not None:
                raise ValueError("副本写入校验失败")
        path.replace(dest)
        return {
            "path": str(dest),
            "sha256": sha,
            "bytes": dest.stat().st_size,
            "at": info["at"],
        }
    finally:
        path.unlink(missing_ok=True)


def restore(path, sha, target):
    """Require an independently retained digest and a newly provisioned empty DB."""
    if not (target.url.database or "").startswith("inspection_restore_"):
        raise ValueError("仅允许恢复到 inspection_restore_ 开头的新库")
    with Path(path).open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != sha:
            raise ValueError("独立副本摘要不匹配")
        with ZipFile(f) as z:
            info = json.loads(z.read("manifest.json"))
            if info["format"] != 1 or set(info["tables"]) != set(SAVED):
                raise ValueError("副本版本或表清单错误")
            with target.begin() as db:
                if one(
                    db,
                    "SELECT 1 FROM pg_tables WHERE schemaname=current_schema() LIMIT 1",
                ):
                    raise ValueError("目标库已有数据表，拒绝覆盖")
            config = Config("alembic.ini")
            config.attributes["target_engine"] = target
            command.upgrade(config, "head")
            with target.begin() as db:
                if counts(db)["schema_version"] != info["counts"]["schema_version"]:
                    raise ValueError("请用备份时相同版本的程序恢复")
                run(db, "DELETE FROM roles")
                for name in SAVED:
                    with (
                        z.open(name) as data,
                        db.connection.driver_connection.cursor() as cur,
                        cur.copy(f"COPY {name} FROM STDIN (FORMAT BINARY)") as stream,
                    ):
                        while chunk := data.read(1024 * 1024):
                            stream.write(chunk)
                    if table_digest(db, name) != info["tables"][name]:
                        raise ValueError(f"恢复后校验失败 {name}")
                if counts(db) != info["counts"]:
                    raise ValueError("恢复统计不一致")
                reset_sequences(db)
            return info["counts"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("export").add_argument("directory")
    recovery = commands.add_parser("restore")
    recovery.add_argument("archive")
    recovery.add_argument("sha256")
    args = parser.parse_args()
    if args.mode == "export":
        result = export(args.directory)
    else:
        url = make_url(os.environ["INSPECTION_RESTORE_URL"])
        if url.drivername != "postgresql+psycopg":
            raise ValueError("需要 PostgreSQL 恢复库")
        result = restore(args.archive, args.sha256, create_engine(url))
    print(json.dumps(result))
