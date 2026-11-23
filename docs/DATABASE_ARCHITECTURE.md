# Aurora Database Architecture

Reconciled with the code on 2026-11-19. Status labels: **implemented-verified-live** (real implementation, local dependencies, automated tests), **implemented-verified-with-stub**, **interface-only**, **unavailable** (see `docs/INTELLIGENCE_MODULES.md` section 1). Layout and conventions: `docs/CONTRACT.md` sections 3, 12, 15. Table-level detail and diagrams: `docs/DATABASE_ERD.md` (generated from the models). Almost everything was exercised on **SQLite**. Update 2026-11-20/21: Alembic 0001-0003 were applied to Supabase PostgreSQL 17.6 in an isolated `aurora` schema (118 tables) and `tests/core_auth` passed there; the full suite was not run on Postgres. pgvector (extension enabled, unused), Redis, S3 and Neo4j were never used.

## 1. Principles

- PostgreSQL (+ pgvector) is the intended production source of truth (**partly verified**: Supabase PG 17.6, isolated `aurora` schema, shared with another app; `AURORA_DATABASE_SCHEMA` pins `search_path`; optional `AURORA_DATABASE_SYSTEM_URL` selects a privileged engine for pre-tenant work, not exercised against the live DB). SQLite is the dev/test default (`backend/data/aurora.db`), implemented-verified-live. The `integrations` probe reports `postgres` as `not_configured`/`unavailable`.
- One system owns a record's lifecycle: tasks live only in `tasks_*`; a future Temporal engine would replace `DbWorkflowEngine` behind `WorkflowEngine`, never run alongside it.
- Honesty: default embeddings are `local_hash` (deterministic hashed n-grams, **non-neural**), labelled in every retrieval response and in the `neural=false` column of `embeddings_vector`. Saving memory never changes model weights.
- Untrusted content is scanned before storage; model-sourced memory is `unverified`, expert input is `expert_attested`; nothing model-generated is ever stored as `source_verified`.

## 2. Stack

| Component | Role | Status | Limits |
|---|---|---|---|
| SQLAlchemy 2.x (sync) | ORM + Core, typed `Mapped[...]`; matches thread-based runner and SQLite | implemented-verified-live | sync sessions block threadpool workers; pool sizing needed on Postgres |
| SQLite (WAL) | dev/test | implemented-verified-live | one writer (section 9.1); no pgvector; not multi-instance |
| Alembic | revisions `0001_initial_schema` (31 tables), `0002_phase_2_9_schema` (86 tables) | implemented-verified-live on SQLite (`tests/migrations`, 5 test functions; models-vs-head drift test); `0003` exists and all three were applied upward on Postgres (118 tables incl. `alembic_version`) | the container image does not run `alembic upgrade`; the revision/table counts in this row (31 + 86) cover 0001 and 0002 only |
| PostgreSQL 15+ | production target | **partly verified** (remote Supabase PG 17.6; no local server; full suite not run there) | needs hosting, backups, HA |
| pgvector | vector index | **interface-only**: extension 0.8.2 is enabled in the Supabase `extensions` schema, but no column, no index, no code path; `GET /embeddings/pgvector-spec` describes it | needs a separate Postgres-only revision |
| RLS | defence in depth | SQL generator implemented-verified-live; script executed on a scratch PG 17.6 schema (probe-table isolation observed); **not enabled in the running app** | see 4.2 |
| Object storage | blobs | local backend implemented-verified-live; S3 (SigV4 over httpx) implemented-verified-with-stub | S3/MinIO never contacted |
| Redis | shared state | **unavailable**; compose provisions it, no backend code uses it (only a probe reads `AURORA_REDIS_URL`) | |
| Neo4j | graph | **interface-only** backend that always raises `Unavailable`; the real graph is SQL (`kg_entity`, `kg_relationship`) | |
| MLflow | tracking | not integrated | |

## 3. Conventions

- Base: `aurora.db.Base` + `IdMixin` (UUID4 via `aurora.ids.new_id()`), `TimestampMixin` (`created_at/updated_at`, tz-aware UTC via `aurora.clock.utcnow()`), `TenantMixin` (`tenant_id`, indexed, **no FK**).
- Table names `<module>_<noun>`; ORM tables never use SQLite-only types (static test). JSON columns are `Mapped[dict|list]` over portable `JSON`.
- Schema creation: `create_all` at startup in dev (`AURORA_AUTO_CREATE_TABLES`, default true); production sets it `false` and runs `alembic upgrade head` (the Postgres upgrade ran on 2026-11-20 for 0001-0003).
- Sync sessions; background threads and SSE generators open their own `session_scope(factory, tenant_id=...)`.
- Cross-module references are soft UUIDs (6 real FKs in total).

