# Aurora Database ERD

Reconciled with the SQLAlchemy models on 2026-11-19: **117 tables** (115 tenant-scoped; `core_auth_tenant` and `core_auth_login_attempt` are the two global tables), created by Alembic revisions `0001` (initial) and `0002` (Phase 2-9); a test fails when the models drift from the migration head. The diagrams below were **generated from the live SQLAlchemy metadata** (entities show primary key, `tenant_id`, status/kind/flag columns and reference columns, abridged to eight attributes); the models in `backend/aurora/<module>/models.py` are authoritative for exact types. Only six real foreign keys exist; every other relationship is a **soft reference** (a UUID column with no FK), labelled `(soft)`. Everything here was exercised on SQLite only; PostgreSQL was never run.

## 1. Conventions (implemented, verified on SQLite)

- Every table has `id` (UUID pk via `IdMixin`) and `created_at/updated_at` (tz-aware UTC via `TimestampMixin`). A few log tables carry their own timestamp semantics (`audit_event`, `gateway_usage`).
- Tenant-owned tables add `tenant_id` (`TenantMixin`) **without** an FK; `core_auth_tenant` is the registry. The session (`get_tenant_db`) auto-filters SELECT and stamps/validates INSERT; services add explicit filters.
- Names: `<module>_<noun>` (a few short prefixes: `agent_*`, `kg_*`, `evo_rel_*`, `tool_*`, `gateway_*`, `hf_*`). Cross-module references are **soft**: modules stay independently replaceable and migration order stays simple, but integrity and cascade deletes are enforced in services and tests only. Real FKs: `core_auth_session.user_id`, `core_auth_refresh_token.session_id`, `core_auth_user_mfa.user_id`, `core_auth_password_reset.user_id`, `conversations_message.conversation_id`, `documents_chunk.document_id`.
- JSON columns are portable `JSON` (SQLite and Postgres; `JSONB` is a possible production optimisation). No SQLite-only types (enforced by `tests/test_module_layering.py`).
- Secrets: provider keys only as Fernet token (`api_key_encrypted`); passwords as Argon2id hashes; refresh tokens, recovery codes and reset tokens as hashes; webhook signing secrets are Fernet-encrypted; S3/HF secrets are `SecretStr` settings, never stored in tables. Backup files are Fernet-encrypted.
- Honesty columns: `simulated` on gateway usage, messages, agent runs/invocations and workflows; `neural` on `embeddings_vector`; `mode`/`availability` fields on simulation, quantum and robotics records.

## 2. ERDs

Legend: `||--o{` one-to-many. "FK" = real foreign key; "(soft)" = UUID reference without FK. Entities from other groups appear as stubs when referenced.

### Identity, tenancy, access

```mermaid
erDiagram
  core_auth_session ||--o{ core_auth_refresh_token : "FK session_id"
  core_auth_tenant ||--o{ core_auth_user : "tenant_id (soft)"
  core_auth_user ||--o{ conversations_conversation : "user_id (soft)"
  core_auth_user ||--o{ core_auth_password_reset : "FK user_id"
  core_auth_user ||--o{ core_auth_session : "FK user_id"
  core_auth_user ||--o{ core_auth_user_mfa : "FK user_id"
  core_auth_user ||--o{ tasks_task : "created_by (soft)"
  conversations_conversation {
    uuid id PK
    uuid tenant_id
    uuid user_id
    uuid model_id
  }
  core_auth_login_attempt {
    uuid id PK
  }
  core_auth_password_reset {
    uuid id PK
    uuid tenant_id
    uuid user_id FK
  }
  core_auth_refresh_token {
    uuid id PK
    uuid tenant_id
    uuid session_id FK
  }
  core_auth_session {
    uuid id PK
    uuid tenant_id
    uuid user_id FK
  }
  core_auth_tenant {
    uuid id PK
    string name
  }
  core_auth_user {
    uuid id PK
    uuid tenant_id
  }
  core_auth_user_mfa {
    uuid id PK
    uuid tenant_id
    uuid user_id FK
  }
  rbac_role {
    uuid id PK
    uuid tenant_id
    string name
  }
  tasks_task {
    uuid id PK
    uuid tenant_id
    string kind
    string status
  }
```

### Conversations, tasks, gateway, memory, uploads (Phase 1)

