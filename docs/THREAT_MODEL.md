# Aurora Threat Model

Scope: the platform as implemented on 2026-11-19 (54 modules, 439 routes), reconciled with the code. Companions: `docs/SECURITY_AND_SAFETY.md` (control detail), `docs/INCIDENT_RESPONSE.md`, `docs/KNOWN_LIMITATIONS.md`. Where this document and `backend/aurora/contracts/` disagree, code wins.

Status labels: **verified-live** (implemented-verified-live), **verified-with-stub**, **interface-only**, **unavailable** (see `docs/INTELLIGENCE_MODULES.md` section 1). "Residual" is what remains after the control. **No external security audit or penetration test has been performed; every control below is unproven against a skilled attacker, and nothing is a certification claim.** Everything was exercised on SQLite on a single developer machine; nothing is deployed.

Method: STRIDE per trust boundary, with LLM-specific threats mapped to the OWASP Top 10 for LLM Applications and MITRE ATLAS; governance framing follows NIST AI RMF 1.0 and the Generative AI Profile (NIST AI 600-1). References (not re-fetched in this pass; verify before citing):
- NIST AI RMF: https://www.nist.gov/itl/ai-risk-management-framework
- NIST AI 600-1: https://doi.org/10.6028/NIST.AI.600-1
- OWASP Top 10 for LLM Applications: https://owasp.org/www-project-top-10-for-large-language-model-applications/
- MITRE ATLAS: https://atlas.mitre.org/
- OWASP ASVS: https://owasp.org/www-project-application-security-verification-standard/

## 1. Assets

| Asset | Why it matters |
|---|---|
| User credentials, sessions, MFA secrets, recovery codes | Account takeover |
| Provider API keys, webhook secrets, S3/HF credentials | Cost abuse, exfiltration |
| Conversations, uploads, memory, documents, research notes | Confidentiality; memory/knowledge is also an integrity target (poisoning) |
| Audit chain | Accountability evidence |
| Policies, roles, STOP state, approvals | Control plane for everything else |
| Active configuration (prompts, routing) released by `evo_release` | Integrity of behaviour; must never reach security controls |
| Backups and object-store blobs | Contain everything; Fernet key is the single protection |
| Model registry, training checkpoints, datasets | Integrity; leakage |
| Compute / budget | Availability, cost (16 GB host) |
| Tenant boundary | Isolation between tenants |
| Honesty of outputs (maturity, `simulated`, `mode=simulation`) | Preventing the platform from implying capabilities it lacks |

## 2. Actors

Anonymous internet client; authenticated low-privilege user; malicious tenant member; compromised/malicious model provider or endpoint; malicious content author (uploaded document, web page, paper abstract, memory entry, webhook receiver); a compromised or misbehaving agent (model-driven); insider with DB or filesystem access; operator/admin (trusted, but fallible); a proposer or approver colluding in the approval chain. The **model itself is never trusted** as an authority for permissions.

## 3. Trust boundaries

```mermaid
flowchart LR
  subgraph Untrusted
    B[Browser / anonymous]
    UC[Uploads, documents, papers, web text, tool/model/agent output, webhook responses]
  end
  subgraph Aurora[Aurora trust zone]
    W[Next.js web + admin proxies] --> A[FastAPI: authn, RBAC, tenant filter]
    A --> G[Security gate: STOP, policy, approval, budget]
    G --> GW[Model gateway]
    G --> TG[Tool gateway]
    G --> AG[Agent runtime + LangGraph]
    G --> SB[Sandbox]
    A --> DB[(DB, tenant-scoped)]
    A --> AU[(Audit chain)]
    A --> OS[(Object store, backups)]
  end
  subgraph External[Semi-trusted external]
    P[Providers]
    RS[Research APIs]
    WH[Webhook receivers]
  end
  B -->|cookies + CSRF| W
  UC -->|scan_text, delimit as data| G
  GW -->|SSRF-checked| P
  TG -->|egress allowlist| RS
  A -->|SSRF-guarded, HMAC| WH
  SB -.->|same OS user: NOT a boundary| HOST[Host]
```

Boundaries: (1) browser to API, (2) tenant to tenant, (3) untrusted content to prompt/memory/tools/agents, (4) gateway to provider, (5) app to database/disk/object store, (6) operator config to runtime, (7) agent to tools/sandbox, (8) generated code to host.

## 4. Threats and mitigations

