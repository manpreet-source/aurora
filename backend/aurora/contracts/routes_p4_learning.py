"""Phase 4 route tables: learning_validation, learning_sched, learning_reports, eval_bench."""

from __future__ import annotations

from . import eval_bench as eb
from . import learning_reports as lr
from . import learning_sched as ls
from . import learning_validation as lv
from .common import Page
from .routes_base import R, Route

ROUTES: tuple[Route, ...] = (
    # ---- learning_validation -------------------------------------------------------------------------------
    R("learning_validation", "POST", "/learning/validation/candidates", "Validate a knowledge candidate (accept/reject with reasons)", perm="learning:review", req=lv.CandidateIn, resp=lv.CandidateOut, status=201),
    R("learning_validation", "GET", "/learning/validation/candidates", "List candidates", perm="learning:read", resp=Page[lv.CandidateOut], query="limit,cursor,status"),
    R("learning_validation", "GET", "/learning/validation/candidates/{id}", "Get candidate", perm="learning:read", resp=lv.CandidateOut),
    R("learning_validation", "GET", "/learning/validation/stats", "Counts + top reject reasons", perm="learning:read", resp=lv.ValidationStatsOut),
    R("learning_validation", "GET", "/learning/validation/policy", "Validation policy", perm="learning:read", resp=lv.ValidationPolicyOut),
    R("learning_validation", "PUT", "/learning/validation/policy", "Update policy (audited)", perm="learning:manage", req=lv.ValidationPolicyIn, resp=lv.ValidationPolicyOut),
    R("learning_validation", "POST", "/learning/validation/leakage-check", "Train/validation/test leakage + eval-overlap detection", perm="learning:review", req=lv.LeakageIn, resp=lv.LeakageReport),
    R("learning_validation", "POST", "/learning/validation/split", "Leakage-safe seeded split", perm="learning:review", req=lv.SplitIn, resp=lv.SplitOut),
    # ---- learning_sched ------------------------------------------------------------------------------------
    R("learning_sched", "GET", "/learning/jobs", "List jobs", perm="learning:read", resp=list[ls.JobOut]),
    R("learning_sched", "POST", "/learning/jobs", "Create job", perm="learning:manage", req=ls.JobCreate, resp=ls.JobOut, status=201),
    R("learning_sched", "GET", "/learning/jobs/{id}", "Get job", perm="learning:read", resp=ls.JobOut),
    R("learning_sched", "PATCH", "/learning/jobs/{id}", "Edit job", perm="learning:manage", req=ls.JobUpdate, resp=ls.JobOut),
    R("learning_sched", "DELETE", "/learning/jobs/{id}", "Delete job (history kept)", perm="learning:manage", status=204),
    R("learning_sched", "POST", "/learning/jobs/{id}/pause", "Pause", perm="learning:manage", resp=ls.JobOut),
    R("learning_sched", "POST", "/learning/jobs/{id}/resume", "Resume", perm="learning:manage", resp=ls.JobOut),
    R("learning_sched", "POST", "/learning/jobs/{id}/run-now", "Submit a run now through the task engine", perm="learning:run", resp=ls.JobRunOut, status=202),
    R("learning_sched", "GET", "/learning/jobs/{id}/runs", "Run history of a job", perm="learning:read", resp=Page[ls.JobRunOut], query="limit,cursor"),
    R("learning_sched", "GET", "/learning/runs", "All runs", perm="learning:read", resp=Page[ls.JobRunOut], query="limit,cursor,status"),
    R("learning_sched", "GET", "/learning/workflows", "Daily/weekly/monthly workflow definitions", perm="learning:read", resp=list[ls.WorkflowDefOut]),
    R("learning_sched", "GET", "/learning/scheduler", "Scheduler status", perm="learning:read", resp=ls.SchedulerStatusOut),
    # ---- learning_reports ----------------------------------------------------------------------------------
    R("learning_reports", "POST", "/learning/reports", "Generate report from real data (honest empty state)", perm="learning:run", req=lr.LearningReportCreate, resp=lr.LearningReportOut, status=201),
    R("learning_reports", "GET", "/learning/reports", "List reports", perm="learning:read", resp=Page[lr.LearningReportListItem], query="limit,cursor,period"),
    R("learning_reports", "GET", "/learning/reports/{id}", "Get report", perm="learning:read", resp=lr.LearningReportOut),
    R("learning_reports", "GET", "/learning/reports/{id}/export", "Markdown export (raw text/markdown)", perm="learning:read"),
    # ---- eval_bench ----------------------------------------------------------------------------------------
    R("eval_bench", "GET", "/eval/suites", "Registered suites with availability", perm="eval:read", resp=list[eb.SuiteOut]),
    R("eval_bench", "POST", "/eval/suites/reload", "Re-scan datasets/evaluation", perm="eval:manage", resp=list[eb.SuiteOut]),
    R("eval_bench", "POST", "/eval/runs", "Start a benchmark run (task eval.run); scores only from executed items", perm="eval:run", req=eb.EvalRunCreate, resp=eb.EvalRunOut, status=202),
    R("eval_bench", "GET", "/eval/runs", "List runs", perm="eval:read", resp=Page[eb.EvalRunOut], query="limit,cursor,state"),
    R("eval_bench", "GET", "/eval/runs/{id}", "Get run", perm="eval:read", resp=eb.EvalRunOut),
    R("eval_bench", "GET", "/eval/runs/{id}/items", "Per-item results", perm="eval:read", resp=Page[eb.EvalItemOut], query="limit,cursor,suite_key,verdict"),
    R("eval_bench", "POST", "/eval/runs/{id}/cancel", "Cancel run", perm="eval:run", resp=eb.EvalRunOut),
    R("eval_bench", "POST", "/eval/compare", "Compare two runs", perm="eval:read", req=eb.CompareRunsIn, resp=eb.CompareRunsOut),
    R("eval_bench", "POST", "/eval/baselines", "Pin a run as a stable baseline", perm="eval:manage", req=eb.BaselineCreate, resp=eb.BaselineOut, status=201),
    R("eval_bench", "GET", "/eval/baselines", "List baselines", perm="eval:read", resp=list[eb.BaselineOut]),
    R("eval_bench", "POST", "/eval/gate", "Regression gate: candidate run vs baseline", perm="eval:run", req=eb.GateIn, resp=eb.GateOut),
)