```mermaid
erDiagram
  conversations_conversation ||--o{ conversations_message : "FK conversation_id"
  conversations_conversation ||--o{ gateway_usage : "conversation_id (soft)"
  conversations_message ||--o{ chat_stream_feedback : "message_id (soft)"
  core_auth_user ||--o{ conversations_conversation : "user_id (soft)"
  core_auth_user ||--o{ tasks_task : "created_by (soft)"
  gateway_model ||--o{ conversations_conversation : "model_id (soft)"
  gateway_model ||--o{ eval_bench_run : "model_id (soft)"
  gateway_model ||--o{ gateway_usage : "model_id (soft)"
  gateway_providers_provider ||--o{ gateway_circuit : "provider_id (soft)"
  gateway_providers_provider ||--o{ gateway_model : "provider_id (soft)"
  memory_record ||--o{ collab_expert_input : "memory_record_id (soft)"
  memory_record ||--o{ consolidation_poison_item : "record_id (soft)"
  memory_record ||--o{ embeddings_vector : "owner_id (soft)"
  memory_record ||--o{ learning_validation_candidate : "memory_record_id (soft)"
  memory_record ||--o{ memory_record_version : "record_id (soft)"
  tasks_task ||--o{ agent_graph_workflow : "task_id (soft)"
  tasks_task ||--o{ agent_messages_run : "task_id (soft)"
  tasks_task ||--o{ budgets_usage : "task_id (soft)"
  tasks_task ||--o{ consolidation_run : "task_id (soft)"
  tasks_task ||--o{ documents_document : "task_id (soft)"
  tasks_task ||--o{ eval_bench_run : "task_id (soft)"
  tasks_task ||--o{ gateway_usage : "task_id (soft)"
  tasks_task ||--o{ learning_job_run : "task_id (soft)"
  tasks_task ||--o{ tasks_event : "task_id (soft)"
  tasks_task ||--o{ tasks_step : "task_id (soft)"
  tasks_task ||--o{ training_job : "task_id (soft)"
  uploads_file ||--o{ documents_document : "upload_id (soft)"
  agent_graph_workflow {
    uuid id PK
    uuid tenant_id
    uuid task_id
    string status
    uuid pending_approval_id
    bool simulated
  }
  agent_messages_run {
    uuid id PK
    uuid tenant_id
    string status
    uuid workflow_id
    uuid task_id
    bool simulated
  }
  budgets_budget {
    uuid id PK
    uuid tenant_id
    uuid scope_id
  }
  budgets_usage {
    uuid id PK
    uuid tenant_id
    uuid user_id
    uuid task_id
    uuid conversation_id
  }
  chat_stream_feedback {
    uuid id PK
    uuid tenant_id
    uuid message_id
    uuid conversation_id
    uuid user_id
  }
  collab_expert_input {
    uuid id PK
    uuid tenant_id
    uuid memory_record_id
    string status
  }
  consolidation_poison_item {
    uuid id PK
    uuid tenant_id
    uuid record_id
    string status
    uuid run_id
  }
  consolidation_run {
    uuid id PK
    uuid tenant_id
    string kind
    uuid task_id
  }
  conversations_conversation {
    uuid id PK
    uuid tenant_id
    uuid user_id
    uuid model_id
  }
  conversations_message {
    uuid id PK
    uuid tenant_id
    uuid conversation_id FK
    uuid user_id
    string status
    bool simulated
    uuid parent_id
  }
  core_auth_user {
    uuid id PK
    uuid tenant_id
  }
  documents_document {
    uuid id PK
    uuid tenant_id
    string status
    uuid task_id
    uuid upload_id
  }
  embeddings_vector {
    uuid id PK
    uuid tenant_id
    string owner_id
  }
  eval_bench_run {
    uuid id PK
    uuid tenant_id
    uuid task_id
    uuid model_id
    bool simulated
  }
  gateway_circuit {
    uuid id PK
    uuid tenant_id
    uuid provider_id
  }
  gateway_model {
    uuid id PK
    uuid tenant_id
    uuid provider_id
    string name
    bool simulated
    string status
  }
  gateway_providers_provider {
    uuid id PK
    uuid tenant_id
    string name
    string kind
    string status
  }
  gateway_routing_policy {
    uuid id PK
    uuid tenant_id
    uuid default_model_id
  }
  gateway_usage {
    uuid id PK
    uuid tenant_id
    uuid user_id
    uuid model_id
    uuid provider_id
    bool simulated
    uuid task_id
    uuid conversation_id
  }
  learning_job_run {
    uuid id PK
    uuid tenant_id
    uuid job_id
    string status
    uuid task_id
  }
  learning_validation_candidate {
    uuid id PK
    uuid tenant_id
    string status
    uuid memory_record_id
  }
  memory_record {
    uuid id PK
    uuid tenant_id
    string kind
    string status
  }
  memory_record_version {
    uuid id PK
    uuid tenant_id
    uuid record_id
  }
  tasks_event {
    uuid id PK
    uuid tenant_id
    uuid task_id
  }
  tasks_step {
    uuid id PK
    uuid tenant_id
    uuid task_id
    string name
    string status
  }
  tasks_task {
    uuid id PK
    uuid tenant_id
    string kind
    string status
  }
  training_job {
    uuid id PK
    uuid tenant_id
    string name
    uuid dataset_id
    uuid task_id
    uuid model_id
    bool simulated
  }
  uploads_file {
    uuid id PK
    uuid tenant_id
    uuid user_id
  }
```