| ID | STRIDE | Threat | Mitigation | Status | Residual risk |
|---|---|---|---|---|---|
| T1 | S | Credential stuffing, brute force | Argon2id, constant-time unknown-user path, 5 failures/15 min per account+IP -> 429; lockout review and clear (audited) | verified-live | Throttle is in-process; no global rate limit |
| T2 | S/E | Session theft, CSRF | httpOnly cookies, SameSite=Lax, double-submit CSRF, 15 min JWT, rotating refresh with reuse detection, session listing/revocation, TOTP MFA | verified-live | XSS would still act as the user; HS256 shared secret without key-ID rollover; MFA is optional per user and not enforceable per tenant |
| T3 | E | Privilege escalation | Server-side RBAC per request; cannot grant permissions you lack; last owner protected; approver-only permissions withheld from analyst/operator | verified-live | Permission cache staleness <= 30 s; `admin` holds every catalogued permission (separation for `admin` relies on service checks, T27) |
| T4 | I | Cross-tenant data access | `TenantMixin` auto-filtered sessions + explicit service filters + isolation tests; tenant only from JWT; Postgres RLS SQL generated for every tenant table | app layer verified-live; **RLS interface-only (never executed)** | ORM-level only; a missed filter leaks until RLS is actually run and tested on Postgres |
| T5 | T/E | Direct prompt injection (LLM01) | Heuristic scanner; untrusted delimiters; model output cannot grant permissions; agent scope AND RBAC AND policy | verified-live (heuristic) | Bypassable by paraphrase/novel encodings; the real defence is no ambient authority |
| T6 | T/I | Indirect injection via uploads, documents, papers, web pages, tool output, memory, other agents' messages | Same scan; every such text is wrapped and labelled untrusted; evidence ids `E#` are the only citation handles; handlers parse model output and never execute it | verified-live | As T5; an injected instruction can still bias text an agent returns to a human |
| T7 | T | Memory/knowledge poisoning (LLM04) | Scan on write, quarantine, validation scoring (source/licence/reliability/freshness), poisoning review queue, `unverified`/`expert_attested` trust labels, record versioning | verified-live | Subtle false facts pass; contradiction rules are lexical; embeddings non-neural |
| T8 | T/D | Malicious upload | Size cap, allowlist, magic bytes, sanitised names, attachment+nosniff | verified-live | No malware scanning |
| T9 | I/E | SSRF via provider `base_url` | http/https only; metadata/link-local rejected; localhost/LAN allowed on purpose; redirects not followed | verified-live | DNS rebinding between check and connect not fully mitigated; `models:manage`/`providers:manage` can probe the LAN |
| T10 | I | Secret leakage | Fernet-encrypted keys and webhook secrets, write-only APIs, `SecretStr` settings, redacted logs and tool logs; prod refuses dev secret | verified-live | Key lives with the app; no KMS/HSM; rotation manual and breaks stored secrets until re-entered |
| T11 | R/T | Audit tampering or gaps | Per-tenant append-only chain, listeners, `GET /audit/verify` | verified-live | Tamper-evident only; DB admin can rewrite the chain; no external anchor; the claim "every mutating route audits" is contract-level and was not exhaustively re-proven |
| T12 | D | Cost/compute exhaustion, runaway loops (LLM10) | Budgets, compute leases, breakers, STOP, per-run agent limits (steps/tools/depth/messages/seconds), LangGraph recursion limit, per-job scheduler budgets, sandbox timeouts and rlimits | verified-live | Only login, scan/evaluate and research sources are rate limited; no general API rate limit |
| T13 | T | XSS from model/server output (LLM05) | Snippets escaped; no server HTML rendered; reports exported as markdown/PDF with attachment headers | verified-live | Markdown renderer must stay sanitised |
| T14 | I | Data sent to external providers | `network.external.*` policy; local-first routing; cloud executor off unless configured; `AURORA_CLOUD_ENABLED` is unread by code and is not a control | verified-live | Once a cloud provider is enabled, prompts leave the machine |
| T15 | S/T | Compromised provider endpoint (LLM03) | Provider output untrusted; models discovered, not hardcoded; no execution of model output outside the sandbox | verified-with-stub | A malicious endpoint can return misleading text |
| T16 | E | Excessive agency (LLM06) | Default-deny per-agent tool allowlist + `tool.invoke.<name>` policy + registration in `tool_allowlist`; scopes explicit and non-inheritable; `delegate` held only by supervisor; per-tool risk and approvals; STOP before each step | verified-live | The model can still choose among allowed tools; allowed tools are as dangerous as their implementations (e.g. `file_read` jail) |
| T17 | E | Approval bypass / replay | Approvals single-use, 24 h expiry, fingerprint-bound to exact action+params (the evolution approval also binds the proposal hash), decider != requester | verified-live | Depends on each caller using `consume_approval`; reviewed for evolution, training, innovation, robotics, collab, backups |
| T18 | D | Kill switch unavailable | Tenant-wide persisted STOP, cache <= 1 s | verified-live | Cannot interrupt an in-flight upstream call faster than timeout; per-process cache requires one API process |
| T19 | I | Verbose errors, log leakage | Error envelope without internals; no bodies logged (hash/size) | verified-live | Third-party library logs need review |
| T20 | I | Hallucination or over-reliance presented as fact (LLM09) | Fallback labelled `simulated`; reports built only from stored records with citation integrity (`integrity_failed` not exportable); hypotheses `aurora_generated` vs `published`; `verified` needs non-paper evidence; no AGI/consciousness claims | verified-live | Real LLM output can still be wrong; the platform has never run with a real LLM, so its real-world hallucination rate is unknown |
| T21 | T | Deployment misconfiguration | Prod refuses dev secret and insecure cookies; explicit `ALLOW_REGISTRATION`, `CORS_ORIGINS`; `AURORA_WEBHOOK_ALLOW_PRIVATE_HOSTS` documented as tests-only | verified-live | Dev defaults are weak by design; compose, proxy and TLS never run |
| T22 | T | Training-data/weights tampering, learning-loop poisoning | Learning != training; dataset validation, provenance, dedup, leakage-checked split; registry `active` needs bound approval; trainer cannot touch gateway models; checkpoints sha256-verified | verified-live (demo scale) | Only a toy numpy trainer exists; real fine-tuning is unavailable and unassessed |
| T23 | E | Delegation abuse / privilege laundering between agents | Scopes never inherited via delegation; cycle detection with rejected edges recorded; depth/message limits; child gets only its own scopes; user RBAC always also required | verified-live | Conflict resolution and review depend on humans |
| T24 | E/T | Untrusted or generated code runs on the host (programmer, innovation, eval coding items, evo code candidates) | Only through `sandbox`; static analysis; policy `sandbox.run.<purpose>` (non-eval needs approval); `strict` refused unless guaranteed; scrubbed env, rlimits, timeout kill; STOP checked | subprocess backend live but **not a security boundary**; container backend **unavailable** | Code can read/write anything the API's OS user can; network denial depends on a live probe; forged test reports; no fork-bomb protection. Do not run untrusted code on a host holding secrets |
| T25 | T/I | Poisoned or fabricated research content (malicious abstracts, fake citations) | Sources untrusted, scanned, licence/attribution captured, `SourceStatus` instead of invented data, citation integrity check in reports, agents check cited ids against retrieved evidence | verified-with-stub | Live APIs never exercised; a real source can still contain misleading content |
| T26 | I/E | Exfiltration or SSRF through `web_fetch`, research egress, webhooks, HF Hub | Egress allowlists (research: 4 hosts; `web_fetch`: empty), resolve-and-block private ranges, no redirects, HMAC-signed webhooks, `hf.download` locked deny | verified-with-stub | No host-level egress firewall; DNS rebinding; webhook receivers are untrusted third parties |
| T27 | E | Self-improvement abuse: approval collusion, benchmark gaming, forbidden-target edits | Only prompt/config/routing deployable; `FORBIDDEN_TARGET_PREFIXES`; locked deny `evolution.modify_security`; proposer cannot approve or decide the bound approval; proposal hash bound; regression gate; baseline eval required; rollback | verified-live | `admin`/`owner` can act on both sides across different accounts (two colluding humans); eval suites are small and rule-checkable so a candidate can overfit them; no real-LLM benchmark evidence |
| T28 | T | Training/eval leakage inflating results | Exact + shingle-Jaccard leakage detection, group-aware splits, job refuses leaking splits | verified-live | Paraphrase leakage not detected |
| T29 | E/I | Robot actuation hazard | Every command HIGH risk, locked `robotics.actuate` require-approval, limits enforced before approval, command log, simulated arm only; real adapters `unavailable` (503) | verified-live (simulation) | No hardware interlock, safety certification or real-robot test exists; out of scope until hardware is attached under external safety review |
| T30 | I | Backup/object-store exposure | Fernet-encrypted backups, sha256 verification, tenant-prefixed keys, traversal-safe local backend, S3 secrets `SecretStr` | local verified-live; S3 stub only | The Fernet key protects everything: store it separately; in-place restore overwrites data (needs approval + STOP) |
| T31 | S | MFA and password-reset abuse | Single-use hashed recovery codes and reset tokens, expiry, no enumeration (always 202), reset tokens delivered in-app only | verified-live | No email channel exists, so the reset flow is of limited use to a locked-out user; leaked recovery codes bypass MFA |
| T32 | T/I | Webhook abuse (SSRF, replay) | Resolve-and-block private ranges, HMAC-SHA256 signature header, secret Fernet-encrypted and write-only, event id in payload | verified-with-stub | Receiver must verify signature and dedupe event ids; no retry/replay protection beyond that |
| T33 | I | Information leaked through notifications and reports | Event payloads carry ids as strings and no secrets (contract rule); envelopes carry action names, risk and short error text (<= 300 chars); recipients chosen by permission (e.g. `security:approve`, `tasks:manage`) or explicit user; per-user preferences | verified-live | Titles and error text may reveal sensitive names or paths to inbox readers and webhook receivers |
| T34 | S/E | Admin console (`apps/admin`, port 3001) as an extra privileged surface | Same API, same RBAC and CSRF; no privileges of its own; bound to 127.0.0.1 in compose | not browser-verified by this document | Must be reachable only by operators (network/proxy); not run in production |
| T35 | R | Simulation, quantum or cognitive outputs mistaken for real measurements | `mode="simulation"`, assumptions required, badges, `NO_CONSCIOUSNESS_STATEMENT`, `hardware_claims=false`, calibration needs minimum samples | verified on synthetic fixtures (no real-model data) | UI wording is the last line of defence; users may still over-trust a model |
| T36 | E | Scheduler abuse (cron-style job escalation) | Jobs run as their owner: dispatch re-derives the owner's current context, records a refusal for an inactive owner, STOP, exhausted budget or missing `tasks:create`; submitted through the task engine; `next_run_at` persisted and claimed by compare-and-set so two schedulers never double-fire | verified-live | A job owner's reduced role takes effect at the next dispatch, not retroactively; claim logic is DB-level, not distributed-lock-grade |
| T37 | T | Supply chain (new dependencies: LangGraph, Qiskit/Aer, SciPy, ReportLab, PyOTP, boto3, OpenTelemetry) (LLM03) | Pinned `requirements-lock.txt`; optional packages degrade to `unavailable` | partial | No `pip-audit`/SBOM/CI scanning; CI never executed |
| T38 | D | Availability: single process, SQLite single writer | Documented single-process assumption; recovery marks orphans `interrupted`; backups | verified-live | No HA; a slow writer can stall others up to 30 s; Redis shared state unavailable |

