# Aurora Administrator Guide

Written 2026-11-19 against the code (`backend/aurora/`, `apps/web`, `apps/admin`). Audience: the person who installs, configures and operates an Aurora tenant. Nothing here was exercised in production: Aurora has only run on one development machine (SQLite) and **nothing is deployed**. The admin console (`apps/admin`, port 3001) exists in the repository; its behaviour in a browser was not verified by this document. Everything the console does is also available through the API (`/api/v1`, see `docs/API_DOCUMENTATION.md`), and the web app's pages (Settings, Security, Models) cover most tasks. Where this guide and the code disagree, the code wins. Incident handling: `docs/INCIDENT_RESPONSE.md`.

Status labels: **verified-live**, **verified-with-stub**, **interface-only**, **unavailable** (`docs/INTELLIGENCE_MODULES.md` section 1). Aurora makes no AGI or consciousness claim; do not describe it that way to users.

## 1. What you are administering (read this first)

| Fact | Consequence for you |
|---|---|
| No real LLM has ever answered; the only provider that works out of the box is the labelled `local_fallback` (a deterministic rule-based text restatement) | Until you add and test a real provider, chat, agents and evaluations produce `simulated` output. Users must not treat it as model intelligence. |
| Single process, single node, SQLite by default | Run exactly one API process; no HA. Postgres is unverified. |
| The subprocess sandbox is not a security boundary | Grant `sandbox:run` sparingly; prefer the container backend on a disposable host (unavailable on a plain dev machine). |
| Tenant isolation is application-layer; Postgres RLS has never run | Treat multi-tenant hosting with caution. |
| Audit chain is tamper-evident, not tamper-proof | Export and keep audit data off-host if it matters. |
| No email, SSO, Redis, Temporal, GPU, container runtime here | Features depending on them report `unavailable`. |

## 2. First start

1. Use the project venv (`.venv`, Python 3.12); never system Python. Do not install packages ad hoc.
2. Set, for production, `AURORA_ENV=prod`, a >= 32 char `AURORA_SECRET_KEY`, `AURORA_COOKIE_SECURE=true`; the API refuses to start otherwise. Add `AURORA_ENCRYPTION_KEY` (Fernet; `python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"`). See `docs/ENVIRONMENT_VARIABLES.md`. Never commit or paste secrets.
3. Create the first admin: either set `AURORA_BOOTSTRAP_ADMIN_EMAIL` + `AURORA_BOOTSTRAP_ADMIN_PASSWORD` (>= 10 chars) for the first start (creates an `owner` only if no users exist), or use `POST /auth/register` while `AURORA_ALLOW_REGISTRATION=true`. Afterwards remove the bootstrap variables and set `AURORA_ALLOW_REGISTRATION=false`.
4. Log in to the web app, enable MFA for the owner (Settings, or `POST /auth/mfa/enroll` then `/auth/mfa/verify`; store the recovery codes shown once).
5. Check `GET /health/ready` and `GET /health/modules`: every module should be `loaded`; any `error`/`skipped` is a defect to fix before use. Check `GET /system/modules` for maturities and `GET /overview/state` for honesty notes and the `unavailable` list.

## 3. Roles and permissions

101 permissions (`GET /rbac/permissions`). Default roles (`contracts/rbac.py`, `contracts/permissions.py`):

| Role | Count | Intent |
|---|---|---|
| `owner` | `*` | everything; the last owner cannot be removed |
| `admin` | all 101 | everything catalogued; **holds both sides of separation-of-duty pairs**, so rely on the service-level checks and on not letting one human hold two accounts |
| `operator` | 90 | analyst plus operations: agents/tools/learning/eval/training/discovery management and runs, models/providers/budgets/compute, `security:approve`, `security:stop`, `memory:manage`, `sandbox:run`, `evolution:review`/`rollback`, `backups:create`, `robotics:manage`, notifications and storage management |
| `analyst` | 58 | all reads plus working permissions: `chat:use`, `tasks:create`, `memory:write`, `agents:run`, `tools:execute`, `research:*` writes, `documents:write`, `knowledge:write`, `experiments:write/run`, `sim:run`, `quantum:run`, `cognitive:run`, `innovation:write`, `evolution:propose`, `learning:review`, `collab:write`, `intelligence:execute` |
| `viewer` | 23 | read-only for a subset (no audit, observability, rbac, users, backups, tools, training, evolution, learning, sandbox, storage, collab, documents, robotics reads) |

Not held by analyst or operator (admin/owner only): `evolution:approve`, `evolution:release`, `innovation:approve`, `robotics:actuate`, `backups:restore`, `backups:manage`, `sandbox:manage`; also `users:manage`, `rbac:manage`, `security:manage`, `settings:manage`.

**Separation of duties.** Proposer-side and approver-side permissions are separate, and services additionally require requester != approver (evolution, innovation, robotics, collab, backups, training promotion). Operate with distinct people: e.g. analysts propose, a different admin/owner approves and releases. Never share accounts.

