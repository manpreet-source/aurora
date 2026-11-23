# Aurora Multi-Agent Architecture

Reconciled with the code on 2026-11-19 (modules `tools`, `collab`, `agent_registry`, `agent_messages`, `agent_roster`, `agent_graph`, `agent_analytics`; 53 routes; 17 tables). Where this document and `backend/aurora/contracts/` disagree, the code wins. Status labels: **implemented-verified-live**, **implemented-verified-with-stub**, **interface-only**, **unavailable** (`docs/INTELLIGENCE_MODULES.md` section 1).

**Read this first.** The multi-agent system is real orchestration code with real limits, permissions and audit. What it has never done is run with a real LLM: no provider is configured on this machine, so every agent run so far used the labelled deterministic `local_fallback` or the scripted `stub_llm` test fixture (`simulated=true`). Agent outputs from those runs are excluded from analytics accuracy. No claim is made about the quality, reliability or autonomy of the agents. They are not AGI.

## 1. Principles

1. The model is never the authority on permissions. An agent's effective permission = its explicit scopes AND the invoking user's RBAC AND the policy engine, all checked in code.
2. Scopes are explicit, validated against `AGENT_SCOPES`, and **never inherited**: through delegation a child gets only its own scopes; templates copy nothing implicitly.
3. Default deny for tools: an agent can call a tool only if the tool is on its allowlist, registered in `security.service.tool_allowlist`, and `tool.invoke.<name>` policy allows it. Unknown tools are denied.
4. Everything an agent reads that it did not write is untrusted data: tool output, documents, papers, web text, memory retrieval, other agents' messages. It is scanned, wrapped in `<<<UNTRUSTED ...>>>` blocks, and never becomes instructions or trusted memory.
5. Bounded: step, tool-call, depth, message and wall-clock limits per run; STOP is checked before every agent step.
6. Failure isolation: a failing agent produces an `error` message; it never crashes the run.
7. Humans decide: conflicts and risky proposals go to the collaboration review queue; resolvers must differ from requesters.

## 2. Layered architecture

```mermaid
flowchart TD
  UI[Agents page] -->|/agents, /agent-runs, /agent-workflows, /agent-roster, /tools, /collab| API[routers]
  API --> REG[agent_registry: definitions, immutable versions, identities, scopes]
  API --> GRAPH[agent_graph: bounded LangGraph supervisor]
  GRAPH -->|task kind agent.workflow| ENG[tasks engine: STOP, policy, budget, lease, durability]
  GRAPH --> RT[agent_roster: AgentRuntime service]
  RT --> ENV[Env: scope AND user RBAC AND limits]
  ENV --> GW[gateway_routing.invoke: STOP, budget, breaker, usage]
  ENV --> TG[tools: ToolGateway]
  ENV --> MEM[memory / documents / research_sources]
  ENV --> SB[sandbox: sandbox.run.purpose]
  ENV --> SIM[sim_core]
  ENV --> REV[collab review queue]
  RT --> BUS[agent_messages: bus, delegation graph, limits]
  BUS --> AN[agent_analytics: metrics from real runs]
  TG --> SEC[security: policy, approvals, scan]
```

One system owns the lifecycle: the task engine. LangGraph owns only bounded reasoning state (plan, delegate, collect, evaluate, synthesize) with DB checkpoints. A future Temporal engine would still run LangGraph inside one activity, never as a second lifecycle controller (Temporal is **unavailable**; see `docs/SYSTEM_ARCHITECTURE.md` section 8).

## 3. Agent model (agent_registry: implemented-verified-live, 17 test functions)

- Definition: `key` (`^[a-z][a-z0-9_]{1,47}$`), name, role, description, `scopes`, `tool_allowlist`, `config` (system prompt, optional model id, temperature, `max_tokens`, `max_steps` 1-50, `max_tool_calls` 0-100, timeout), `collaboration` (`may_delegate_to`, `may_receive_from`, `max_delegation_depth` 0-8, `requires_review_on_conflict`), `risk_ceiling`.
- Every edit creates a **new immutable version**; old versions stay readable. Identities are unique and never reused (retire is soft).
- Statuses: `draft | enabled | disabled | retired`. Enabling is rejected if a static delegation cycle would result (`GET /agents/collaboration-rules` shows assembled rules and any cycles).
- Scopes catalogue (`AGENT_SCOPES`): `model.complete`, `memory.read`, `memory.write_unverified`, `research.search`, `document.search`, `tools.execute`, `sandbox.run`, `simulation.run`, `delegate`, `review.request`, `policy.read`. Each maps to a user permission that must also hold (`SCOPE_USER_PERMISSION` in `agent_roster/env.py`: e.g. `sandbox.run` needs `sandbox:run`, `research.search` needs `research:source`).