### Governance (Phase 1)

```mermaid
erDiagram
  security_approval ||--o{ collab_proposal : "approval_id (soft)"
  security_approval ||--o{ evo_pipeline_proposal : "approval_id (soft)"
  security_approval ||--o{ hf_download_plan : "approval_id (soft)"
  security_approval ||--o{ innovation_release_record : "approval_id (soft)"
  security_approval ||--o{ robotics_command : "approval_id (soft)"
  audit_event {
    uuid id PK
    uuid tenant_id
    uuid actor_id
    string resource_id
    string request_id
  }
  collab_proposal {
    uuid id PK
    uuid tenant_id
    string mode
    string status
    uuid approval_id
  }
  compute_lease {
    uuid id PK
    uuid tenant_id
  }
  compute_limits {
    uuid id PK
    uuid tenant_id
  }
  evo_pipeline_proposal {
    uuid id PK
    uuid tenant_id
    string stage
    string kind
    uuid baseline_run_id
    uuid candidate_run_id
    uuid sandbox_run_id
    uuid security_review_id
  }
  hf_download_plan {
    uuid id PK
    uuid tenant_id
    string repo_id
    string status
    uuid approval_id
  }
  innovation_release_record {
    uuid id PK
    uuid tenant_id
    uuid idea_id
    uuid approval_id
  }
  robotics_command {
    uuid id PK
    uuid tenant_id
    uuid device_id
    string status
    uuid approval_id
    bool simulated
  }
  security_approval {
    uuid id PK
    uuid tenant_id
    string status
  }
  security_finding {
    uuid id PK
    uuid tenant_id
    uuid user_id
  }
  security_policy {
    uuid id PK
    uuid tenant_id
    string name
  }
  security_stop {
    uuid id PK
    uuid tenant_id
  }
  system_settings {
    uuid id PK
    uuid tenant_id
    uuid default_model_id
  }
```

### Agents, tools, collaboration

