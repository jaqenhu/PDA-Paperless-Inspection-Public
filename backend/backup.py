"""Consistent restore points, attachment manifest and isolated recovery checks.

Photos live in revision answers, historical snapshots and catalog_images; there is no
separate file volume. A restore point therefore carries a SHA-256 checksum for
every stored image so recovery can be reconciled item by item.
"""

import base64
import hashlib
import json
import pickle
from collections import Counter
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from .catalog import lock, require
from .db import engine, one, rows, run

# Restore order follows foreign-key dependencies: parents first, children after.
TABLES = (
    "roles",
    "workshops",
    "users",
    "terminals",
    "sessions",
    "audit_events",
    "settings",
    "catalog",
    "templates",
    "releases",
    "devices",
    "assignments",
    "catalog_images",
    "import_previews",
    "schedules",
    "pauses",
    "tasks",
    "inspections",
    "revisions",
    "findings",
    "jobs",
)


def counts(db):
    """Reconciliation counters. Both sides of a recovery call this function."""
    return dict(
        one(
            db,
            """SELECT (SELECT count(*) FROM workshops) workshops,
        (SELECT count(*) FROM users) users,
        (SELECT count(*) FROM terminals) terminals,
        (SELECT count(*) FROM devices) devices,
        (SELECT count(*) FROM catalog WHERE kind='project') projects,
        (SELECT count(*) FROM templates) templates,
        (SELECT coalesce(sum(version),0) FROM releases) template_versions,
        (SELECT count(*) FROM schedules) schedules,
        (SELECT count(*) FROM tasks) tasks,
        (SELECT count(*) FROM inspections) inspections,
        (SELECT count(*) FROM revisions) revisions,
        (SELECT count(*) FROM findings) findings,
        (SELECT count(*) FROM findings WHERE retired IS NULL AND handled_at IS NULL) pending,
        (SELECT count(*) FROM catalog_images) images,
        (SELECT count(*) FROM audit_events) audit,
        (SELECT version_num FROM alembic_version) schema_version""",
        )
    )


def checksum_images(images):
    """Checksum stored catalog images. Accepts any row mapping."""
    return [
        {
            "id": str(r["id"]),
            "mime": r["mime"],
            "bytes": len(r["content"] or b""),
            "sha256": hashlib.sha256(r["content"] or b"").hexdigest(),
        }
        for r in images
    ]


def checksum_frozen(records, revisions=()):
    """Checksum photo payloads frozen inside inspection snapshots."""
    frozen = []
    fields = {r["id"]: r["snapshot"].get("items", []) for r in records}

    def collect(record, rev, values):
        for field in fields.get(record, []):
            if field["type"] != "图片":
                continue
            for raw in values.get(field["code"], {}).get("value") or []:
                data = base64.b64decode(raw)
                frozen.append(
                    {
                        "record": record,
                        **({"rev": rev} if rev else {}),
                        "code": field["code"],
                        "bytes": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(),
                    }
                )

    for r in records:
        collect(r["id"], None, r["snapshot"].get("values", {}))
    for r in revisions:
        collect(r["record"], r["rev"], r["result"].get("values", {}))
    return frozen


def manifest(db):
    """Checksum stored images plus photo payloads frozen into snapshots."""
    return {
        "stored": checksum_images(
            rows(db, "SELECT id,mime,content FROM catalog_images ORDER BY id")
        ),
        "frozen": checksum_frozen(
            rows(db, "SELECT id,snapshot FROM inspections ORDER BY id"),
            rows(db, "SELECT record,rev,result FROM revisions ORDER BY record,rev"),
        ),
    }


def manifest_of(data):
    """Rebuild the same manifest from a restored payload."""
    return {
        "stored": checksum_images(data.get("catalog_images") or []),
        "frozen": checksum_frozen(
            data.get("inspections") or [], data.get("revisions") or []
        ),
    }


def snapshot_tables(db):
    """Serialize every business table inside the caller's transaction."""
    return {
        name: [dict(r) for r in rows(db, f"SELECT * FROM {name} ORDER BY 1")]
        for name in TABLES
    }


