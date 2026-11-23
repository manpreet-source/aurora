"""Phase 5-6 route tables: evo_pipeline, evo_release, training, experiments, discovery."""

from __future__ import annotations

from . import discovery as dv
from . import evo_pipeline as ep
from . import evo_release as er
from . import experiments as ex
from . import training as tr
from .common import Page
from .routes_base import R, Route
from .sandbox import SandboxRunIn, SandboxRunOut

ROUTES: tuple[Route, ...] = (
    # ---- evo_pipeline --------------------------------------------------------------------------------------
    R("evo_pipeline", "GET", "/evolution/observations", "Observations derived from real failures/low scores", perm="evolution:read", resp=Page[ep.ObservationOut], query="limit,cursor,source"),
    R("evo_pipeline", "POST", "/evolution/observations/scan", "Scan real task/tool/eval/agent records for new observations", perm="evolution:propose", req=ep.ScanIn, resp=ep.ScanOut),
    R("evo_pipeline", "GET", "/evolution/proposals", "List proposals", perm="evolution:read", resp=Page[ep.ProposalOut], query="limit,cursor,stage,kind"),
    R("evo_pipeline", "POST", "/evolution/proposals", "Create proposal from observations (code kind = sandbox only)", perm="evolution:propose", req=ep.ProposalCreate, resp=ep.ProposalOut, status=201),
    R("evo_pipeline", "GET", "/evolution/proposals/{id}", "Get proposal", perm="evolution:read", resp=ep.ProposalOut),
    R("evo_pipeline", "POST", "/evolution/proposals/{id}/advance", "Advance one stage (gate enforced; approval/deployment stages not reachable here)", perm="evolution:propose", req=ep.AdvanceIn, resp=ep.ProposalOut),
    R("evo_pipeline", "POST", "/evolution/proposals/{id}/experiment", "Run baseline+candidate benchmarks (eval tasks)", perm="evolution:propose", req=ep.ExperimentIn, resp=ep.ProposalOut, status=202),
    R("evo_pipeline", "POST", "/evolution/proposals/{id}/sandbox", "Code candidates: run in the sandbox ONLY", perm="evolution:propose", req=SandboxRunIn, resp=SandboxRunOut, status=201),
    R("evo_pipeline", "POST", "/evolution/proposals/{id}/security-review", "Record security review (reviewer != proposer)", perm="evolution:review", req=ep.SecurityReviewIn, resp=ep.ProposalOut),
    R("evo_pipeline", "POST", "/evolution/proposals/{id}/approve", "Approve with bound security approval (approver != proposer)", perm="evolution:approve", req=ep.ApproveIn, resp=ep.ProposalOut),
    R("evo_pipeline", "POST", "/evolution/proposals/{id}/reject", "Reject", perm="evolution:review", req=ep.RejectIn, resp=ep.ProposalOut),
    R("evo_pipeline", "GET", "/evolution/proposals/{id}/evidence", "Evidence record (real eval/sandbox/security data)", perm="evolution:read", resp=ep.EvidenceOut),
    # ---- evo_release ---------------------------------------------------------------------------------------
    R("evo_release", "POST", "/evolution/releases", "Start staged release of an APPROVED prompt/config/routing candidate", perm="evolution:release", req=er.ReleaseCreate, resp=er.ReleaseOut, status=201),
    R("evo_release", "GET", "/evolution/releases", "Deployment history", perm="evolution:read", resp=Page[er.ReleaseOut], query="limit,cursor,status"),
    R("evo_release", "GET", "/evolution/releases/{id}", "Get release", perm="evolution:read", resp=er.ReleaseOut),
    R("evo_release", "POST", "/evolution/releases/{id}/advance", "Advance to the next stage (blocked while regression detected)", perm="evolution:release", req=er.AdvanceStageIn, resp=er.ReleaseOut),
    R("evo_release", "POST", "/evolution/releases/{id}/rollback", "Manual rollback to the previous config version", perm="evolution:rollback", req=er.RollbackIn, resp=er.ReleaseOut),
    R("evo_release", "GET", "/evolution/releases/{id}/monitor", "Monitoring data (real metrics; insufficient_data when too few samples)", perm="evolution:read", resp=er.MonitorOut),
    R("evo_release", "POST", "/evolution/releases/{id}/check", "Run regression check now (may auto-rollback)", perm="evolution:release", resp=er.MonitorOut),
    R("evo_release", "GET", "/evolution/releases/{id}/events", "Release events", perm="evolution:read", resp=list[er.DeploymentEventOut]),
    R("evo_release", "GET", "/evolution/config", "Active config versions per target", perm="evolution:read", resp=list[er.ConfigVersionOut]),
    R("evo_release", "GET", "/evolution/config/history", "All config versions", perm="evolution:read", resp=Page[er.ConfigVersionOut], query="limit,cursor,target"),
    # ---- training ------------------------------------------------------------------------------------------
    R("training", "GET", "/training/trainers", "Trainer plugins (GPU trainers = unavailable)", perm="training:read", resp=list[tr.TrainerOut]),
    R("training", "POST", "/training/datasets", "Register + validate dataset (provenance, licence, dedup)", perm="training:run", req=tr.DatasetCreate, resp=tr.DatasetOut, status=201),
    R("training", "GET", "/training/datasets", "List datasets", perm="training:read", resp=Page[tr.DatasetOut], query="limit,cursor"),
    R("training", "GET", "/training/datasets/{id}", "Get dataset", perm="training:read", resp=tr.DatasetOut),
    R("training", "POST", "/training/datasets/{id}/split", "Leakage-checked split", perm="training:run", req=tr.SplitDatasetIn, resp=tr.DatasetOut),
    R("training", "POST", "/training/jobs", "Start training job (task training.run)", perm="training:run", req=tr.JobCreate, resp=tr.JobOut, status=202),
    R("training", "GET", "/training/jobs", "List jobs", perm="training:read", resp=Page[tr.JobOut], query="limit,cursor,state"),
    R("training", "GET", "/training/jobs/{id}", "Get job", perm="training:read", resp=tr.JobOut),
    R("training", "GET", "/training/jobs/{id}/checkpoints", "Checkpoints", perm="training:read", resp=list[tr.CheckpointOut]),
    R("training", "POST", "/training/jobs/{id}/cancel", "Cancel job", perm="training:run", resp=tr.JobOut),
    R("training", "GET", "/training/models", "Model version registry", perm="training:read", resp=Page[tr.ModelVersionOut], query="limit,cursor,name,stage"),
    R("training", "GET", "/training/models/{id}", "Get model version", perm="training:read", resp=tr.ModelVersionOut),
    R("training", "POST", "/training/models/{id}/stage", "Change stage (`active` needs bound approval; registry pointer only)", perm="training:manage", req=tr.StageChangeIn, resp=tr.ModelVersionOut),
    R("training", "POST", "/training/models/{id}/compare", "Compare two versions", perm="training:read", req=tr.CompareModelsIn, resp=tr.CompareModelsOut),
    R("training", "POST", "/training/models/{id}/regression-test", "Regression test vs the previous version", perm="training:manage", resp=tr.RegressionOut),
    R("training", "POST", "/training/models/{id}/rollback", "Make this version the active one again (needs bound approval)", perm="training:manage", req=tr.StageChangeIn, resp=tr.RollbackOut),
    # ---- experiments ---------------------------------------------------------------------------------------
    R("experiments", "POST", "/experiments", "Register experiment", perm="experiments:write", req=ex.ExperimentCreate, resp=ex.ExperimentOut, status=201),
    R("experiments", "GET", "/experiments", "List experiments", perm="experiments:read", resp=Page[ex.ExperimentOut], query="limit,cursor,status,q"),
    R("experiments", "GET", "/experiments/progress", "Dashboard counts (completed/ongoing/failed/reproducible)", perm="experiments:read", resp=ex.ProgressOut),
    R("experiments", "GET", "/experiments/datasets", "Datasets", perm="experiments:read", resp=list[ex.DatasetOut]),
    R("experiments", "POST", "/experiments/datasets", "Create dataset", perm="experiments:write", req=ex.DatasetCreate, resp=ex.DatasetOut, status=201),
    R("experiments", "GET", "/experiments/datasets/{id}/versions", "Dataset versions", perm="experiments:read", resp=list[ex.DatasetVersionOut]),
    R("experiments", "POST", "/experiments/datasets/{id}/versions", "Add immutable dataset version", perm="experiments:write", req=ex.DatasetVersionCreate, resp=ex.DatasetVersionOut, status=201),
    R("experiments", "GET", "/experiments/runs/{run_id}", "Get run", perm="experiments:read", resp=ex.RunOut),
    R("experiments", "GET", "/experiments/runs/{run_id}/reproduction", "Reproduction check vs original run", perm="experiments:read", resp=ex.ReproductionCheckOut),
    R("experiments", "GET", "/experiments/{id}", "Get experiment", perm="experiments:read", resp=ex.ExperimentOut),
    R("experiments", "PATCH", "/experiments/{id}", "Edit (draft only; completed = immutable 409)", perm="experiments:write", req=ex.ExperimentUpdate, resp=ex.ExperimentOut),
    R("experiments", "POST", "/experiments/{id}/runs", "Run (task experiments.run); results only from the executor", perm="experiments:run", req=ex.RunCreate, resp=ex.RunOut, status=202),
    R("experiments", "GET", "/experiments/{id}/runs", "Runs of an experiment", perm="experiments:read", resp=list[ex.RunOut]),
    R("experiments", "POST", "/experiments/{id}/complete", "Complete with conclusion + limitations (immutable afterwards)", perm="experiments:run", req=ex.CompleteIn, resp=ex.ExperimentOut),
    R("experiments", "POST", "/experiments/{id}/reproduce", "Re-run with same seed/config and compare", perm="experiments:run", resp=ex.ReproduceOut, status=202),
    # ---- discovery -----------------------------------------------------------------------------------------
    R("discovery", "POST", "/discovery/projects", "Start discovery lifecycle (task discovery.run) with review gates", perm="discovery:run", req=dv.DiscoveryCreate, resp=dv.DiscoveryOut, status=201),
    R("discovery", "GET", "/discovery/projects", "List", perm="discovery:read", resp=Page[dv.DiscoveryOut], query="limit,cursor,status"),
    R("discovery", "GET", "/discovery/projects/{id}", "Get", perm="discovery:read", resp=dv.DiscoveryOut),
    R("discovery", "GET", "/discovery/projects/{id}/stages", "Stage records", perm="discovery:read", resp=list[dv.StageOut]),
    R("discovery", "GET", "/discovery/projects/{id}/findings", "Findings with evidence links", perm="discovery:read", resp=list[dv.FindingOut]),
    R("discovery", "POST", "/discovery/projects/{id}/gates/{stage}/decide", "Decide a human review gate", perm="discovery:review", req=dv.GateDecisionIn, resp=dv.DiscoveryOut),
    R("discovery", "POST", "/discovery/projects/{id}/cancel", "Cancel", perm="discovery:run", resp=dv.DiscoveryOut),
)
