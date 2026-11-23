# AURORA AI Model Strategy

Reconciled with the code on 2026-11-19. Labels: **implemented-verified-live**, **implemented-verified-with-stub**, **interface-only**, **unavailable** (`docs/INTELLIGENCE_MODULES.md` section 1). Where this document and `backend/aurora/contracts/` disagree, the code wins. External URLs were not re-fetched in this pass; verify before citing.

**Reality check.** No real LLM has ever answered in any Aurora test or smoke run. The adapters for OpenAI-compatible servers and Anthropic are tested only against `httpx.MockTransport` and a local stub HTTP server; the only model that has answered live is the deterministic `local-fallback-v1`, which is not an LLM, and the scripted `stub_llm` fixture in tests. Hardware here is Apple M5, 16 GB, Metal only, no CUDA. Everything below about quality, cost or throughput of real models is a plan, not a measurement.

## 1. Principles

1. Provider-agnostic: any OpenAI-compatible endpoint or the Anthropic Messages API plugs in; no model IDs are hardcoded (discovery or manual entry).
2. Local-first routing; data leaves the machine only through an explicitly configured external provider and the `network.external.*` policy.
3. The model is never the authority on permissions, and its output is never executed outside the sandbox.
4. Every call goes through `gateway_routing.invoke` (STOP, budget, circuit breaker, usage record) including agents, eval, tasks and consumers added in Phases 2-9.
5. Stand-in output (`simulated=true`) is labelled everywhere and excluded from capability evidence (eval scores, agent analytics, cognitive calibration).
6. Learning is not training; the only weight-producing code is the numpy demonstration trainer.

## 2. Architecture

```mermaid
flowchart LR
  UI[Chat / Models UI] -->|SSE| CS[chat_stream]
  CS --> G[gateway_routing.invoke: complete / stream]
  T[tasks: llm.complete] --> G
  AG[agent_roster: env.complete] --> G
  EV[eval_bench runner] --> G
  KG[knowledge_graph model extraction] --> G
  G -->|STOP, budget, circuit breaker| R{Routing policy}
  R --> A1[openai_compatible: vLLM / Ollama / LM Studio / OpenAI - stub-tested only]
  R --> A2[anthropic - mock-transport-tested only]
  R --> A3[local_fallback - simulated, verified live]
  G --> U[(gateway_usage: simulated, tokens_estimated)]
  M[memory + documents retrieval] -->|delimited untrusted context| CS
  AC[evo_release active_config] -.->|approved prompt/routing config| AG
```

`gateway_providers` holds adapters and encrypted keys; `gateway_routing` holds registry, policy, breaker and usage. Provider keys are Fernet-encrypted, never returned (`has_api_key` only), never logged; `base_url` is SSRF-checked (private LAN allowed for local servers; redirects not followed).

## 3. Provider adapters

| Adapter | Covers | Status |
|---|---|---|
| `openai_compatible` | chat/completions + SSE + `/models`; vLLM, Ollama `/v1`, LM Studio, OpenAI | implemented-verified-with-stub |
| `anthropic` | Messages API + streaming | implemented-verified-with-stub |
| `local_fallback` | offline, deterministic, labelled simulation | implemented-verified-live |
| `hf_integration` endpoint adapter | Hugging Face inference endpoints through the gateway provider interface | implemented-verified-with-stub (MockTransport); live unverified |
| Native vLLM/TGI/llama.cpp tuning, LoRA adapter serving | | not implemented |

All adapters implement one `ProviderAdapter` interface. Capabilities (chat, streaming, embeddings, tools) are recorded per model and filterable. Vision, speech and rerank model categories are not modelled in the gateway (a lexical reranker and an optional cross-encoder live in `embeddings`).

## 4. Routing and resilience (implemented-verified-live for the fallback path)

- Policies `local_first` (default), `cost`, `latency`, `quality`; `POST /routing/resolve` explains the decision.
- Circuit breaker per provider: 3 consecutive failures -> open 30 s -> single half-open probe; the chain ends at `local_fallback`, always flagged simulated. Breaker state is per process.
- Every call: STOP check, budget check, usage record (tokens, cost, latency, ok/error, simulated, task/conversation ids).
- `quality` routing uses operator-assigned model metadata only; there is no measured quality to route on (no real-LLM evaluation exists).
- Agents can pin a `model_id` in their config; otherwise routing decides. Approved `routing` config candidates released through `evo_release` change routing only after a bound human approval and can be rolled back.

## 5. Serving options (technology selection)

| Option | Role | Available here? | Limits / cost | Notes |
|---|---|---|---|---|
| Ollama | Dev and small self-host (CPU/Metal, GGUF) | **no** (not installed) | low throughput under concurrency | https://github.com/ollama/ollama ; OpenAI compat: https://github.com/ollama/ollama/blob/main/docs/openai.md |
| vLLM | High-throughput GPU serving | **no** (needs NVIDIA/AMD GPU; compose profile exists, never run) | GPU cost, ops complexity | https://docs.vllm.ai/ |
| llama.cpp server | CPU-friendly quantised inference | no | slower | https://github.com/ggml-org/llama.cpp |
| LM Studio | Desktop dev | no | not a server platform | https://lmstudio.ai/docs |
| OpenAI / Anthropic APIs | optional capacity burst | no key configured | per-token cost, data leaves boundary | https://platform.openai.com/docs ; https://docs.anthropic.com/ |
| Cloud GPU executor | remote jobs | **unavailable** unless `AURORA_CLOUD_GPU_ENDPOINT`, `_API_KEY`, `_PRICE_PER_HOUR_USD` are set; Aurora's own generic job API, never run against a real provider | metered spend | not used by task kinds (tasks run in process) |