```mermaid
erDiagram
  agent_definition ||--o{ agent_version : "agent_id (soft)"
  agent_graph_workflow ||--o{ agent_graph_checkpoint : "workflow_id (soft)"
  agent_graph_workflow ||--o{ agent_messages_run : "workflow_id (soft)"
  agent_messages_run ||--o{ agent_messages_conflict : "run_id (soft)"
  agent_messages_run ||--o{ agent_messages_edge : "run_id (soft)"
  agent_messages_run ||--o{ agent_messages_message : "run_id (soft)"
  agent_messages_run ||--o{ agent_roster_invocation : "run_id (soft)"
  agent_messages_run ||--o{ tool_execution : "run_id (soft)"
  collab_review_item ||--o{ agent_messages_conflict : "review_item_id (soft)"
  memory_record ||--o{ collab_expert_input : "memory_record_id (soft)"
  security_approval ||--o{ collab_proposal : "approval_id (soft)"
  tasks_task ||--o{ agent_graph_workflow : "task_id (soft)"
  tasks_task ||--o{ agent_messages_run : "task_id (soft)"
  agent_definition {
    uuid id PK
    uuid tenant_id
    uuid identity_id
    string key
    string name
    string status
  }
  agent_graph_checkpoint {
    uuid id PK
    uuid tenant_id
    uuid workflow_id
  }
  agent_graph_workflow {
    uuid id PK
    uuid tenant_id
    uuid task_id
    string status
    uuid pending_approval_id
    bool simulated
  }
  agent_messages_conflict {
    uuid id PK
    uuid tenant_id
    uuid run_id
    string status
    uuid review_item_id
  }
  agent_messages_edge {
    uuid id PK
    uuid tenant_id
    uuid run_id
    uuid message_id
    string status
  }
  agent_messages_message {
    uuid id PK
    uuid tenant_id
    uuid run_id
    uuid parent_message_id
  }
  agent_messages_run {
    uuid id PK
    uuid tenant_id
    string status
    uuid workflow_id
    uuid task_id
    bool simulated
  }
  agent_roster_invocation {
    uuid id PK
    uuid tenant_id
    uuid run_id
    string status
    bool simulated
  }
  agent_version {
    uuid id PK
    uuid tenant_id
    uuid agent_id
  }
  collab_expert_input {
    uuid id PK
    uuid tenant_id
    uuid memory_record_id
    string status
  }
  collab_feedback {
    uuid id PK
    uuid tenant_id
    string target_id
  }
  collab_proposal {
    uuid id PK
    uuid tenant_id
    string mode
    string status
    uuid approval_id
  }
  collab_review_item {
    uuid id PK
    uuid tenant_id
    string kind
    string status
    string ref_id
  }
  collab_settings {
    uuid id PK
    uuid tenant_id
  }
  memory_record {
    uuid id PK
    uuid tenant_id
    string kind
    string status
  }
  security_approval {
    uuid id PK
    uuid tenant_id
    string status
  }
  tasks_task {
    uuid id PK
    uuid tenant_id
    string kind
    string status
  }
  tool_allowlist {
    uuid id PK
    uuid tenant_id
  }
  tool_execution {
    uuid id PK
    uuid tenant_id
    uuid run_id
    string status
  }
  tool_setting {
    uuid id PK
    uuid tenant_id
    string name
  }
```

### Knowledge, documents, memory, graph

```mermaid
erDiagram
  consolidation_duplicate_group ||--o{ consolidation_merge_link : "group_id (soft)"
  consolidation_run ||--o{ consolidation_contradiction : "run_id (soft)"
  consolidation_run ||--o{ consolidation_duplicate_group : "run_id (soft)"
  documents_document ||--o{ documents_chunk : "FK document_id"
  documents_document ||--o{ documents_chunk : "document_id"
  kg_entity ||--o{ kg_relationship : "source_id (soft)"
  kg_entity ||--o{ kg_relationship : "target_id (soft)"
  memory_record ||--o{ collab_expert_input : "memory_record_id (soft)"
  memory_record ||--o{ consolidation_poison_item : "record_id (soft)"
  memory_record ||--o{ embeddings_vector : "owner_id (soft)"
  memory_record ||--o{ learning_validation_candidate : "memory_record_id (soft)"
  memory_record ||--o{ memory_record_version : "record_id (soft)"
  tasks_task ||--o{ consolidation_run : "task_id (soft)"
  tasks_task ||--o{ documents_document : "task_id (soft)"
  uploads_file ||--o{ documents_document : "upload_id (soft)"
  collab_expert_input {
    uuid id PK
    uuid tenant_id
    uuid memory_record_id
    string status
  }
  consolidation_contradiction {
    uuid id PK
    uuid tenant_id
    string status
    uuid owner_id
    uuid run_id
  }
  consolidation_duplicate_group {
    uuid id PK
    uuid tenant_id
    string status
    uuid owner_id
    uuid keep_record_id
    uuid run_id
  }
  consolidation_merge_link {
    uuid id PK
    uuid tenant_id
    uuid keeper_id
    uuid merged_record_id
    uuid group_id
  }
  consolidation_poison_item {
    uuid id PK
    uuid tenant_id
    uuid record_id
    string status
    uuid run_id
  }
  consolidation_record_event {
    uuid id PK
    uuid tenant_id
    uuid record_id
    uuid actor_id
  }
  consolidation_run {
    uuid id PK
    uuid tenant_id
    string kind
    uuid task_id
  }
  documents_chunk {
    uuid id PK
    uuid tenant_id
    uuid document_id FK
  }
  documents_document {
    uuid id PK
    uuid tenant_id
    string status
    uuid task_id
    uuid upload_id
  }
  embeddings_vector {
    uuid id PK
    uuid tenant_id
    string owner_id
  }
  kg_entity {
    uuid id PK
    uuid tenant_id
    string name
    string status
  }
  kg_relationship {
    uuid id PK
    uuid tenant_id
    uuid source_id
    uuid target_id
    string status
  }
  learning_validation_candidate {
    uuid id PK
    uuid tenant_id
    string status
    uuid memory_record_id
  }
  memory_record {
    uuid id PK
    uuid tenant_id
    string kind
    string status
  }
  memory_record_version {
    uuid id PK
    uuid tenant_id
    uuid record_id
  }
  object_storage_object {
    uuid id PK
    uuid tenant_id
    string name
    string key
  }
  research_source_query {
    uuid id PK
    uuid tenant_id
    uuid user_id
    string kind
  }
  tasks_task {
    uuid id PK
    uuid tenant_id
    string kind
    string status
  }
  uploads_file {
    uuid id PK
    uuid tenant_id
    uuid user_id
  }
```

