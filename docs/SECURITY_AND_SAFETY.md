# Aurora Security and Safety

Reconciled with the code on 2026-11-19. Authority: `docs/CONTRACT.md` and `backend/aurora/contracts/`; where they disagree, code wins. Status labels: **implemented-verified-live**, **implemented-verified-with-stub**, **interface-only**, **unavailable** (`docs/INTELLIGENCE_MODULES.md` section 1). **No penetration test, external audit, fuzzing campaign or formal review has been performed. Nothing is a certification claim.** Operational procedures: `docs/INCIDENT_RESPONSE.md`, `docs/ADMIN_GUIDE.md`. Threat register: `docs/THREAT_MODEL.md`.

## 1. Principles

1. The model is never the authority on permissions. Authorisation is deterministic code: agent scopes AND the invoking user's RBAC AND the policy engine.
2. Untrusted content (uploads, memory, documents, papers, web text, tool output, model output, agent messages) is data, never instructions, and never trusted memory.
3. Unknown tools and unmatched actions are denied by default.
4. Nothing is faked: unavailable infrastructure reports `unavailable`; the deterministic fallback model is labelled `simulated`; simulations are labelled `simulation`.
5. No claims of AGI, consciousness or autonomous learning. Saving memory does not change model weights.
6. Every mutating or security-relevant event is audited; secrets are never logged.
7. Approvals are bound to the exact action, single-use, expiring, and never self-approved. Approver-side permissions are separate from proposer-side ones.
8. No automatic production self-modification. Generated code runs only through the `sandbox` module and is never auto-deployed.

## 2. Trust boundaries

```mermaid
flowchart LR
  U[Browser / admin console] -->|cookies + CSRF| W[Next.js proxy /api/v1]
  W --> A[FastAPI: authn -> RBAC -> tenant filter]
  A --> S[Security gate: STOP, policy, approval, budget]
  S --> G[Model gateway] -->|SSRF-checked base_url| P[Providers]
  S --> TG[Tool gateway: allowlist + policy + scan]
  TG -->|egress allowlist, no redirects| EXT[Research APIs, web_fetch targets]
  S --> SB[Sandbox: static analysis, policy, approval]
  SB -->|subprocess, not a boundary| HOST[Host OS user]
  A --> D[(DB, tenant-scoped)]
  X[Untrusted: uploads, documents, papers, tool/model/agent output] -->|scan_text + delimit as data| S
  A --> AU[(Audit hash chain)]
  A --> NW[Notifications: SSRF-guarded signed webhooks]
```

Trust levels: operator/config (trusted) > authenticated user input (authorised within their permissions, not trusted as instructions beyond that) > everything else (untrusted).

## 3. Control summary

| Threat | Mitigation | Status |
|---|---|---|
| Credential stuffing | Argon2id, constant-time unknown-email path, 5 failures/15 min per account+IP -> 429, lockout review (`GET /auth/lockouts`, clear is audited) | verified-live |
| Weak second factor | TOTP MFA (PyOTP), hashed single-use recovery codes; 401 `mfa_required`/`mfa_invalid` | verified-live (local); enrolment optional, not enforced by policy |
| Session theft / CSRF | httpOnly cookies, SameSite=Lax, double-submit CSRF, 15 min JWT, rotating refresh with reuse detection, per-session listing/revocation | verified-live |
| Password reset abuse | Hashed single-use expiring tokens, always-202 response (no enumeration); delivery is in-app only: there is no email sender | verified-live |
| Privilege escalation | Permissions loaded per request (<= 30 s cache); cannot grant what you lack unless owner; last owner protected; approver-only permissions not granted to analyst/operator | verified-live |
| Cross-tenant access | `TenantMixin` auto-filter + explicit service filters + isolation tests; tenant only from JWT | app layer verified-live; Postgres RLS interface-only |
| Prompt injection | Heuristic scanner; untrusted delimiter blocks; model has no authority | verified-live (heuristic) |
| Memory/knowledge poisoning | Scan on write, quarantine, validation pipeline, consolidation poisoning review, `expert_attested` never `source_verified` | verified-live |
| Malicious upload | Size cap, type allowlist, magic-byte sniffing, filename sanitisation, attachment+nosniff | verified-live; no malware scanning |
| SSRF | Provider URL guard; webhook guard (resolves host, blocks loopback/private/link-local unless `AURORA_WEBHOOK_ALLOW_PRIVATE_HOSTS`, a tests-only flag); research egress allowlist; `web_fetch` allowlist default empty; redirects not followed | verified-with-stub |
| Tool abuse by agents | Default-deny allowlist per agent + `tool.invoke.<name>` policy + registration in `tool_allowlist`; redacted execution log; outputs scanned | verified-live |
| Code execution abuse | `sandbox` only; static analysis (AST, ruff, bandit if present); policy `sandbox.run.<purpose>` (`eval` allowed; others require approval); strict isolation refused unless guaranteed; see section 11 | subprocess backend live but **not a security boundary**; container backend unavailable |
| Self-modification | Only approved prompt/config/routing candidates; forbidden target prefixes; locked deny `evolution.modify_security`; proposer != approver; bound approval | verified-live |
| Secret leakage | Fernet provider keys and webhook secrets; `SecretStr` S3/HF settings; never returned or logged; prod refuses dev secret/insecure cookies; backup files Fernet-encrypted | verified-live |
| Audit tampering | Per-tenant hash chain, `GET /audit/verify` | tamper-evident only |
| Runaway cost/loops | Budgets, compute leases, breakers, STOP, per-run agent limits, per-job scheduler budgets | verified-live |
| Robot actuation | Every command HIGH risk, `robotics.actuate` locked require-approval policy, limits enforced before approval, command log; only a simulated arm exists | verified-live as simulation |
| Data loss | SQLite backup/restore verification, retention; in-place restore needs approval + STOP | verified-live (SQLite); Postgres scripts never run |