Custom roles: `POST /rbac/roles` (`rbac:manage`). A custom role can be anything you design, but do not give one role both sides of a pair. Role changes apply within ~30 s (permission cache). `PUT /rbac/users/{user_id}/roles` replaces a user's roles.

## 4. Users and sessions

- Create: `POST /users` (`users:manage`). Deactivate rather than delete: `PATCH /users/{id}`.
- Sessions: users list/revoke their own (`GET /auth/sessions`, `DELETE /auth/sessions/{id}`); admins list a user's sessions and revoke all (`GET /users/{id}/sessions`, `POST /users/{id}/sessions/revoke-all`). Changing a password revokes other sessions.
- Lockouts: 5 failed logins per 15 minutes per account+IP; review with `GET /auth/lockouts`, clear with `POST /auth/lockouts/{id}/clear` (audited).
- MFA: optional per user (TOTP + single-use recovery codes). It cannot be enforced per tenant. A user who lost both authenticator and recovery codes needs an owner to deactivate and recreate the account.
- Password reset: `POST /auth/password/forgot` always answers 202; the reset token is delivered **only as an in-app notification** (no email exists), so a locked-out user cannot receive it without another way to log in. Plan a manual reset path.

## 5. Models, providers, budgets, compute

- Providers (`providers:manage`): OpenAI-compatible (vLLM, Ollama `/v1`, LM Studio, OpenAI) and Anthropic; keys are Fernet-encrypted and write-only. Test with `POST /providers/{id}/test`, then `POST /models/discover`. **None of these paths has ever been run against a real server.** Follow `docs/AI_MODEL_STRATEGY.md` section 10 when bringing the first real model online.
- Routing: `local_first` default; `PUT /routing/policy`. The chain always ends at the simulated fallback; tell users when they are getting fallback output.
- Prices: set per-model prices, otherwise cost reports show $0 for that model.
- Budgets (`budgets:manage`): `POST /budgets` (hard/soft). Enforced before each gateway call. Per-agent and per-job caps exist as well (section 8).
- Compute: `GET /compute/hardware|status`, `PUT /compute/limits`. Cloud placement is denied unless the cloud GPU executor is configured (`AURORA_CLOUD_GPU_ENDPOINT`, `_API_KEY`, `_PRICE_PER_HOUR_USD`); tasks run in process regardless. `AURORA_CLOUD_ENABLED` is read by no code.
- Tenant `settings` (`PATCH /settings`) are stored and audited but **not applied** by chat, memory or security.

## 6. Security operations

- **Policies** (`security:manage`): 73 seeded builtin policies; default deny for unknown actions; locked policies (`hf.download`, `innovation.release`, `training.promote`, `evolution.approve`, `evolution.release`, `evolution.modify_security`, `robotics.actuate`, `backup.restore`) cannot be loosened. You may add stricter rules.
- **Approvals** (`security:approve`): `GET /security/approvals`; decide with `POST /security/approvals/{id}/decide`. An approval is bound to the exact action and parameters, single-use, expires in 24 h, and cannot be decided by its requester for high-risk actions. Read what you are approving: the fingerprint binds the action, not your judgment.
- **STOP** (`security:stop`): `POST /security/stop` `{"scope":"all|tasks|generation","reason":"..."}`; release with `POST /security/stop/release`. Use it freely during incidents; it is persisted per tenant.
- **Findings and scanner:** `GET /security/findings`; `POST /security/scan` for manual checks. The scanner is heuristic.
- **Audit:** `GET /audit/events`, `GET /audit/verify` (run it regularly and after any restore). Export audit data off-host if you need evidence beyond the DB.
- **RLS:** `GET /rls/status`, `GET /rls/script` show generated Postgres policies; they have **never been executed**; do not enable `AURORA_RLS_ENABLED` without testing on Postgres.

## 7. Intelligence features: what to configure and what to watch

