"""Equipment catalog, project bindings and versioned forms."""

from alembic import op

revision = "002_catalog"
down_revision = "001_identity"


def upgrade():
    op.execute("""
    CREATE TABLE catalog (
        workshop text REFERENCES workshops, kind text CHECK(kind IN ('process','line','project')),
        code text NOT NULL, name text NOT NULL, enabled boolean NOT NULL,
        attrs jsonb NOT NULL, rev int NOT NULL DEFAULT 1,
        PRIMARY KEY(workshop,kind,code)
    );
    CREATE TABLE devices (
        code text PRIMARY KEY, workshop text NOT NULL REFERENCES workshops,
        qr uuid UNIQUE NOT NULL DEFAULT gen_random_uuid(),
        name text NOT NULL, process text NOT NULL, line text NOT NULL DEFAULT '',
        project text NOT NULL DEFAULT '', location text NOT NULL, state text NOT NULL,
        attrs jsonb NOT NULL, rev int NOT NULL DEFAULT 1
    );
    CREATE INDEX device_filter ON devices(workshop,process,line);
    CREATE TABLE assignments (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, batch uuid NOT NULL, workshop text REFERENCES workshops,
        device text REFERENCES devices, previous text NOT NULL, project text NOT NULL,
        actor text NOT NULL, at timestamptz NOT NULL DEFAULT now(), mode text NOT NULL,
        UNIQUE(batch,device)
    );
    CREATE TABLE templates (
        workshop text REFERENCES workshops, process text, draft jsonb NOT NULL,
        rev int NOT NULL DEFAULT 1, version int NOT NULL DEFAULT 0,
        PRIMARY KEY(workshop,process)
    );
    CREATE TABLE releases (
        workshop text, process text, version int NOT NULL, content jsonb NOT NULL,
        actor text NOT NULL, at timestamptz NOT NULL DEFAULT now(), restored_from int,
        PRIMARY KEY(workshop,process,version),
        FOREIGN KEY(workshop,process) REFERENCES templates
    );
    CREATE TABLE catalog_images (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), workshop text REFERENCES workshops,
        content bytea NOT NULL, mime text NOT NULL
    );
    CREATE TABLE import_previews (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(), workshop text REFERENCES workshops,
        owner_id uuid NOT NULL, kind text NOT NULL, payload jsonb NOT NULL,
        expires timestamptz NOT NULL DEFAULT now()+interval '30 minutes'
    );
    """)


def downgrade():
    op.execute(
        "DROP TABLE import_previews, catalog_images, releases, templates, assignments, devices, catalog"
    )
