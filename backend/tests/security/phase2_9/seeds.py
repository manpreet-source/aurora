"""Seed one tenant with objects of (nearly) every new resource kind: API where it is synchronous and cheap, generic rows
(`rowfactory`) for everything that is normally produced by a background task, a model or an external system."""

from __future__ import annotations

import base64
import uuid
from collections.abc import Callable
from typing import Any

from aurora.contracts.common import AuthContext
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from .conftest import P
from .rowfactory import make_row

CANARY = "TNTA-CANARY"
SeedLog = list[tuple[str, str, str, int]]  # (kind, method, path, status)


class Seeder:
    def __init__(self, actor: Callable[[AuthContext], TestClient], ctx: AuthContext, db: Session, marker: str) -> None:
        self.actor, self.ctx, self.db, self.marker = actor, ctx, db, marker
        self.ids: dict[str, str] = {}
        self.bodies: dict[tuple[str, str], dict[str, Any]] = {}
        self.api_calls: list[tuple[str, str, int, int]] = []  # method, path, status, audit events delta
        self.failed: list[str] = []

    # -- helpers --------------------------------------------------------------------------------------------------
    def _audit_count(self) -> int:
        from aurora.audit.models import AuditEvent
        from sqlalchemy import func, select
        self.db.rollback()  # end any open read snapshot: a stale snapshot cannot upgrade to a write on file-backed SQLite
        self.db.info.pop("tenant_id", None)
        n = int(self.db.execute(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.tenant_id == self.ctx.tenant_id)).scalar_one())
        self.db.rollback()
        return n

    def api(self, kind: str, method: str, path: str, body: dict[str, Any] | None = None, *, key: str = "id",
            template: str | None = None, ok: tuple[int, ...] = (200, 201, 202), keep: bool = True) -> Any:
        c = self.actor(self.ctx)
        before = self._audit_count()
        r = c.request(method, f"{P}{path}", json=body)
        self.api_calls.append((method, template or path, r.status_code, self._audit_count() - before))
        if r.status_code not in ok:
            self.failed.append(f"{kind}: {method} {path} -> {r.status_code} {r.text[:160]}")
            return None
        data = r.json() if r.content else {}
        if keep and kind and isinstance(data, dict) and key in data:
            self.ids[kind] = str(data[key])
        if body is not None and template:
            self.bodies[(method, template)] = body
        return data

    def row(self, __kind: str, model: type[Any], **kw: Any) -> Any:
        self.db.rollback()
        self.db.info["tenant_id"] = self.ctx.tenant_id
        obj = make_row(self.db, model, self.ctx.tenant_id, marker=self.marker)
        for k, v in kw.items():
            setattr(obj, k, v)
        self.db.commit()
        self.ids.setdefault(__kind, str(obj.id))
        self.db.info.pop("tenant_id", None)
        return obj

    # -- seeding --------------------------------------------------------------------------------------------------
    def run(self) -> dict[str, str]:  # noqa: C901, PLR0915 - one flat recipe list is the clearest form
        m = self.marker
        a = self.api
        # tools / allowlists / executions
        a("", "PUT", "/tools/allowlists/agent_seed", {"tools": ["calculator"]}, template="/tools/allowlists/{agent_key}")
        self.ids["agent_key"] = "agent_seed"
        a("tool_exec", "POST", "/tools/calculator/execute", {"args": {"expression": "1+1"}})
        ex = self.actor(self.ctx).get(f"{P}/tools/executions").json()["items"]
        if ex:
            self.ids["tool_exec"] = str(ex[0]["id"])
        # agents
        ag = a("agent", "POST", "/agents", {"key": "seed_agent", "name": f"{m} agent", "scopes": ["model.complete"]},
               template="/agents")
        a("", "POST", f"/agents/{ag['id']}/enable") if ag else None
        # collab
        a("collab_proposal", "POST", "/collab/proposals", {"title": f"{m} proposal", "mode": "suggest"},
          template="/collab/proposals")
        a("", "POST", "/collab/feedback", {"target_type": "message", "target_id": "t1", "rating": 1})
        a("", "POST", "/collab/expert-knowledge", {"content": f"{m} expert fact", "domain": "physics"})
        # research lab
        a("project", "POST", "/research/projects", {"title": f"{m} project", "objective": "study graphene"})
        pid = self.ids.get("project")
        if pid:
            paper = a("paper", "POST", f"/research/projects/{pid}/papers", {"title": f"{m} paper", "abstract": "x"},
                      template="/research/projects/{id}/papers")
            a("note", "POST", f"/research/projects/{pid}/notes", {"body": f"{m} note"}, key="id",
              template="/research/projects/{id}/notes")
            a("hypothesis", "POST", f"/research/projects/{pid}/hypotheses",
              {"statement": f"{m} hypothesis", "origin": "user"}, template="/research/projects/{id}/hypotheses")
            a("report", "POST", "/research/reports", {"project_id": pid}, template="/research/reports")
            del paper
        # documents / knowledge graph / learning validation / memory
        a("entity", "POST", "/knowledge-graph/entities", {"name": f"{m} entity", "type": "concept"})
        e1 = self.ids.get("entity")
        e2 = a("", "POST", "/knowledge-graph/entities", {"name": f"{m} entity two", "type": "concept"}, keep=False)
        if e1 and e2:
            a("relationship", "POST", "/knowledge-graph/relationships",
              {"source_id": e1, "target_id": e2["id"], "type": "related_to",
               "evidence": [{"source_type": "user", "source_id": "t", "quote": "q"}]})
        a("candidate", "POST", "/learning/validation/candidates",
          {"content": f"{m} water boils at 100 degrees celsius at sea level", "source_type": "user", "license": "mit"})
        rec = a("record", "POST", "/memory/records", {"content": f"{m} memory", "kind": "fact",
                                                       "source": {"type": "user"}, "shared": True})
        del rec
        # learning scheduler / reports
        a("ljob", "POST", "/learning/jobs", {"name": f"{m} job", "workflow": "consolidation.run"})
        a("lreport", "POST", "/learning/reports", {"period": "daily"})
        # evolution (real observation -> proposal)
        c = self.actor(self.ctx)
        c.post(f"{P}/tools/calculator/execute", json={"args": {"expression": "1/0"}})
        sc = a("", "POST", "/evolution/observations/scan", {}, keep=False)
        if sc and sc["observations"]:
            a("proposal", "POST", "/evolution/proposals", {
                "title": f"{m} proposal", "observation_ids": [sc["observations"][0]["id"]],
                "diagnosis": "calculator fails on division by zero", "kind": "prompt",
                "target": "agent:researcher.system_prompt", "change": {"system_prompt": f"{m} prompt"}},
              template="/evolution/proposals")
        # training dataset (sync)
        from aurora.training import service as training_service
        a("tdataset", "POST", "/training/datasets", {"name": f"{m} ds", "items": training_service.bundled_demo_items(),
                                                     "source": "authored", "license": "CC0-1.0"})
        # experiments
        a("experiment", "POST", "/experiments", {"title": f"{m} exp", "question": "does x improve y?",
                                                 "hypothesis": "x improves y", "executor": "simulation"})
        a("exp_dataset", "POST", "/experiments/datasets", {"name": f"{m} ds", "license": "CC0-1.0", "source": "authored"})
        # simulation
        a("scenario", "POST", "/simulation/scenarios", {
            "name": f"{m} scenario", "domain": "physics.projectile",
            "parameters": {"speed": 10.0, "angle_deg": 45.0}, "assumptions": "no drag, flat ground, point mass",
            "validation_notes": "compare against analytic range formula"}, template="/simulation/scenarios")
        if self.ids.get("scenario"):
            a("sim_run", "POST", f"/simulation/scenarios/{self.ids['scenario']}/runs", {"seed": 1},
              template="/simulation/scenarios/{id}/runs")
        # innovation
        a("idea", "POST", "/innovation/ideas", {"title": f"{m} idea", "description": "an idea for testing"})
        if self.ids.get("idea"):
            a("artifact", "POST", f"/innovation/ideas/{self.ids['idea']}/artifacts",
              {"kind": "note", "name": f"{m}.md", "content": f"{m} content"}, key="id",
              template="/innovation/ideas/{id}/artifacts")
        # quantum
        circuit = {"num_qubits": 1, "num_clbits": 1, "ops": [{"gate": "H", "targets": [0]},
                                                             {"gate": "MEASURE", "targets": [0], "clbit": 0}]}
        a("circuit", "POST", "/quantum/circuits", {"name": f"{m} circuit", "circuit": circuit})
        if self.ids.get("circuit"):
            a("qjob", "POST", "/quantum/jobs", {"circuit_id": self.ids["circuit"], "shots": 16, "seed": 1})
        # robotics
        a("profile", "POST", "/robotics/profiles", {"name": f"{m} profile", "adapter": "simulated_arm"})
        a("device", "POST", "/robotics/devices", {"name": f"{m} arm", "adapter": "simulated_arm"},
          template="/robotics/devices")
        # platform
        a("object", "POST", "/storage/objects", {"name": f"{m}.txt", "content_base64": base64.b64encode(m.encode()).decode()})
        a("webhook", "POST", "/notifications/webhooks", {"url": "https://hooks.example.com/in", "secret": "s" * 24},
          template="/notifications/webhooks")
        a("backup", "POST", "/backups", {"label": f"{m} backup"})
        a("", "POST", "/hf/download-plans", {"repo_id": "org/model"}, keep=False, ok=(200, 201, 202, 502, 503))
        self.generic_rows()
        self.ids.pop("", None)
        return self.ids

    def generic_rows(self) -> None:
        """Kinds normally created by background tasks / models / external systems: junk placeholder rows."""
        from aurora.agent_graph.models import AgentGraphCheckpoint, AgentGraphWorkflow
        from aurora.agent_messages.models import AgentConflictRow, AgentRunRow
        from aurora.collab.models import CollabReviewItem
        from aurora.consolidation.models import (
            ConsolidationContradiction,
            ConsolidationDuplicateGroup,
            ConsolidationPoisonItem,
            ConsolidationRun,
        )
        from aurora.discovery.models import DiscoveryProject
        from aurora.documents.models import DocumentsDocument
        from aurora.eval_bench.models import EvalBenchRun
        from aurora.evo_release.models import EvoRelease
        from aurora.experiments.models import ExperimentRun
        from aurora.notifications.models import NotificationRow
        from aurora.sandbox.models import SandboxRun
        from aurora.training.models import TrainingJob, TrainingModelVersion

        self.row("run", AgentRunRow)
        self.row("conflict", AgentConflictRow, run_id=uuid.UUID(self.ids["run"]))
        wf = self.row("workflow", AgentGraphWorkflow, phase="plan", status="running")
        self.row("", AgentGraphCheckpoint, workflow_id=wf.id)
        self.row("review_item", CollabReviewItem)
        self.row("document", DocumentsDocument, status="stored")
        self.row("cons_run", ConsolidationRun, kind="all", state="succeeded")
        self.row("dup", ConsolidationDuplicateGroup)
        self.row("contra", ConsolidationContradiction)
        self.row("poison", ConsolidationPoisonItem)
        self.row("eval_run", EvalBenchRun)
        self.row("release", EvoRelease, target="agent_prompt", status="active")
        self.row("discovery", DiscoveryProject)
        guarantees = {"scrubbed_env": True, "temp_workspace": True, "cpu_time_limit": True, "memory_limit": False,
                      "wall_timeout": True, "network_disabled": False, "filesystem_isolated": False,
                      "process_isolated": False, "notes": []}
        self.row("sbx_run", SandboxRun, purpose="manual", status="succeeded", backend="subprocess",
                 isolation="best_effort", result={"status": "succeeded", "backend": "subprocess",
                                                  "isolation_requested": "best_effort", "guarantees": guarantees,
                                                  "stdout": self.marker})
        self.row("notification", NotificationRow)
        self.row("tjob", TrainingJob)
        self.row("tmodel", TrainingModelVersion)
        if "experiment" in self.ids:
            self.row("exp_run", ExperimentRun, experiment_id=uuid.UUID(self.ids["experiment"]))
        else:
            self.row("exp_run", ExperimentRun)