## 4. Authentication and RBAC

Per CONTRACT section 5: Argon2id (min 10 chars), HS256 JWT claims `sub,tid,sid,iss,iat,exp,jti`, tenant bound from the token only. 101 permissions in `contracts/rbac.PERMISSIONS`; default roles `owner` (`*`), `admin` (every catalogued permission), `operator`, `analyst`, `viewer`; tenant custom roles in `rbac_role`. Routes use `require_permissions(...)`; 15 routes need only an authenticated session (own data: `/auth/me`, MFA, own sessions, own notifications). Denials are typed errors (`permission_denied`, `tenant_mismatch`).

Separation of duties (`contracts/permissions.py`): pairs `evolution:propose` vs `evolution:approve|release`, `innovation:write` vs `innovation:approve`, `robotics:manage` vs `robotics:actuate`, `backups:create` vs `backups:restore`. Approver-only permissions (`evolution:approve`, `evolution:release`, `innovation:approve`, `robotics:actuate`, `backups:restore`, `backups:manage`, `sandbox:manage`) are held only by `admin` and `owner`. A test asserts no non-wildcard, non-`admin` role holds both sides of a pair. **Because `admin` holds every permission, separation for `admin` relies on service-level checks (requester != approver, decider != proposer), which exist in the code paths read for this document (evolution, innovation, robotics, collab, backups) but were not exhaustively proven.**

Limits: HS256 shared secret (no key-ID rollover); MFA not enforceable per tenant; no SSO; no password-reset email; rate limits are in-process.

## 5. Action gate: policy, approvals, STOP

```mermaid
sequenceDiagram
  participant C as Caller (route / task / agent / tool)
  participant S as security.service
  participant AP as Approvals
  C->>S: assert_not_stopped()
  S-->>C: SystemStopped (423) if STOP engaged
  C->>S: require_allowed(action, resource)
  S->>S: match policy (fnmatch), risk level; default deny
  alt allow
    S-->>C: ok
  else deny (locked policies cannot be loosened)
    S-->>C: PolicyDenied (403)
  else require_approval
    S->>AP: create approval bound to action+params (expires 24 h)
    S-->>C: ApprovalRequired (409, approval_id)
    Note over AP: decider != requester; single-use; fingerprint binds exact action and parameters
    C->>S: consume_approval(approval_id, action, resource, context)
  end
```

- 73 builtin policies are seeded per tenant (`security.service.BUILTIN_POLICIES`: 16 Phase 1 plus 57 Phase 2-9). Locked policies include `hf.download` (deny), `innovation.release`, `training.promote`, `evolution.approve`, `evolution.release`, `evolution.modify_security` (deny), `robotics.actuate`, `backup.restore` (all require approval unless noted).
- STOP is tenant-wide, persisted, cached <= 1 s, requires `security:stop`. The contract requires checks before every generation, task start, tool execution, agent step, sandbox run and between task steps; the Phase 1 paths were tested earlier, and Phase 2-9 modules each carry tests for their own STOP handling (not re-audited here). An in-flight upstream HTTP call cannot be interrupted faster than the client timeout.
- The model's output can request an action but never grant one.