def create(db, kind, actor):
    """Build one restore point inside the caller's transaction.

    Reading every table and registering the point share one transaction, so the
    payload cannot straddle a concurrent commit. Callers roll back on failure,
    which leaves previously registered restore points untouched.
    """
    started = datetime.now(UTC)
    # Labels stay unique even for two points taken inside the same second.
    label = started.strftime("bk%Y%m%d-%H%M%S-") + f"{started.microsecond // 1000:03d}z"
    label += uuid4().hex[:12]
    state = counts(db)
    tables = snapshot_tables(db)
    files = manifest_of(tables)
    payload = pickle.dumps(tables, 4)
    run(
        db,
        """INSERT INTO backups(label,kind,actor,started,finished,duration,schema,
        manifest,payload,bytes,digest,ok)
        VALUES(:label,:kind,:actor,:started,clock_timestamp(),
        extract(epoch from (clock_timestamp()-:started)),:schema,
        CAST(:manifest AS jsonb),:payload,:bytes,:digest,true)""",
        label=label,
        kind=kind,
        actor=actor,
        started=started,
        schema=state["schema_version"],
        manifest=json.dumps({"counts": state, "files": files}, ensure_ascii=False),
        payload=payload,
        bytes=len(payload),
        digest=hashlib.sha256(payload).hexdigest(),
    )
    return {
        "label": label,
        "bytes": len(payload),
        "inspections": state["inspections"],
        "images": len(files["stored"]) + len(files["frozen"]),
        "seconds": round((datetime.now(UTC) - started).total_seconds(), 3),
        "at": started.isoformat(),
    }


def note_failure(db, kind, actor, error):
    """Record a failed backup attempt without disturbing existing restore points."""
    started = datetime.now(UTC)
    label = started.strftime("bk%Y%m%d-%H%M%S-") + f"{started.microsecond // 1000:03d}z"
    try:
        run(
            db,
            """INSERT INTO backups(label,kind,actor,started,finished,duration,schema,
            manifest,digest,ok,error)
            VALUES(:label,:kind,:actor,now(),now(),0,'',CAST('{}' AS jsonb),'',false,:error)""",
            label=label,
            kind=kind,
            actor=actor,
            error=type(error).__name__,
        )
    except SQLAlchemyError:
        # The original failure is what the caller must see, not this write.
        return None
    return label


def reconcile(expected, actual, manifest, restored):
    """Compare a restore point with a recovered database, item by item.

    ``expected``/``actual`` are counter mappings, ``manifest`` is the checksum
    list stored with the restore point and ``restored`` the tables rebuilt from
    the payload. Every image is compared by SHA-256, so a truncated or altered
    payload cannot pass silently.
    """
    diffs = [
        {"counter": k, "expected": expected.get(k), "actual": actual.get(k)}
        for k in sorted(set(expected) | set(actual))
        if expected.get(k) != actual.get(k)
    ]
    rebuilt = manifest_of(restored)
    checked = 0

    def entries(items):
        return Counter(json.dumps(x, sort_keys=True) for x in items)

    for group in ("stored", "frozen"):
        expected_files = entries(manifest[group])
        actual_files = entries(rebuilt[group])
        checked += expected_files.total()
        for diff in (expected_files - actual_files, actual_files - expected_files):
            for key in diff:
                item = json.loads(key)
                diffs.append(
                    {
                        "counter": f"{group}:{item.get('id', item.get('record'))}",
                        "expected": expected_files[key],
                        "actual": actual_files[key],
                    }
                )
    return {
        "counters": len(set(expected) | set(actual)),
        "attachments": checked,
        "diffs": diffs,
        "ok": not diffs,
    }


def load(row):
    """Verify a payload before trusting it."""
    if not row["payload"]:
        raise HTTPException(404, "恢复点无数据副本")
    if hashlib.sha256(row["payload"]).hexdigest() != row["digest"]:
        raise HTTPException(409, "恢复点副本校验失败，未恢复任何数据")
    return pickle.loads(row["payload"])