## 5. OWASP LLM Top 10 mapping

| OWASP LLM risk | Aurora coverage |
|---|---|
| Prompt injection | T5, T6 (heuristic + architectural) |
| Sensitive information disclosure | T10, T14, T19, T33 |
| Supply chain | T15, T37 |
| Data/model poisoning | T7, T22, T25, T28 |
| Improper output handling | T13, T24 |
| Excessive agency | T16, T23, T27, T29 |
| System prompt leakage | scanner rule for prompt exfil; no secrets in prompts by rule |
| Vector/embedding weaknesses | tenant filter T4; embeddings non-neural by default; vectors stored with model/version |
| Misinformation | T20, T35 |
| Unbounded consumption | T12, T36 |

## 6. Approval gate flow

```mermaid
sequenceDiagram
  participant C as Route / task / agent / tool
  participant S as security.require_allowed
  participant H as Human approver
  C->>S: action, resource, context
  S->>S: assert_not_stopped, policy match (default deny)
  alt allowed
    S-->>C: proceed (audited)
  else require_approval
    S-->>C: 409 approval_required
    H->>S: decide (not the requester; fingerprint binds action+params)
    C->>S: retry with approval id (single use, unexpired)
  else denied
    S-->>C: 403 policy_denied (audited)
  end
```

