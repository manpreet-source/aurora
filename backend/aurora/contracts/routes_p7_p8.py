"""Phase 7-8 route tables: sandbox, sim_core, sim_domains, innovation, quantum, quantum_providers, cognitive, robotics."""

from __future__ import annotations

from . import cognitive as cg
from . import innovation as inn
from . import quantum as q
from . import quantum_providers as qp
from . import robotics as rb
from . import sandbox as sb
from . import sim_core as sc
from .common import Page
from .routes_base import R, Route

ROUTES: tuple[Route, ...] = (
    # ---- sandbox -------------------------------------------------------------------------------------------
    R("sandbox", "GET", "/sandbox/capabilities", "Backends, guarantees AND non-guarantees", perm="sandbox:read", resp=sb.SandboxCapabilitiesOut),
    R("sandbox", "POST", "/sandbox/analyze", "Static analysis only (ruff/bandit/builtin); no execution", perm="sandbox:run", req=sb.AnalyzeIn, resp=sb.StaticAnalysisOut),
    R("sandbox", "POST", "/sandbox/runs", "Run code in the sandbox (policy `sandbox.run.<purpose>`; strict isolation refused when unattainable)", perm="sandbox:run", req=sb.SandboxRunIn, resp=sb.SandboxRunOut, status=201),
    R("sandbox", "GET", "/sandbox/runs", "List runs", perm="sandbox:read", resp=Page[sb.SandboxRunOut], query="limit,cursor,status,purpose"),
    R("sandbox", "GET", "/sandbox/runs/{id}", "Get run with logs", perm="sandbox:read", resp=sb.SandboxRunOut),
    R("sandbox", "GET", "/sandbox/runs/{id}/artifacts", "Artifacts", perm="sandbox:read", resp=list[sb.SandboxArtifactOut]),
    R("sandbox", "GET", "/sandbox/runs/{id}/artifacts/{name}", "Download artifact (raw, attachment, nosniff)", perm="sandbox:read"),
    R("sandbox", "DELETE", "/sandbox/runs/{id}", "Delete run + artifacts", perm="sandbox:manage", status=204),
    # ---- sim_core ------------------------------------------------------------------------------------------
    R("sim_core", "GET", "/simulation/status", "Engine status (mode=simulation; MuJoCo/Isaac unavailable)", perm="sim:read", resp=sc.SimEngineStatusOut),
    R("sim_core", "POST", "/simulation/scenarios", "Create scenario (assumptions + validation notes required)", perm="sim:run", req=sc.ScenarioCreate, resp=sc.ScenarioOut, status=201),
    R("sim_core", "GET", "/simulation/scenarios", "List scenarios", perm="sim:read", resp=Page[sc.ScenarioOut], query="limit,cursor,domain,q"),
    R("sim_core", "POST", "/simulation/scenarios/validate", "Validate without saving", perm="sim:read", req=sc.ScenarioCreate, resp=sc.ValidateScenarioOut),
    R("sim_core", "GET", "/simulation/scenarios/{id}", "Get scenario", perm="sim:read", resp=sc.ScenarioOut),
    R("sim_core", "PATCH", "/simulation/scenarios/{id}", "Edit scenario (bumps version)", perm="sim:run", req=sc.ScenarioUpdate, resp=sc.ScenarioOut),
    R("sim_core", "DELETE", "/simulation/scenarios/{id}", "Delete scenario (runs keep their copy)", perm="sim:manage", status=204),
    R("sim_core", "POST", "/simulation/scenarios/{id}/runs", "Run (seeded, reproducible)", perm="sim:run", req=sc.SimRunCreate, resp=sc.SimRunOut, status=201),
    R("sim_core", "GET", "/simulation/runs", "Run history", perm="sim:read", resp=Page[sc.SimRunOut], query="limit,cursor,scenario_id,domain,state"),
    R("sim_core", "POST", "/simulation/runs/compare", "Compare runs", perm="sim:read", req=sc.CompareRunsIn, resp=sc.CompareRunsOut),
    R("sim_core", "GET", "/simulation/runs/{id}", "Get run", perm="sim:read", resp=sc.SimRunOut),
    R("sim_core", "GET", "/simulation/runs/{id}/series", "Time series / tables of a run", perm="sim:read"),
    R("sim_core", "GET", "/simulation/runs/{id}/export", "Export CSV/JSON (raw): query format=csv|json", perm="sim:read", query="format"),
    # ---- sim_domains ---------------------------------------------------------------------------------------
    R("sim_domains", "GET", "/simulation/domains", "Domain plugins with parameters + documented assumptions", perm="sim:read", resp=list[sc.SimDomainOut]),
    R("sim_domains", "GET", "/simulation/domains/{name}", "One domain", perm="sim:read", resp=sc.SimDomainOut),
    # ---- innovation ----------------------------------------------------------------------------------------
    R("innovation", "POST", "/innovation/ideas", "Create idea", perm="innovation:write", req=inn.IdeaCreate, resp=inn.IdeaOut, status=201),
    R("innovation", "GET", "/innovation/ideas", "List ideas", perm="innovation:read", resp=Page[inn.IdeaOut], query="limit,cursor,stage,q"),
    R("innovation", "GET", "/innovation/ideas/{id}", "Get idea", perm="innovation:read", resp=inn.IdeaOut),
    R("innovation", "POST", "/innovation/ideas/{id}/advance", "Advance a stage (gates enforced; `human_review`->`approved_release` is not reachable here)", perm="innovation:write", req=inn.AdvanceIn, resp=inn.IdeaOut),
    R("innovation", "POST", "/innovation/ideas/{id}/artifacts", "Add artifact", perm="innovation:write", req=inn.ArtifactCreate, resp=inn.ArtifactOut, status=201),
    R("innovation", "GET", "/innovation/ideas/{id}/artifacts", "Artifacts", perm="innovation:read", resp=list[inn.ArtifactOut]),
    R("innovation", "GET", "/innovation/artifacts/{artifact_id}/content", "Artifact content (raw text/plain, nosniff)", perm="innovation:read"),
    R("innovation", "POST", "/innovation/ideas/{id}/prototype-run", "Run a code artifact (+tests) via the SANDBOX contract only", perm="innovation:write", req=inn.PrototypeRunIn, resp=sb.SandboxRunOut, status=201),
    R("innovation", "POST", "/innovation/ideas/{id}/review", "Human review decision (reviewer != creator; approve records a release record, deploys nothing)", perm="innovation:approve", req=inn.ReviewDecisionIn, resp=inn.IdeaOut),
    R("innovation", "GET", "/innovation/ideas/{id}/release-record", "Release record (if approved)", perm="innovation:read", resp=inn.ReleaseRecordOut),
    # ---- quantum -------------------------------------------------------------------------------------------
    R("quantum", "GET", "/quantum/capabilities", "Capabilities (always labelled simulation)", perm="quantum:read", resp=q.QuantumCapabilitiesOut),
    R("quantum", "POST", "/quantum/circuits", "Save a validated circuit", perm="quantum:run", req=q.CircuitCreate, resp=q.CircuitOut, status=201),
    R("quantum", "GET", "/quantum/circuits", "List circuits", perm="quantum:read", resp=Page[q.CircuitOut], query="limit,cursor"),
    R("quantum", "GET", "/quantum/circuits/{id}", "Get circuit", perm="quantum:read", resp=q.CircuitOut),
    R("quantum", "DELETE", "/quantum/circuits/{id}", "Delete circuit", perm="quantum:manage", status=204),
    R("quantum", "POST", "/quantum/jobs", "Submit simulator job (seeded; sync for small circuits)", perm="quantum:run", req=q.QuantumJobCreate, resp=q.QuantumJobOut, status=201),
    R("quantum", "GET", "/quantum/jobs", "Job history", perm="quantum:read", resp=Page[q.QuantumJobOut], query="limit,cursor,state"),
    R("quantum", "GET", "/quantum/jobs/{id}", "Get job + result", perm="quantum:read", resp=q.QuantumJobOut),
    R("quantum", "POST", "/quantum/jobs/{id}/cancel", "Cancel a queued/running job", perm="quantum:run", resp=q.QuantumJobOut),
    # ---- quantum_providers ---------------------------------------------------------------------------------
    R("quantum_providers", "GET", "/quantum/providers", "Providers (numpy, qiskit-aer, IBM = unavailable w/o credentials)", perm="quantum:read", resp=list[qp.ProviderOut]),
    R("quantum_providers", "POST", "/quantum/providers/crosscheck", "Cross-check numpy vs qiskit-aer on a circuit", perm="quantum:run", req=qp.CrossCheckIn, resp=qp.CrossCheckOut),
    R("quantum_providers", "GET", "/quantum/providers/{name}/capabilities", "Hardware/capability check", perm="quantum:read", resp=qp.ProviderCapabilityOut),
    R("quantum_providers", "POST", "/quantum/vqe/demo", "Hybrid VQE-style demo minimiser (simulation)", perm="quantum:run", req=qp.VqeIn, resp=qp.VqeOut),
    # ---- cognitive -----------------------------------------------------------------------------------------
    R("cognitive", "GET", "/cognitive/self-assessment", "Self-assessment from real eval/feedback records (empty when none)", perm="cognitive:read", resp=cg.SelfAssessmentOut),
    R("cognitive", "POST", "/cognitive/uncertainty", "Heuristic uncertainty estimate (labelled)", perm="cognitive:run", req=cg.UncertaintyIn, resp=cg.UncertaintyOut),
    R("cognitive", "GET", "/cognitive/calibration", "ECE/reliability from graded records", perm="cognitive:read", resp=cg.CalibrationOut),
    R("cognitive", "POST", "/cognitive/knowledge-limits", "What the knowledge base can/cannot answer", perm="cognitive:run", req=cg.KnowledgeLimitIn, resp=cg.KnowledgeLimitOut),
    R("cognitive", "POST", "/cognitive/trace-summary", "Reasoning-trace SUMMARY of a run/task (never raw chain of thought)", perm="cognitive:run", req=cg.TraceSummaryIn, resp=cg.TraceSummaryOut),
    R("cognitive", "GET", "/cognitive/errors", "Recognised errors from real failures", perm="cognitive:read", resp=list[cg.RecognisedError], query="limit"),
    R("cognitive", "GET", "/cognitive/research-registry", "BCI/neural/cognitive-modelling registry (experimental, no hardware)", perm="cognitive:read", resp=list[cg.ResearchEntryOut]),
    R("cognitive", "POST", "/cognitive/research-registry", "Add registry entry", perm="cognitive:run", req=cg.ResearchEntryCreate, resp=cg.ResearchEntryOut, status=201),
    # ---- robotics ------------------------------------------------------------------------------------------
    R("robotics", "GET", "/robotics/adapters", "Adapters (real = unavailable; simulated labelled)", perm="robotics:read", resp=list[rb.AdapterOut]),
    R("robotics", "GET", "/robotics/profiles", "Robot profiles", perm="robotics:read", resp=list[rb.ProfileOut]),
    R("robotics", "POST", "/robotics/profiles", "Create profile", perm="robotics:manage", req=rb.ProfileCreate, resp=rb.ProfileOut, status=201),
    R("robotics", "GET", "/robotics/devices", "Devices", perm="robotics:read", resp=list[rb.DeviceOut]),
    R("robotics", "POST", "/robotics/devices", "Register device (real adapters -> 503 unavailable)", perm="robotics:manage", req=rb.DeviceCreate, resp=rb.DeviceOut, status=201),
    R("robotics", "GET", "/robotics/devices/{id}", "Get device", perm="robotics:read", resp=rb.DeviceOut),
    R("robotics", "DELETE", "/robotics/devices/{id}", "Remove device", perm="robotics:manage", status=204),
    R("robotics", "GET", "/robotics/devices/{id}/state", "Device state", perm="robotics:read", resp=dict),
    R("robotics", "POST", "/robotics/devices/{id}/commands", "Issue command: HIGH risk, bound approval required (409 approval_required)", perm="robotics:actuate", req=rb.CommandIn, resp=rb.CommandOut, status=201),
    R("robotics", "GET", "/robotics/devices/{id}/commands", "Command log", perm="robotics:read", resp=Page[rb.CommandOut], query="limit,cursor,status"),
)
