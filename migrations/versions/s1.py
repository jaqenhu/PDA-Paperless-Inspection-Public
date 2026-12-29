"""S1 identity and access boundary, PostgreSQL."""

from alembic import op

revision = "001_identity"
down_revision = None


def upgrade():
    op.execute("""
    CREATE TABLE workshops (id text PRIMARY KEY, name text NOT NULL);
    CREATE TABLE roles (id text PRIMARY KEY, name text NOT NULL);
    INSERT INTO roles VALUES ('admin','管理员'), ('inspector','巡检员'), ('viewer','只读用户');
    CREATE TABLE users (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        login text NOT NULL UNIQUE, name text NOT NULL, password_hash text NOT NULL,
        role text NOT NULL REFERENCES roles, workshop text NOT NULL REFERENCES workshops,
        duty text, enabled boolean NOT NULL DEFAULT true, must_change boolean NOT NULL DEFAULT true
    );
    CREATE TABLE terminals (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        label text UNIQUE NOT NULL, key_hash text UNIQUE NOT NULL,
        workshop text NOT NULL REFERENCES workshops, enabled boolean NOT NULL DEFAULT true
    );
    CREATE TABLE sessions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        token_hash text UNIQUE NOT NULL, user_id uuid NOT NULL REFERENCES users,
        terminal_id uuid REFERENCES terminals,
        created_at timestamptz NOT NULL DEFAULT now(), last_seen timestamptz NOT NULL DEFAULT now(),
        revoked_at timestamptz
    );
    CREATE INDEX active_users ON sessions(user_id) WHERE revoked_at IS NULL;
    CREATE INDEX active_terminals ON sessions(terminal_id) WHERE revoked_at IS NULL;
    CREATE TABLE audit_events (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), at timestamptz NOT NULL DEFAULT clock_timestamp(),
        actor text NOT NULL, workshop text REFERENCES workshops,
        action text NOT NULL, target text NOT NULL, ok boolean NOT NULL
    );
    CREATE INDEX recent_logs ON audit_events(workshop,at DESC);
    CREATE TABLE settings (
        workshop text PRIMARY KEY REFERENCES workshops, idle_minutes integer NOT NULL DEFAULT 30
        CHECK (idle_minutes BETWEEN 1 AND 480)
    );
    """)


def downgrade():
    op.execute(
        "DROP TABLE audit_events, sessions, terminals, settings, users, roles, workshops"
    )
