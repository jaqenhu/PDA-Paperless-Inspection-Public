"""Refuse to register a restore point without its payload.

Kept separate from 006 so databases that already applied that revision still
receive the integrity guarantee on upgrade.
"""

from alembic import op

revision = "007_backup_integrity"
down_revision = "006_delivery"


def upgrade():
    op.execute("""
    ALTER TABLE backups ADD CONSTRAINT backup_payload_present
      CHECK (bytes >= 0 AND (ok = false OR (payload IS NOT NULL AND digest <> '')));
    """)


def downgrade():
    op.execute("ALTER TABLE backups DROP CONSTRAINT backup_payload_present")