### Research lab and discovery

```mermaid
erDiagram
  discovery_project ||--o{ discovery_finding : "discovery_id (soft)"
  discovery_project ||--o{ discovery_report : "discovery_id (soft)"
  discovery_project ||--o{ discovery_stage : "discovery_id (soft)"
  research_lab_hypothesis ||--o{ research_lab_note : "hypothesis_id (soft)"
  research_lab_project ||--o{ discovery_project : "research_project_id (soft)"
  research_lab_project ||--o{ research_lab_citation : "project_id (soft)"
  research_lab_project ||--o{ research_lab_hypothesis : "project_id (soft)"
  research_lab_project ||--o{ research_lab_note : "project_id (soft)"
  research_lab_project ||--o{ research_lab_paper : "project_id (soft)"
  research_lab_project ||--o{ research_report : "project_id (soft)"
  sim_core_scenario ||--o{ discovery_project : "simulation_scenario_id (soft)"
  discovery_finding {
    uuid id PK
    uuid tenant_id
    uuid discovery_id
    string kind
  }
  discovery_project {
    uuid id PK
    uuid tenant_id
    string status
    uuid simulation_scenario_id
    uuid research_project_id
    uuid report_id
    uuid task_id
  }
  discovery_report {
    uuid id PK
    uuid tenant_id
    uuid discovery_id
  }
  discovery_stage {
    uuid id PK
    uuid tenant_id
    uuid discovery_id
    string stage
    string status
    uuid review_item_id
  }
  research_lab_citation {
    uuid id PK
    uuid tenant_id
    uuid project_id
    uuid citing_paper_id
    uuid cited_paper_id
  }
  research_lab_hypothesis {
    uuid id PK
    uuid tenant_id
    uuid project_id
    string status
    uuid source_paper_id
  }
  research_lab_note {
    uuid id PK
    uuid tenant_id
    uuid project_id
    uuid paper_id
    uuid hypothesis_id
  }
  research_lab_paper {
    uuid id PK
    uuid tenant_id
    uuid project_id
    string external_id
  }
  research_lab_project {
    uuid id PK
    uuid tenant_id
    string status
  }
  research_report {
    uuid id PK
    uuid tenant_id
    uuid project_id
    string status
  }
  sim_core_scenario {
    uuid id PK
    uuid tenant_id
    string name
  }
```

### Learning, evaluation, training, self-improvement

