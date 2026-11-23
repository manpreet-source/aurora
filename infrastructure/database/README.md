# Database: migrations and PostgreSQL + pgvector

Source of truth in production is PostgreSQL with pgvector. SQLite is for dev/test only.

## Migrations (Alembic)

Config: `backend/alembic.ini`, env: `backend/alembic/env.py`. Run from `backend/`.
URL precedence: programmatic `sqlalchemy.url` > `-x url=...` > `AURORA_DATABASE_URL`.

```bash
cd backend
export AURORA_DATABASE_URL=postgresql+psycopg://aurora:***@localhost:5432/aurora   # driver must be installed
../.venv/bin/alembic upgrade head
../.venv/bin/alembic downgrade -1
../.venv/bin/alembic revision --autogenerate -m "describe change"   # review the output before committing
../.venv/bin/alembic upgrade head --sql > schema.sql                # offline SQL
```

Set `AURORA_AUTO_CREATE_TABLES=false` in production so the app never creates tables itself.
`tests/migrations` fails if models drift from the migration head (generate a new revision).
Revision `0001` uses portable types only (`Uuid`, `JSON`, `DateTime(timezone=True)`); it does not import app code.

## PostgreSQL + pgvector

1. Install PostgreSQL 15+ and the pgvector extension (`postgresql-16-pgvector`, or use the `pgvector/pgvector` image).
2. As a superuser: `CREATE EXTENSION IF NOT EXISTS vector;` in the `aurora` database.
3. Create role/db, then run `alembic upgrade head`.
4. Memory embeddings are currently a JSON float list (`memory_record.embedding`), so retrieval works without
   pgvector. Adopting pgvector is a separate, Postgres-only revision (not yet written): add a `vector(N)` column
   (N = embedding model dimension), backfill from JSON, create an HNSW index
   (`CREATE INDEX ... USING hnsw (embedding vector_cosine_ops)`), and guard it with
   `if op.get_bind().dialect.name == "postgresql"`. Until then pgvector is optional.

## Status

Not verified against a live PostgreSQL (not installed in the dev environment). Verified on SQLite only.
