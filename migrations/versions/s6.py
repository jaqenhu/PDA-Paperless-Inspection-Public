"""Backup restore points, scheduled jobs and capacity counters."""

from alembic import op

revision = "006_delivery"
down_revision = "005_operations"


def upgrade():
    op.execute("""
    CREATE TABLE backups (
      id bigserial PRIMARY KEY, label text UNIQUE NOT NULL, kind text NOT NULL
      CHECK (kind IN ('manual','daily')), actor text NOT NULL, started timestamptz NOT NULL,
      finished timestamptz, duration double precision, schema text NOT NULL,
      manifest jsonb NOT NULL, payload bytea, bytes bigint, digest text NOT NULL,
      ok boolean NOT NULL DEFAULT false, error text NOT NULL DEFAULT ''
    );
    CREATE INDEX backup_recent ON backups(started DESC);
    CREATE TABLE jobs (
      id bigserial PRIMARY KEY, name text NOT NULL, started timestamptz NOT NULL,
      finished timestamptz, duration double precision, ok boolean NOT NULL DEFAULT false,
      detail text NOT NULL DEFAULT '', owner text
    );
    CREATE INDEX job_recent ON jobs(name,started DESC);
    ALTER TABLE settings ADD COLUMN backup jsonb NOT NULL DEFAULT '{}';
    """)


def downgrade():
    op.execute("""
    ALTER TABLE settings DROP COLUMN backup;
    DROP TABLE jobs, backups;
    """)