```mermaid
erDiagram
  eval_bench_run ||--o{ eval_bench_baseline : "run_id (soft)"
  eval_bench_run ||--o{ eval_bench_item : "run_id (soft)"
  eval_bench_run ||--o{ evo_pipeline_proposal : "baseline_run_id (soft)"
  eval_bench_run ||--o{ evo_pipeline_proposal : "candidate_run_id (soft)"
  evo_pipeline_proposal ||--o{ evo_pipeline_observation : "proposal_id (soft)"
  evo_pipeline_proposal ||--o{ evo_rel_release : "proposal_id (soft)"
  evo_pipeline_sandbox_run ||--o{ evo_pipeline_proposal : "sandbox_run_id (soft)"
  evo_pipeline_security_review ||--o{ evo_pipeline_proposal : "security_review_id (soft)"
  evo_rel_release ||--o{ evo_pipeline_proposal : "release_id (soft)"
  evo_rel_release ||--o{ evo_rel_config_version : "release_id (soft)"
  evo_rel_release ||--o{ evo_rel_event : "release_id (soft)"
  gateway_model ||--o{ eval_bench_run : "model_id (soft)"
  learning_job ||--o{ learning_job_run : "job_id (soft)"
  memory_record ||--o{ learning_validation_candidate : "memory_record_id (soft)"
  security_approval ||--o{ evo_pipeline_proposal : "approval_id (soft)"
  tasks_task ||--o{ eval_bench_run : "task_id (soft)"
  tasks_task ||--o{ learning_job_run : "task_id (soft)"
  tasks_task ||--o{ training_job : "task_id (soft)"
  training_dataset ||--o{ training_job : "dataset_id (soft)"
  training_job ||--o{ training_checkpoint : "job_id (soft)"
  training_job ||--o{ training_model_version : "job_id (soft)"
  eval_bench_baseline {
    uuid id PK
    uuid tenant_id
    uuid run_id
    bool simulated
  }
  eval_bench_item {
    uuid id PK
    uuid tenant_id
    uuid run_id
    string item_id
  }
  eval_bench_run {
    uuid id PK
    uuid tenant_id
    uuid task_id
    uuid model_id
    bool simulated
  }
  evo_pipeline_observation {
    uuid id PK
    uuid tenant_id
    string ref_id
    uuid proposal_id
  }
  evo_pipeline_proposal {
    uuid id PK
    uuid tenant_id
    string stage
    string kind
    uuid baseline_run_id
    uuid candidate_run_id
    uuid sandbox_run_id
    uuid security_review_id
  }
  evo_pipeline_sandbox_run {
    uuid id PK
    uuid tenant_id
    uuid proposal_id
    string status
  }
  evo_pipeline_security_review {
    uuid id PK
    uuid tenant_id
    uuid proposal_id
    uuid reviewer_id
  }
  evo_rel_config_version {
    uuid id PK
    uuid tenant_id
    uuid release_id
  }
  evo_rel_event {
    uuid id PK
    uuid tenant_id
    uuid release_id
    uuid actor_id
  }
  evo_rel_release {
    uuid id PK
    uuid tenant_id
    uuid proposal_id
    string status
    uuid approval_id
  }
  gateway_model {
    uuid id PK
    uuid tenant_id
    uuid provider_id
    string name
    bool simulated
    string status
  }
  learning_job {
    uuid id PK
    uuid tenant_id
    string name
    string status
  }
  learning_job_run {
    uuid id PK
    uuid tenant_id
    uuid job_id
    string status
    uuid task_id
  }
  learning_reports_report {
    uuid id PK
    uuid tenant_id
  }
  learning_validation_candidate {
    uuid id PK
    uuid tenant_id
    string status
    uuid memory_record_id
  }
  learning_validation_policy {
    uuid id PK
    uuid tenant_id
  }
  memory_record {
    uuid id PK
    uuid tenant_id
    string kind
    string status
  }
  security_approval {
    uuid id PK
    uuid tenant_id
    string status
  }
  tasks_task {
    uuid id PK
    uuid tenant_id
    string kind
    string status
  }
  training_checkpoint {
    uuid id PK
    uuid tenant_id
    uuid job_id
    uuid object_id
  }
  training_dataset {
    uuid id PK
    uuid tenant_id
    string name
    string status
  }
  training_job {
    uuid id PK
    uuid tenant_id
    string name
    uuid dataset_id
    uuid task_id
    uuid model_id
    bool simulated
  }
  training_model_version {
    uuid id PK
    uuid tenant_id
    string name
    uuid job_id
    uuid dataset_id
    string stage
    uuid object_id
  }
```

### Experiments, simulation, innovation, sandbox, quantum, robotics, cognitive