## 4. Tenant isolation

```mermaid
flowchart LR
  Req[Request + AuthContext] --> Dep[get_tenant_db]
  Dep --> Sess[Session: auto-filter SELECT on TenantMixin, stamp/validate on INSERT]
  Sess --> Svc[service.py: explicit tenant + owner filter by id]
  Svc --> DB[(DB)]
  Sess -.->|postgresql + rls_enabled only| BIND[after_begin: SELECT set_config app.tenant_id]
  Sys[System sweeps / workers: explicit tenant_filter] --> DB
```

### 4.1 Application layer (implemented-verified-live on SQLite)
Session event filter + explicit service filters; per-user ownership for conversations, uploads, non-shared memory, tasks unless a `*:read_all`/manage permission applies. `tests/test_db_tenant_binding.py` and per-module isolation tests exist.

### 4.2 Postgres row-level security (script executed on a scratch schema; not enabled in the app)
`aurora.rls.generator` builds SQL from `Base.metadata`: every table with a `tenant_id` column gets `ENABLE` + `FORCE ROW LEVEL SECURITY` and one `aurora_tenant_isolation` policy with `USING` and `WITH CHECK` on `tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid` (unset setting => NULL => no rows, fail closed). `rls.hooks` registers the per-transaction `set_config(..., true)` binding only when `AURORA_RLS_ENABLED=true` **and** the dialect is PostgreSQL; on SQLite it is a no-op. `GET /rls/status` reports coverage and `executed_against_postgres=false`; `GET /rls/script` returns the SQL. Warnings the generator itself emits (its text predates the 2026-11-20 scratch-schema run, in which all 114 policies applied without error and a probe table showed tenant A 2 rows, tenant B 1, unset tenant 0, cross-tenant INSERT rejected): pre-tenant lookups (login by email, token refresh) need a `BYPASSRLS` role or a `SECURITY DEFINER` function under `FORCE`; the two global tables get no policy. `infrastructure/database/generate_rls.py` is a CLI wrapper that prints the same SQL. The optional `AURORA_DATABASE_SYSTEM_URL` engine (BYPASSRLS role) now serves pre-tenant work, but creating the non-bypass `aurora_app` role on the live DB was not approved and RLS is off in the running app. **Do not describe tenant isolation as database-enforced.**

## 5. Schema map (117 tables, 115 tenant-scoped)

See `docs/DATABASE_ERD.md` for generated diagrams per area. Summary:

| Area | Modules | Tables |
|---|---|---|
| Identity, access, audit | core_auth, rbac, audit | 7 + 1 + 1 |
| Gateway, chat, tasks, budgets, compute, system | gateway_*, conversations, chat_stream, tasks, budgets, compute, system | 1 + 4 + 2 + 1 + 3 + 2 + 2 + 1 |
| Security | security | 4 |
| Memory, uploads, embeddings, documents, graph, consolidation | memory, uploads, embeddings, documents, knowledge_graph, consolidation | 2 + 1 + 1 + 2 + 2 + 6 |
| Agents, tools, collaboration | agent_registry, agent_messages, agent_roster, agent_graph, tools, collab | 2 + 4 + 1 + 2 + 3 + 5 |
| Research, discovery | research_sources, research_lab, research_reports, discovery | 1 + 5 + 1 + 4 |
| Learning, evaluation, training, self-improvement | learning_*, eval_bench, training, evo_pipeline, evo_release | 2 + 2 + 1 + 3 + 4 + 4 + 3 |
| Experiments, simulation, innovation, sandbox, quantum, robotics, cognitive | | 4 + 2 + 4 + 2 + 2 + 3 + 1 |
| Platform | object_storage, notifications, backups, hf_integration, idempotency | 1 + 4 + 2 + 1 + 1 |

## 6. Audit chain (implemented-verified-live)

`audit_event(seq, ts, actor_id, action, resource_type, resource_id, outcome, details JSON, request_id, prev_hash, hash)`. Hash rule in `contracts/audit.py`. ORM `before_update`/`before_delete` listeners raise; no update/delete routes; a per-tenant lock prevents seq gaps/forks; `GET /audit/verify` detects tampering. Mutating routes in the Phase 2-9 modules record events in the same transaction (contract rule; names listed in `CONTRACT.md` 15.10). Limit: ORM listeners do not stop raw SQL, and the chain is not externally anchored, so an attacker who rewrites the whole chain is not detected (tamper-evident, not tamper-proof). Production hardening (revoke UPDATE/DELETE from the app role, trigger-based immutability, external head-hash anchoring) is **not implemented**. Secrets and full message bodies are never audited.

