# Aurora Incident Response Runbook

Written 2026-11-19 against the code in `backend/aurora/` (routes from `contracts/routes.py`). **This runbook has never been exercised: no tabletop, drill or real incident has been run, nothing is deployed, and the procedures were derived by reading the code and its tests.** Treat it as a starting point to rehearse before relying on it. Aurora is a single-node research platform; it has no paging integration, no SIEM export, no external audit anchoring and no automated remediation. Everything below is done by a human operator using the API or the admin console (`apps/admin`, port 3001; same API, same RBAC).

Companions: `docs/SECURITY_AND_SAFETY.md`, `docs/THREAT_MODEL.md` (threat IDs T#), `docs/ADMIN_GUIDE.md`, `docs/KNOWN_LIMITATIONS.md`. Process reference (not re-fetched in this pass; verify before citing): NIST SP 800-61 Rev. 3 https://csrc.nist.gov/pubs/sp/800/61/r3/final . Aligned in spirit with the NIST AI RMF Manage function; no conformance is claimed.

Paths below are relative to `/api/v1`. "Needs" lists the permission; `owner` holds all, `admin` holds every catalogued permission.

## 1. Principles

1. **Stop first, understand second.** Engaging STOP is cheap and reversible.
2. **Preserve evidence before you change state.** Copy the DB and data dir, export audit events, record request ids.
3. **Least change.** Disable the narrowest thing (a provider, an agent, a tool allowlist, a user, a job) before taking the whole system down.
4. **Humans decide.** Never approve your own request; separation of duties is enforced for approvals, releases, innovation and robotics.
5. **Honest reporting.** State what is unknown. Aurora's audit chain is tamper-evident, not tamper-proof.

## 2. Severity

| Sev | Meaning | Examples | Target response (suggested, not enforced) |
|---|---|---|---|
| 1 | Active compromise or confirmed cross-tenant exposure, secret exposure, sandbox escape, unauthorised actuation or release | leaked admin session, provider key in a public place, audit chain broken | immediately engage STOP, page owners |
| 2 | Suspected compromise or severe integrity failure | agent acting outside scope, poisoned knowledge in use, evo release regression, failing restore | within the hour |
| 3 | Degraded service, cost anomaly, single-user issue | provider outage, runaway job, locked-out user, module `error` | same day |
| 4 | Hygiene | dependency advisory, doc drift | backlog |

## 3. First 15 minutes (any Sev 1/2)

| Step | Action | Needs |
|---|---|---|
| 1 | Declare an incident owner and a log (time, what, who). | n/a |
| 2 | **Engage STOP:** `POST /security/stop` with `{"scope":"all","reason":"<incident id and short reason>"}` (scopes `all`, `tasks`, `generation`). Blocks generation, task starts and tool execution; the contract also requires agent steps and sandbox runs to check it. Cached up to 1 s. In-flight upstream calls finish or time out on their own. Check with `GET /security/stop`. | `security:stop` |
| 3 | **Preserve evidence:** stop the API cleanly if you must, then copy the DB file (`backend/data/aurora.db` or your Postgres dump) and the whole `AURORA_DATA_DIR` (uploads, objects, backups, sandbox artifacts). Or use `POST /backups` (`{"label":"incident-<id>","encrypt":true}`) then `POST /backups/{id}/verify`. | `backups:create` |
| 4 | **Verify the audit chain:** `GET /audit/verify`. A failure is itself a Sev 1 (T11). Export recent events with `GET /audit/events` (filter by time/actor/action) and save the output off the host. | `audit:read` |
| 5 | **Check health:** `GET /health/ready`, `GET /health/modules` (a module `error` or `skipped` is a defect), `GET /overview/state`, `GET /security/overview`, `GET /security/findings`. | `observability:read`, `security:read`, `system:read` |
| 6 | Decide containment (section 4) and scope. Do not release STOP (`POST /security/stop/release`) until the cause is contained. | `security:stop` |

Run only **one API process**: STOP state is persisted per tenant, but caches and counters are in-process.

## 4. Containment toolbox

| Goal | Action |
|---|---|
| Disable a user | `PATCH /users/{id}` (deactivate); `POST /users/{id}/sessions/revoke-all`; review `GET /users/{id}/sessions` (needs `users:manage`) |
| Revoke a role | `PUT /rbac/users/{user_id}/roles` (cannot remove the last owner) (`rbac:manage`) |
| Contain a stolen session or MFA | user changes password (`POST /auth/password` revokes other sessions); revoke sessions as above; MFA reset: the user disables MFA with password + code, or an owner deactivates and recreates the account. Recovery codes are single-use and hashed |
| Review throttling | `GET /auth/lockouts`; `POST /auth/lockouts/{id}/clear` (audited) |
| Disable a model provider | `PATCH /providers/{id}` with `{"enabled": false}` (`providers:manage`); rotate its API key by sending a new `api_key` (write-only); delete with `DELETE /providers/{id}` (not the local fallback) |
| Cap cost | `PUT /compute/limits`, `PATCH /budgets/{id}`; cancel tasks `POST /tasks/{id}/cancel`; pause jobs `POST /learning/jobs/{id}/pause`; `AURORA_SCHEDULER_ENABLED=false` and restart to stop the scheduler loop |
| Disable an agent | `POST /agents/{id}/disable` (`agents:manage`); cancel runs `POST /agent-runs/{id}/cancel`, workflows `POST /agent-workflows/{id}/cancel` (`agents:run`) |
| Remove a tool | `PUT /tools/allowlists/{agent_key}` with a smaller list; `PATCH /tools/{name}` to disable (`tools:manage`); empty `AURORA_TOOL_EGRESS_ALLOWLIST` denies all `web_fetch` hosts |
| Block a policy-gated action | `POST /security/policies` / `PATCH /security/policies/{id}` to deny (locked policies cannot be loosened; they can already only be stricter) (`security:manage`) |
| Reject pending approvals | `POST /security/approvals/{id}/decide` with reject (`security:approve`; you may not decide your own request) |
| Stop outbound webhooks | `DELETE /notifications/webhooks/{id}` (`notifications:manage`) |
| Stop research egress | clear `AURORA_RESEARCH_EGRESS_ALLOWLIST` and restart; policies `network.external.research.*` can be changed to deny |
| Stop code execution | revoke `sandbox:run` from roles; add a deny policy for `sandbox.run.*`; STOP blocks sandbox runs; delete runs/artifacts `DELETE /sandbox/runs/{id}` (`sandbox:manage`) |
| Roll back a release | `POST /evolution/releases/{id}/rollback` (`evolution:rollback`; operators have it) |
| Registry/model pointer | `POST /training/models/{id}/rollback` (needs a bound approval) |
| Last resort | stop the API process; the data dir remains for forensics |

## 5. Playbooks

For each: **detect, contain, eradicate, recover, learn**. "Evidence" lists what to save.

### 5.1 Suspected account or session compromise (T1, T2, T31)
- **Detect:** unexpected `auth.login` or MFA failures in `GET /audit/events`; notifications of approval requests you did not expect; `GET /auth/lockouts` spikes.
- **Contain:** deactivate the account, revoke all sessions, review its audit trail (every action it took), cancel its tasks/jobs (jobs run as their owner and are skipped if the owner is inactive).
- **Eradicate/recover:** reset the password, re-enrol MFA, review role grants and any custom roles created, review policies and approvals it touched, rotate any provider keys it could read (keys are write-only, but a `providers:manage` holder could repoint a provider).
- **Evidence:** audit events for the actor; `GET /users/{id}/sessions`.

### 5.2 Leaked secret (provider key, webhook secret, encryption key, JWT secret, S3 or HF credential) (T10, T26, T30)
- **Provider key:** disable provider, revoke the key at the vendor, enter the new key. Review `gateway_usage` for the window (`GET /system/analytics/query?dataset=usage`, needs `budgets:read` too).
- **Webhook secret:** delete the webhook, recreate with a new secret (min 16 chars), tell the receiver.
- **`AURORA_ENCRYPTION_KEY`:** rotating it makes stored provider keys, webhook secrets and backup files unreadable until re-entered; decrypt backups before rotating if you must keep them.
- **`AURORA_SECRET_KEY` (JWT signing, HS256):** there is no key-ID rollover; changing it invalidates every session (everyone logs in again). Do this for any suspected JWT forgery.
- **S3/HF:** rotate at the vendor, update the env, restart.
- Never paste secrets into tickets or logs.

### 5.3 Prompt injection or poisoned content influencing outputs (T5, T6, T7, T25)
- **Detect:** `GET /security/findings` with `blocked`/`suspicious` verdicts; a reviewer flags a suspect memory record, document, paper or agent answer; unexpected tool calls in `GET /tools/executions`.
- **Contain:** remove the suspect record(s): `DELETE /memory/records/{id}` (`memory:write`) or `DELETE /documents/{id}` (`documents:write`); there is no manual quarantine route (records are quarantined automatically when the scan hits, and `POST /memory/records/{id}/release` releases them, `memory:manage`: do not release suspect records); disable the affected agent/tool; engage STOP if actions are in flight.
- **Eradicate:** `GET /consolidation/poison-review` queue: release or purge (`consolidation:manage`; `consolidation.purge` requires approval); delete the source document; check what retrieved it (agent runs: `GET /agent-runs/{id}/messages`).
- **Recover:** re-run consolidation in dry-run mode; re-check affected reports (`POST /research/reports/{id}/check-citations` where applicable).
- **Learn:** add the pattern to review notes. The scanner is heuristic; do not assume it caught everything. Remember injection can only influence text, not permissions.

### 5.4 Agent or tool misbehaviour / excessive agency (T16, T23)
- **Contain:** STOP or disable the agent; shrink its allowlist; cancel runs; check `GET /agent-runs/{id}/graph` for rejected delegation edges and `GET /agent-runs/{id}/conflicts`.
- **Investigate:** `GET /tools/executions` (args are redacted), audit actions `tool.execute`, `agent.run.*`; confirm whether the action needed an approval and who decided it.
- **Recover:** revert any state the agent changed (memory entries it wrote are `unverified`; unwanted records can be deleted).
- **Note:** no real LLM has been run here, so real-model misbehaviour modes are unknown.

### 5.5 Suspected sandbox misuse or escape (T24)
- The subprocess backend is **not a security boundary**: code runs as the API's OS user. If untrusted code ran, assume the host's files readable by that user were readable.
- **Contain:** STOP; revoke `sandbox:run`; stop the API; isolate the host from the network.
- **Investigate:** `GET /sandbox/runs/{id}` (logs, `network_disabled`, guarantee report), artifacts; review host process list and files modified by the API user.
- **Recover:** rebuild the host from a clean image if integrity is in doubt; rotate every secret the API user could read; restore data from a verified backup.
- **Prevent:** use the container backend on a disposable host (unavailable on the dev machine) and keep `sandbox.run.*` approval-gated.

### 5.6 Runaway cost or loop (T12)
- **Detect:** `GET /system/analytics/query?dataset=usage`, budgets near hard limits, many tasks/agent runs, `learning` job runs.
- **Contain:** STOP (scope `generation` or `all`); cancel tasks and runs; pause jobs; lower budgets; disable the provider if needed.
- **Recover:** find the loop's origin in the task events (`GET /tasks/{id}/events`) and job history; set per-job budgets and limits.
- **Note:** unpriced models count $0, so reported cost may understate; check the vendor's invoice.

### 5.7 Bad self-improvement release (T27)
- **Detect:** regression alerts (notification `evolution_proposal`/`release.rolled_back` events), `POST /evolution/releases/{id}/check`.
- **Contain:** `POST /evolution/releases/{id}/rollback` (restores the previous config version); `GET /evolution/proposals/{id}/evidence` shows eval/sandbox/security evidence.
- **Investigate:** who proposed and who decided the bound approval (they must differ); whether the regression gate used `simulated` runs (not capability evidence).
- **Hard rule:** security policies, permissions, approvals, STOP, audit and auth are never valid release targets; any sign of such a change is a Sev 1 bug and an audit review.

### 5.8 Audit chain verification failure or suspected tampering (T11)
- **Detect:** `GET /audit/verify` reports a break.
- **Contain:** STOP; preserve the DB immediately (do not "fix" the chain); restrict DB access.
- **Investigate:** compare against the last known-good export or backup (`POST /backups/{id}/verify`, restore to scratch with `{"target":"scratch"}` and verify the chain there). The chain is not externally anchored, so a full rewrite is undetectable: treat unexplained breaks as hostile.
- **Recover:** continue from a verified backup; document the gap.

### 5.9 Suspected cross-tenant exposure (T4)
- Tenant isolation is application-layer only (RLS never executed). Treat any cross-tenant read as Sev 1: STOP, preserve evidence, identify the route and the missing filter, add an isolation test, notify affected tenants. Do not enable `AURORA_RLS_ENABLED` as an emergency fix: the policies have never been run.

### 5.10 Malicious upload or document (T8)
- Delete via `DELETE /uploads/{id}` and `DELETE /documents/{id}`; check `GET /security/findings`; confirm no downstream records (chunks, embeddings, memory) remain (`documents.delete` audits). No malware scanning exists: do not open files on a workstation.

### 5.11 Webhook or outbound egress abuse (T26, T32)
- Delete the webhook; review `last_status` (`delivered|failed|blocked_ssrf`); confirm `AURORA_WEBHOOK_ALLOW_PRIVATE_HOSTS` is false; review `web_fetch` allowlist and research allowlist.

### 5.12 Data loss, corruption or failed restore
- **Backups:** `GET /backups`, `POST /backups/{id}/verify` (restore into a scratch DB and compare row counts). Restore to scratch first (`POST /backups/{id}/restore` with `{"target":"scratch"}`); **in-place restore requires STOP engaged and a decided bound approval** (`{"target":"in_place","approval_id":"..."}`, needs `backups:restore`, an approver-only permission).
- After any restore: `GET /audit/verify`, re-run the health checks, restart the API.
- Postgres: `scripts/backup_postgres.sh`/`restore_postgres.sh` exist but **were never run**; do not rely on them without a rehearsal.
- No restore drill has been performed.

### 5.13 Service degradation or outage
- `GET /health/live`, `/health/ready`, `/health/modules`; logs carry `request_id`, `tenant_id`, `user_id` (JSON with `AURORA_LOG_JSON=true`); `GET /metrics`; check disk (SQLite file, data dir, backups), SQLite write contention (slow writers can stall others up to 30 s), a module in `error`.
- Provider outage: the circuit breaker opens after 3 failures for 30 s and routing falls back toward `local_fallback`, **which is simulated and not an LLM**; tell users when answers are fallback output.
- Orphaned tasks after a crash are marked `interrupted` on startup; resume with `POST /tasks/{id}/resume`.
- Stale dev servers on port 8000 have caused confusion in the past; check for stray `uvicorn` processes.

### 5.14 Robotics
Only a simulated arm exists; real adapters (`ros2`, `serial`) are unavailable and device creation returns 503. If real hardware is ever attached: use the hardware's own emergency stop first (software STOP is not a safety interlock), every command is HIGH risk and needs a bound `robotics.actuate` approval, and an external safety review is required before use.

## 6. Communication

- Internal: log in the incident document; name an owner and a scribe. In-app notifications (`/notifications`) and optional signed webhooks carry approval, task-failure, security-finding, backup and review events; they are not a paging system.
- Users: say plainly what happened, what data may be affected, and what to do (change passwords, re-enrol MFA). Do not speculate about model "intent"; Aurora makes no claim of agency or consciousness.
- External/regulatory: Aurora does not decide these obligations for you. Consult your own counsel.

## 7. Recovery checklist

1. Cause contained and understood (or recorded as unknown).
2. Secrets rotated where exposure was possible; sessions revoked if the JWT secret changed.
3. Data restored from a verified backup if integrity was in doubt; `GET /audit/verify` passes.
4. Roles, policies, allowlists, providers, agents and webhooks reviewed against the expected state (`GET /rbac/roles`, `/security/policies`, `/tools/allowlists`, `/providers`, `/agents`, `/notifications/webhooks`).
5. STOP released (`POST /security/stop/release`), generation and a task smoke test confirmed.
6. Regression test added for the defect where applicable.

## 8. Post-incident review (blameless)

Within a week: timeline, root cause, what detection would have caught it earlier, what containment was missing, which of the T# in `docs/THREAT_MODEL.md` it maps to, and updates to this runbook and the known-limitations list. Add a new threat row before shipping any feature that adds execution, egress or write access.

## 9. Gaps in the current incident capability (be aware)

- No tested runbook, no drills, no on-call or paging; notifications are in-app/webhook only.
- No external anchoring of the audit chain; no immutable log shipping; no SIEM.
- No automatic anomaly detection beyond the heuristic scanner and budgets; metrics are per process.
- No forensic tooling for the sandbox host; subprocess sandbox offers no isolation.
- Single-process assumption: STOP and breaker caches are not shared; Redis state does not exist.
- Postgres, RLS, Docker, restore drills and DR were never exercised.
