"""Separate system operations from workshop administrator privileges."""

from alembic import op

revision = "003_shop_admin"
down_revision = "002_catalog"


def upgrade():
    op.execute(
        "ALTER TABLE users ADD COLUMN manage_shops boolean NOT NULL DEFAULT false"
    )


def downgrade():
    op.execute("ALTER TABLE users DROP COLUMN manage_shops")
