# Row-level security (UNEXECUTED against real Postgres)

`backend/aurora/rls/` generates Postgres RLS policies from SQLAlchemy metadata: every table with a `tenant_id` column gets
`ENABLE` + `FORCE ROW LEVEL SECURITY` and policy `aurora_tenant_isolation` (USING and WITH CHECK
`tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid`). Unset setting => no rows (fail closed).

**Status: the SQL has never been executed against any PostgreSQL instance; no Postgres exists in the dev environment.**
Review and test on a scratch database before use. Unit tests only check coverage of the generated text.

- Generate: `cd backend && ../.venv/bin/python ../infrastructure/database/generate_rls.py > rls_policies.sql`
  (also `GET /api/v1/rls/script`, permission `security:manage`; coverage at `GET /api/v1/rls/status`).
- Per-request binding: set `AURORA_RLS_ENABLED=true`; `aurora.rls.hooks` registers `SELECT set_config('app.tenant_id', ..., true)`
  at the start of every transaction of a tenant-scoped session. No-op on SQLite.
- Caveats: pre-tenant lookups (login by email, refresh) and cross-tenant workers need a BYPASSRLS role or SECURITY DEFINER
  functions; migrations must run as such a role. Tables without `tenant_id` get no policy.