## 6. Prompt-injection and untrusted content

Flow: input -> `scan_text` (versioned rules, no network) -> verdict (`blocked` raises 422 `injection_blocked`; `suspicious` labelled) -> if used in a prompt, wrapped as `<<<UNTRUSTED ...>>>` data -> findings recorded. Applied to chat input, uploads (blocked ones never stored), memory writes and retrieval, document ingestion, tool output, research-source text, validation candidates and agent handler evidence. Honest limit: the scanner is a heuristic rule set; novel or obfuscated injection will bypass it (OWASP LLM01). Delimiting reduces but does not eliminate risk. The real defence is architectural: the model holds no ambient authority, so a successful injection can influence text, not permissions. Do not describe the scanner as "prevents injection".

## 7. Memory and knowledge safety

Records carry `SourceRef`, `verification`, TTL, `status`, trust score. Retrieval excludes quarantined, expired and deleted records and honours per-user isolation. Model-sourced memory is `unverified`; expert input is `expert_attested`; nothing generated is `source_verified`. Knowledge candidates pass licence/source/reliability/freshness scoring and leakage checks (`learning_validation`); contradictions and near-duplicates are surfaced for review (`consolidation`, dry-run default; `consolidation.purge` requires approval). Embeddings are non-neural by default (labelled); learning is not training.

## 8. Data protection

| Area | Control | Status |
|---|---|---|
| In transit | TLS at the reverse proxy; `AURORA_COOKIE_SECURE` required in prod | config; TLS is the operator's job |
| Secrets at rest | Fernet via `AURORA_ENCRYPTION_KEY` (or derived from `SECRET_KEY`); rotating it makes stored provider keys and webhook secrets unreadable until re-entered | verified-live |
| DB/uploads at rest | Not encrypted by Aurora; rely on disk/volume encryption | operator |
| Backups | Fernet-encrypted by default; restore verified into a scratch DB; keep the key separately | verified-live (SQLite) |
| Logging | No passwords, keys, full message bodies, webhook URLs with query strings, signed headers | verified-live |
| Object store | Tenant-prefixed keys, sha256 verified on read, traversal-safe local backend | local verified-live; S3 stub only |
| Confidential data | Placement never sends confidential workloads off-machine; cloud needs enablement, approval and a configured executor | verified-live (denied by default) |
| Retention | Memory TTL, backup retention, notifications; audit retention and hard-delete/erase workflow not implemented | partial |
| Scientific data licences | Research sources record licence/attribution; validation checks licence; HF downloads are plan-only (locked deny `hf.download`) | verified-with-stub |

Data sent to an external provider leaves the trust boundary; routing default is `local_first`, and the UI shows the serving provider.

## 9. Audit

`audit_event` rows form a per-tenant hash chain; `GET /audit/verify` recomputes it. Standard action names: `CONTRACT.md` sections 8 and 15.10. Limits: tamper-evident, not tamper-proof (no external anchoring, ORM-level immutability only); this document did not audit every one of the 218 mutating routes for an audit call; per-module tests assert the audit event for the module's key mutations.

## 10. Egress control

| Path | Control |
|---|---|
| Model providers | URL validation (http/https, metadata/link-local blocked), redirects off |
| Research sources | `AURORA_RESEARCH_EGRESS_ALLOWLIST` (arXiv, Crossref, OpenAlex, NCBI E-utilities hosts), policy `network.external.research.*`, rate limit, TTL cache, no off-list redirects; `AURORA_RESEARCH_CONTACT_EMAIL` unset by default and never sent unless set |
| `web_fetch` tool | `AURORA_TOOL_EGRESS_ALLOWLIST` default empty => deny all |
| Hugging Face | metadata only under `network.external.hf.metadata`; `hf.download` locked deny; download plan only |
| Webhooks | resolve + block loopback/private/link-local, HMAC-SHA256 signature header, policy `network.external.webhook` |
| Sandbox network | denied only when an OS facility passes a live connect probe; otherwise reported `network_disabled=false` |
| Cloud GPU | denied unless `AURORA_CLOUD_GPU_*` configured; spend metered |

There is **no host-level egress firewall** in Aurora; allowlists are application controls. DNS rebinding between check and connect is not fully mitigated for providers (see THREAT_MODEL).

## 11. Sandbox: what is and is not guaranteed

`GET /sandbox/capabilities` returns the truthful guarantee report. Summary of `sandbox/README.md`:

