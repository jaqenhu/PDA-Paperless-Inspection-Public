from alembic import context

from backend.db import engine

with context.config.attributes.get("target_engine", engine).begin() as connection:
    context.configure(connection=connection)
    context.run_migrations()