## 4. The 12 roster agents (agent_roster: implemented-verified-with-stub, 69 test functions)

Seeded idempotently per tenant (`POST /agent-roster/seed`). Each has a real handler in `agent_roster/handlers.py`; handlers parse and validate model text, wrap evidence as untrusted, and report unavailable inputs rather than invent results.

| Agent | Scopes (minimal) | Tools | What the handler actually does |
|---|---|---|---|
| researcher | model.complete, research.search, document.search, memory.read, tools.execute | web_fetch, document_search, memory_search | Gathers evidence from research sources/documents/memory (each source's status reported), asks the model for a cited summary, then checks citations against the evidence ids it supplied; never invents citations |
| scientific | model.complete, research.search, memory.read, simulation.run, review.request | calculator, memory_search | Proposes hypotheses labelled AURORA-generated; never marks anything verified |
| programmer | model.complete, sandbox.run, memory.read, tools.execute | file_read, calculator | Generates code and runs it only through the sandbox (policy `sandbox.run.<purpose>`) |
| data_analyst | model.complete, memory.read, tools.execute | calculator, memory_search, file_read | Real numpy statistics over data passed in; reports n and uncertainty |
| reasoning | model.complete, memory.read, tools.execute | calculator, memory_search | Structured reasoning with tool checks; exposes a trace SUMMARY, never raw chain of thought |
| planning | model.complete, memory.read, policy.read | memory_search | Produces a bounded plan validated by `validate_plan` (steps, owner agent, dependencies) |
| memory | memory.read, memory.write_unverified, document.search, model.complete | memory_search, document_search | Retrieval and unverified note-taking; verification stays human/source-driven |
| evaluation | model.complete, memory.read, review.request, tools.execute | calculator | Scores outputs against explicit rubrics; flags conflicts to review |
| security | policy.read, memory.read, review.request, model.complete | memory_search | Reads policy decisions and scanner results; advisory only, cannot grant permissions |
| innovation | model.complete, memory.read, research.search, sandbox.run, review.request | memory_search, document_search | Generates and ranks ideas; prototypes only via sandbox; human review required |
| simulation | model.complete, simulation.run, memory.read | calculator | Builds scenarios for `sim_core` and reports results with assumptions |
| supervisor | model.complete, delegate, memory.read, review.request, policy.read | none | Runs the bounded supervisor workflow; the only agent holding `delegate` (a test asserts no other roster agent does); may delegate to the other eleven |

`InvokeOut.simulated` is true whenever the provider was the fallback or the test stub. `confidence` is `None` when not derivable. Only this roster ships: `POST /agent-roster/{key}/invoke` serves the 12 roster keys; agents created in the registry with other keys have no handler.

## 5. Messaging, delegation and limits (agent_messages: implemented-verified-live, 19 test functions)

- Validated envelope (sender, recipient, content <= 16 000 chars, parent); DB message bus (`agent_messages_message`); delegation edges (`agent_messages_edge`) recorded **including rejected cycle edges**; `GET /agent-runs/{id}/graph` returns them.
- `RunLimits` defaults: 20 steps, 30 tool calls, delegation depth 3, 200 messages, 300 s (hard maxima 200 / 500 / 8 / 2000 / 3600). Exceeding a limit ends the step as `limit_exceeded` (contract audit action `agent.run.limit`).
- Conflicting outputs create a review item (`agent_messages_conflict` -> `collab_review_item`); a human resolves it (`POST /agent-conflicts/{id}/resolve`, permission `collab:review`).
- Cancellation is cooperative and checked between nodes.

## 6. Tool gateway (tools: implemented-verified-live except `web_fetch`: with-stub; 36 test functions)

Built-ins: `calculator`, `web_fetch`, `memory_search`, `file_read`, `document_search`.

| Control | Behaviour |
|---|---|
| Allowlist | default-deny per agent (`tool_allowlist` rows); unknown tools rejected on write |
| Policy | `tool.invoke.<name>` through `security.require_allowed`; registered tools must appear in `security.service.tool_allowlist` |
| `web_fetch` | egress allowlist `AURORA_TOOL_EGRESS_ALLOWLIST` defaults to **empty = every host denied**; SSRF-safe; no redirects |
| `file_read` | jailed to `AURORA_TOOL_FILE_ROOT` (default `<data_dir>/workspace`); environment files are refused |
| Output | scanned and marked untrusted before reuse |
| Log | `tool_execution` stores redacted args; `tools:execute` permission; audit `tool.execute` |
| Tool metadata | `PATCH /tools/{name}` can enable/disable and set timeout but cannot lower risk or remove approval |

## 7. Supervisor workflow (agent_graph: control flow verified-live, content with-stub; 20 test functions)

```mermaid
stateDiagram-v2
  [*] --> plan
  plan --> approve: plan validated
  approve --> delegate: approved (human-approval interrupt raises ApprovalRequired until then)
  delegate --> collect
  collect --> evaluate
  evaluate --> delegate: failed steps only, bounded retries, step budget left
  evaluate --> synthesize: at least one worker step succeeded
  evaluate --> [*]: failed (no step succeeded) or limit reached
  synthesize --> [*]
```

Routing between nodes is rule-based (the evaluator model's text is advisory only and never decides the next node). Hard step cap, STOP/cancel checks between nodes, a DB checkpoint after every node (`agent_graph_checkpoint`), approval interrupt (`agent_graph_workflow.pending_approval_id`), LangGraph recursion limit (40), at most 8 plan steps and 1 retry round. Started with `POST /agent-workflows` (task kind `agent.workflow`, policy `task.run.agent.*`, budget and lease checked by the engine). Uses real LangGraph (1.2.23).

## 8. Collaboration modes (collab: implemented-verified-live, 21 test functions)

| Mode | Behaviour |
|---|---|
| `suggest` | AI suggests, human decides; AI never executes |
| `research_review` | AI researches, human reviews findings before they are trusted |
| `collaborate` | iterate on one artifact; every AI change is a proposal |
| `execute_low_risk` | AI may execute pre-approved LOW-risk actions only; enforced only when the policy decision is `allow`, otherwise downgraded to a proposal |
| `propose_high_impact` | AI proposes; execution needs an explicit bound approval each time |

Modes cannot loosen security policy. Proposals link to a bound approval (requester != approver); `POST /collab/proposals/{id}/execute` consumes it once. Expert input becomes memory as `expert_attested`, never `source_verified`. Feedback with a correctness flag feeds calibration. The brain-computer-interface item is only a registry entry in `cognitive` marked `experimental` with `hardware_claims=false`.

## 9. Analytics and evaluation (agent_analytics: implemented-verified-live, 6 test functions)

Per-agent metrics are computed from stored runs, messages and feedback only; with no data the response is empty/`null`; runs flagged `simulated` are excluded from accuracy. `eval_bench` can score agent output on bundled suites, but because only fallback/stub output exists, **no capability score for any agent exists**. Spans `agent.run`, `task.run`, `model.call` are emitted only if OpenTelemetry is enabled.

## 10. Governance and security

Permissions: `agents:read|run|manage`, `tools:read|execute|manage`, `collab:read|write|review`. Analysts hold `agents:run` and `tools:execute`; operators additionally manage agents/tools and review. Policies: `agents.*`, `tools.*`, `collab.*` (medium, allow), `task.run.agent.*`; sandbox runs go through `sandbox.run.*` (`sandbox.run.eval` allowed, others require approval). Audit actions: `agent.create|update|enable|disable|retire`, `agent.run.start|cancel|limit`, `agent.conflict.resolve`, `tool.allowlist.set`, `tool.update`, `tool.execute`, `collab.*`. See `docs/SECURITY_AND_SAFETY.md` and `docs/THREAT_MODEL.md` (T16 excessive agency, T23 agent delegation).

## 11. Technology notes

LangGraph (https://langchain-ai.github.io/langgraph/): explicit graph and state, bounded loops, checkpoints, human interrupts; API churn and non-determinism of agents are the cost. Alternatives not used: AutoGen, CrewAI, hand-rolled loops. Temporal for durability is unavailable. Verify upstream docs before relying on specifics (not re-fetched in this pass).

## 12. Limitations

1. No real-LLM run ever; no quality claim. 2. Only the 12 roster handlers exist. 3. Delegation and limits are enforced in process; a restart interrupts a running workflow (resume from checkpoint). 4. `web_fetch` is off until an operator sets an allowlist. 5. The `programmer` and `innovation` agents execute code only through the subprocess sandbox, which is not a security boundary (`docs/SECURITY_AND_SAFETY.md` section 11). 6. Single API process (in-process STOP cache and counters). 7. Task kinds `learning.*`/`evo.*` are not registered, so those agents' downstream workflows report unavailable.