## 7. NIST AI RMF alignment (summary)

| Function | Practice | Status |
|---|---|---|
| Govern | Honesty rule, maturity labels, role accountability, separation of duties, audit chain, runbooks | implemented |
| Map | This document, asset/actor inventory, `KNOWN_LIMITATIONS.md` | implemented |
| Measure | Metrics from real state; eval/agent analytics mechanisms; no real-LLM benchmark; no red-team suite | partial |
| Manage | STOP, budgets, approvals, quarantine, rollback, backups, `INCIDENT_RESPONSE.md` | implemented |

Generative AI Profile themes map to T20/T35 (confabulation), T5-T6/T10/T26 (information security), T14/T30 (privacy), T16/T17/T18/T27 (human-AI configuration), T15/T37 (value chain). Formal conformance assessment has not been done.

## 8. Known gaps (prioritised)

1. Run RLS and the migrations on a real PostgreSQL (T4). 2. A real isolation boundary for the sandbox: container backend on a disposable host, reviewed (T24). 3. General API rate limiting and per-user quotas; shared state (Redis) for multi-process STOP/limits (T1, T12, T18, T38). 4. Connect-time SSRF re-validation (T9, T26). 5. External anchoring of the audit head; DB-level immutability (T11). 6. MFA enforcement, SSO, JWT key-ID rollover, KMS (T2, T10). 7. Upload malware scanning (T8). 8. Real-LLM evaluation, red-teaming, bias and harm evaluation (T20). 9. Dependency and container scanning in CI (T37). 10. Hardware safety review before any real robot adapter (T29). 11. An independent security review.

## 9. Maintenance

Review on every new module, provider type, tool kind, task kind, egress path or approval type. A feature that adds execution, network egress, or write access to memory requires a new row here before it ships.