```mermaid
erDiagram
  experiments_dataset ||--o{ experiments_dataset_version : "dataset_id (soft)"
  experiments_dataset_version ||--o{ experiments_experiment : "dataset_version_id (soft)"
  experiments_experiment ||--o{ experiments_run : "experiment_id (soft)"
  innovation_idea ||--o{ innovation_artifact : "idea_id (soft)"
  innovation_idea ||--o{ innovation_release_record : "idea_id (soft)"
  innovation_idea ||--o{ innovation_sandbox_run : "idea_id (soft)"
  quantum_circuit ||--o{ quantum_job : "circuit_id (soft)"
  robotics_device ||--o{ robotics_command : "device_id (soft)"
  robotics_profile ||--o{ robotics_device : "profile_id (soft)"
  sandbox_run ||--o{ sandbox_artifact : "run_id (soft)"
  security_approval ||--o{ innovation_release_record : "approval_id (soft)"
  security_approval ||--o{ robotics_command : "approval_id (soft)"
  sim_core_scenario ||--o{ discovery_project : "simulation_scenario_id (soft)"
  sim_core_scenario ||--o{ sim_core_run : "scenario_id (soft)"
  cognitive_research_entry {
    uuid id PK
    uuid tenant_id
  }
  discovery_project {
    uuid id PK
    uuid tenant_id
    string status
    uuid simulation_scenario_id
    uuid research_project_id
    uuid report_id
    uuid task_id
  }
  experiments_dataset {
    uuid id PK
    uuid tenant_id
    string name
  }
  experiments_dataset_version {
    uuid id PK
    uuid tenant_id
    uuid dataset_id
  }
  experiments_experiment {
    uuid id PK
    uuid tenant_id
    uuid dataset_version_id
    uuid project_id
    string status
  }
  experiments_run {
    uuid id PK
    uuid tenant_id
    uuid experiment_id
    uuid task_id
    bool simulated
  }
  innovation_artifact {
    uuid id PK
    uuid tenant_id
    uuid idea_id
    string kind
    string name
    uuid object_id
  }
  innovation_idea {
    uuid id PK
    uuid tenant_id
    string stage
    uuid release_record_id
  }
  innovation_release_record {
    uuid id PK
    uuid tenant_id
    uuid idea_id
    uuid approval_id
  }
  innovation_sandbox_run {
    uuid id PK
    uuid tenant_id
    uuid idea_id
    uuid code_artifact_id
    uuid tests_artifact_id
    string status
  }
  quantum_circuit {
    uuid id PK
    uuid tenant_id
    string name
  }
  quantum_job {
    uuid id PK
    uuid tenant_id
    uuid circuit_id
    uuid task_id
  }
  robotics_command {
    uuid id PK
    uuid tenant_id
    uuid device_id
    string status
    uuid approval_id
    bool simulated
  }
  robotics_device {
    uuid id PK
    uuid tenant_id
    string name
    uuid profile_id
  }
  robotics_profile {
    uuid id PK
    uuid tenant_id
    string name
  }
  sandbox_artifact {
    uuid id PK
    uuid tenant_id
    uuid run_id
    string name
  }
  sandbox_run {
    uuid id PK
    uuid tenant_id
    string status
  }
  security_approval {
    uuid id PK
    uuid tenant_id
    string status
  }
  sim_core_run {
    uuid id PK
    uuid tenant_id
    uuid scenario_id
    uuid task_id
  }
  sim_core_scenario {
    uuid id PK
    uuid tenant_id
    string name
  }
```

### Platform

```mermaid
erDiagram
  security_approval ||--o{ hf_download_plan : "approval_id (soft)"
  backups_backup {
    uuid id PK
    uuid tenant_id
    string kind
    string status
  }
  backups_retention {
    uuid id PK
    uuid tenant_id
  }
  hf_download_plan {
    uuid id PK
    uuid tenant_id
    string repo_id
    string status
    uuid approval_id
  }
  idempotency_records {
    uuid id PK
    uuid tenant_id
    uuid user_id
    string key
  }
  notifications_cursor {
    uuid id PK
    uuid tenant_id
  }
  notifications_item {
    uuid id PK
    uuid tenant_id
    uuid user_id
    string kind
  }
  notifications_preference {
    uuid id PK
    uuid tenant_id
    uuid user_id
  }
  notifications_webhook {
    uuid id PK
    uuid tenant_id
  }
  security_approval {
    uuid id PK
    uuid tenant_id
    string status
  }
```


## 3. Table notes

