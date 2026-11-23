// GENERATED from backend/aurora/contracts route tables (Phases 2-9) by the web_api owner. Types come from ./types/generated.
// Re-generate whenever the contract changes (make contract); do not hand-edit route paths.
import type { ApiClient } from "./client";
import { newIdempotencyKey } from "./client";
import type { Page } from "./types/common";
import type * as C from "./types/generated";
import { download, type Download } from "./download";

type Sig = AbortSignal | undefined;
type QV = string | number | boolean | null;
type PageQ = { limit?: number; cursor?: string | null };
export type QueryArgs = Record<string, string | number | boolean | null | undefined>;
const enc = encodeURIComponent;

export function createModuleApi(c: ApiClient) {
  const idem = (key?: string) => ({ idempotencyKey: key ?? newIdempotencyKey() });
  return {
    tools: {
      /** GET /tools -- Tool registry (built-ins + plugin tools) [tools:read] */
      list: (s?: Sig) => c.get<Array<C.ToolOut>>(`/tools`, undefined, s),
      /** GET /tools/allowlists -- All per-agent allowlists (default deny) [tools:read] */
      listAllowlists: (s?: Sig) => c.get<Array<C.AllowlistOut>>(`/tools/allowlists`, undefined, s),
      /** GET /tools/allowlists/{agent_key} -- One agent's allowlist [tools:read] */
      getAllowlist: (agent_key: string, s?: Sig) => c.get<C.AllowlistOut>(`/tools/allowlists/${enc(agent_key)}`, undefined, s),
      /** PUT /tools/allowlists/{agent_key} -- Replace an agent's allowlist (unknown tools rejected; audited) [tools:manage] */
      setAllowlists: (agent_key: string, b: C.AllowlistIn, s?: Sig) => c.request<C.AllowlistOut>("PUT", `/tools/allowlists/${enc(agent_key)}`, { body: b, signal: s }),
      /** GET /tools/executions -- Execution log (newest first) [tools:read] */
      listExecutions: (q?: PageQ & { tool?: QV; status?: QV; agent_key?: QV; run_id?: QV }, s?: Sig) => c.get<Page<C.ToolExecutionOut>>(`/tools/executions`, q, s),
      /** GET /tools/executions/{id} -- One execution [tools:read] */
      getExecution: (id: string, s?: Sig) => c.get<C.ToolExecutionOut>(`/tools/executions/${enc(id)}`, undefined, s),
      /** PATCH /tools/{name} -- Enable/disable, set timeout (cannot lower risk or remove approval) [tools:manage] */
      update: (name: string, b: C.ToolUpdate, s?: Sig) => c.request<C.ToolOut>("PATCH", `/tools/${enc(name)}`, { body: b, signal: s }),
      /** POST /tools/{name}/execute -- Execute a tool through the gateway (policy, approval, scan, log). 409 approval_required when needed [tools:execute] */
      execute: (name: string, b: C.ToolExecuteIn, s?: Sig) => c.request<C.ToolResult>("POST", `/tools/${enc(name)}/execute`, { body: b, signal: s }),
    },
    collab: {
      /** GET /collab/modes -- The five collaboration modes [collab:read] */
      listModes: (s?: Sig) => c.get<Array<C.ModeOut>>(`/collab/modes`, undefined, s),
      /** GET /collab/settings -- Default + per-domain mode [collab:read] */
      getSettings: (s?: Sig) => c.get<C.CollabSettingsOut>(`/collab/settings`, undefined, s),
      /** PUT /collab/settings -- Set modes (audited; cannot loosen security policy) [collab:review] */
      setSettings: (b: C.CollabSettingsIn, s?: Sig) => c.request<C.CollabSettingsOut>("PUT", `/collab/settings`, { body: b, signal: s }),
      /** POST /collab/proposals -- Create a proposal; mode enforced via security policy/approval [collab:write] */
      createProposal: (b: C.collab_ProposalCreate, key?: string, s?: Sig) => c.request<C.collab_ProposalOut>("POST", `/collab/proposals`, { body: b, ...idem(key), signal: s }),
      /** GET /collab/proposals -- List proposals [collab:read] */
      listProposals: (q?: PageQ & { status?: QV; mode?: QV; domain?: QV }, s?: Sig) => c.get<Page<C.collab_ProposalOut>>(`/collab/proposals`, q, s),
      /** GET /collab/proposals/{id} -- Get proposal [collab:read] */
      getProposal: (id: string, s?: Sig) => c.get<C.collab_ProposalOut>(`/collab/proposals/${enc(id)}`, undefined, s),
      /** POST /collab/proposals/{id}/decision -- Human decision (approver != proposer) [collab:review] */
      proposalsDecision: (id: string, b: C.ProposalDecisionIn, s?: Sig) => c.request<C.collab_ProposalOut>("POST", `/collab/proposals/${enc(id)}/decision`, { body: b, signal: s }),
      /** POST /collab/proposals/{id}/execute -- Execute an approved proposal (consumes the bound approval once) [collab:write] */
      proposalsExecute: (id: string, s?: Sig) => c.request<C.collab_ProposalOut>("POST", `/collab/proposals/${enc(id)}/execute`, { signal: s }),
      /** POST /collab/feedback -- Human feedback on an output (feeds calibration when correctness set) [collab:write] */
      createFeedback: (b: C.collab_FeedbackIn, s?: Sig) => c.request<C.collab_FeedbackOut>("POST", `/collab/feedback`, { body: b, signal: s }),
      /** GET /collab/feedback -- List feedback [collab:read] */
      listFeedback: (q?: PageQ & { target_type?: QV; target_id?: QV }, s?: Sig) => c.get<Page<C.collab_FeedbackOut>>(`/collab/feedback`, q, s),
      /** POST /collab/expert-knowledge -- Expert input -> memory as `expert_attested` (guarded, labelled, never source-verified) [collab:write] */
      createExpertKnowledge: (b: C.ExpertInputIn, s?: Sig) => c.request<C.ExpertInputOut>("POST", `/collab/expert-knowledge`, { body: b, signal: s }),
      /** GET /collab/review-queue -- Research/knowledge review queue [collab:read] */
      listReviewQueue: (q?: PageQ & { status?: QV; kind?: QV }, s?: Sig) => c.get<Page<C.ReviewItemOut>>(`/collab/review-queue`, q, s),
      /** POST /collab/review-queue/{id}/resolve -- Resolve a review item (resolver != requester) [collab:review] */
      reviewQueueResolve: (id: string, b: C.ReviewResolveIn, s?: Sig) => c.request<C.ReviewItemOut>("POST", `/collab/review-queue/${enc(id)}/resolve`, { body: b, signal: s }),
    },
    agentRegistry: {
      /** GET /agents -- List agent definitions [agents:read] */
      list: (q?: PageQ & { status?: QV; q?: QV }, s?: Sig) => c.get<Page<C.AgentOut>>(`/agents`, q, s),
      /** POST /agents -- Create agent (new unique identity; scopes explicit, validated) [agents:manage] */
      create: (b: C.AgentCreate, key?: string, s?: Sig) => c.request<C.AgentOut>("POST", `/agents`, { body: b, ...idem(key), signal: s }),
      /** GET /agents/templates -- Validated agent templates [agents:read] */
      listTemplates: (s?: Sig) => c.get<Array<C.AgentTemplateOut>>(`/agents/templates`, undefined, s),
      /** POST /agents/templates/{key}/instantiate -- Create an agent from a template [agents:manage] */
      createTemplatesInstantiate: (key: string, b: C.InstantiateIn, s?: Sig) => c.request<C.AgentOut>("POST", `/agents/templates/${enc(key)}/instantiate`, { body: b, signal: s }),
      /** GET /agents/collaboration-rules -- Assembled collaboration rules + static delegation cycles [agents:read] */
      getCollaborationRules: (s?: Sig) => c.get<C.CollaborationRulesOut>(`/agents/collaboration-rules`, undefined, s),
      /** POST /agents/validate -- Dry-run validate a definition [agents:manage] */
      validate: (b: C.AgentCreate, s?: Sig) => c.request<C.ValidateOut>("POST", `/agents/validate`, { body: b, signal: s }),
      /** GET /agents/{id} -- Get agent [agents:read] */
      get: (id: string, s?: Sig) => c.get<C.AgentOut>(`/agents/${enc(id)}`, undefined, s),
      /** PATCH /agents/{id} -- Edit agent (creates a new immutable version) [agents:manage] */
      update: (id: string, b: C.AgentUpdate, s?: Sig) => c.request<C.AgentOut>("PATCH", `/agents/${enc(id)}`, { body: b, signal: s }),
      /** GET /agents/{id}/versions -- Version history [agents:read] */
      listVersions: (id: string, s?: Sig) => c.get<Array<C.AgentVersionOut>>(`/agents/${enc(id)}/versions`, undefined, s),
      /** POST /agents/{id}/enable -- Enable (rejected if delegation cycle would result) [agents:manage] */
      enable: (id: string, s?: Sig) => c.request<C.AgentOut>("POST", `/agents/${enc(id)}/enable`, { signal: s }),
      /** POST /agents/{id}/disable -- Disable [agents:manage] */
      disable: (id: string, s?: Sig) => c.request<C.AgentOut>("POST", `/agents/${enc(id)}/disable`, { signal: s }),
      /** DELETE /agents/{id} -- Retire agent (soft; identity never reused) [agents:manage] */
      delete: (id: string, s?: Sig) => c.request<void>("DELETE", `/agents/${enc(id)}`, { signal: s }),
    },
    agentMessages: {
      /** GET /agent-runs -- List agent runs [agents:read] */
      list: (q?: PageQ & { status?: QV; agent?: QV }, s?: Sig) => c.get<Page<C.AgentRunOut>>(`/agent-runs`, q, s),
      /** GET /agent-runs/{id} -- Get run (limits + counters) [agents:read] */
      get: (id: string, s?: Sig) => c.get<C.AgentRunOut>(`/agent-runs/${enc(id)}`, undefined, s),
      /** GET /agent-runs/{id}/messages -- Run messages, oldest first [agents:read] */
      listMessages: (id: string, q?: PageQ, s?: Sig) => c.get<Page<C.AgentMessageOut>>(`/agent-runs/${enc(id)}/messages`, q, s),
      /** GET /agent-runs/{id}/graph -- Delegation graph incl. rejected cycles [agents:read] */
      getGraph: (id: string, s?: Sig) => c.get<C.DelegationGraphOut>(`/agent-runs/${enc(id)}/graph`, undefined, s),
      /** POST /agent-runs/{id}/cancel -- Cancel a run (cooperative) [agents:run] */
      cancel: (id: string, s?: Sig) => c.request<C.AgentRunOut>("POST", `/agent-runs/${enc(id)}/cancel`, { signal: s }),
      /** GET /agent-runs/{id}/conflicts -- Conflicting-output review items [agents:read] */
      listConflicts: (id: string, s?: Sig) => c.get<Array<C.ConflictOut>>(`/agent-runs/${enc(id)}/conflicts`, undefined, s),
      /** POST /agent-conflicts/{id}/resolve -- Resolve a conflict (human) [collab:review] */
      resolve: (id: string, b: C.ConflictResolveIn, s?: Sig) => c.request<C.ConflictOut>("POST", `/agent-conflicts/${enc(id)}/resolve`, { body: b, signal: s }),
      /** POST /agent-messages/validate -- Validate an envelope without sending [agents:read] */
      validate: (b: C.AgentMessage, s?: Sig) => c.request<C.ValidateMessageOut>("POST", `/agent-messages/validate`, { body: b, signal: s }),
    },
    agentRoster: {
      /** GET /agent-roster -- The 12 roster agents + seeded/enabled state [agents:read] */
      list: (s?: Sig) => c.get<Array<C.RosterEntryOut>>(`/agent-roster`, undefined, s),
      /** POST /agent-roster/seed -- Seed roster into the registry (idempotent) [agents:manage] */
      seed: (s?: Sig) => c.request<C.SeedOut>("POST", `/agent-roster/seed`, { signal: s }),
      /** POST /agent-roster/{key}/invoke -- Invoke one roster agent (single bounded run) [agents:run] */
      invoke: (key: string, b: C.InvokeIn, s?: Sig) => c.request<C.InvokeOut>("POST", `/agent-roster/${enc(key)}/invoke`, { body: b, signal: s }),
    },
    agentGraph: {
      /** POST /agent-workflows -- Start supervisor workflow (task kind agent.workflow) [agents:run] */
      create: (b: C.WorkflowCreate, key?: string, s?: Sig) => c.request<C.WorkflowOut>("POST", `/agent-workflows`, { body: b, ...idem(key), signal: s }),
      /** GET /agent-workflows -- List workflows [agents:read] */
      list: (q?: PageQ & { status?: QV }, s?: Sig) => c.get<Page<C.WorkflowOut>>(`/agent-workflows`, q, s),
      /** GET /agent-workflows/{id} -- Get workflow [agents:read] */
      get: (id: string, s?: Sig) => c.get<C.WorkflowOut>(`/agent-workflows/${enc(id)}`, undefined, s),
      /** GET /agent-workflows/{id}/checkpoints -- Persisted checkpoints [agents:read] */
      listCheckpoints: (id: string, s?: Sig) => c.get<Array<C.agent_graph_CheckpointOut>>(`/agent-workflows/${enc(id)}/checkpoints`, undefined, s),
      /** POST /agent-workflows/{id}/resume -- Resume past a human-approval interrupt (bound approval) [agents:run] */
      resume: (id: string, b: C.WorkflowResumeIn, s?: Sig) => c.request<C.WorkflowOut>("POST", `/agent-workflows/${enc(id)}/resume`, { body: b, signal: s }),
      /** POST /agent-workflows/{id}/cancel -- Cancel workflow [agents:run] */
      cancel: (id: string, s?: Sig) => c.request<C.WorkflowOut>("POST", `/agent-workflows/${enc(id)}/cancel`, { signal: s }),
    },
    agentAnalytics: {
      /** GET /agent-analytics/agents -- Per-agent metrics from real executions (empty when none) [agents:read] */
      getAgents: (q?: { since?: QV; until?: QV }, s?: Sig) => c.get<C.AgentStatsList>(`/agent-analytics/agents`, q, s),
      /** GET /agent-analytics/agents/{key} -- One agent's metrics [agents:read] */
      getAgent: (key: string, q?: { since?: QV; until?: QV }, s?: Sig) => c.get<C.AgentStatsOut>(`/agent-analytics/agents/${enc(key)}`, q, s),
      /** POST /agent-analytics/compare -- Compare agents [agents:read] */
      compare: (b: C.agent_analytics_CompareIn, s?: Sig) => c.request<C.CompareOut>("POST", `/agent-analytics/compare`, { body: b, signal: s }),
    },
    embeddings: {
      /** GET /embeddings/providers -- Providers with honest availability (local hash is labelled non-neural) [embeddings:read] */
      listProviders: (s?: Sig) => c.get<Array<C.EmbeddingProviderOut>>(`/embeddings/providers`, undefined, s),
      /** POST /embeddings/embed -- Embed texts [embeddings:read] */
      embed: (b: C.EmbedIn, s?: Sig) => c.request<C.EmbedOut>("POST", `/embeddings/embed`, { body: b, signal: s }),
      /** POST /embeddings/rerank -- Rerank candidates (lexical fallback is labelled) [embeddings:read] */
      rerank: (b: C.RerankIn, s?: Sig) => c.request<C.RerankOut>("POST", `/embeddings/rerank`, { body: b, signal: s }),
      /** GET /embeddings/stats -- Stored vectors by model/dim/version + stale count [embeddings:read] */
      getStats: (s?: Sig) => c.get<C.VectorStatsOut>(`/embeddings/stats`, undefined, s),
      /** POST /embeddings/reembed -- Start re-embed task (embeddings.reembed) [embeddings:manage] */
      reembed: (b: C.ReembedIn, s?: Sig) => c.request<C.TaskRefOut>("POST", `/embeddings/reembed`, { body: b, signal: s }),
      /** GET /embeddings/pgvector-spec -- pgvector column/index spec (never applied here) [embeddings:read] */
      getPgvectorSpec: (s?: Sig) => c.get<C.PgvectorSpecOut>(`/embeddings/pgvector-spec`, undefined, s),
    },
    researchSources: {
      /** GET /research/sources -- Source adapters: availability, rate limits, live-verified flag [research:read] */
      listSources: (s?: Sig) => c.get<Array<C.SourceHealth>>(`/research/sources`, undefined, s),
      /** POST /research/sources/search -- Search sources (egress policy applies; partial results + per-source errors) [research:source] */
      sourcesSearch: (b: C.SourceSearchIn, s?: Sig) => c.request<C.SourceSearchOut>("POST", `/research/sources/search`, { body: b, signal: s }),
      /** GET /research/sources/lookup -- Look up one record by id [research:source] */
      getSourcesLookup: (q?: { source?: QV; external_id?: QV }, s?: Sig) => c.get<C.SourceRecord>(`/research/sources/lookup`, q, s),
    },
    researchLab: {
      /** GET /research/projects -- List projects [research:read] */
      listProjects: (q?: PageQ & { status?: QV; q?: QV }, s?: Sig) => c.get<Page<C.ProjectOut>>(`/research/projects`, q, s),
      /** POST /research/projects -- Create project [research:write] */
      createProject: (b: C.ProjectCreate, s?: Sig) => c.request<C.ProjectOut>("POST", `/research/projects`, { body: b, signal: s }),
      /** GET /research/projects/{id} -- Get project [research:read] */
      getProject: (id: string, s?: Sig) => c.get<C.ProjectOut>(`/research/projects/${enc(id)}`, undefined, s),
      /** PATCH /research/projects/{id} -- Edit/archive project [research:write] */
      updateProject: (id: string, b: C.ProjectUpdate, s?: Sig) => c.request<C.ProjectOut>("PATCH", `/research/projects/${enc(id)}`, { body: b, signal: s }),
      /** GET /research/projects/{id}/papers -- Project papers [research:read] */
      listProjectsPapers: (id: string, q?: PageQ, s?: Sig) => c.get<Page<C.PaperOut>>(`/research/projects/${enc(id)}/papers`, q, s),
      /** POST /research/projects/{id}/papers -- Add paper manually (fields not given stay empty) [research:write] */
      createProjectsPaper: (id: string, b: C.PaperCreate, s?: Sig) => c.request<C.PaperOut>("POST", `/research/projects/${enc(id)}/papers`, { body: b, signal: s }),
      /** POST /research/projects/{id}/papers/import -- Import by (source, external_id); server re-fetches the record [research:source] */
      createProjectsPapersImport: (id: string, b: C.PaperImportIn, s?: Sig) => c.request<Array<C.PaperOut>>("POST", `/research/projects/${enc(id)}/papers/import`, { body: b, signal: s }),
      /** POST /research/projects/{id}/papers/search-preview -- Search sources for candidates (not stored) [research:source] */
      projectsPapersSearchPreview: (id: string, b: C.SearchAndAddIn, s?: Sig) => c.request<C.SearchPreviewOut>("POST", `/research/projects/${enc(id)}/papers/search-preview`, { body: b, signal: s }),
      /** DELETE /research/papers/{paper_id} -- Remove paper [research:write] */
      deletePaper: (paper_id: string, s?: Sig) => c.request<void>("DELETE", `/research/papers/${enc(paper_id)}`, { signal: s }),
      /** GET /research/projects/{id}/citations -- Citation links [research:read] */
      listProjectsCitations: (id: string, s?: Sig) => c.get<Array<C.CitationOut>>(`/research/projects/${enc(id)}/citations`, undefined, s),
      /** POST /research/projects/{id}/citations -- Link two papers (both must be in the project) [research:write] */
      createProjectsCitation: (id: string, b: C.CitationCreate, s?: Sig) => c.request<C.CitationOut>("POST", `/research/projects/${enc(id)}/citations`, { body: b, signal: s }),
      /** GET /research/projects/{id}/notes -- Notes [research:read] */
      listProjectsNotes: (id: string, s?: Sig) => c.get<Array<C.NoteOut>>(`/research/projects/${enc(id)}/notes`, undefined, s),
      /** POST /research/projects/{id}/notes -- Add note [research:write] */
      createProjectsNote: (id: string, b: C.NoteCreate, s?: Sig) => c.request<C.NoteOut>("POST", `/research/projects/${enc(id)}/notes`, { body: b, signal: s }),
      /** PATCH /research/notes/{note_id} -- Edit note [research:write] */
      updateNote: (note_id: string, b: C.NoteUpdate, s?: Sig) => c.request<C.NoteOut>("PATCH", `/research/notes/${enc(note_id)}`, { body: b, signal: s }),
      /** DELETE /research/notes/{note_id} -- Delete note [research:write] */
      deleteNote: (note_id: string, s?: Sig) => c.request<void>("DELETE", `/research/notes/${enc(note_id)}`, { signal: s }),
      /** POST /research/projects/{id}/compare -- Side-by-side source comparison (rule-based) [research:read] */
      projectsCompare: (id: string, b: C.research_lab_CompareIn, s?: Sig) => c.request<C.ComparisonOut>("POST", `/research/projects/${enc(id)}/compare`, { body: b, signal: s }),
      /** GET /research/projects/{id}/hypotheses -- Hypotheses with origin + verification status [research:read] */
      listProjectsHypotheses: (id: string, q?: { status?: QV; origin?: QV }, s?: Sig) => c.get<Array<C.HypothesisOut>>(`/research/projects/${enc(id)}/hypotheses`, q, s),
      /** POST /research/projects/{id}/hypotheses -- Add hypothesis (published needs a source paper; generated stays labelled) [research:write] */
      createProjectsHypotheses: (id: string, b: C.HypothesisCreate, s?: Sig) => c.request<C.HypothesisOut>("POST", `/research/projects/${enc(id)}/hypotheses`, { body: b, signal: s }),
      /** POST /research/hypotheses/{hid}/status -- Change verification status (`verified` needs non-paper evidence + human; never self-promoted by agents) [research:write] */
      hypothesesStatus: (hid: string, b: C.HypothesisStatusIn, s?: Sig) => c.request<C.HypothesisOut>("POST", `/research/hypotheses/${enc(hid)}/status`, { body: b, signal: s }),
      /** POST /research/projects/{id}/review-request -- Send project findings to the review queue (collab) [research:write] */
      createProjectsReviewRequest: (id: string, s?: Sig) => c.request<C.ReviewRequestOut>("POST", `/research/projects/${enc(id)}/review-request`, { signal: s }),
    },
    researchReports: {
      /** POST /research/reports -- Generate report from stored records only [research:report] */
      createReport: (b: C.ReportCreate, s?: Sig) => c.request<C.ReportOut>("POST", `/research/reports`, { body: b, signal: s }),
      /** GET /research/reports -- List reports [research:read] */
      listReports: (q?: PageQ & { project_id?: QV }, s?: Sig) => c.get<Page<C.ReportListItem>>(`/research/reports`, q, s),
      /** GET /research/reports/{id} -- Get report [research:read] */
      getReport: (id: string, s?: Sig) => c.get<C.ReportOut>(`/research/reports/${enc(id)}`, undefined, s),
      /** GET /research/reports/{id}/export -- Download (raw): query format=md|pdf; integrity_failed reports are refused [research:report] */
      downloadReportsExport: (id: string, q?: { format?: QV }, s?: Sig) => download(c, `/research/reports/${enc(id)}/export`, q, s),
      /** POST /research/reports/{id}/check-citations -- Re-run citation integrity check [research:report] */
      reportsCheckCitations: (id: string, s?: Sig) => c.request<C.CitationCheckOut>("POST", `/research/reports/${enc(id)}/check-citations`, { signal: s }),
      /** DELETE /research/reports/{id} -- Delete report [research:report] */
      deleteReport: (id: string, s?: Sig) => c.request<void>("DELETE", `/research/reports/${enc(id)}`, { signal: s }),
    },
    documents: {
      /** POST /documents -- Ingest (async task documents.ingest); returns queued record [documents:write] */
      create: (b: C.DocIngestIn, key?: string, s?: Sig) => c.request<C.DocumentOut>("POST", `/documents`, { body: b, ...idem(key), signal: s }),
      /** GET /documents -- List documents [documents:read] */
      list: (q?: PageQ & { status?: QV; collection?: QV; q?: QV }, s?: Sig) => c.get<Page<C.DocumentOut>>(`/documents`, q, s),
      /** POST /documents/search -- Search chunks with citations (text is untrusted data) [documents:read] */
      search: (b: C.DocSearchIn, s?: Sig) => c.request<Array<C.DocHitOut>>("POST", `/documents/search`, { body: b, signal: s }),
      /** GET /documents/{id} -- Get document [documents:read] */
      get: (id: string, s?: Sig) => c.get<C.DocumentOut>(`/documents/${enc(id)}`, undefined, s),
      /** GET /documents/{id}/chunks -- Chunks [documents:read] */
      listChunks: (id: string, q?: PageQ, s?: Sig) => c.get<Page<C.ChunkOut>>(`/documents/${enc(id)}/chunks`, q, s),
      /** POST /documents/{id}/reingest -- Re-run pipeline (e.g. after embedding change) [documents:write] */
      reingest: (id: string, s?: Sig) => c.request<C.DocumentOut>("POST", `/documents/${enc(id)}/reingest`, { signal: s }),
      /** DELETE /documents/{id} -- Delete document + chunks + vectors [documents:write] */
      delete: (id: string, s?: Sig) => c.request<void>("DELETE", `/documents/${enc(id)}`, { signal: s }),
    },
    knowledgeGraph: {
      /** GET /knowledge-graph/entities -- List entities [knowledge:read] */
      listEntities: (q?: PageQ & { type?: QV; status?: QV; q?: QV }, s?: Sig) => c.get<Page<C.EntityOut>>(`/knowledge-graph/entities`, q, s),
      /** POST /knowledge-graph/entities -- Create entity [knowledge:write] */
      createEntity: (b: C.EntityCreate, s?: Sig) => c.request<C.EntityOut>("POST", `/knowledge-graph/entities`, { body: b, signal: s }),
      /** GET /knowledge-graph/entities/{id} -- Get entity [knowledge:read] */
      getEntity: (id: string, s?: Sig) => c.get<C.EntityOut>(`/knowledge-graph/entities/${enc(id)}`, undefined, s),
      /** PATCH /knowledge-graph/entities/{id} -- Edit entity [knowledge:write] */
      updateEntity: (id: string, b: C.EntityUpdate, s?: Sig) => c.request<C.EntityOut>("PATCH", `/knowledge-graph/entities/${enc(id)}`, { body: b, signal: s }),
      /** DELETE /knowledge-graph/entities/{id} -- Delete entity + incident edges [knowledge:write] */
      deleteEntity: (id: string, s?: Sig) => c.request<void>("DELETE", `/knowledge-graph/entities/${enc(id)}`, { signal: s }),
      /** GET /knowledge-graph/entities/{id}/neighbourhood -- Neighbourhood (depth<=3, capped) [knowledge:read] */
      getEntitiesNeighbourhood: (id: string, q?: PageQ & { depth?: QV }, s?: Sig) => c.get<C.NeighbourhoodOut>(`/knowledge-graph/entities/${enc(id)}/neighbourhood`, q, s),
      /** GET /knowledge-graph/relationships -- List relationships [knowledge:read] */
      listRelationships: (q?: PageQ & { type?: QV; entity_id?: QV }, s?: Sig) => c.get<Page<C.RelationshipOut>>(`/knowledge-graph/relationships`, q, s),
      /** POST /knowledge-graph/relationships -- Create relationship (evidence required) [knowledge:write] */
      createRelationship: (b: C.RelationshipCreate, s?: Sig) => c.request<C.RelationshipOut>("POST", `/knowledge-graph/relationships`, { body: b, signal: s }),
      /** DELETE /knowledge-graph/relationships/{id} -- Delete relationship [knowledge:write] */
      deleteRelationship: (id: string, s?: Sig) => c.request<void>("DELETE", `/knowledge-graph/relationships/${enc(id)}`, { signal: s }),
      /** GET /knowledge-graph/path -- Shortest path between entities [knowledge:read] */
      getPath: (q?: { source?: QV; target?: QV; max_depth?: QV }, s?: Sig) => c.get<C.PathOut>(`/knowledge-graph/path`, q, s),
      /** POST /knowledge-graph/extract -- Extract entities/relationships from memory/papers/text (rules; model only if a real provider exists) [knowledge:write] */
      extract: (b: C.ExtractIn, s?: Sig) => c.request<C.ExtractOut>("POST", `/knowledge-graph/extract`, { body: b, signal: s }),
      /** GET /knowledge-graph/export -- Graph for the UI (capped) [knowledge:read] */
      getExport: (q?: PageQ & { type?: QV }, s?: Sig) => c.get<C.GraphExportOut>(`/knowledge-graph/export`, q, s),
      /** GET /knowledge-graph/stats -- Counts [knowledge:read] */
      getStats: (s?: Sig) => c.get<C.GraphStatsOut>(`/knowledge-graph/stats`, undefined, s),
      /** GET /knowledge-graph/backends -- Backends (sql; neo4j = unavailable interface) [knowledge:read] */
      listBackends: (s?: Sig) => c.get<Array<C.GraphBackendOut>>(`/knowledge-graph/backends`, undefined, s),
    },
    consolidation: {
      /** POST /consolidation/runs -- Start a consolidation run (task); default dry_run [consolidation:manage] */
      runs: (b: C.consolidation_RunCreate, s?: Sig) => c.request<C.consolidation_RunOut>("POST", `/consolidation/runs`, { body: b, signal: s }),
      /** GET /consolidation/runs -- Run history [consolidation:read] */
      listRuns: (q?: PageQ & { kind?: QV; state?: QV }, s?: Sig) => c.get<Page<C.consolidation_RunOut>>(`/consolidation/runs`, q, s),
      /** GET /consolidation/runs/{id} -- Run detail [consolidation:read] */
      getRun: (id: string, s?: Sig) => c.get<C.consolidation_RunOut>(`/consolidation/runs/${enc(id)}`, undefined, s),
      /** GET /consolidation/duplicates -- Near-duplicate groups [consolidation:read] */
      listDuplicates: (q?: PageQ & { status?: QV }, s?: Sig) => c.get<Page<C.DuplicateGroupOut>>(`/consolidation/duplicates`, q, s),
      /** POST /consolidation/duplicates/{id}/decision -- Merge or dismiss (merge keeps provenance links) [consolidation:manage] */
      duplicatesDecision: (id: string, b: C.DuplicateDecisionIn, s?: Sig) => c.request<C.DuplicateGroupOut>("POST", `/consolidation/duplicates/${enc(id)}/decision`, { body: b, signal: s }),
      /** GET /consolidation/contradictions -- Detected contradictions with evidence [consolidation:read] */
      listContradictions: (q?: PageQ & { status?: QV }, s?: Sig) => c.get<Page<C.ContradictionOut>>(`/consolidation/contradictions`, q, s),
      /** POST /consolidation/contradictions/{id}/resolve -- Resolve/dismiss [consolidation:manage] */
      contradictionsResolve: (id: string, b: C.ContradictionResolveIn, s?: Sig) => c.request<C.ContradictionOut>("POST", `/consolidation/contradictions/${enc(id)}/resolve`, { body: b, signal: s }),
      /** GET /consolidation/poison-review -- Poisoning review queue [consolidation:read] */
      listPoisonReview: (q?: PageQ & { status?: QV }, s?: Sig) => c.get<Page<C.PoisonReviewItemOut>>(`/consolidation/poison-review`, q, s),
      /** POST /consolidation/poison-review/{id}/decision -- Release or purge [consolidation:manage] */
      poisonReviewDecision: (id: string, b: C.PoisonDecisionIn, s?: Sig) => c.request<C.PoisonReviewItemOut>("POST", `/consolidation/poison-review/${enc(id)}/decision`, { body: b, signal: s }),
      /** GET /consolidation/records/{record_id}/versions -- Record version history [consolidation:read] */
      listRecordsVersions: (record_id: string, s?: Sig) => c.get<Array<C.RecordVersionOut>>(`/consolidation/records/${enc(record_id)}/versions`, undefined, s),
    },
    learningValidation: {
      /** POST /learning/validation/candidates -- Validate a knowledge candidate (accept/reject with reasons) [learning:review] */
      createValidationCandidate: (b: C.CandidateIn, s?: Sig) => c.request<C.CandidateOut>("POST", `/learning/validation/candidates`, { body: b, signal: s }),
      /** GET /learning/validation/candidates -- List candidates [learning:read] */
      listValidationCandidates: (q?: PageQ & { status?: QV }, s?: Sig) => c.get<Page<C.CandidateOut>>(`/learning/validation/candidates`, q, s),
      /** GET /learning/validation/candidates/{id} -- Get candidate [learning:read] */
      getValidationCandidate: (id: string, s?: Sig) => c.get<C.CandidateOut>(`/learning/validation/candidates/${enc(id)}`, undefined, s),
      /** GET /learning/validation/stats -- Counts + top reject reasons [learning:read] */
      getValidationStats: (s?: Sig) => c.get<C.ValidationStatsOut>(`/learning/validation/stats`, undefined, s),
      /** GET /learning/validation/policy -- Validation policy [learning:read] */
      getValidationPolicy: (s?: Sig) => c.get<C.ValidationPolicyOut>(`/learning/validation/policy`, undefined, s),
      /** PUT /learning/validation/policy -- Update policy (audited) [learning:manage] */
      setValidationPolicy: (b: C.ValidationPolicyIn, s?: Sig) => c.request<C.ValidationPolicyOut>("PUT", `/learning/validation/policy`, { body: b, signal: s }),
      /** POST /learning/validation/leakage-check -- Train/validation/test leakage + eval-overlap detection [learning:review] */
      validationLeakageCheck: (b: C.LeakageIn, s?: Sig) => c.request<C.LeakageReport>("POST", `/learning/validation/leakage-check`, { body: b, signal: s }),
      /** POST /learning/validation/split -- Leakage-safe seeded split [learning:review] */
      validationSplit: (b: C.SplitIn, s?: Sig) => c.request<C.SplitOut>("POST", `/learning/validation/split`, { body: b, signal: s }),
    },
    learningSched: {
      /** GET /learning/jobs -- List jobs [learning:read] */
      listJobs: (s?: Sig) => c.get<Array<C.learning_sched_JobOut>>(`/learning/jobs`, undefined, s),
      /** POST /learning/jobs -- Create job [learning:manage] */
      createJob: (b: C.learning_sched_JobCreate, s?: Sig) => c.request<C.learning_sched_JobOut>("POST", `/learning/jobs`, { body: b, signal: s }),
      /** GET /learning/jobs/{id} -- Get job [learning:read] */
      getJob: (id: string, s?: Sig) => c.get<C.learning_sched_JobOut>(`/learning/jobs/${enc(id)}`, undefined, s),
      /** PATCH /learning/jobs/{id} -- Edit job [learning:manage] */
      updateJob: (id: string, b: C.JobUpdate, s?: Sig) => c.request<C.learning_sched_JobOut>("PATCH", `/learning/jobs/${enc(id)}`, { body: b, signal: s }),
      /** DELETE /learning/jobs/{id} -- Delete job (history kept) [learning:manage] */
      deleteJob: (id: string, s?: Sig) => c.request<void>("DELETE", `/learning/jobs/${enc(id)}`, { signal: s }),
      /** POST /learning/jobs/{id}/pause -- Pause [learning:manage] */
      jobsPause: (id: string, s?: Sig) => c.request<C.learning_sched_JobOut>("POST", `/learning/jobs/${enc(id)}/pause`, { signal: s }),
      /** POST /learning/jobs/{id}/resume -- Resume [learning:manage] */
      jobsResume: (id: string, s?: Sig) => c.request<C.learning_sched_JobOut>("POST", `/learning/jobs/${enc(id)}/resume`, { signal: s }),
      /** POST /learning/jobs/{id}/run-now -- Submit a run now through the task engine [learning:run] */
      jobsRunNow: (id: string, s?: Sig) => c.request<C.JobRunOut>("POST", `/learning/jobs/${enc(id)}/run-now`, { signal: s }),
      /** GET /learning/jobs/{id}/runs -- Run history of a job [learning:read] */
      listJobsRuns: (id: string, q?: PageQ, s?: Sig) => c.get<Page<C.JobRunOut>>(`/learning/jobs/${enc(id)}/runs`, q, s),
      /** GET /learning/runs -- All runs [learning:read] */
      listRuns: (q?: PageQ & { status?: QV }, s?: Sig) => c.get<Page<C.JobRunOut>>(`/learning/runs`, q, s),
      /** GET /learning/workflows -- Daily/weekly/monthly workflow definitions [learning:read] */
      listWorkflows: (s?: Sig) => c.get<Array<C.WorkflowDefOut>>(`/learning/workflows`, undefined, s),
      /** GET /learning/scheduler -- Scheduler status [learning:read] */
      getScheduler: (s?: Sig) => c.get<C.SchedulerStatusOut>(`/learning/scheduler`, undefined, s),
    },
    learningReports: {
      /** POST /learning/reports -- Generate report from real data (honest empty state) [learning:run] */
      createReport: (b: C.LearningReportCreate, s?: Sig) => c.request<C.LearningReportOut>("POST", `/learning/reports`, { body: b, signal: s }),
      /** GET /learning/reports -- List reports [learning:read] */
      listReports: (q?: PageQ & { period?: QV }, s?: Sig) => c.get<Page<C.LearningReportListItem>>(`/learning/reports`, q, s),
      /** GET /learning/reports/{id} -- Get report [learning:read] */
      getReport: (id: string, s?: Sig) => c.get<C.LearningReportOut>(`/learning/reports/${enc(id)}`, undefined, s),
      /** GET /learning/reports/{id}/export -- Markdown export (raw text/markdown) [learning:read] */
      downloadReportsExport: (id: string, s?: Sig) => download(c, `/learning/reports/${enc(id)}/export`, undefined, s),
    },
    evalBench: {
      /** GET /eval/suites -- Registered suites with availability [eval:read] */
      listSuites: (s?: Sig) => c.get<Array<C.SuiteOut>>(`/eval/suites`, undefined, s),
      /** POST /eval/suites/reload -- Re-scan datasets/evaluation [eval:manage] */
      suitesReload: (s?: Sig) => c.request<Array<C.SuiteOut>>("POST", `/eval/suites/reload`, { signal: s }),
      /** POST /eval/runs -- Start a benchmark run (task eval.run); scores only from executed items [eval:run] */
      runs: (b: C.EvalRunCreate, s?: Sig) => c.request<C.EvalRunOut>("POST", `/eval/runs`, { body: b, signal: s }),
      /** GET /eval/runs -- List runs [eval:read] */
      listRuns: (q?: PageQ & { state?: QV }, s?: Sig) => c.get<Page<C.EvalRunOut>>(`/eval/runs`, q, s),
      /** GET /eval/runs/{id} -- Get run [eval:read] */
      getRun: (id: string, s?: Sig) => c.get<C.EvalRunOut>(`/eval/runs/${enc(id)}`, undefined, s),
      /** GET /eval/runs/{id}/items -- Per-item results [eval:read] */
      listRunsItems: (id: string, q?: PageQ & { suite_key?: QV; verdict?: QV }, s?: Sig) => c.get<Page<C.EvalItemOut>>(`/eval/runs/${enc(id)}/items`, q, s),
      /** POST /eval/runs/{id}/cancel -- Cancel run [eval:run] */
      runsCancel: (id: string, s?: Sig) => c.request<C.EvalRunOut>("POST", `/eval/runs/${enc(id)}/cancel`, { signal: s }),
      /** POST /eval/compare -- Compare two runs [eval:read] */
      compare: (b: C.eval_bench_CompareRunsIn, s?: Sig) => c.request<C.eval_bench_CompareRunsOut>("POST", `/eval/compare`, { body: b, signal: s }),
      /** POST /eval/baselines -- Pin a run as a stable baseline [eval:manage] */
      createBaseline: (b: C.BaselineCreate, s?: Sig) => c.request<C.BaselineOut>("POST", `/eval/baselines`, { body: b, signal: s }),
      /** GET /eval/baselines -- List baselines [eval:read] */
      listBaselines: (s?: Sig) => c.get<Array<C.BaselineOut>>(`/eval/baselines`, undefined, s),
      /** POST /eval/gate -- Regression gate: candidate run vs baseline [eval:run] */
      gate: (b: C.GateIn, s?: Sig) => c.request<C.GateOut>("POST", `/eval/gate`, { body: b, signal: s }),
    },
    evoPipeline: {
      /** GET /evolution/observations -- Observations derived from real failures/low scores [evolution:read] */
      listObservations: (q?: PageQ & { source?: QV }, s?: Sig) => c.get<Page<C.ObservationOut>>(`/evolution/observations`, q, s),
      /** POST /evolution/observations/scan -- Scan real task/tool/eval/agent records for new observations [evolution:propose] */
      observationsScan: (b: C.evo_pipeline_ScanIn, s?: Sig) => c.request<C.evo_pipeline_ScanOut>("POST", `/evolution/observations/scan`, { body: b, signal: s }),
      /** GET /evolution/proposals -- List proposals [evolution:read] */
      listProposals: (q?: PageQ & { stage?: QV; kind?: QV }, s?: Sig) => c.get<Page<C.evo_pipeline_ProposalOut>>(`/evolution/proposals`, q, s),
      /** POST /evolution/proposals -- Create proposal from observations (code kind = sandbox only) [evolution:propose] */
      createProposal: (b: C.evo_pipeline_ProposalCreate, s?: Sig) => c.request<C.evo_pipeline_ProposalOut>("POST", `/evolution/proposals`, { body: b, signal: s }),
      /** GET /evolution/proposals/{id} -- Get proposal [evolution:read] */
      getProposal: (id: string, s?: Sig) => c.get<C.evo_pipeline_ProposalOut>(`/evolution/proposals/${enc(id)}`, undefined, s),
      /** POST /evolution/proposals/{id}/advance -- Advance one stage (gate enforced; approval/deployment stages not reachable here) [evolution:propose] */
      proposalsAdvance: (id: string, b: C.evo_pipeline_AdvanceIn, s?: Sig) => c.request<C.evo_pipeline_ProposalOut>("POST", `/evolution/proposals/${enc(id)}/advance`, { body: b, signal: s }),
      /** POST /evolution/proposals/{id}/experiment -- Run baseline+candidate benchmarks (eval tasks) [evolution:propose] */
      proposalsExperiment: (id: string, b: C.ExperimentIn, s?: Sig) => c.request<C.evo_pipeline_ProposalOut>("POST", `/evolution/proposals/${enc(id)}/experiment`, { body: b, signal: s }),
      /** POST /evolution/proposals/{id}/sandbox -- Code candidates: run in the sandbox ONLY [evolution:propose] */
      createProposalsSandbox: (id: string, b: C.SandboxRunIn, s?: Sig) => c.request<C.SandboxRunOut>("POST", `/evolution/proposals/${enc(id)}/sandbox`, { body: b, signal: s }),
      /** POST /evolution/proposals/{id}/security-review -- Record security review (reviewer != proposer) [evolution:review] */
      proposalsSecurityReview: (id: string, b: C.SecurityReviewIn, s?: Sig) => c.request<C.evo_pipeline_ProposalOut>("POST", `/evolution/proposals/${enc(id)}/security-review`, { body: b, signal: s }),
      /** POST /evolution/proposals/{id}/approve -- Approve with bound security approval (approver != proposer) [evolution:approve] */
      proposalsApprove: (id: string, b: C.ApproveIn, s?: Sig) => c.request<C.evo_pipeline_ProposalOut>("POST", `/evolution/proposals/${enc(id)}/approve`, { body: b, signal: s }),
      /** POST /evolution/proposals/{id}/reject -- Reject [evolution:review] */
      proposalsReject: (id: string, b: C.RejectIn, s?: Sig) => c.request<C.evo_pipeline_ProposalOut>("POST", `/evolution/proposals/${enc(id)}/reject`, { body: b, signal: s }),
      /** GET /evolution/proposals/{id}/evidence -- Evidence record (real eval/sandbox/security data) [evolution:read] */
      getProposalsEvidence: (id: string, s?: Sig) => c.get<C.EvidenceOut>(`/evolution/proposals/${enc(id)}/evidence`, undefined, s),
    },
    evoRelease: {
      /** POST /evolution/releases -- Start staged release of an APPROVED prompt/config/routing candidate [evolution:release] */
      createReleases: (b: C.ReleaseCreate, s?: Sig) => c.request<C.ReleaseOut>("POST", `/evolution/releases`, { body: b, signal: s }),
      /** GET /evolution/releases -- Deployment history [evolution:read] */
      listReleases: (q?: PageQ & { status?: QV }, s?: Sig) => c.get<Page<C.ReleaseOut>>(`/evolution/releases`, q, s),
      /** GET /evolution/releases/{id} -- Get release [evolution:read] */
      getReleases: (id: string, s?: Sig) => c.get<C.ReleaseOut>(`/evolution/releases/${enc(id)}`, undefined, s),
      /** POST /evolution/releases/{id}/advance -- Advance to the next stage (blocked while regression detected) [evolution:release] */
      releasesAdvance: (id: string, b: C.AdvanceStageIn, s?: Sig) => c.request<C.ReleaseOut>("POST", `/evolution/releases/${enc(id)}/advance`, { body: b, signal: s }),
      /** POST /evolution/releases/{id}/rollback -- Manual rollback to the previous config version [evolution:rollback] */
      releasesRollback: (id: string, b: C.RollbackIn, s?: Sig) => c.request<C.ReleaseOut>("POST", `/evolution/releases/${enc(id)}/rollback`, { body: b, signal: s }),
      /** GET /evolution/releases/{id}/monitor -- Monitoring data (real metrics; insufficient_data when too few samples) [evolution:read] */
      getReleasesMonitor: (id: string, s?: Sig) => c.get<C.MonitorOut>(`/evolution/releases/${enc(id)}/monitor`, undefined, s),
      /** POST /evolution/releases/{id}/check -- Run regression check now (may auto-rollback) [evolution:release] */
      releasesCheck: (id: string, s?: Sig) => c.request<C.MonitorOut>("POST", `/evolution/releases/${enc(id)}/check`, { signal: s }),
      /** GET /evolution/releases/{id}/events -- Release events [evolution:read] */
      listReleasesEvents: (id: string, s?: Sig) => c.get<Array<C.DeploymentEventOut>>(`/evolution/releases/${enc(id)}/events`, undefined, s),
      /** GET /evolution/config -- Active config versions per target [evolution:read] */
      listConfig: (s?: Sig) => c.get<Array<C.ConfigVersionOut>>(`/evolution/config`, undefined, s),
      /** GET /evolution/config/history -- All config versions [evolution:read] */
      listConfigHistory: (q?: PageQ & { target?: QV }, s?: Sig) => c.get<Page<C.ConfigVersionOut>>(`/evolution/config/history`, q, s),
    },
    training: {
      /** GET /training/trainers -- Trainer plugins (GPU trainers = unavailable) [training:read] */
      listTrainers: (s?: Sig) => c.get<Array<C.TrainerOut>>(`/training/trainers`, undefined, s),
      /** POST /training/datasets -- Register + validate dataset (provenance, licence, dedup) [training:run] */
      createDataset: (b: C.training_DatasetCreate, s?: Sig) => c.request<C.training_DatasetOut>("POST", `/training/datasets`, { body: b, signal: s }),
      /** GET /training/datasets -- List datasets [training:read] */
      listDatasets: (q?: PageQ, s?: Sig) => c.get<Page<C.training_DatasetOut>>(`/training/datasets`, q, s),
      /** GET /training/datasets/{id} -- Get dataset [training:read] */
      getDataset: (id: string, s?: Sig) => c.get<C.training_DatasetOut>(`/training/datasets/${enc(id)}`, undefined, s),
      /** POST /training/datasets/{id}/split -- Leakage-checked split [training:run] */
      datasetsSplit: (id: string, b: C.SplitDatasetIn, s?: Sig) => c.request<C.training_DatasetOut>("POST", `/training/datasets/${enc(id)}/split`, { body: b, signal: s }),
      /** POST /training/jobs -- Start training job (task training.run) [training:run] */
      jobs: (b: C.training_JobCreate, s?: Sig) => c.request<C.training_JobOut>("POST", `/training/jobs`, { body: b, signal: s }),
      /** GET /training/jobs -- List jobs [training:read] */
      listJobs: (q?: PageQ & { state?: QV }, s?: Sig) => c.get<Page<C.training_JobOut>>(`/training/jobs`, q, s),
      /** GET /training/jobs/{id} -- Get job [training:read] */
      getJob: (id: string, s?: Sig) => c.get<C.training_JobOut>(`/training/jobs/${enc(id)}`, undefined, s),
      /** GET /training/jobs/{id}/checkpoints -- Checkpoints [training:read] */
      listJobsCheckpoints: (id: string, s?: Sig) => c.get<Array<C.training_CheckpointOut>>(`/training/jobs/${enc(id)}/checkpoints`, undefined, s),
      /** POST /training/jobs/{id}/cancel -- Cancel job [training:run] */
      jobsCancel: (id: string, s?: Sig) => c.request<C.training_JobOut>("POST", `/training/jobs/${enc(id)}/cancel`, { signal: s }),
      /** GET /training/models -- Model version registry [training:read] */
      listModels: (q?: PageQ & { name?: QV; stage?: QV }, s?: Sig) => c.get<Page<C.ModelVersionOut>>(`/training/models`, q, s),
      /** GET /training/models/{id} -- Get model version [training:read] */
      getModel: (id: string, s?: Sig) => c.get<C.ModelVersionOut>(`/training/models/${enc(id)}`, undefined, s),
      /** POST /training/models/{id}/stage -- Change stage (`active` needs bound approval; registry pointer only) [training:manage] */
      modelsStage: (id: string, b: C.StageChangeIn, s?: Sig) => c.request<C.ModelVersionOut>("POST", `/training/models/${enc(id)}/stage`, { body: b, signal: s }),
      /** POST /training/models/{id}/compare -- Compare two versions [training:read] */
      modelsCompare: (id: string, b: C.CompareModelsIn, s?: Sig) => c.request<C.CompareModelsOut>("POST", `/training/models/${enc(id)}/compare`, { body: b, signal: s }),
      /** POST /training/models/{id}/regression-test -- Regression test vs the previous version [training:manage] */
      modelsRegressionTest: (id: string, s?: Sig) => c.request<C.RegressionOut>("POST", `/training/models/${enc(id)}/regression-test`, { signal: s }),
      /** POST /training/models/{id}/rollback -- Make this version the active one again (needs bound approval) [training:manage] */
      modelsRollback: (id: string, b: C.StageChangeIn, s?: Sig) => c.request<C.RollbackOut>("POST", `/training/models/${enc(id)}/rollback`, { body: b, signal: s }),
    },
    experiments: {
      /** POST /experiments -- Register experiment [experiments:write] */
      create: (b: C.ExperimentCreate, s?: Sig) => c.request<C.ExperimentOut>("POST", `/experiments`, { body: b, signal: s }),
      /** GET /experiments -- List experiments [experiments:read] */
      list: (q?: PageQ & { status?: QV; q?: QV }, s?: Sig) => c.get<Page<C.ExperimentOut>>(`/experiments`, q, s),
      /** GET /experiments/progress -- Dashboard counts (completed/ongoing/failed/reproducible) [experiments:read] */
      getProgress: (s?: Sig) => c.get<C.ProgressOut>(`/experiments/progress`, undefined, s),
      /** GET /experiments/datasets -- Datasets [experiments:read] */
      listDatasets: (s?: Sig) => c.get<Array<C.experiments_DatasetOut>>(`/experiments/datasets`, undefined, s),
      /** POST /experiments/datasets -- Create dataset [experiments:write] */
      createDataset: (b: C.experiments_DatasetCreate, s?: Sig) => c.request<C.experiments_DatasetOut>("POST", `/experiments/datasets`, { body: b, signal: s }),
      /** GET /experiments/datasets/{id}/versions -- Dataset versions [experiments:read] */
      listDatasetsVersions: (id: string, s?: Sig) => c.get<Array<C.DatasetVersionOut>>(`/experiments/datasets/${enc(id)}/versions`, undefined, s),
      /** POST /experiments/datasets/{id}/versions -- Add immutable dataset version [experiments:write] */
      createDatasetsVersion: (id: string, b: C.DatasetVersionCreate, s?: Sig) => c.request<C.DatasetVersionOut>("POST", `/experiments/datasets/${enc(id)}/versions`, { body: b, signal: s }),
      /** GET /experiments/runs/{run_id} -- Get run [experiments:read] */
      getRun: (run_id: string, s?: Sig) => c.get<C.experiments_RunOut>(`/experiments/runs/${enc(run_id)}`, undefined, s),
      /** GET /experiments/runs/{run_id}/reproduction -- Reproduction check vs original run [experiments:read] */
      getRunsReproduction: (run_id: string, s?: Sig) => c.get<C.ReproductionCheckOut>(`/experiments/runs/${enc(run_id)}/reproduction`, undefined, s),
      /** GET /experiments/{id} -- Get experiment [experiments:read] */
      get: (id: string, s?: Sig) => c.get<C.ExperimentOut>(`/experiments/${enc(id)}`, undefined, s),
      /** PATCH /experiments/{id} -- Edit (draft only; completed = immutable 409) [experiments:write] */
      update: (id: string, b: C.ExperimentUpdate, s?: Sig) => c.request<C.ExperimentOut>("PATCH", `/experiments/${enc(id)}`, { body: b, signal: s }),
      /** POST /experiments/{id}/runs -- Run (task experiments.run); results only from the executor [experiments:run] */
      runs: (id: string, b: C.experiments_RunCreate, s?: Sig) => c.request<C.experiments_RunOut>("POST", `/experiments/${enc(id)}/runs`, { body: b, signal: s }),
      /** GET /experiments/{id}/runs -- Runs of an experiment [experiments:read] */
      listRuns: (id: string, s?: Sig) => c.get<Array<C.experiments_RunOut>>(`/experiments/${enc(id)}/runs`, undefined, s),
      /** POST /experiments/{id}/complete -- Complete with conclusion + limitations (immutable afterwards) [experiments:run] */
      complete: (id: string, b: C.CompleteIn, s?: Sig) => c.request<C.ExperimentOut>("POST", `/experiments/${enc(id)}/complete`, { body: b, signal: s }),
      /** POST /experiments/{id}/reproduce -- Re-run with same seed/config and compare [experiments:run] */
      reproduce: (id: string, s?: Sig) => c.request<C.ReproduceOut>("POST", `/experiments/${enc(id)}/reproduce`, { signal: s }),
    },
    discovery: {
      /** POST /discovery/projects -- Start discovery lifecycle (task discovery.run) with review gates [discovery:run] */
      createProject: (b: C.DiscoveryCreate, s?: Sig) => c.request<C.discovery_DiscoveryOut>("POST", `/discovery/projects`, { body: b, signal: s }),
      /** GET /discovery/projects -- List [discovery:read] */
      listProjects: (q?: PageQ & { status?: QV }, s?: Sig) => c.get<Page<C.discovery_DiscoveryOut>>(`/discovery/projects`, q, s),
      /** GET /discovery/projects/{id} -- Get [discovery:read] */
      getProject: (id: string, s?: Sig) => c.get<C.discovery_DiscoveryOut>(`/discovery/projects/${enc(id)}`, undefined, s),
      /** GET /discovery/projects/{id}/stages -- Stage records [discovery:read] */
      listProjectsStages: (id: string, s?: Sig) => c.get<Array<C.StageOut>>(`/discovery/projects/${enc(id)}/stages`, undefined, s),
      /** GET /discovery/projects/{id}/findings -- Findings with evidence links [discovery:read] */
      listProjectsFindings: (id: string, s?: Sig) => c.get<Array<C.FindingOut>>(`/discovery/projects/${enc(id)}/findings`, undefined, s),
      /** POST /discovery/projects/{id}/gates/{stage}/decide -- Decide a human review gate [discovery:review] */
      projectsGatesDecide: (id: string, stage: string, b: C.GateDecisionIn, s?: Sig) => c.request<C.discovery_DiscoveryOut>("POST", `/discovery/projects/${enc(id)}/gates/${enc(stage)}/decide`, { body: b, signal: s }),
      /** POST /discovery/projects/{id}/cancel -- Cancel [discovery:run] */
      projectsCancel: (id: string, s?: Sig) => c.request<C.discovery_DiscoveryOut>("POST", `/discovery/projects/${enc(id)}/cancel`, { signal: s }),
    },
    sandbox: {
      /** GET /sandbox/capabilities -- Backends, guarantees AND non-guarantees [sandbox:read] */
      getCapabilities: (s?: Sig) => c.get<C.SandboxCapabilitiesOut>(`/sandbox/capabilities`, undefined, s),
      /** POST /sandbox/analyze -- Static analysis only (ruff/bandit/builtin); no execution [sandbox:run] */
      analyze: (b: C.AnalyzeIn, s?: Sig) => c.request<C.StaticAnalysisOut>("POST", `/sandbox/analyze`, { body: b, signal: s }),
      /** POST /sandbox/runs -- Run code in the sandbox (policy `sandbox.run.<purpose>`; strict isolation refused when unattainable) [sandbox:run] */
      createRun: (b: C.SandboxRunIn, s?: Sig) => c.request<C.SandboxRunOut>("POST", `/sandbox/runs`, { body: b, signal: s }),
      /** GET /sandbox/runs -- List runs [sandbox:read] */
      listRuns: (q?: PageQ & { status?: QV; purpose?: QV }, s?: Sig) => c.get<Page<C.SandboxRunOut>>(`/sandbox/runs`, q, s),
      /** GET /sandbox/runs/{id} -- Get run with logs [sandbox:read] */
      getRun: (id: string, s?: Sig) => c.get<C.SandboxRunOut>(`/sandbox/runs/${enc(id)}`, undefined, s),
      /** GET /sandbox/runs/{id}/artifacts -- Artifacts [sandbox:read] */
      listRunsArtifacts: (id: string, s?: Sig) => c.get<Array<C.SandboxArtifactOut>>(`/sandbox/runs/${enc(id)}/artifacts`, undefined, s),
      /** GET /sandbox/runs/{id}/artifacts/{name} -- Download artifact (raw, attachment, nosniff) [sandbox:read] */
      downloadRunsArtifacts: (id: string, name: string, s?: Sig) => download(c, `/sandbox/runs/${enc(id)}/artifacts/${enc(name)}`, undefined, s),
      /** DELETE /sandbox/runs/{id} -- Delete run + artifacts [sandbox:manage] */
      deleteRun: (id: string, s?: Sig) => c.request<void>("DELETE", `/sandbox/runs/${enc(id)}`, { signal: s }),
    },
    simCore: {
      /** GET /simulation/status -- Engine status (mode=simulation; MuJoCo/Isaac unavailable) [sim:read] */
      getStatus: (s?: Sig) => c.get<C.SimEngineStatusOut>(`/simulation/status`, undefined, s),
      /** POST /simulation/scenarios -- Create scenario (assumptions + validation notes required) [sim:run] */
      createScenario: (b: C.ScenarioCreate, s?: Sig) => c.request<C.ScenarioOut>("POST", `/simulation/scenarios`, { body: b, signal: s }),
      /** GET /simulation/scenarios -- List scenarios [sim:read] */
      listScenarios: (q?: PageQ & { domain?: QV; q?: QV }, s?: Sig) => c.get<Page<C.ScenarioOut>>(`/simulation/scenarios`, q, s),
      /** POST /simulation/scenarios/validate -- Validate without saving [sim:read] */
      scenariosValidate: (b: C.ScenarioCreate, s?: Sig) => c.request<C.ValidateScenarioOut>("POST", `/simulation/scenarios/validate`, { body: b, signal: s }),
      /** GET /simulation/scenarios/{id} -- Get scenario [sim:read] */
      getScenario: (id: string, s?: Sig) => c.get<C.ScenarioOut>(`/simulation/scenarios/${enc(id)}`, undefined, s),
      /** PATCH /simulation/scenarios/{id} -- Edit scenario (bumps version) [sim:run] */
      updateScenario: (id: string, b: C.ScenarioUpdate, s?: Sig) => c.request<C.ScenarioOut>("PATCH", `/simulation/scenarios/${enc(id)}`, { body: b, signal: s }),
      /** DELETE /simulation/scenarios/{id} -- Delete scenario (runs keep their copy) [sim:manage] */
      deleteScenario: (id: string, s?: Sig) => c.request<void>("DELETE", `/simulation/scenarios/${enc(id)}`, { signal: s }),
      /** POST /simulation/scenarios/{id}/runs -- Run (seeded, reproducible) [sim:run] */
      createScenariosRun: (id: string, b: C.SimRunCreate, s?: Sig) => c.request<C.SimRunOut>("POST", `/simulation/scenarios/${enc(id)}/runs`, { body: b, signal: s }),
      /** GET /simulation/runs -- Run history [sim:read] */
      listRuns: (q?: PageQ & { scenario_id?: QV; domain?: QV; state?: QV }, s?: Sig) => c.get<Page<C.SimRunOut>>(`/simulation/runs`, q, s),
      /** POST /simulation/runs/compare -- Compare runs [sim:read] */
      runsCompare: (b: C.sim_core_CompareRunsIn, s?: Sig) => c.request<C.sim_core_CompareRunsOut>("POST", `/simulation/runs/compare`, { body: b, signal: s }),
      /** GET /simulation/runs/{id} -- Get run [sim:read] */
      getRun: (id: string, s?: Sig) => c.get<C.SimRunOut>(`/simulation/runs/${enc(id)}`, undefined, s),
      /** GET /simulation/runs/{id}/series -- Time series / tables of a run [sim:read] */
      getRunsSeries: (id: string, s?: Sig) => c.get<unknown>(`/simulation/runs/${enc(id)}/series`, undefined, s),
      /** GET /simulation/runs/{id}/export -- Export CSV/JSON (raw): query format=csv|json [sim:read] */
      downloadRunsExport: (id: string, q?: { format?: QV }, s?: Sig) => download(c, `/simulation/runs/${enc(id)}/export`, q, s),
    },
    simDomains: {
      /** GET /simulation/domains -- Domain plugins with parameters + documented assumptions [sim:read] */
      listDomains: (s?: Sig) => c.get<Array<C.SimDomainOut>>(`/simulation/domains`, undefined, s),
      /** GET /simulation/domains/{name} -- One domain [sim:read] */
      getDomain: (name: string, s?: Sig) => c.get<C.SimDomainOut>(`/simulation/domains/${enc(name)}`, undefined, s),
    },
    innovation: {
      /** POST /innovation/ideas -- Create idea [innovation:write] */
      createIdea: (b: C.IdeaCreate, s?: Sig) => c.request<C.IdeaOut>("POST", `/innovation/ideas`, { body: b, signal: s }),
      /** GET /innovation/ideas -- List ideas [innovation:read] */
      listIdeas: (q?: PageQ & { stage?: QV; q?: QV }, s?: Sig) => c.get<Page<C.IdeaOut>>(`/innovation/ideas`, q, s),
      /** GET /innovation/ideas/{id} -- Get idea [innovation:read] */
      getIdea: (id: string, s?: Sig) => c.get<C.IdeaOut>(`/innovation/ideas/${enc(id)}`, undefined, s),
      /** POST /innovation/ideas/{id}/advance -- Advance a stage (gates enforced; `human_review`->`approved_release` is not reachable here) [innovation:write] */
      ideasAdvance: (id: string, b: C.innovation_AdvanceIn, s?: Sig) => c.request<C.IdeaOut>("POST", `/innovation/ideas/${enc(id)}/advance`, { body: b, signal: s }),
      /** POST /innovation/ideas/{id}/artifacts -- Add artifact [innovation:write] */
      createIdeasArtifact: (id: string, b: C.ArtifactCreate, s?: Sig) => c.request<C.ArtifactOut>("POST", `/innovation/ideas/${enc(id)}/artifacts`, { body: b, signal: s }),
      /** GET /innovation/ideas/{id}/artifacts -- Artifacts [innovation:read] */
      listIdeasArtifacts: (id: string, s?: Sig) => c.get<Array<C.ArtifactOut>>(`/innovation/ideas/${enc(id)}/artifacts`, undefined, s),
      /** GET /innovation/artifacts/{artifact_id}/content -- Artifact content (raw text/plain, nosniff) [innovation:read] */
      downloadArtifactsContent: (artifact_id: string, s?: Sig) => download(c, `/innovation/artifacts/${enc(artifact_id)}/content`, undefined, s),
      /** POST /innovation/ideas/{id}/prototype-run -- Run a code artifact (+tests) via the SANDBOX contract only [innovation:write] */
      createIdeasPrototypeRun: (id: string, b: C.PrototypeRunIn, s?: Sig) => c.request<C.SandboxRunOut>("POST", `/innovation/ideas/${enc(id)}/prototype-run`, { body: b, signal: s }),
      /** POST /innovation/ideas/{id}/review -- Human review decision (reviewer != creator; approve records a release record, deploys nothing) [innovation:approve] */
      ideasReview: (id: string, b: C.ReviewDecisionIn, s?: Sig) => c.request<C.IdeaOut>("POST", `/innovation/ideas/${enc(id)}/review`, { body: b, signal: s }),
      /** GET /innovation/ideas/{id}/release-record -- Release record (if approved) [innovation:read] */
      getIdeasReleaseRecord: (id: string, s?: Sig) => c.get<C.ReleaseRecordOut>(`/innovation/ideas/${enc(id)}/release-record`, undefined, s),
    },
    quantum: {
      /** GET /quantum/capabilities -- Capabilities (always labelled simulation) [quantum:read] */
      getCapabilities: (s?: Sig) => c.get<C.QuantumCapabilitiesOut>(`/quantum/capabilities`, undefined, s),
      /** POST /quantum/circuits -- Save a validated circuit [quantum:run] */
      createCircuit: (b: C.CircuitCreate, s?: Sig) => c.request<C.quantum_CircuitOut>("POST", `/quantum/circuits`, { body: b, signal: s }),
      /** GET /quantum/circuits -- List circuits [quantum:read] */
      listCircuits: (q?: PageQ, s?: Sig) => c.get<Page<C.quantum_CircuitOut>>(`/quantum/circuits`, q, s),
      /** GET /quantum/circuits/{id} -- Get circuit [quantum:read] */
      getCircuit: (id: string, s?: Sig) => c.get<C.quantum_CircuitOut>(`/quantum/circuits/${enc(id)}`, undefined, s),
      /** DELETE /quantum/circuits/{id} -- Delete circuit [quantum:manage] */
      deleteCircuit: (id: string, s?: Sig) => c.request<void>("DELETE", `/quantum/circuits/${enc(id)}`, { signal: s }),
      /** POST /quantum/jobs -- Submit simulator job (seeded; sync for small circuits) [quantum:run] */
      createJob: (b: C.QuantumJobCreate, s?: Sig) => c.request<C.QuantumJobOut>("POST", `/quantum/jobs`, { body: b, signal: s }),
      /** GET /quantum/jobs -- Job history [quantum:read] */
      listJobs: (q?: PageQ & { state?: QV }, s?: Sig) => c.get<Page<C.QuantumJobOut>>(`/quantum/jobs`, q, s),
      /** GET /quantum/jobs/{id} -- Get job + result [quantum:read] */
      getJob: (id: string, s?: Sig) => c.get<C.QuantumJobOut>(`/quantum/jobs/${enc(id)}`, undefined, s),
      /** POST /quantum/jobs/{id}/cancel -- Cancel a queued/running job [quantum:run] */
      jobsCancel: (id: string, s?: Sig) => c.request<C.QuantumJobOut>("POST", `/quantum/jobs/${enc(id)}/cancel`, { signal: s }),
    },
    quantumProviders: {
      /** GET /quantum/providers -- Providers (numpy, qiskit-aer, IBM = unavailable w/o credentials) [quantum:read] */
      listProviders: (s?: Sig) => c.get<Array<C.quantum_providers_ProviderOut>>(`/quantum/providers`, undefined, s),
      /** POST /quantum/providers/crosscheck -- Cross-check numpy vs qiskit-aer on a circuit [quantum:run] */
      providersCrosscheck: (b: C.CrossCheckIn, s?: Sig) => c.request<C.CrossCheckOut>("POST", `/quantum/providers/crosscheck`, { body: b, signal: s }),
      /** GET /quantum/providers/{name}/capabilities -- Hardware/capability check [quantum:read] */
      getProvidersCapabilities: (name: string, s?: Sig) => c.get<C.ProviderCapabilityOut>(`/quantum/providers/${enc(name)}/capabilities`, undefined, s),
      /** POST /quantum/vqe/demo -- Hybrid VQE-style demo minimiser (simulation) [quantum:run] */
      vqeDemo: (b: C.VqeIn, s?: Sig) => c.request<C.VqeOut>("POST", `/quantum/vqe/demo`, { body: b, signal: s }),
    },
    cognitive: {
      /** GET /cognitive/self-assessment -- Self-assessment from real eval/feedback records (empty when none) [cognitive:read] */
      getSelfAssessment: (s?: Sig) => c.get<C.SelfAssessmentOut>(`/cognitive/self-assessment`, undefined, s),
      /** POST /cognitive/uncertainty -- Heuristic uncertainty estimate (labelled) [cognitive:run] */
      uncertainty: (b: C.UncertaintyIn, s?: Sig) => c.request<C.UncertaintyOut>("POST", `/cognitive/uncertainty`, { body: b, signal: s }),
      /** GET /cognitive/calibration -- ECE/reliability from graded records [cognitive:read] */
      getCalibration: (s?: Sig) => c.get<C.CalibrationOut>(`/cognitive/calibration`, undefined, s),
      /** POST /cognitive/knowledge-limits -- What the knowledge base can/cannot answer [cognitive:run] */
      knowledgeLimits: (b: C.KnowledgeLimitIn, s?: Sig) => c.request<C.KnowledgeLimitOut>("POST", `/cognitive/knowledge-limits`, { body: b, signal: s }),
      /** POST /cognitive/trace-summary -- Reasoning-trace SUMMARY of a run/task (never raw chain of thought) [cognitive:run] */
      traceSummary: (b: C.TraceSummaryIn, s?: Sig) => c.request<C.TraceSummaryOut>("POST", `/cognitive/trace-summary`, { body: b, signal: s }),
      /** GET /cognitive/errors -- Recognised errors from real failures [cognitive:read] */
      listErrors: (q?: PageQ, s?: Sig) => c.get<Array<C.RecognisedError>>(`/cognitive/errors`, q, s),
      /** GET /cognitive/research-registry -- BCI/neural/cognitive-modelling registry (experimental, no hardware) [cognitive:read] */
      listResearchRegistry: (s?: Sig) => c.get<Array<C.ResearchEntryOut>>(`/cognitive/research-registry`, undefined, s),
      /** POST /cognitive/research-registry -- Add registry entry [cognitive:run] */
      createResearchRegistry: (b: C.ResearchEntryCreate, s?: Sig) => c.request<C.ResearchEntryOut>("POST", `/cognitive/research-registry`, { body: b, signal: s }),
    },
    robotics: {
      /** GET /robotics/adapters -- Adapters (real = unavailable; simulated labelled) [robotics:read] */
      listAdapters: (s?: Sig) => c.get<Array<C.AdapterOut>>(`/robotics/adapters`, undefined, s),
      /** GET /robotics/profiles -- Robot profiles [robotics:read] */
      listProfiles: (s?: Sig) => c.get<Array<C.ProfileOut>>(`/robotics/profiles`, undefined, s),
      /** POST /robotics/profiles -- Create profile [robotics:manage] */
      createProfile: (b: C.ProfileCreate, s?: Sig) => c.request<C.ProfileOut>("POST", `/robotics/profiles`, { body: b, signal: s }),
      /** GET /robotics/devices -- Devices [robotics:read] */
      listDevices: (s?: Sig) => c.get<Array<C.DeviceOut>>(`/robotics/devices`, undefined, s),
      /** POST /robotics/devices -- Register device (real adapters -> 503 unavailable) [robotics:manage] */
      createDevice: (b: C.DeviceCreate, s?: Sig) => c.request<C.DeviceOut>("POST", `/robotics/devices`, { body: b, signal: s }),
      /** GET /robotics/devices/{id} -- Get device [robotics:read] */
      getDevice: (id: string, s?: Sig) => c.get<C.DeviceOut>(`/robotics/devices/${enc(id)}`, undefined, s),
      /** DELETE /robotics/devices/{id} -- Remove device [robotics:manage] */
      deleteDevice: (id: string, s?: Sig) => c.request<void>("DELETE", `/robotics/devices/${enc(id)}`, { signal: s }),
      /** GET /robotics/devices/{id}/state -- Device state [robotics:read] */
      getDevicesState: (id: string, s?: Sig) => c.get<Record<string, unknown>>(`/robotics/devices/${enc(id)}/state`, undefined, s),
      /** POST /robotics/devices/{id}/commands -- Issue command: HIGH risk, bound approval required (409 approval_required) [robotics:actuate] */
      createDevicesCommand: (id: string, b: C.CommandIn, s?: Sig) => c.request<C.CommandOut>("POST", `/robotics/devices/${enc(id)}/commands`, { body: b, signal: s }),
      /** GET /robotics/devices/{id}/commands -- Command log [robotics:read] */
      listDevicesCommands: (id: string, q?: PageQ & { status?: QV }, s?: Sig) => c.get<Page<C.CommandOut>>(`/robotics/devices/${enc(id)}/commands`, q, s),
    },
    coreAuth: {
      /** GET /auth/mfa -- Own MFA status */
      getMfa: (s?: Sig) => c.get<C.MfaStatusOut>(`/auth/mfa`, undefined, s),
      /** POST /auth/mfa/enroll -- Begin TOTP enrolment (inactive until verified) */
      createMfaEnroll: (s?: Sig) => c.request<C.MfaEnrollOut>("POST", `/auth/mfa/enroll`, { signal: s }),
      /** POST /auth/mfa/verify -- Verify first code -> MFA enabled; returns recovery codes once */
      mfaVerify: (b: C.MfaVerifyIn, s?: Sig) => c.request<C.MfaVerifyOut>("POST", `/auth/mfa/verify`, { body: b, signal: s }),
      /** POST /auth/mfa/disable -- Disable MFA (password + code) */
      mfaDisable: (b: C.MfaDisableIn, s?: Sig) => c.request<void>("POST", `/auth/mfa/disable`, { body: b, signal: s }),
      /** POST /auth/mfa/recovery-codes -- Regenerate recovery codes (needs a valid TOTP code) */
      mfaRecoveryCodes: (b: C.MfaVerifyIn, s?: Sig) => c.request<C.RecoveryCodesOut>("POST", `/auth/mfa/recovery-codes`, { body: b, signal: s }),
      /** POST /auth/password/forgot -- Request reset (always 202; no user enumeration; delivered via notifications, no real email) */
      passwordForgot: (b: C.ForgotPasswordIn, s?: Sig) => c.request<C.Ok>("POST", `/auth/password/forgot`, { body: b, signal: s }),
      /** POST /auth/password/reset -- Reset with single-use expiring token */
      passwordReset: (b: C.ResetPasswordIn, s?: Sig) => c.request<void>("POST", `/auth/password/reset`, { body: b, signal: s }),
      /** GET /auth/sessions -- Own sessions */
      listSessions: (s?: Sig) => c.get<Array<C.SessionInfoOut>>(`/auth/sessions`, undefined, s),
      /** DELETE /auth/sessions/{id} -- Revoke own session */
      deleteSession: (id: string, s?: Sig) => c.request<void>("DELETE", `/auth/sessions/${enc(id)}`, { signal: s }),
      /** GET /users/{id}/sessions -- A user's sessions [users:manage] */
      getUsersIdSessions: (id: string, s?: Sig) => c.get<Array<C.SessionInfoOut>>(`/users/${enc(id)}/sessions`, undefined, s),
      /** POST /users/{id}/sessions/revoke-all -- Revoke all of a user's sessions [users:manage] */
      sessionsRevokeAll: (id: string, s?: Sig) => c.request<void>("POST", `/users/${enc(id)}/sessions/revoke-all`, { signal: s }),
      /** GET /auth/lockouts -- Accounts/IPs currently throttled (review) [users:manage] */
      listLockouts: (s?: Sig) => c.get<Array<C.LockoutOut>>(`/auth/lockouts`, undefined, s),
      /** POST /auth/lockouts/{id}/clear -- Clear a lockout (audited) [users:manage] */
      lockoutsClear: (id: string, s?: Sig) => c.request<void>("POST", `/auth/lockouts/${enc(id)}/clear`, { signal: s }),
    },
    objectStorage: {
      /** GET /storage/status -- Backend status (S3 = unverified) [storage:read] */
      getStatus: (s?: Sig) => c.get<C.StorageStatusOut>(`/storage/status`, undefined, s),
      /** GET /storage/objects -- List objects (tenant prefix) [storage:read] */
      listObjects: (q?: PageQ & { namespace?: QV }, s?: Sig) => c.get<Page<C.StorageObjectOut>>(`/storage/objects`, q, s),
      /** POST /storage/objects -- Put object (base64) [storage:manage] */
      createObject: (b: C.PutObjectIn, s?: Sig) => c.request<C.StorageObjectOut>("POST", `/storage/objects`, { body: b, signal: s }),
      /** POST /storage/verify -- Verify checksums of stored objects [storage:manage] */
      verify: (s?: Sig) => c.request<C.StorageVerifyOut>("POST", `/storage/verify`, { signal: s }),
      /** GET /storage/objects/{id} -- Object metadata [storage:read] */
      getObject: (id: string, s?: Sig) => c.get<C.StorageObjectOut>(`/storage/objects/${enc(id)}`, undefined, s),
      /** GET /storage/objects/{id}/download -- Download (raw, attachment, nosniff) [storage:read] */
      downloadObjectsDownload: (id: string, s?: Sig) => download(c, `/storage/objects/${enc(id)}/download`, undefined, s),
      /** DELETE /storage/objects/{id} -- Delete [storage:manage] */
      deleteObject: (id: string, s?: Sig) => c.request<void>("DELETE", `/storage/objects/${enc(id)}`, { signal: s }),
    },
    notifications: {
      /** GET /notifications -- Own inbox */
      list: (q?: PageQ & { unread?: QV; kind?: QV }, s?: Sig) => c.get<Page<C.NotificationOut>>(`/notifications`, q, s),
      /** GET /notifications/unread-count -- Own unread count */
      getUnreadCount: (s?: Sig) => c.get<C.UnreadCountOut>(`/notifications/unread-count`, undefined, s),
      /** POST /notifications/read-all -- Mark all own as read */
      readAll: (s?: Sig) => c.request<C.Ok>("POST", `/notifications/read-all`, { signal: s }),
      /** GET /notifications/preferences -- Own preferences */
      getPreferences: (s?: Sig) => c.get<C.PreferencesOut>(`/notifications/preferences`, undefined, s),
      /** PUT /notifications/preferences -- Update own preferences */
      setPreferences: (b: C.PreferencesIn, s?: Sig) => c.request<C.PreferencesOut>("PUT", `/notifications/preferences`, { body: b, signal: s }),
      /** GET /notifications/webhooks -- Webhooks (secrets never returned) [notifications:manage] */
      listWebhooks: (s?: Sig) => c.get<Array<C.WebhookOut>>(`/notifications/webhooks`, undefined, s),
      /** POST /notifications/webhooks -- Create webhook (SSRF-checked, HMAC-signed deliveries) [notifications:manage] */
      createWebhook: (b: C.WebhookCreate, s?: Sig) => c.request<C.WebhookOut>("POST", `/notifications/webhooks`, { body: b, signal: s }),
      /** POST /notifications/{id}/read -- Mark one own notification read */
      read: (id: string, s?: Sig) => c.request<C.NotificationOut>("POST", `/notifications/${enc(id)}/read`, { signal: s }),
      /** DELETE /notifications/webhooks/{id} -- Delete webhook [notifications:manage] */
      deleteWebhook: (id: string, s?: Sig) => c.request<void>("DELETE", `/notifications/webhooks/${enc(id)}`, { signal: s }),
      /** POST /notifications/webhooks/{id}/test -- Send a signed test delivery [notifications:manage] */
      webhooksTest: (id: string, s?: Sig) => c.request<C.WebhookTestOut>("POST", `/notifications/webhooks/${enc(id)}/test`, { signal: s }),
    },
    telemetry: {
      /** GET /telemetry/status -- OTel/Prometheus/GPU status (no-op when unset) [observability:read] */
      getStatus: (s?: Sig) => c.get<C.TelemetryStatusOut>(`/telemetry/status`, undefined, s),
      /** GET /telemetry/gpu -- GPU metrics (unavailable without nvidia-smi) [observability:read] */
      getGpu: (s?: Sig) => c.get<C.GpuMetricsOut>(`/telemetry/gpu`, undefined, s),
      /** GET /telemetry/metrics -- Prometheus text incl. extension metrics (text/plain) [observability:read] */
      getMetrics: (s?: Sig) => c.fetchRaw("GET", `/telemetry/metrics`, { query: undefined, signal: s, accept: "text/plain" }).then((x) => x.text()),
    },
    hfIntegration: {
      /** GET /hf/status -- Hub status (live = unverified) [hf:read] */
      getStatus: (s?: Sig) => c.get<C.HFStatusOut>(`/hf/status`, undefined, s),
      /** GET /hf/models/search -- Search model metadata [hf:read] */
      listModelsSearch: (q?: PageQ & { q?: QV; pipeline_tag?: QV }, s?: Sig) => c.get<Array<C.HFModelOut>>(`/hf/models/search`, q, s),
      /** GET /hf/models/detail -- One repo's metadata + licence warnings [hf:read] */
      getModelsDetail: (q?: { repo_id?: QV }, s?: Sig) => c.get<C.HFModelOut>(`/hf/models/detail`, q, s),
      /** POST /hf/download-plans -- Create a download PLAN (no download; approval required before any future fetch) [hf:manage] */
      createDownloadPlan: (b: C.DownloadPlanCreate, s?: Sig) => c.request<C.DownloadPlanOut>("POST", `/hf/download-plans`, { body: b, signal: s }),
      /** GET /hf/download-plans -- List plans [hf:read] */
      listDownloadPlans: (q?: PageQ, s?: Sig) => c.get<Page<C.DownloadPlanOut>>(`/hf/download-plans`, q, s),
      /** POST /hf/endpoints/check -- Check an HF inference endpoint through the gateway adapter [hf:manage] */
      endpointsCheck: (b: C.HFEndpointCheckIn, s?: Sig) => c.request<C.HFEndpointCheckOut>("POST", `/hf/endpoints/check`, { body: b, signal: s }),
    },
    rls: {
      /** GET /rls/status -- RLS coverage (UNEXECUTED against Postgres) [security:read] */
      getStatus: (s?: Sig) => c.get<C.RlsStatusOut>(`/rls/status`, undefined, s),
      /** GET /rls/script -- Generated policy SQL [security:manage] */
      getScript: (s?: Sig) => c.get<C.RlsScriptOut>(`/rls/script`, undefined, s),
    },
    backups: {
      /** GET /backups -- List backups [backups:read] */
      list: (q?: PageQ & { status?: QV }, s?: Sig) => c.get<Page<C.BackupOut>>(`/backups`, q, s),
      /** POST /backups -- Create backup (SQLite online backup; encrypted by default) [backups:create] */
      create: (b: C.BackupCreateIn, s?: Sig) => c.request<C.BackupOut>("POST", `/backups`, { body: b, signal: s }),
      /** GET /backups/retention -- Retention policy [backups:read] */
      getRetention: (s?: Sig) => c.get<C.RetentionOut>(`/backups/retention`, undefined, s),
      /** PUT /backups/retention -- Set retention [backups:manage] */
      setRetention: (b: C.RetentionIn, s?: Sig) => c.request<C.RetentionOut>("PUT", `/backups/retention`, { body: b, signal: s }),
      /** POST /backups/rotate -- Apply retention now [backups:manage] */
      rotate: (s?: Sig) => c.request<C.RotateOut>("POST", `/backups/rotate`, { signal: s }),
      /** GET /backups/{id} -- Get backup [backups:read] */
      get: (id: string, s?: Sig) => c.get<C.BackupOut>(`/backups/${enc(id)}`, undefined, s),
      /** POST /backups/{id}/verify -- Restore into scratch DB and compare row counts [backups:create] */
      verify: (id: string, s?: Sig) => c.request<C.BackupVerifyOut>("POST", `/backups/${enc(id)}/verify`, { signal: s }),
      /** POST /backups/{id}/restore -- Restore (scratch default; in_place needs bound approval + STOP) [backups:restore] */
      restore: (id: string, b: C.RestoreIn, s?: Sig) => c.request<C.RestoreOut>("POST", `/backups/${enc(id)}/restore`, { body: b, signal: s }),
      /** DELETE /backups/{id} -- Delete backup [backups:manage] */
      delete: (id: string, s?: Sig) => c.request<void>("DELETE", `/backups/${enc(id)}`, { signal: s }),
    },
  };
}

export type ModuleApi = ReturnType<typeof createModuleApi>;