## 7. Memory, embeddings and retrieval

- `memory_record` (implemented-verified-live): `SourceRef`, `verification`, retention/TTL, `status` (incl. `quarantined`), trust score, `shared`, JSON embedding. Poisoning guard on create/update.
- `embeddings_vector` (implemented-verified-live): one row per (tenant, owner_module, owner_id) holding provider, model, dim, version, `neural`, `text_hash` and the JSON vector; indexes on (tenant, model, version). Re-embedding is the `embeddings.reembed` task. A gateway embedding provider is stub-tested only; `sentence-transformers` is not installed.
- Hybrid retrieval: BM25-style keyword + cosine over hashed n-gram vectors, min-max fused, brute force in process within tenant/user scope: fine for thousands of records, not millions.
- `documents_*`: ingest (txt, markdown, PDF via pypdf) -> chunk -> dedup (content hash) -> classify (rule-based, labelled) -> embed -> search with `Citation`. Document text is untrusted.
- `consolidation_*`: near-duplicates (exact normalised hash + cosine on the configured embedding), lexical contradiction rules, freshness, poisoning review queue; default **dry-run**.
- `kg_*`: SQL entities/relationships (relationship requires evidence); traversal in SQL.
- Not implemented: pgvector ANN, neural embeddings (needs a real provider), graph database.

## 8. Tasks and durable execution

`DbWorkflowEngine` behind `WorkflowEngine` (implemented-verified-live): atomic claim, heartbeat, cooperative cancel, checkpoints between steps, `recover()` marks orphaned `running` as `interrupted`, transitions in `contracts/tasks.TRANSITIONS`, events replayable by sequence. Single process, thread pool; SQLite write serialisation (9.1). Not implemented: `FOR UPDATE SKIP LOCKED` multi-worker claims, Temporal (`unavailable`). Agent workflows persist bounded-graph checkpoints in `agent_graph_checkpoint`.

## 9. Migration and SQLite -> Postgres path

### 9.1 SQLite write serialisation (`backend/aurora/db.py`), dev/test only
SQLite allows one writer. `make_engine` enables WAL and `busy_timeout=30000` ms; short sessions start `BEGIN IMMEDIATE` so writers queue on the busy timeout instead of failing with `SQLITE_BUSY`; long-lived SSE sessions stay `DEFERRED`. Trade-off: one writer at a time; a slow writer can stall others up to 30 s; reads proceed under WAL. Postgres MVCC is unaffected; Postgres has been used only for migrations, login and `tests/core_auth`.

```mermaid
flowchart LR
  A[create_all dev] --> B[Alembic 0001 + 0002]
  B --> C[CI migrations on SQLite and Postgres: Postgres leg run manually only, no hosted CI]
  C --> D[Postgres: RLS script run on scratch schema; pgvector, roles: not done]
  D --> E[Data copy SQLite -> Postgres, verify audit chains: not written]
```

Rules: portable types only in shared models; dialect-specific features (full-text search, pgvector, RLS) isolated behind service functions with a fallback; migrations reviewed and reversible where possible; audit chain verified after any data copy.

## 10. Operations

| Area | Status |
|---|---|
| SQLite backup | `backups` module: online backup API -> optional Fernet encryption -> restore into a scratch DB with row-count verification -> retention (`AURORA_BACKUP_RETENTION_KEEP_LAST`); implemented-verified-live. In-place restore requires bound approval + STOP. `scripts/backup_sqlite.sh` / `restore_sqlite.sh` also exist |
| Postgres backup | `scripts/backup_postgres.sh` / `restore_postgres.sh` written; **never run** |
| Health | `/health/ready` runs a DB check (live) |
| Retention | memory TTL (query time), backup retention; audit retention policy and conversation purge: not implemented |
| Encryption | provider keys, webhook secrets, backup files: Fernet; disk/volume and Postgres TLS: operator responsibility |
| Restore drill / DR | not performed |

## 11. Governance reference

Data handling, provenance and audit design map to NIST AI RMF 1.0 and AI 600-1 (alignment intent, not a compliance claim): https://www.nist.gov/itl/ai-risk-management-framework , https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf . URLs not re-fetched in this pass.

## 12. Open items

1. Run the remaining test modules on PostgreSQL and enable RLS in the app (needs approval for the non-bypass role); migrations and `core_auth` already ran. 2. pgvector revision and neural embeddings. 3. Orphan-check job for soft references. 4. DB-level audit immutability and external anchoring. 5. Retention jobs and partitioning. 6. Table counts in section 5 are summed from the model files at writing time; regenerate with the snippet in `DATABASE_ERD.md` if models change.