| Area | Tables | Key rules |
|---|---|---|
| core_auth | tenant, user, session, refresh_token, login_attempt, user_mfa, password_reset | Email unique; refresh rotated (`rotated_at`), reuse revokes the family; MFA secret handling and recovery codes hashed; reset tokens hashed, single-use, expiring |
| audit | `audit_event` | Append-only per-tenant hash chain; ORM `before_update/before_delete` listeners raise; no update/delete routes |
| security | policy, approval, stop, finding | Approvals bound to a fingerprint of action+params, single-use (`consumed_at`), expiring; locked policies cannot be loosened |
| memory | record, record_version | `status` includes `quarantined`; `trust_score`, `verification`, poisoning-guard output; `embedding` JSON from `local-hash-v1` (non-neural) |
| embeddings | `embeddings_vector` | One vector per (tenant, owner_module, owner_id); stores provider, model, dim, version, `neural`, `text_hash` (never the text); JSON vector, **no pgvector column** |
| documents | document, chunk | Dedup by content hash; chunk carries source, licence, dates, reliability; text is untrusted |
| agents | definition, version, run, message, edge, conflict, invocation, workflow, checkpoint | Versions immutable; delegation edges (including rejected cycle edges) recorded; checkpoints are DB state for the bounded graph |
| tools | setting, allowlist, execution | Default-deny allowlist rows per agent; execution log stores redacted args |
| collab | settings, proposal, feedback, expert_input, review_item | Expert input becomes memory as `expert_attested`; proposals link to a bound approval |
| research | lab_project/paper/citation/note/hypothesis, report, source_query | Hypothesis `source` (`aurora_generated`/`published`) and verification status never collapsed |
| kg | entity, relationship | A relationship requires evidence |
| consolidation | run, duplicate_group, contradiction, poison_item, record_event, merge_link | Dry-run default; nothing mutates memory unless `dry_run=false` |
| learning | job, job_run, validation_candidate, validation_policy, reports_report | `next_run_at` persisted so the scheduler resumes after restart |
| eval_bench | run, item, baseline | Item `error` is neither pass nor fail; scores only from executed items; `simulated` flagged |
| training | dataset, job, checkpoint, model_version | Registry `active` pointer needs a bound approval; checkpoints stored through `object_storage` |
| evo | pipeline observation/proposal/security_review/sandbox_run, rel release/config_version/event | Stage transitions enforced by `STAGE_TRANSITIONS` and `GATES`; versioned config with rollback |
| experiments | dataset, dataset_version, experiment, run | Completed runs immutable; repro info (seed, env hash, packages) |
| sim_core | scenario, run | Assumptions required; seeded; `mode="simulation"` |
| discovery | project, stage, finding, report | Finding rows link to stored evidence; review gates recorded per stage |
| innovation | idea, artifact, sandbox_run, release_record | Release record deploys nothing |
| sandbox | run, artifact | Full logs and sha256-verified artifacts; guarantee report is truthful |
| quantum, robotics, cognitive | circuit/job; profile/device/command; research_entry | Always `mode="simulation"` for quantum and the simulated arm; commands log approval id |
| platform | object_storage_object, notifications (item/preference/webhook/cursor), backups (backup/retention), hf_download_plan, `idempotency_records` | Webhook secrets stored Fernet-encrypted (`secret_enc`), never returned; HF plan is a plan only (no bytes) |

## 4. Indexing, retention, scale (status)

- Implemented: indexes on tenant-scoped lookups, `user_id`, `status`, `kind`, `expires_at`, usage `created_at`, unique `email`, `slug`, `token_hash`, and the embeddings uniqueness/model indexes.
- Not done: composite `(tenant_id, ...)` indexes validated with `EXPLAIN` on Postgres; time partitioning of `gateway_usage`, `audit_event`, `tasks_event`; physical retention jobs beyond memory TTL at query time and backup retention (`backups_retention`).
- No table stores invented activity; empty tables render as empty states.

## 5. PostgreSQL + pgvector (not run)

| Item | Today | Production target (unverified) |
|---|---|---|
| Engine | SQLite (dev/test) | PostgreSQL 15+; driver `psycopg` 3.3.9 is installed, no server was ever started |
| Vectors | JSON lists, numpy cosine (hashed n-gram unless a real provider is configured) | `vector` column + HNSW (separate Postgres-only revision, **not written**) |
| Keyword search | in-process BM25-style for memory; escaped `LIKE` elsewhere | `tsvector` + GIN |
| Isolation | session-level tenant filter | RLS: `aurora.rls` generates `ENABLE`+`FORCE ROW LEVEL SECURITY` and one policy per tenant table (test enumerates tables); `SET app.tenant_id` via `db.set_tenant_binding` only on Postgres; **SQL never executed** |
| Migrations | `create_all` in dev; Alembic `0001`, `0002` tested up/down on SQLite | forward-only, run on both engines in CI (CI file exists, never executed) |
| Audit immutability | ORM listeners | DB trigger / restricted role |

Changing embedding model requires re-embedding (`embeddings.reembed` task): mixed-model vectors must not be compared.

References: https://github.com/pgvector/pgvector , https://www.postgresql.org/docs/current/ddl-rowsecurity.html , https://docs.sqlalchemy.org/en/20/ , https://alembic.sqlalchemy.org/en/latest/ (not re-fetched in this pass).

## 6. Known gaps

1. Postgres compatibility and RLS are untested (Postgres unavailable). 2. Soft references lack integrity checks (no orphan-check job). 3. Audit immutability is ORM-level only. 4. Abridged column lists; models are authoritative. 5. `IntelligenceModule` registry persists nothing (no table).