Practical local models on this machine are small quantised open-weight ones; throughput and quality claims must come from measurement after a provider is connected. Data-sensitive tenants should keep `local_first` and not enable external providers.

## 6. Embeddings and retrieval

- **Default (implemented-verified-live): `local_hash`**, deterministic hashed char-n-gram vectors, labelled non-neural (`neural=false` in `embeddings_vector`; the API and UI label it). Memory retrieval = BM25-style keyword + cosine, min-max fused. Lexical-ish; weak on paraphrase.
- **Gateway embedding provider** (`gateway:<provider>`, implemented-verified-with-stub): used only when a provider with the embeddings capability is really configured.
- **`sentence-transformers` and cross-encoder reranker**: registered but the package is **not installed**, so they report **unavailable**.
- **Lexical reranker** (implemented-verified-live, labelled).
- Every vector is stored with (provider, model, dim, version); changing models requires the `embeddings.reembed` task; mixed-model vectors must not be compared (`GET /embeddings/stats` shows stale counts).
- **pgvector**: `GET /embeddings/pgvector-spec` describes the column and HNSW index; nothing is applied, no Postgres exists here (interface-only).
- Document and memory search results carry citations/provenance; text is untrusted data.

## 7. Evaluation and observability

- Usage and latency come from `gateway_usage` (real calls through the gateway); simulated rows are flagged. No fabricated metrics.
- `eval_bench` provides 9 bundled suites (176 items) with deterministic checkers, a runner (model or agent), baselines and a regression gate. Because only the fallback and stubs exist, the stored runs measure the fallback, flagged `simulated`; **no accuracy or quality figure for any real model exists or is displayed**.
- `agent_analytics` and `cognitive` calibration exclude simulated output.
- OpenTelemetry spans (`model.call`, `agent.run`, `task.run`, `http.request`) are opt-in (`AURORA_OTEL_ENABLED`); no collector was ever run. GPU metrics need `nvidia-smi` (unavailable here).
- Hallucination/grounding checks are limited to citation integrity (a report may only cite stored sources; agents check cited ids against retrieved evidence). They do not guarantee correctness.

## 8. Training, fine-tuning, learning

- `training` (implemented-verified-live, demonstration scale): dataset validation/provenance/dedup/leakage-checked split, jobs, checkpoints (object store, sha256), registry stages, rollback. One real trainer: numpy softmax text classifier on the bundled `demo_intents.jsonl`. `gpu_transformer_finetune` is **unavailable**. The registry cannot reference or modify gateway models; `active` needs a bound human approval.
- LoRA/QLoRA fine-tuning of self-hosted weights (https://arxiv.org/abs/2106.09685, https://arxiv.org/abs/2305.14314) remains a plan: it needs a GPU and a real evaluation gate that does not exist yet.
- Feedback (`collab_feedback`, `chat_stream_feedback`) is stored and can feed calibration; it never auto-modifies prompts, routing or weights. Only approved `prompt`/`config`/`routing` candidates, through `evo_pipeline` and `evo_release`, change behaviour.
- Licences: respect each model's licence (open-weight is not necessarily open-source). `hf_integration` surfaces licence warnings and produces a download plan only; `hf.download` is a locked deny policy; no weights are ever fetched by Aurora.

## 9. Security and governance

- Prompt injection: user text scanned (block or label); retrieved/uploaded/tool/agent content delimited as untrusted; model output is parsed and validated, never executed outside the sandbox. Reference: https://owasp.org/www-project-top-10-for-large-language-model-applications/
- Secrets: encrypted at rest, write-only in UI, audited provider changes (`provider.*`, `model.*`).
- Cost controls: budgets enforced pre-call; STOP halts generation and task start; per-run agent limits; per-job scheduler budgets.
- Governance: NIST AI RMF 1.0 and the Generative AI Profile NIST AI 600-1 (https://www.nist.gov/itl/ai-risk-management-framework , https://doi.org/10.6028/NIST.AI.600-1) guide the structure; design intent, not a compliance claim.

## 10. Bringing a real model online: verification checklist

1. Run a local OpenAI-compatible server (e.g. Ollama) and add it under Models; run discovery and `POST /models/{id}/test`.
2. Confirm a streamed chat reply shows `simulated=false` and the real provider label; check token usage fields (otherwise counts are estimated and flagged in `gateway_usage`).
3. Set model prices if cost tracking matters (unpriced models count $0 and understate cost).
4. Run `eval_bench` suites against the model, create a baseline, and record the scores with their run ids. Until then, no score claim is allowed.
5. Seed the roster and run a supervisor workflow; check that analytics now include the non-simulated runs.
6. Only then consider embeddings through the gateway (and re-embed), and any fine-tuning plan.

## 11. Known limits

- No real LLM, GPU, neural-embedding path, vLLM, Ollama, Postgres, pgvector or Docker verified here.
- `local_first` with only the fallback configured yields simulated output; the UI shows the simulated badge.
- Token/cost accounting for providers omitting usage fields is estimated (flag lives in `gateway_usage` only; aggregates mix real and estimated counts). Unpriced models cost $0 in reports.
- Circuit-breaker and STOP caches are per process.
- Tenant `settings` (default model, temperature) are stored but not applied by chat or agents; routing uses `/routing/policy`.
