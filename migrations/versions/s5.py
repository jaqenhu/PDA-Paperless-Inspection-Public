"""Workshop policy, export grants and scoped reporting indexes."""

from alembic import op

revision = "005_operations"
down_revision = "004_inspections"


def upgrade():
    op.execute("""
    ALTER TABLE settings ADD COLUMN options jsonb NOT NULL DEFAULT '{}';
    ALTER TABLE users ADD COLUMN can_export boolean NOT NULL DEFAULT false;
    CREATE INDEX reporting_production ON inspections(workshop, production, device);
    CREATE INDEX reporting_calendar ON inspections(workshop, calendar_day, device);
    CREATE INDEX pending_findings ON findings(record,id) WHERE retired IS NULL AND handled_at IS NULL;
    """)


def downgrade():
    op.execute("""
    DROP INDEX pending_findings,reporting_calendar,reporting_production;
    ALTER TABLE users DROP COLUMN can_export;
    ALTER TABLE settings DROP COLUMN options;
    """)
