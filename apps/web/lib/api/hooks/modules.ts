"use client";

// GENERATED with endpoints-modules.ts: one typed hook per GET route of the Phase 2-9 modules.
// Plain GETs poll via usePolling (pass intervalMs to refresh); cursor-paginated GETs use useCursorList.
import { api } from "../endpoints";
import type * as C from "../types/generated";
import { useCursorList } from "./use-cursor-list";
import { usePolling, type PollingResult } from "./use-polling";

type Poll = { intervalMs?: number; enabled?: boolean };
type QV = string | number | boolean | null;

/** Stable key for a list item: `id`, else `name`/`key`/`version`/`seq`, else its JSON. */
const itemKey = (x: unknown): string => {
  const o = x as Record<string, unknown>;
  for (const k of ["id", "name", "key", "version", "seq"]) if (o[k] != null) return String(o[k]);
  return JSON.stringify(x);
};

export const useToolsList = (o: Poll = {}): PollingResult<Array<C.ToolOut>> =>
  usePolling((s) => api.tools.list(s), { deps: ['useToolsList', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useToolsListAllowlists = (o: Poll = {}): PollingResult<Array<C.AllowlistOut>> =>
  usePolling((s) => api.tools.listAllowlists(s), { deps: ['useToolsListAllowlists', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useToolsGetAllowlist = (agent_key: string | null | undefined, o: Poll = {}): PollingResult<C.AllowlistOut> =>
  usePolling((s) => api.tools.getAllowlist(agent_key as string, s), { deps: ['useToolsGetAllowlist', agent_key], intervalMs: o.intervalMs ?? null, enabled: !!agent_key && (o.enabled ?? true) });
export const useToolsListExecutions = (q: Omit<NonNullable<Parameters<(typeof api)['tools']['listExecutions']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.tools.listExecutions({ ...q, cursor }, s), itemKey, ['useToolsListExecutions', q], { enabled: (o.enabled ?? true) });
export const useToolsGetExecution = (id: string | null | undefined, o: Poll = {}): PollingResult<C.ToolExecutionOut> =>
  usePolling((s) => api.tools.getExecution(id as string, s), { deps: ['useToolsGetExecution', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useCollabListModes = (o: Poll = {}): PollingResult<Array<C.ModeOut>> =>
  usePolling((s) => api.collab.listModes(s), { deps: ['useCollabListModes', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useCollabGetSettings = (o: Poll = {}): PollingResult<C.CollabSettingsOut> =>
  usePolling((s) => api.collab.getSettings(s), { deps: ['useCollabGetSettings', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useCollabListProposals = (q: Omit<NonNullable<Parameters<(typeof api)['collab']['listProposals']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.collab.listProposals({ ...q, cursor }, s), itemKey, ['useCollabListProposals', q], { enabled: (o.enabled ?? true) });
export const useCollabGetProposal = (id: string | null | undefined, o: Poll = {}): PollingResult<C.collab_ProposalOut> =>
  usePolling((s) => api.collab.getProposal(id as string, s), { deps: ['useCollabGetProposal', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useCollabListFeedback = (q: Omit<NonNullable<Parameters<(typeof api)['collab']['listFeedback']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.collab.listFeedback({ ...q, cursor }, s), itemKey, ['useCollabListFeedback', q], { enabled: (o.enabled ?? true) });
export const useCollabListReviewQueue = (q: Omit<NonNullable<Parameters<(typeof api)['collab']['listReviewQueue']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.collab.listReviewQueue({ ...q, cursor }, s), itemKey, ['useCollabListReviewQueue', q], { enabled: (o.enabled ?? true) });
export const useAgentRegistryList = (q: Omit<NonNullable<Parameters<(typeof api)['agentRegistry']['list']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.agentRegistry.list({ ...q, cursor }, s), itemKey, ['useAgentRegistryList', q], { enabled: (o.enabled ?? true) });
export const useAgentRegistryListTemplates = (o: Poll = {}): PollingResult<Array<C.AgentTemplateOut>> =>
  usePolling((s) => api.agentRegistry.listTemplates(s), { deps: ['useAgentRegistryListTemplates', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useAgentRegistryGetCollaborationRules = (o: Poll = {}): PollingResult<C.CollaborationRulesOut> =>
  usePolling((s) => api.agentRegistry.getCollaborationRules(s), { deps: ['useAgentRegistryGetCollaborationRules', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useAgentRegistryGet = (id: string | null | undefined, o: Poll = {}): PollingResult<C.AgentOut> =>
  usePolling((s) => api.agentRegistry.get(id as string, s), { deps: ['useAgentRegistryGet', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useAgentRegistryListVersions = (id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.AgentVersionOut>> =>
  usePolling((s) => api.agentRegistry.listVersions(id as string, s), { deps: ['useAgentRegistryListVersions', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useAgentMessagesList = (q: Omit<NonNullable<Parameters<(typeof api)['agentMessages']['list']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.agentMessages.list({ ...q, cursor }, s), itemKey, ['useAgentMessagesList', q], { enabled: (o.enabled ?? true) });
export const useAgentMessagesGet = (id: string | null | undefined, o: Poll = {}): PollingResult<C.AgentRunOut> =>
  usePolling((s) => api.agentMessages.get(id as string, s), { deps: ['useAgentMessagesGet', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useAgentMessagesListMessages = (id: string | null | undefined, q: Omit<NonNullable<Parameters<(typeof api)['agentMessages']['listMessages']>[1]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.agentMessages.listMessages(id as string, { ...q, cursor }, s), itemKey, ['useAgentMessagesListMessages', id, q], { enabled: !!id && (o.enabled ?? true) });
export const useAgentMessagesGetGraph = (id: string | null | undefined, o: Poll = {}): PollingResult<C.DelegationGraphOut> =>
  usePolling((s) => api.agentMessages.getGraph(id as string, s), { deps: ['useAgentMessagesGetGraph', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useAgentMessagesListConflicts = (id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.ConflictOut>> =>
  usePolling((s) => api.agentMessages.listConflicts(id as string, s), { deps: ['useAgentMessagesListConflicts', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useAgentRosterList = (o: Poll = {}): PollingResult<Array<C.RosterEntryOut>> =>
  usePolling((s) => api.agentRoster.list(s), { deps: ['useAgentRosterList', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useAgentGraphList = (q: Omit<NonNullable<Parameters<(typeof api)['agentGraph']['list']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.agentGraph.list({ ...q, cursor }, s), itemKey, ['useAgentGraphList', q], { enabled: (o.enabled ?? true) });
export const useAgentGraphGet = (id: string | null | undefined, o: Poll = {}): PollingResult<C.WorkflowOut> =>
  usePolling((s) => api.agentGraph.get(id as string, s), { deps: ['useAgentGraphGet', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useAgentGraphListCheckpoints = (id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.agent_graph_CheckpointOut>> =>
  usePolling((s) => api.agentGraph.listCheckpoints(id as string, s), { deps: ['useAgentGraphListCheckpoints', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useAgentAnalyticsGetAgents = (q?: NonNullable<Parameters<(typeof api)['agentAnalytics']['getAgents']>[0]>, o: Poll = {}): PollingResult<C.AgentStatsList> =>
  usePolling((s) => api.agentAnalytics.getAgents(q, s), { deps: ['useAgentAnalyticsGetAgents', q], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useAgentAnalyticsGetAgent = (key: string | null | undefined, q?: NonNullable<Parameters<(typeof api)['agentAnalytics']['getAgent']>[1]>, o: Poll = {}): PollingResult<C.AgentStatsOut> =>
  usePolling((s) => api.agentAnalytics.getAgent(key as string, q, s), { deps: ['useAgentAnalyticsGetAgent', key, q], intervalMs: o.intervalMs ?? null, enabled: !!key && (o.enabled ?? true) });
export const useEmbeddingsListProviders = (o: Poll = {}): PollingResult<Array<C.EmbeddingProviderOut>> =>
  usePolling((s) => api.embeddings.listProviders(s), { deps: ['useEmbeddingsListProviders', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useEmbeddingsGetStats = (o: Poll = {}): PollingResult<C.VectorStatsOut> =>
  usePolling((s) => api.embeddings.getStats(s), { deps: ['useEmbeddingsGetStats', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useEmbeddingsGetPgvectorSpec = (o: Poll = {}): PollingResult<C.PgvectorSpecOut> =>
  usePolling((s) => api.embeddings.getPgvectorSpec(s), { deps: ['useEmbeddingsGetPgvectorSpec', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useResearchSourcesListSources = (o: Poll = {}): PollingResult<Array<C.SourceHealth>> =>
  usePolling((s) => api.researchSources.listSources(s), { deps: ['useResearchSourcesListSources', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useResearchSourcesGetSourcesLookup = (q?: NonNullable<Parameters<(typeof api)['researchSources']['getSourcesLookup']>[0]>, o: Poll = {}): PollingResult<C.SourceRecord> =>
  usePolling((s) => api.researchSources.getSourcesLookup(q, s), { deps: ['useResearchSourcesGetSourcesLookup', q], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useResearchLabListProjects = (q: Omit<NonNullable<Parameters<(typeof api)['researchLab']['listProjects']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.researchLab.listProjects({ ...q, cursor }, s), itemKey, ['useResearchLabListProjects', q], { enabled: (o.enabled ?? true) });
export const useResearchLabGetProject = (id: string | null | undefined, o: Poll = {}): PollingResult<C.ProjectOut> =>
  usePolling((s) => api.researchLab.getProject(id as string, s), { deps: ['useResearchLabGetProject', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useResearchLabListProjectsPapers = (id: string | null | undefined, q: Omit<NonNullable<Parameters<(typeof api)['researchLab']['listProjectsPapers']>[1]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.researchLab.listProjectsPapers(id as string, { ...q, cursor }, s), itemKey, ['useResearchLabListProjectsPapers', id, q], { enabled: !!id && (o.enabled ?? true) });
export const useResearchLabListProjectsCitations = (id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.CitationOut>> =>
  usePolling((s) => api.researchLab.listProjectsCitations(id as string, s), { deps: ['useResearchLabListProjectsCitations', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useResearchLabListProjectsNotes = (id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.NoteOut>> =>
  usePolling((s) => api.researchLab.listProjectsNotes(id as string, s), { deps: ['useResearchLabListProjectsNotes', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useResearchLabListProjectsHypotheses = (id: string | null | undefined, q?: NonNullable<Parameters<(typeof api)['researchLab']['listProjectsHypotheses']>[1]>, o: Poll = {}): PollingResult<Array<C.HypothesisOut>> =>
  usePolling((s) => api.researchLab.listProjectsHypotheses(id as string, q, s), { deps: ['useResearchLabListProjectsHypotheses', id, q], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useResearchReportsListReports = (q: Omit<NonNullable<Parameters<(typeof api)['researchReports']['listReports']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.researchReports.listReports({ ...q, cursor }, s), itemKey, ['useResearchReportsListReports', q], { enabled: (o.enabled ?? true) });
export const useResearchReportsGetReport = (id: string | null | undefined, o: Poll = {}): PollingResult<C.ReportOut> =>
  usePolling((s) => api.researchReports.getReport(id as string, s), { deps: ['useResearchReportsGetReport', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useDocumentsList = (q: Omit<NonNullable<Parameters<(typeof api)['documents']['list']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.documents.list({ ...q, cursor }, s), itemKey, ['useDocumentsList', q], { enabled: (o.enabled ?? true) });
export const useDocumentsGet = (id: string | null | undefined, o: Poll = {}): PollingResult<C.DocumentOut> =>
  usePolling((s) => api.documents.get(id as string, s), { deps: ['useDocumentsGet', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useDocumentsListChunks = (id: string | null | undefined, q: Omit<NonNullable<Parameters<(typeof api)['documents']['listChunks']>[1]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.documents.listChunks(id as string, { ...q, cursor }, s), itemKey, ['useDocumentsListChunks', id, q], { enabled: !!id && (o.enabled ?? true) });
export const useKnowledgeGraphListEntities = (q: Omit<NonNullable<Parameters<(typeof api)['knowledgeGraph']['listEntities']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.knowledgeGraph.listEntities({ ...q, cursor }, s), itemKey, ['useKnowledgeGraphListEntities', q], { enabled: (o.enabled ?? true) });
export const useKnowledgeGraphGetEntity = (id: string | null | undefined, o: Poll = {}): PollingResult<C.EntityOut> =>
  usePolling((s) => api.knowledgeGraph.getEntity(id as string, s), { deps: ['useKnowledgeGraphGetEntity', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useKnowledgeGraphGetEntitiesNeighbourhood = (id: string | null | undefined, q?: NonNullable<Parameters<(typeof api)['knowledgeGraph']['getEntitiesNeighbourhood']>[1]>, o: Poll = {}): PollingResult<C.NeighbourhoodOut> =>
  usePolling((s) => api.knowledgeGraph.getEntitiesNeighbourhood(id as string, q, s), { deps: ['useKnowledgeGraphGetEntitiesNeighbourhood', id, q], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useKnowledgeGraphListRelationships = (q: Omit<NonNullable<Parameters<(typeof api)['knowledgeGraph']['listRelationships']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.knowledgeGraph.listRelationships({ ...q, cursor }, s), itemKey, ['useKnowledgeGraphListRelationships', q], { enabled: (o.enabled ?? true) });
export const useKnowledgeGraphGetPath = (q?: NonNullable<Parameters<(typeof api)['knowledgeGraph']['getPath']>[0]>, o: Poll = {}): PollingResult<C.PathOut> =>
  usePolling((s) => api.knowledgeGraph.getPath(q, s), { deps: ['useKnowledgeGraphGetPath', q], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useKnowledgeGraphGetExport = (q?: NonNullable<Parameters<(typeof api)['knowledgeGraph']['getExport']>[0]>, o: Poll = {}): PollingResult<C.GraphExportOut> =>
  usePolling((s) => api.knowledgeGraph.getExport(q, s), { deps: ['useKnowledgeGraphGetExport', q], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useKnowledgeGraphGetStats = (o: Poll = {}): PollingResult<C.GraphStatsOut> =>
  usePolling((s) => api.knowledgeGraph.getStats(s), { deps: ['useKnowledgeGraphGetStats', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useKnowledgeGraphListBackends = (o: Poll = {}): PollingResult<Array<C.GraphBackendOut>> =>
  usePolling((s) => api.knowledgeGraph.listBackends(s), { deps: ['useKnowledgeGraphListBackends', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useConsolidationListRuns = (q: Omit<NonNullable<Parameters<(typeof api)['consolidation']['listRuns']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.consolidation.listRuns({ ...q, cursor }, s), itemKey, ['useConsolidationListRuns', q], { enabled: (o.enabled ?? true) });
export const useConsolidationGetRun = (id: string | null | undefined, o: Poll = {}): PollingResult<C.consolidation_RunOut> =>
  usePolling((s) => api.consolidation.getRun(id as string, s), { deps: ['useConsolidationGetRun', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useConsolidationListDuplicates = (q: Omit<NonNullable<Parameters<(typeof api)['consolidation']['listDuplicates']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.consolidation.listDuplicates({ ...q, cursor }, s), itemKey, ['useConsolidationListDuplicates', q], { enabled: (o.enabled ?? true) });
export const useConsolidationListContradictions = (q: Omit<NonNullable<Parameters<(typeof api)['consolidation']['listContradictions']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.consolidation.listContradictions({ ...q, cursor }, s), itemKey, ['useConsolidationListContradictions', q], { enabled: (o.enabled ?? true) });
export const useConsolidationListPoisonReview = (q: Omit<NonNullable<Parameters<(typeof api)['consolidation']['listPoisonReview']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.consolidation.listPoisonReview({ ...q, cursor }, s), itemKey, ['useConsolidationListPoisonReview', q], { enabled: (o.enabled ?? true) });
export const useConsolidationListRecordsVersions = (record_id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.RecordVersionOut>> =>
  usePolling((s) => api.consolidation.listRecordsVersions(record_id as string, s), { deps: ['useConsolidationListRecordsVersions', record_id], intervalMs: o.intervalMs ?? null, enabled: !!record_id && (o.enabled ?? true) });
export const useLearningValidationListValidationCandidates = (q: Omit<NonNullable<Parameters<(typeof api)['learningValidation']['listValidationCandidates']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.learningValidation.listValidationCandidates({ ...q, cursor }, s), itemKey, ['useLearningValidationListValidationCandidates', q], { enabled: (o.enabled ?? true) });
export const useLearningValidationGetValidationCandidate = (id: string | null | undefined, o: Poll = {}): PollingResult<C.CandidateOut> =>
  usePolling((s) => api.learningValidation.getValidationCandidate(id as string, s), { deps: ['useLearningValidationGetValidationCandidate', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useLearningValidationGetValidationStats = (o: Poll = {}): PollingResult<C.ValidationStatsOut> =>
  usePolling((s) => api.learningValidation.getValidationStats(s), { deps: ['useLearningValidationGetValidationStats', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useLearningValidationGetValidationPolicy = (o: Poll = {}): PollingResult<C.ValidationPolicyOut> =>
  usePolling((s) => api.learningValidation.getValidationPolicy(s), { deps: ['useLearningValidationGetValidationPolicy', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useLearningSchedListJobs = (o: Poll = {}): PollingResult<Array<C.learning_sched_JobOut>> =>
  usePolling((s) => api.learningSched.listJobs(s), { deps: ['useLearningSchedListJobs', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useLearningSchedGetJob = (id: string | null | undefined, o: Poll = {}): PollingResult<C.learning_sched_JobOut> =>
  usePolling((s) => api.learningSched.getJob(id as string, s), { deps: ['useLearningSchedGetJob', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useLearningSchedListJobsRuns = (id: string | null | undefined, q: Omit<NonNullable<Parameters<(typeof api)['learningSched']['listJobsRuns']>[1]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.learningSched.listJobsRuns(id as string, { ...q, cursor }, s), itemKey, ['useLearningSchedListJobsRuns', id, q], { enabled: !!id && (o.enabled ?? true) });
export const useLearningSchedListRuns = (q: Omit<NonNullable<Parameters<(typeof api)['learningSched']['listRuns']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.learningSched.listRuns({ ...q, cursor }, s), itemKey, ['useLearningSchedListRuns', q], { enabled: (o.enabled ?? true) });
export const useLearningSchedListWorkflows = (o: Poll = {}): PollingResult<Array<C.WorkflowDefOut>> =>
  usePolling((s) => api.learningSched.listWorkflows(s), { deps: ['useLearningSchedListWorkflows', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useLearningSchedGetScheduler = (o: Poll = {}): PollingResult<C.SchedulerStatusOut> =>
  usePolling((s) => api.learningSched.getScheduler(s), { deps: ['useLearningSchedGetScheduler', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useLearningReportsListReports = (q: Omit<NonNullable<Parameters<(typeof api)['learningReports']['listReports']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.learningReports.listReports({ ...q, cursor }, s), itemKey, ['useLearningReportsListReports', q], { enabled: (o.enabled ?? true) });
export const useLearningReportsGetReport = (id: string | null | undefined, o: Poll = {}): PollingResult<C.LearningReportOut> =>
  usePolling((s) => api.learningReports.getReport(id as string, s), { deps: ['useLearningReportsGetReport', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useEvalBenchListSuites = (o: Poll = {}): PollingResult<Array<C.SuiteOut>> =>
  usePolling((s) => api.evalBench.listSuites(s), { deps: ['useEvalBenchListSuites', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useEvalBenchListRuns = (q: Omit<NonNullable<Parameters<(typeof api)['evalBench']['listRuns']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.evalBench.listRuns({ ...q, cursor }, s), itemKey, ['useEvalBenchListRuns', q], { enabled: (o.enabled ?? true) });
export const useEvalBenchGetRun = (id: string | null | undefined, o: Poll = {}): PollingResult<C.EvalRunOut> =>
  usePolling((s) => api.evalBench.getRun(id as string, s), { deps: ['useEvalBenchGetRun', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useEvalBenchListRunsItems = (id: string | null | undefined, q: Omit<NonNullable<Parameters<(typeof api)['evalBench']['listRunsItems']>[1]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.evalBench.listRunsItems(id as string, { ...q, cursor }, s), itemKey, ['useEvalBenchListRunsItems', id, q], { enabled: !!id && (o.enabled ?? true) });
export const useEvalBenchListBaselines = (o: Poll = {}): PollingResult<Array<C.BaselineOut>> =>
  usePolling((s) => api.evalBench.listBaselines(s), { deps: ['useEvalBenchListBaselines', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useEvoPipelineListObservations = (q: Omit<NonNullable<Parameters<(typeof api)['evoPipeline']['listObservations']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.evoPipeline.listObservations({ ...q, cursor }, s), itemKey, ['useEvoPipelineListObservations', q], { enabled: (o.enabled ?? true) });
export const useEvoPipelineListProposals = (q: Omit<NonNullable<Parameters<(typeof api)['evoPipeline']['listProposals']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.evoPipeline.listProposals({ ...q, cursor }, s), itemKey, ['useEvoPipelineListProposals', q], { enabled: (o.enabled ?? true) });
export const useEvoPipelineGetProposal = (id: string | null | undefined, o: Poll = {}): PollingResult<C.evo_pipeline_ProposalOut> =>
  usePolling((s) => api.evoPipeline.getProposal(id as string, s), { deps: ['useEvoPipelineGetProposal', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useEvoPipelineGetProposalsEvidence = (id: string | null | undefined, o: Poll = {}): PollingResult<C.EvidenceOut> =>
  usePolling((s) => api.evoPipeline.getProposalsEvidence(id as string, s), { deps: ['useEvoPipelineGetProposalsEvidence', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useEvoReleaseListReleases = (q: Omit<NonNullable<Parameters<(typeof api)['evoRelease']['listReleases']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.evoRelease.listReleases({ ...q, cursor }, s), itemKey, ['useEvoReleaseListReleases', q], { enabled: (o.enabled ?? true) });
export const useEvoReleaseGetReleases = (id: string | null | undefined, o: Poll = {}): PollingResult<C.ReleaseOut> =>
  usePolling((s) => api.evoRelease.getReleases(id as string, s), { deps: ['useEvoReleaseGetReleases', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useEvoReleaseGetReleasesMonitor = (id: string | null | undefined, o: Poll = {}): PollingResult<C.MonitorOut> =>
  usePolling((s) => api.evoRelease.getReleasesMonitor(id as string, s), { deps: ['useEvoReleaseGetReleasesMonitor', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useEvoReleaseListReleasesEvents = (id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.DeploymentEventOut>> =>
  usePolling((s) => api.evoRelease.listReleasesEvents(id as string, s), { deps: ['useEvoReleaseListReleasesEvents', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useEvoReleaseListConfig = (o: Poll = {}): PollingResult<Array<C.ConfigVersionOut>> =>
  usePolling((s) => api.evoRelease.listConfig(s), { deps: ['useEvoReleaseListConfig', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useEvoReleaseListConfigHistory = (q: Omit<NonNullable<Parameters<(typeof api)['evoRelease']['listConfigHistory']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.evoRelease.listConfigHistory({ ...q, cursor }, s), itemKey, ['useEvoReleaseListConfigHistory', q], { enabled: (o.enabled ?? true) });
export const useTrainingListTrainers = (o: Poll = {}): PollingResult<Array<C.TrainerOut>> =>
  usePolling((s) => api.training.listTrainers(s), { deps: ['useTrainingListTrainers', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useTrainingListDatasets = (q: Omit<NonNullable<Parameters<(typeof api)['training']['listDatasets']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.training.listDatasets({ ...q, cursor }, s), itemKey, ['useTrainingListDatasets', q], { enabled: (o.enabled ?? true) });
export const useTrainingGetDataset = (id: string | null | undefined, o: Poll = {}): PollingResult<C.training_DatasetOut> =>
  usePolling((s) => api.training.getDataset(id as string, s), { deps: ['useTrainingGetDataset', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useTrainingListJobs = (q: Omit<NonNullable<Parameters<(typeof api)['training']['listJobs']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.training.listJobs({ ...q, cursor }, s), itemKey, ['useTrainingListJobs', q], { enabled: (o.enabled ?? true) });
export const useTrainingGetJob = (id: string | null | undefined, o: Poll = {}): PollingResult<C.training_JobOut> =>
  usePolling((s) => api.training.getJob(id as string, s), { deps: ['useTrainingGetJob', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useTrainingListJobsCheckpoints = (id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.training_CheckpointOut>> =>
  usePolling((s) => api.training.listJobsCheckpoints(id as string, s), { deps: ['useTrainingListJobsCheckpoints', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useTrainingListModels = (q: Omit<NonNullable<Parameters<(typeof api)['training']['listModels']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.training.listModels({ ...q, cursor }, s), itemKey, ['useTrainingListModels', q], { enabled: (o.enabled ?? true) });
export const useTrainingGetModel = (id: string | null | undefined, o: Poll = {}): PollingResult<C.ModelVersionOut> =>
  usePolling((s) => api.training.getModel(id as string, s), { deps: ['useTrainingGetModel', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useExperimentsList = (q: Omit<NonNullable<Parameters<(typeof api)['experiments']['list']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.experiments.list({ ...q, cursor }, s), itemKey, ['useExperimentsList', q], { enabled: (o.enabled ?? true) });
export const useExperimentsGetProgress = (o: Poll = {}): PollingResult<C.ProgressOut> =>
  usePolling((s) => api.experiments.getProgress(s), { deps: ['useExperimentsGetProgress', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useExperimentsListDatasets = (o: Poll = {}): PollingResult<Array<C.experiments_DatasetOut>> =>
  usePolling((s) => api.experiments.listDatasets(s), { deps: ['useExperimentsListDatasets', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useExperimentsListDatasetsVersions = (id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.DatasetVersionOut>> =>
  usePolling((s) => api.experiments.listDatasetsVersions(id as string, s), { deps: ['useExperimentsListDatasetsVersions', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useExperimentsGetRun = (run_id: string | null | undefined, o: Poll = {}): PollingResult<C.experiments_RunOut> =>
  usePolling((s) => api.experiments.getRun(run_id as string, s), { deps: ['useExperimentsGetRun', run_id], intervalMs: o.intervalMs ?? null, enabled: !!run_id && (o.enabled ?? true) });
export const useExperimentsGetRunsReproduction = (run_id: string | null | undefined, o: Poll = {}): PollingResult<C.ReproductionCheckOut> =>
  usePolling((s) => api.experiments.getRunsReproduction(run_id as string, s), { deps: ['useExperimentsGetRunsReproduction', run_id], intervalMs: o.intervalMs ?? null, enabled: !!run_id && (o.enabled ?? true) });
export const useExperimentsGet = (id: string | null | undefined, o: Poll = {}): PollingResult<C.ExperimentOut> =>
  usePolling((s) => api.experiments.get(id as string, s), { deps: ['useExperimentsGet', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useExperimentsListRuns = (id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.experiments_RunOut>> =>
  usePolling((s) => api.experiments.listRuns(id as string, s), { deps: ['useExperimentsListRuns', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useDiscoveryListProjects = (q: Omit<NonNullable<Parameters<(typeof api)['discovery']['listProjects']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.discovery.listProjects({ ...q, cursor }, s), itemKey, ['useDiscoveryListProjects', q], { enabled: (o.enabled ?? true) });
export const useDiscoveryGetProject = (id: string | null | undefined, o: Poll = {}): PollingResult<C.discovery_DiscoveryOut> =>
  usePolling((s) => api.discovery.getProject(id as string, s), { deps: ['useDiscoveryGetProject', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useDiscoveryListProjectsStages = (id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.StageOut>> =>
  usePolling((s) => api.discovery.listProjectsStages(id as string, s), { deps: ['useDiscoveryListProjectsStages', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useDiscoveryListProjectsFindings = (id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.FindingOut>> =>
  usePolling((s) => api.discovery.listProjectsFindings(id as string, s), { deps: ['useDiscoveryListProjectsFindings', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useSandboxGetCapabilities = (o: Poll = {}): PollingResult<C.SandboxCapabilitiesOut> =>
  usePolling((s) => api.sandbox.getCapabilities(s), { deps: ['useSandboxGetCapabilities', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useSandboxListRuns = (q: Omit<NonNullable<Parameters<(typeof api)['sandbox']['listRuns']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.sandbox.listRuns({ ...q, cursor }, s), itemKey, ['useSandboxListRuns', q], { enabled: (o.enabled ?? true) });
export const useSandboxGetRun = (id: string | null | undefined, o: Poll = {}): PollingResult<C.SandboxRunOut> =>
  usePolling((s) => api.sandbox.getRun(id as string, s), { deps: ['useSandboxGetRun', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useSandboxListRunsArtifacts = (id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.SandboxArtifactOut>> =>
  usePolling((s) => api.sandbox.listRunsArtifacts(id as string, s), { deps: ['useSandboxListRunsArtifacts', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useSimCoreGetStatus = (o: Poll = {}): PollingResult<C.SimEngineStatusOut> =>
  usePolling((s) => api.simCore.getStatus(s), { deps: ['useSimCoreGetStatus', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useSimCoreListScenarios = (q: Omit<NonNullable<Parameters<(typeof api)['simCore']['listScenarios']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.simCore.listScenarios({ ...q, cursor }, s), itemKey, ['useSimCoreListScenarios', q], { enabled: (o.enabled ?? true) });
export const useSimCoreGetScenario = (id: string | null | undefined, o: Poll = {}): PollingResult<C.ScenarioOut> =>
  usePolling((s) => api.simCore.getScenario(id as string, s), { deps: ['useSimCoreGetScenario', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useSimCoreListRuns = (q: Omit<NonNullable<Parameters<(typeof api)['simCore']['listRuns']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.simCore.listRuns({ ...q, cursor }, s), itemKey, ['useSimCoreListRuns', q], { enabled: (o.enabled ?? true) });
export const useSimCoreGetRun = (id: string | null | undefined, o: Poll = {}): PollingResult<C.SimRunOut> =>
  usePolling((s) => api.simCore.getRun(id as string, s), { deps: ['useSimCoreGetRun', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useSimDomainsListDomains = (o: Poll = {}): PollingResult<Array<C.SimDomainOut>> =>
  usePolling((s) => api.simDomains.listDomains(s), { deps: ['useSimDomainsListDomains', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useSimDomainsGetDomain = (name: string | null | undefined, o: Poll = {}): PollingResult<C.SimDomainOut> =>
  usePolling((s) => api.simDomains.getDomain(name as string, s), { deps: ['useSimDomainsGetDomain', name], intervalMs: o.intervalMs ?? null, enabled: !!name && (o.enabled ?? true) });
export const useInnovationListIdeas = (q: Omit<NonNullable<Parameters<(typeof api)['innovation']['listIdeas']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.innovation.listIdeas({ ...q, cursor }, s), itemKey, ['useInnovationListIdeas', q], { enabled: (o.enabled ?? true) });
export const useInnovationGetIdea = (id: string | null | undefined, o: Poll = {}): PollingResult<C.IdeaOut> =>
  usePolling((s) => api.innovation.getIdea(id as string, s), { deps: ['useInnovationGetIdea', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useInnovationListIdeasArtifacts = (id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.ArtifactOut>> =>
  usePolling((s) => api.innovation.listIdeasArtifacts(id as string, s), { deps: ['useInnovationListIdeasArtifacts', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useInnovationGetIdeasReleaseRecord = (id: string | null | undefined, o: Poll = {}): PollingResult<C.ReleaseRecordOut> =>
  usePolling((s) => api.innovation.getIdeasReleaseRecord(id as string, s), { deps: ['useInnovationGetIdeasReleaseRecord', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useQuantumGetCapabilities = (o: Poll = {}): PollingResult<C.QuantumCapabilitiesOut> =>
  usePolling((s) => api.quantum.getCapabilities(s), { deps: ['useQuantumGetCapabilities', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useQuantumListCircuits = (q: Omit<NonNullable<Parameters<(typeof api)['quantum']['listCircuits']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.quantum.listCircuits({ ...q, cursor }, s), itemKey, ['useQuantumListCircuits', q], { enabled: (o.enabled ?? true) });
export const useQuantumGetCircuit = (id: string | null | undefined, o: Poll = {}): PollingResult<C.quantum_CircuitOut> =>
  usePolling((s) => api.quantum.getCircuit(id as string, s), { deps: ['useQuantumGetCircuit', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useQuantumListJobs = (q: Omit<NonNullable<Parameters<(typeof api)['quantum']['listJobs']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.quantum.listJobs({ ...q, cursor }, s), itemKey, ['useQuantumListJobs', q], { enabled: (o.enabled ?? true) });
export const useQuantumGetJob = (id: string | null | undefined, o: Poll = {}): PollingResult<C.QuantumJobOut> =>
  usePolling((s) => api.quantum.getJob(id as string, s), { deps: ['useQuantumGetJob', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useQuantumProvidersListProviders = (o: Poll = {}): PollingResult<Array<C.quantum_providers_ProviderOut>> =>
  usePolling((s) => api.quantumProviders.listProviders(s), { deps: ['useQuantumProvidersListProviders', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useQuantumProvidersGetProvidersCapabilities = (name: string | null | undefined, o: Poll = {}): PollingResult<C.ProviderCapabilityOut> =>
  usePolling((s) => api.quantumProviders.getProvidersCapabilities(name as string, s), { deps: ['useQuantumProvidersGetProvidersCapabilities', name], intervalMs: o.intervalMs ?? null, enabled: !!name && (o.enabled ?? true) });
export const useCognitiveGetSelfAssessment = (o: Poll = {}): PollingResult<C.SelfAssessmentOut> =>
  usePolling((s) => api.cognitive.getSelfAssessment(s), { deps: ['useCognitiveGetSelfAssessment', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useCognitiveGetCalibration = (o: Poll = {}): PollingResult<C.CalibrationOut> =>
  usePolling((s) => api.cognitive.getCalibration(s), { deps: ['useCognitiveGetCalibration', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useCognitiveListErrors = (q?: NonNullable<Parameters<(typeof api)['cognitive']['listErrors']>[0]>, o: Poll = {}): PollingResult<Array<C.RecognisedError>> =>
  usePolling((s) => api.cognitive.listErrors(q, s), { deps: ['useCognitiveListErrors', q], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useCognitiveListResearchRegistry = (o: Poll = {}): PollingResult<Array<C.ResearchEntryOut>> =>
  usePolling((s) => api.cognitive.listResearchRegistry(s), { deps: ['useCognitiveListResearchRegistry', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useRoboticsListAdapters = (o: Poll = {}): PollingResult<Array<C.AdapterOut>> =>
  usePolling((s) => api.robotics.listAdapters(s), { deps: ['useRoboticsListAdapters', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useRoboticsListProfiles = (o: Poll = {}): PollingResult<Array<C.ProfileOut>> =>
  usePolling((s) => api.robotics.listProfiles(s), { deps: ['useRoboticsListProfiles', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useRoboticsListDevices = (o: Poll = {}): PollingResult<Array<C.DeviceOut>> =>
  usePolling((s) => api.robotics.listDevices(s), { deps: ['useRoboticsListDevices', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useRoboticsGetDevice = (id: string | null | undefined, o: Poll = {}): PollingResult<C.DeviceOut> =>
  usePolling((s) => api.robotics.getDevice(id as string, s), { deps: ['useRoboticsGetDevice', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useRoboticsGetDevicesState = (id: string | null | undefined, o: Poll = {}): PollingResult<Record<string, unknown>> =>
  usePolling((s) => api.robotics.getDevicesState(id as string, s), { deps: ['useRoboticsGetDevicesState', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useRoboticsListDevicesCommands = (id: string | null | undefined, q: Omit<NonNullable<Parameters<(typeof api)['robotics']['listDevicesCommands']>[1]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.robotics.listDevicesCommands(id as string, { ...q, cursor }, s), itemKey, ['useRoboticsListDevicesCommands', id, q], { enabled: !!id && (o.enabled ?? true) });
export const useCoreAuthGetMfa = (o: Poll = {}): PollingResult<C.MfaStatusOut> =>
  usePolling((s) => api.coreAuth.getMfa(s), { deps: ['useCoreAuthGetMfa', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useCoreAuthListSessions = (o: Poll = {}): PollingResult<Array<C.SessionInfoOut>> =>
  usePolling((s) => api.coreAuth.listSessions(s), { deps: ['useCoreAuthListSessions', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useCoreAuthGetUsersIdSessions = (id: string | null | undefined, o: Poll = {}): PollingResult<Array<C.SessionInfoOut>> =>
  usePolling((s) => api.coreAuth.getUsersIdSessions(id as string, s), { deps: ['useCoreAuthGetUsersIdSessions', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useCoreAuthListLockouts = (o: Poll = {}): PollingResult<Array<C.LockoutOut>> =>
  usePolling((s) => api.coreAuth.listLockouts(s), { deps: ['useCoreAuthListLockouts', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useObjectStorageGetStatus = (o: Poll = {}): PollingResult<C.StorageStatusOut> =>
  usePolling((s) => api.objectStorage.getStatus(s), { deps: ['useObjectStorageGetStatus', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useObjectStorageListObjects = (q: Omit<NonNullable<Parameters<(typeof api)['objectStorage']['listObjects']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.objectStorage.listObjects({ ...q, cursor }, s), itemKey, ['useObjectStorageListObjects', q], { enabled: (o.enabled ?? true) });
export const useObjectStorageGetObject = (id: string | null | undefined, o: Poll = {}): PollingResult<C.StorageObjectOut> =>
  usePolling((s) => api.objectStorage.getObject(id as string, s), { deps: ['useObjectStorageGetObject', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
export const useNotificationsList = (q: Omit<NonNullable<Parameters<(typeof api)['notifications']['list']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.notifications.list({ ...q, cursor }, s), itemKey, ['useNotificationsList', q], { enabled: (o.enabled ?? true) });
export const useNotificationsGetUnreadCount = (o: Poll = {}): PollingResult<C.UnreadCountOut> =>
  usePolling((s) => api.notifications.getUnreadCount(s), { deps: ['useNotificationsGetUnreadCount', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useNotificationsGetPreferences = (o: Poll = {}): PollingResult<C.PreferencesOut> =>
  usePolling((s) => api.notifications.getPreferences(s), { deps: ['useNotificationsGetPreferences', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useNotificationsListWebhooks = (o: Poll = {}): PollingResult<Array<C.WebhookOut>> =>
  usePolling((s) => api.notifications.listWebhooks(s), { deps: ['useNotificationsListWebhooks', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useTelemetryGetStatus = (o: Poll = {}): PollingResult<C.TelemetryStatusOut> =>
  usePolling((s) => api.telemetry.getStatus(s), { deps: ['useTelemetryGetStatus', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useTelemetryGetGpu = (o: Poll = {}): PollingResult<C.GpuMetricsOut> =>
  usePolling((s) => api.telemetry.getGpu(s), { deps: ['useTelemetryGetGpu', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useHfIntegrationGetStatus = (o: Poll = {}): PollingResult<C.HFStatusOut> =>
  usePolling((s) => api.hfIntegration.getStatus(s), { deps: ['useHfIntegrationGetStatus', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useHfIntegrationListModelsSearch = (q?: NonNullable<Parameters<(typeof api)['hfIntegration']['listModelsSearch']>[0]>, o: Poll = {}): PollingResult<Array<C.HFModelOut>> =>
  usePolling((s) => api.hfIntegration.listModelsSearch(q, s), { deps: ['useHfIntegrationListModelsSearch', q], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useHfIntegrationGetModelsDetail = (q?: NonNullable<Parameters<(typeof api)['hfIntegration']['getModelsDetail']>[0]>, o: Poll = {}): PollingResult<C.HFModelOut> =>
  usePolling((s) => api.hfIntegration.getModelsDetail(q, s), { deps: ['useHfIntegrationGetModelsDetail', q], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useHfIntegrationListDownloadPlans = (q: Omit<NonNullable<Parameters<(typeof api)['hfIntegration']['listDownloadPlans']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.hfIntegration.listDownloadPlans({ ...q, cursor }, s), itemKey, ['useHfIntegrationListDownloadPlans', q], { enabled: (o.enabled ?? true) });
export const useRlsGetStatus = (o: Poll = {}): PollingResult<C.RlsStatusOut> =>
  usePolling((s) => api.rls.getStatus(s), { deps: ['useRlsGetStatus', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useRlsGetScript = (o: Poll = {}): PollingResult<C.RlsScriptOut> =>
  usePolling((s) => api.rls.getScript(s), { deps: ['useRlsGetScript', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useBackupsList = (q: Omit<NonNullable<Parameters<(typeof api)['backups']['list']>[0]>, 'cursor'> = {}, o: { enabled?: boolean } = {}) =>
  useCursorList((cursor, s) => api.backups.list({ ...q, cursor }, s), itemKey, ['useBackupsList', q], { enabled: (o.enabled ?? true) });
export const useBackupsGetRetention = (o: Poll = {}): PollingResult<C.RetentionOut> =>
  usePolling((s) => api.backups.getRetention(s), { deps: ['useBackupsGetRetention', ], intervalMs: o.intervalMs ?? null, enabled: (o.enabled ?? true) });
export const useBackupsGet = (id: string | null | undefined, o: Poll = {}): PollingResult<C.BackupOut> =>
  usePolling((s) => api.backups.get(id as string, s), { deps: ['useBackupsGet', id], intervalMs: o.intervalMs ?? null, enabled: !!id && (o.enabled ?? true) });