- **SubprocessBackend (implemented-verified-live):** temp workspace deleted afterwards, scrubbed environment (no inherited secrets), `RLIMIT_CPU/FSIZE/NOFILE/CORE`, wall-clock timeout with process-group kill, `python -I -B`, no stdin, secrets redacted from logs. Network denied only if `sandbox-exec` (macOS) or `unshare -rn` (Linux) passes a live probe. Memory limit only on Linux.
- **It is NOT a security boundary.** Same OS user as the API; no filesystem or process isolation; no fork-bomb protection; static analysis is advisory and evadable; test results come from a junit file written by the untrusted process and can be forged (a missing/invalid report is never a pass; non-zero exit is never success).
- **`isolation=strict` is refused** unless the backend can guarantee network, filesystem and process isolation plus limits; the subprocess backend never can; status `refused`, nothing executed.
- **ContainerBackend (docker CLI):** `--network none --read-only --cap-drop ALL --security-opt no-new-privileges --user 65534 --memory --pids-limit`, `--pull=never`, image `python:3.12-slim` must exist locally. **Unavailable without docker** (none here). When docker answers it reports `unverified`; tested only with a fake docker script.
- Consequence: running untrusted code on a machine with secrets is unsafe with the subprocess backend. Use the container backend on a disposable host and treat even that as unreviewed. Policy: `sandbox.run.eval` allowed; `sandbox.run.*` high risk requires approval; `sandbox.strict.*` requires approval; each run is audited and artifacts are sha256-verified.

## 12. Governance: NIST AI RMF mapping

Aurora aligns with (does not certify against) NIST AI RMF 1.0 and the Generative AI Profile.

| Function | Practice | Status |
|---|---|---|
| GOVERN | Honesty rule, maturity labels, RBAC/policy ownership, separation of duties, contract change process, `INCIDENT_RESPONSE.md`, `ADMIN_GUIDE.md` | implemented (docs and code); no formal risk register |
| MAP | Threat model, environment facts, intended use (research platform, not safety-critical), availability vocabulary | implemented (docs) |
| MEASURE | `eval_bench`, `agent_analytics`, `cognitive` calibration, usage/latency/error metrics, injection findings, audit verification | mechanisms implemented; **no real-LLM scores**; no bias/harm evaluation, no red-team programme |
| MANAGE | STOP, budgets, breakers, approvals, quarantine, rollback, backups | implemented |

GenAI-profile themes: confabulation (labelling, citation integrity checks, evidence-only reports; real-LLM hallucination rates unmeasured), information security (injection, SSRF, secrets), data privacy (local-first, confidential data stays local), human-AI configuration (collaboration modes, approvals, STOP), value chain (replaceable adapters, pinned lockfile, no dependency scanning in CI yet).

References (not re-fetched in this pass): https://www.nist.gov/itl/ai-risk-management-framework , https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf , https://genai.owasp.org/llm-top-10/ , https://owasp.org/www-project-application-security-verification-standard/ , https://cheatsheetseries.owasp.org/

## 13. Supply chain and deployment

- Backend: `ruff` and `bandit` gates (`make lint`; bandit exits 1 on two Low findings in `compute/hardware.py` as of the Phase 1 report; medium+ clean at that time); `requirements-lock.txt` pins versions. `pip-audit`, SBOM, container scanning: not run.
- Frontend: lockfiles committed; `npm audit` not run.
- Containers (`docker-compose.yml`): `no-new-privileges`, `cap_drop: ALL`, read-only root fs on api/web/admin, ports bound to 127.0.0.1. **Never built or run.**
- The API sets no CSP/HSTS/X-Frame-Options itself (only `nosniff` and `attachment` on downloads and `X-Request-ID`); set them at the proxy.
- CI workflow `.github/workflows/ci.yml` exists; **never executed** (no hosted CI).
- Model weights: operators pull open-weight models; verify checksums and licences (HF integration provides licence warnings and a download plan only).

## 14. Known gaps (honest list)

No SSO; MFA not enforceable; no email delivery; in-process rate limits on three routes (login, `/security/scan`, `/security/evaluate`) plus the research-source limiter; HS256 single key; heuristic-only injection detection; no DB-at-rest encryption; audit chain not externally anchored; Postgres RLS never executed; the subprocess sandbox is not a boundary and no container backend is available here; no malware scanning; no dependency scanning in CI; no real-LLM safety evaluation or red-teaming; no pen test. Report vulnerabilities to the project owner privately; do not file public issues for exploitable findings.