| Area | Admin actions | Watch for |
|---|---|---|
| Agents (`agents:manage`) | seed the roster `POST /agent-roster/seed`; enable/disable agents; review `GET /agents/collaboration-rules` for delegation cycles | agents are only as good as the configured model; fallback runs are simulated; `delegate` stays on the supervisor only |
| Tools (`tools:manage`) | `PUT /tools/allowlists/{agent_key}` (default deny); `PATCH /tools/{name}`; set `AURORA_TOOL_EGRESS_ALLOWLIST` (empty = `web_fetch` blocked) and `AURORA_TOOL_FILE_ROOT` | review `GET /tools/executions` periodically |
| Collaboration (`collab:review`) | `PUT /collab/settings` (default and per-domain mode); resolve `GET /collab/review-queue` items (resolver != requester) | mode 4 (`execute_low_risk`) only acts when policy allows; modes cannot loosen policy |
| Research | defaults allow only arXiv/Crossref/OpenAlex/NCBI hosts; optionally set `AURORA_RESEARCH_CONTACT_EMAIL` (unset by default; never sent unless set) | live access unverified; results can be empty with `SourceStatus` explaining why |
| Knowledge | `POST /consolidation/runs` (dry-run default), poisoning review `GET /consolidation/poison-review`, `POST /memory/purge-expired` | embeddings are non-neural by default; contradiction rules are lexical |
| Learning | define the validation policy (`PUT /learning/validation/policy`); jobs `POST /learning/jobs` (cadence, budget, failure policy); `run-now`, pause/resume; `AURORA_SCHEDULER_ENABLED` | workflows `daily.source_scan` and `*.report` have no registered task kind (listed `available=false`); jobs run as their owner |
| Evaluation | `GET /eval/suites`; `POST /eval/runs`; baselines and `POST /eval/gate` | scores on fallback/stub runs are `simulated`; no real-model score exists |
| Training | datasets, leakage-checked splits, jobs, registry; promotion to `active` needs a bound approval | demonstration-scale numpy trainer only; GPU trainer unavailable |
| Self-improvement | operators review/rollback; admins/owners approve and release; the proposer cannot approve | only prompt/config/routing releases; a release changes agent prompts, routing policy or default temperature/max tokens; check evidence at `GET /evolution/proposals/{id}/evidence` |
| Sandbox | `GET /sandbox/capabilities` (read the non-guarantees); policy `sandbox.run.*`; delete runs | subprocess backend is not isolation; strict isolation refused |
| Simulation, quantum, cognitive, robotics, experiments, discovery, innovation | grant the matching run/manage permissions; no external setup required | everything is labelled simulation; real hardware adapters are unavailable; release/approval for innovation and robotics is admin/owner |

## 8. Cost and limit controls (where the dials are)

Per-tenant budgets (`/budgets`); compute limits (`/compute/limits`); per-agent config limits (steps, tool calls, tokens, timeout) and run limits (steps 20, tool calls 30, depth 3, messages 200, seconds 300 by default); per-job `budget` and `failure_policy` in the scheduler; sandbox timeout/CPU/memory per run; STOP. See `docs/COST_AND_INFRASTRUCTURE_PLAN.md` section 4.1 for derived upper bounds.

## 9. Storage, backups, notifications, telemetry

- **Object storage** (`storage:manage`): `local` by default (`<data_dir>/objects`); S3 settings exist but are stub-tested only. `POST /storage/verify` checks checksums.
- **Backups** (`backups:create`; restore/manage are approver-only): `POST /backups` (encrypted by default), `POST /backups/{id}/verify`, retention `PUT /backups/retention`, `POST /backups/rotate`. Schedule via a `backups.create` learning job or an external cron. Keep the encryption key separate; an in-place restore needs STOP + a bound approval. No restore drill has been run, so rehearse one.
- **Notifications:** in-app inbox for everyone; webhooks (`notifications:manage`) are HMAC-signed and SSRF-guarded (private hosts are blocked; `AURORA_WEBHOOK_ALLOW_PRIVATE_HOSTS` is for tests only). Titles may contain sensitive names; choose receivers carefully.
- **Telemetry:** OTel is off by default; enable only with a reviewed collector (`AURORA_OTEL_ENABLED`, `AURORA_OTEL_EXPORTER`, endpoint). GPU metrics require `nvidia-smi` (unavailable on the dev Mac). `infrastructure/monitoring/*` is unvalidated.
- **Hugging Face:** metadata only and download *plans*; Aurora never downloads weights.

## 10. Upgrades and schema

Back up first (verify it). `AURORA_AUTO_CREATE_TABLES=false` in production; run `cd backend && ../.venv/bin/alembic upgrade head` (revisions `0001`, `0002`; tested up/down on SQLite only; **never run on Postgres**). After upgrading: `GET /health/modules`, `GET /audit/verify`, spot-check `GET /system/modules`. The route table and TypeScript types are regenerated with `make contract`. Docker images were never built; see `docs/DEPLOYMENT_GUIDE.md` for known Dockerfile gaps (no extras installed).

## 11. Routine checklist

| When | Check |
|---|---|
| Daily | `GET /health/ready`, `/health/modules`; `GET /overview/state` alerts and `unavailable`; pending approvals and review queue; failed tasks and jobs; budget status |
| Weekly | `GET /audit/verify`; `GET /security/findings`; `GET /tools/executions` anomalies; `GET /backups` and one `POST /backups/{id}/verify`; role/user review; disk usage (DB, data dir, backups) |
| Monthly | rotate provider keys where policy requires; review policies and allowlists; rehearse restore (scratch); review this guide and `docs/KNOWN_LIMITATIONS.md` for drift |
| After any incident | `docs/INCIDENT_RESPONSE.md` section 7 |

## 12. Things an administrator must not promise users

- That answers come from an intelligent model (until a real provider is configured and tested).
- That agents, benchmarks or "learning" have measured quality or autonomy.
- That code execution is isolated (subprocess sandbox), that tenants are isolated by the database (no RLS), or that audit logs are tamper-proof.
- That anything has been penetration-tested, certified or deployed.
- That quantum, simulation or robotics results describe real hardware or the real world.