def apply(target_engine, data):
    """Restore into an isolated database. Never touches the source database."""
    from sqlalchemy import text

    # psycopg 3 will not adapt a Python dict or bytes as a parameter. JSONB and
    # bytea columns are therefore sent as JSON text / MemoryView respectively and
    # cast in SQL. ``content`` is bytea in catalog_images but jsonb in releases.
    jsonb = {
        "settings": {"options", "backup"},
        "catalog": {"attrs"},
        "devices": {"attrs"},
        "templates": {"draft"},
        "releases": {"content"},
        "schedules": {"config"},
        "inspections": {"snapshot"},
        "revisions": {"result"},
        "findings": {"value"},
        "import_previews": {"payload"},
        "backups": {"manifest"},
    }
    binary = {"catalog_images": {"content"}, "backups": {"payload"}}
    with target_engine.begin() as db:
        if any(
            one(db, f"SELECT 1 FROM {table} LIMIT 1")
            for table in (*TABLES, "backups")
            if table != "roles"
        ):
            raise ValueError("恢复目标必须为空库")
        for name in TABLES:
            identity = one(
                db,
                "SELECT count(*) n FROM information_schema.columns "
                "WHERE table_name=:t AND column_name='id' "
                "AND is_identity='YES'",
                t=name,
            )["n"]
            json_columns = jsonb.get(name, set())
            binary_columns = binary.get(name, set())
            for row in data.get(name) or []:
                columns = list(row)
                params = dict(row)
                for column in json_columns:
                    params[column] = json.dumps(params[column], ensure_ascii=False)
                cols = ",".join(columns)
                marks = ",".join(
                    f"CAST(:{c} AS jsonb)"
                    if c in json_columns
                    else f"CAST(:{c} AS bytea)"
                    if c in binary_columns
                    else f":{c}"
                    for c in columns
                )
                # Identity columns keep their original values: record numbers,
                # receipt ids and task ids must survive a restore unchanged.
                overriding = (
                    "OVERRIDING SYSTEM VALUE" if identity and "id" in columns else ""
                )
                conflict = " ON CONFLICT DO NOTHING" if name == "roles" else ""
                db.execute(
                    text(
                        f"INSERT INTO {name}({cols}) {overriding} "
                        f"VALUES({marks}){conflict}"
                    ),
                    params,
                )

        reset_sequences(db)


def reset_sequences(db):
    for table in (
        "assignments",
        "schedules",
        "pauses",
        "tasks",
        "inspections",
        "findings",
        "jobs",
    ):
        run(
            db,
            f"""SELECT setval(pg_get_serial_sequence('{table}','id'),
            coalesce(max(id),1),max(id) IS NOT NULL) FROM {table}""",
        )


class Policy(BaseModel):
    keep: int = Field(default=30, ge=1, le=365)
    daily: bool = True


def register(app, transaction, identity, admin, log):
    """Admin-only backup listing, manual backup and retention policy."""
    router = APIRouter(prefix="/api/v1/ops")
    tx = Depends(transaction, scope="function")

    def manager(u=Depends(identity)):
        require(u["role"] == "admin" and not u["terminal_id"], "无备份管理权限", 403)
        return u

    @router.get("/backups")
    def listing(u=Depends(manager), db=tx):
        from .jobs import policy as effective_policy

        return {
            "effective": effective_policy(db),
            "successful": one(db, "SELECT count(*) AS n FROM backups WHERE ok")["n"],
            "latest": one(db, "SELECT max(finished) AS at FROM backups WHERE ok")["at"],
            "policy": one(
                db, "SELECT backup FROM settings WHERE workshop=:w", w=u["workshop"]
            )["backup"],
            "points": rows(
                db,
                """SELECT label,kind,actor,started,finished,duration,bytes,ok,error,
            manifest->'counts' AS counts FROM backups ORDER BY started DESC LIMIT 30""",
            ),
            "jobs": rows(
                db,
                "SELECT name,started,finished,duration,ok,detail FROM jobs "
                "ORDER BY started DESC LIMIT 20",
            ),
        }

    @router.post("/backup")
    def backup(u=Depends(manager), db=tx):
        lock(db, u["workshop"])
        try:
            result = create(db, "manual", u["login"])
        except SQLAlchemyError as exc:
            db.rollback()
            try:
                with engine.begin() as audit:
                    note_failure(audit, "manual", u["login"], exc)
            except SQLAlchemyError:
                pass  # database unavailable, surface the original failure
            raise HTTPException(500, "备份失败，原恢复点未受影响") from exc
        log(db, u, "手动备份", result["label"])
        return result

    @router.post("/backup/policy")
    def policy(p: Policy, u=Depends(manager), db=tx):
        run(
            db,
            "UPDATE settings SET backup=CAST(:value AS jsonb) WHERE workshop=:w",
            value=json.dumps(p.model_dump(), ensure_ascii=False),
            w=u["workshop"],
        )
        log(db, u, "更新备份策略", f"保留 {p.keep} 个 · 每日 {p.daily}")
        return {"ok": True}

    app.include_router(router)
