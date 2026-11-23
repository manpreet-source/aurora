"""Phase 3 route tables: research_sources, research_lab, research_reports, embeddings, documents, knowledge_graph, consolidation."""

from __future__ import annotations

from . import consolidation as cs
from . import documents as dc
from . import embeddings as em
from . import knowledge_graph as kg
from . import research_lab as rl
from . import research_reports as rr
from . import research_sources as rs
from .common import Page, TaskRefOut
from .routes_base import R, Route

ROUTES: tuple[Route, ...] = (
    # ---- embeddings ----------------------------------------------------------------------------------------
    R("embeddings", "GET", "/embeddings/providers", "Providers with honest availability (local hash is labelled non-neural)", perm="embeddings:read", resp=list[em.EmbeddingProviderOut]),
    R("embeddings", "POST", "/embeddings/embed", "Embed texts", perm="embeddings:read", req=em.EmbedIn, resp=em.EmbedOut),
    R("embeddings", "POST", "/embeddings/rerank", "Rerank candidates (lexical fallback is labelled)", perm="embeddings:read", req=em.RerankIn, resp=em.RerankOut),
    R("embeddings", "GET", "/embeddings/stats", "Stored vectors by model/dim/version + stale count", perm="embeddings:read", resp=em.VectorStatsOut),
    R("embeddings", "POST", "/embeddings/reembed", "Start re-embed task (embeddings.reembed)", perm="embeddings:manage", req=em.ReembedIn, resp=TaskRefOut, status=202),
    R("embeddings", "GET", "/embeddings/pgvector-spec", "pgvector column/index spec (never applied here)", perm="embeddings:read", resp=em.PgvectorSpecOut),
    # ---- research_sources ----------------------------------------------------------------------------------
    R("research_sources", "GET", "/research/sources", "Source adapters: availability, rate limits, live-verified flag", perm="research:read", resp=list[rs.SourceHealth]),
    R("research_sources", "POST", "/research/sources/search", "Search sources (egress policy applies; partial results + per-source errors)", perm="research:source", req=rs.SourceSearchIn, resp=rs.SourceSearchOut),
    R("research_sources", "GET", "/research/sources/lookup", "Look up one record by id", perm="research:source", resp=rs.SourceRecord, query="source,external_id"),
    # ---- research_lab --------------------------------------------------------------------------------------
    R("research_lab", "GET", "/research/projects", "List projects", perm="research:read", resp=Page[rl.ProjectOut], query="limit,cursor,status,q"),
    R("research_lab", "POST", "/research/projects", "Create project", perm="research:write", req=rl.ProjectCreate, resp=rl.ProjectOut, status=201),
    R("research_lab", "GET", "/research/projects/{id}", "Get project", perm="research:read", resp=rl.ProjectOut),
    R("research_lab", "PATCH", "/research/projects/{id}", "Edit/archive project", perm="research:write", req=rl.ProjectUpdate, resp=rl.ProjectOut),
    R("research_lab", "GET", "/research/projects/{id}/papers", "Project papers", perm="research:read", resp=Page[rl.PaperOut], query="limit,cursor"),
    R("research_lab", "POST", "/research/projects/{id}/papers", "Add paper manually (fields not given stay empty)", perm="research:write", req=rl.PaperCreate, resp=rl.PaperOut, status=201),
    R("research_lab", "POST", "/research/projects/{id}/papers/import", "Import by (source, external_id); server re-fetches the record", perm="research:source", req=rl.PaperImportIn, resp=list[rl.PaperOut], status=201),
    R("research_lab", "POST", "/research/projects/{id}/papers/search-preview", "Search sources for candidates (not stored)", perm="research:source", req=rl.SearchAndAddIn, resp=rl.SearchPreviewOut),
    R("research_lab", "DELETE", "/research/papers/{paper_id}", "Remove paper", perm="research:write", status=204),
    R("research_lab", "GET", "/research/projects/{id}/citations", "Citation links", perm="research:read", resp=list[rl.CitationOut]),
    R("research_lab", "POST", "/research/projects/{id}/citations", "Link two papers (both must be in the project)", perm="research:write", req=rl.CitationCreate, resp=rl.CitationOut, status=201),
    R("research_lab", "GET", "/research/projects/{id}/notes", "Notes", perm="research:read", resp=list[rl.NoteOut]),
    R("research_lab", "POST", "/research/projects/{id}/notes", "Add note", perm="research:write", req=rl.NoteCreate, resp=rl.NoteOut, status=201),
    R("research_lab", "PATCH", "/research/notes/{note_id}", "Edit note", perm="research:write", req=rl.NoteUpdate, resp=rl.NoteOut),
    R("research_lab", "DELETE", "/research/notes/{note_id}", "Delete note", perm="research:write", status=204),
    R("research_lab", "POST", "/research/projects/{id}/compare", "Side-by-side source comparison (rule-based)", perm="research:read", req=rl.CompareIn, resp=rl.ComparisonOut),
    R("research_lab", "GET", "/research/projects/{id}/hypotheses", "Hypotheses with origin + verification status", perm="research:read", resp=list[rl.HypothesisOut], query="status,origin"),
    R("research_lab", "POST", "/research/projects/{id}/hypotheses", "Add hypothesis (published needs a source paper; generated stays labelled)", perm="research:write", req=rl.HypothesisCreate, resp=rl.HypothesisOut, status=201),
    R("research_lab", "POST", "/research/hypotheses/{hid}/status", "Change verification status (`verified` needs non-paper evidence + human; never self-promoted by agents)", perm="research:write", req=rl.HypothesisStatusIn, resp=rl.HypothesisOut),
    R("research_lab", "POST", "/research/projects/{id}/review-request", "Send project findings to the review queue (collab)", perm="research:write", resp=rl.ReviewRequestOut, status=201),
    # ---- research_reports ----------------------------------------------------------------------------------
    R("research_reports", "POST", "/research/reports", "Generate report from stored records only", perm="research:report", req=rr.ReportCreate, resp=rr.ReportOut, status=201),
    R("research_reports", "GET", "/research/reports", "List reports", perm="research:read", resp=Page[rr.ReportListItem], query="limit,cursor,project_id"),
    R("research_reports", "GET", "/research/reports/{id}", "Get report", perm="research:read", resp=rr.ReportOut),
    R("research_reports", "GET", "/research/reports/{id}/export", "Download (raw): query format=md|pdf; integrity_failed reports are refused", perm="research:report", query="format"),
    R("research_reports", "POST", "/research/reports/{id}/check-citations", "Re-run citation integrity check", perm="research:report", resp=rr.CitationCheckOut),
    R("research_reports", "DELETE", "/research/reports/{id}", "Delete report", perm="research:report", status=204),
    # ---- documents -----------------------------------------------------------------------------------------
    R("documents", "POST", "/documents", "Ingest (async task documents.ingest); returns queued record", perm="documents:write", req=dc.DocIngestIn, resp=dc.DocumentOut, status=202, idem=True),
    R("documents", "GET", "/documents", "List documents", perm="documents:read", resp=Page[dc.DocumentOut], query="limit,cursor,status,collection,q"),
    R("documents", "POST", "/documents/search", "Search chunks with citations (text is untrusted data)", perm="documents:read", req=dc.DocSearchIn, resp=list[dc.DocHitOut]),
    R("documents", "GET", "/documents/{id}", "Get document", perm="documents:read", resp=dc.DocumentOut),
    R("documents", "GET", "/documents/{id}/chunks", "Chunks", perm="documents:read", resp=Page[dc.ChunkOut], query="limit,cursor"),
    R("documents", "POST", "/documents/{id}/reingest", "Re-run pipeline (e.g. after embedding change)", perm="documents:write", resp=dc.DocumentOut, status=202),
    R("documents", "DELETE", "/documents/{id}", "Delete document + chunks + vectors", perm="documents:write", status=204),
    # ---- knowledge_graph -----------------------------------------------------------------------------------
    R("knowledge_graph", "GET", "/knowledge-graph/entities", "List entities", perm="knowledge:read", resp=Page[kg.EntityOut], query="limit,cursor,type,status,q"),
    R("knowledge_graph", "POST", "/knowledge-graph/entities", "Create entity", perm="knowledge:write", req=kg.EntityCreate, resp=kg.EntityOut, status=201),
    R("knowledge_graph", "GET", "/knowledge-graph/entities/{id}", "Get entity", perm="knowledge:read", resp=kg.EntityOut),
    R("knowledge_graph", "PATCH", "/knowledge-graph/entities/{id}", "Edit entity", perm="knowledge:write", req=kg.EntityUpdate, resp=kg.EntityOut),
    R("knowledge_graph", "DELETE", "/knowledge-graph/entities/{id}", "Delete entity + incident edges", perm="knowledge:write", status=204),
    R("knowledge_graph", "GET", "/knowledge-graph/entities/{id}/neighbourhood", "Neighbourhood (depth<=3, capped)", perm="knowledge:read", resp=kg.NeighbourhoodOut, query="depth,limit"),
    R("knowledge_graph", "GET", "/knowledge-graph/relationships", "List relationships", perm="knowledge:read", resp=Page[kg.RelationshipOut], query="limit,cursor,type,entity_id"),
    R("knowledge_graph", "POST", "/knowledge-graph/relationships", "Create relationship (evidence required)", perm="knowledge:write", req=kg.RelationshipCreate, resp=kg.RelationshipOut, status=201),
    R("knowledge_graph", "DELETE", "/knowledge-graph/relationships/{id}", "Delete relationship", perm="knowledge:write", status=204),
    R("knowledge_graph", "GET", "/knowledge-graph/path", "Shortest path between entities", perm="knowledge:read", resp=kg.PathOut, query="source,target,max_depth"),
    R("knowledge_graph", "POST", "/knowledge-graph/extract", "Extract entities/relationships from memory/papers/text (rules; model only if a real provider exists)", perm="knowledge:write", req=kg.ExtractIn, resp=kg.ExtractOut),
    R("knowledge_graph", "GET", "/knowledge-graph/export", "Graph for the UI (capped)", perm="knowledge:read", resp=kg.GraphExportOut, query="limit,type"),
    R("knowledge_graph", "GET", "/knowledge-graph/stats", "Counts", perm="knowledge:read", resp=kg.GraphStatsOut),
    R("knowledge_graph", "GET", "/knowledge-graph/backends", "Backends (sql; neo4j = unavailable interface)", perm="knowledge:read", resp=list[kg.GraphBackendOut]),
    # ---- consolidation -------------------------------------------------------------------------------------
    R("consolidation", "POST", "/consolidation/runs", "Start a consolidation run (task); default dry_run", perm="consolidation:manage", req=cs.RunCreate, resp=cs.RunOut, status=202),
    R("consolidation", "GET", "/consolidation/runs", "Run history", perm="consolidation:read", resp=Page[cs.RunOut], query="limit,cursor,kind,state"),
    R("consolidation", "GET", "/consolidation/runs/{id}", "Run detail", perm="consolidation:read", resp=cs.RunOut),
    R("consolidation", "GET", "/consolidation/duplicates", "Near-duplicate groups", perm="consolidation:read", resp=Page[cs.DuplicateGroupOut], query="limit,cursor,status"),
    R("consolidation", "POST", "/consolidation/duplicates/{id}/decision", "Merge or dismiss (merge keeps provenance links)", perm="consolidation:manage", req=cs.DuplicateDecisionIn, resp=cs.DuplicateGroupOut),
    R("consolidation", "GET", "/consolidation/contradictions", "Detected contradictions with evidence", perm="consolidation:read", resp=Page[cs.ContradictionOut], query="limit,cursor,status"),
    R("consolidation", "POST", "/consolidation/contradictions/{id}/resolve", "Resolve/dismiss", perm="consolidation:manage", req=cs.ContradictionResolveIn, resp=cs.ContradictionOut),
    R("consolidation", "GET", "/consolidation/poison-review", "Poisoning review queue", perm="consolidation:read", resp=Page[cs.PoisonReviewItemOut], query="limit,cursor,status"),
    R("consolidation", "POST", "/consolidation/poison-review/{id}/decision", "Release or purge", perm="consolidation:manage", req=cs.PoisonDecisionIn, resp=cs.PoisonReviewItemOut),
    R("consolidation", "GET", "/consolidation/records/{record_id}/versions", "Record version history", perm="consolidation:read", resp=list[cs.RecordVersionOut]),
)
