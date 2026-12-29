"""Inspection events, immutable revisions and scheduling."""

from alembic import op

revision = "004_inspections"
down_revision = "003_shop_admin"


def upgrade():
    op.execute("""
    ALTER TABLE devices ADD COLUMN active_since timestamptz NOT NULL DEFAULT now();
    CREATE FUNCTION mark_process_change() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF OLD.process <> NEW.process THEN NEW.active_since := now(); END IF;
      RETURN NEW;
    END $$;
    CREATE TRIGGER process_changed BEFORE UPDATE ON devices FOR EACH ROW EXECUTE FUNCTION mark_process_change();
    CREATE TABLE schedules (
      id bigserial PRIMARY KEY, workshop text NOT NULL, process text NOT NULL, config jsonb NOT NULL,
      effective timestamptz NOT NULL, actor text NOT NULL, created timestamptz DEFAULT now(),
      UNIQUE(workshop,process,effective));
    CREATE TABLE pauses (
      id bigserial PRIMARY KEY, workshop text NOT NULL, device text NOT NULL, starts timestamptz NOT NULL,
      ends timestamptz NOT NULL, reason text NOT NULL, actor text NOT NULL, resumed_by text, CHECK(ends>starts));
    CREATE TABLE tasks (
      id bigserial PRIMARY KEY, workshop text NOT NULL, device text NOT NULL, process text NOT NULL,
      plan bigint NOT NULL REFERENCES schedules, starts timestamptz NOT NULL, ends timestamptz NOT NULL,
      production date NOT NULL, shift text NOT NULL, pause bigint REFERENCES pauses,
      completed timestamptz, missed boolean DEFAULT false, UNIQUE(device,starts), CHECK(ends>starts));
    CREATE INDEX task_windows ON tasks(workshop,ends,device);
    CREATE TABLE inspections (
      id bigserial PRIMARY KEY, workshop text NOT NULL, device text NOT NULL, inspector uuid NOT NULL,
      actor text NOT NULL, snapshot jsonb NOT NULL, submitted timestamptz NOT NULL,
      calendar_day date NOT NULL, production date NOT NULL, task bigint REFERENCES tasks,
      repeat_of bigint REFERENCES inspections, rev int NOT NULL DEFAULT 1, qualifying boolean NOT NULL,
      receipt uuid UNIQUE NOT NULL, fingerprint text NOT NULL);
    CREATE INDEX inspection_search ON inspections(workshop,device,submitted DESC);
    CREATE INDEX contributions ON inspections(task) WHERE qualifying;
    CREATE TABLE revisions (
      record bigint REFERENCES inspections, rev int, at timestamptz NOT NULL, actor text NOT NULL,
      reason text NOT NULL, result jsonb NOT NULL, PRIMARY KEY(record,rev));
    CREATE TABLE findings (
      id bigserial PRIMARY KEY, record bigint REFERENCES inspections, code text NOT NULL, value jsonb NOT NULL,
      opened int NOT NULL, retired int, handled_by text, handled_at timestamptz, note text);
    CREATE UNIQUE INDEX live_issue ON findings(record,code) WHERE retired IS NULL;
    """)


def downgrade():
    op.execute("""DROP TABLE findings,revisions,inspections,tasks,pauses,schedules;
    DROP TRIGGER process_changed ON devices;
    DROP FUNCTION mark_process_change();
    ALTER TABLE devices DROP COLUMN active_since;""")
