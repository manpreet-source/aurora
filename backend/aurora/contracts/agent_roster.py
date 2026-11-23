"""agent_roster contract: the 12 roster agents (templates with scoped permissions + real handlers)."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import Field

from .common import Maturity, RequestSchema, Schema


class RosterSpec(Schema):
    key: str
    name: str
    role: str
    scopes: list[str]
    tools: list[str]
    delegates_to: list[str] = Field(default_factory=list)
    description: str


# Authoritative roster. Scopes are explicit and minimal; nothing here is inherited by delegation.
ROSTER: tuple[RosterSpec, ...] = (
    RosterSpec(key="researcher", name="Researcher", role="Find and summarise published sources",
               scopes=["model.complete", "research.search", "document.search", "memory.read", "tools.execute"],
               tools=["web_fetch", "document_search", "memory_search"],
               description="Searches the research lab/sources and returns cited findings; never invents citations."),
    RosterSpec(key="scientific", name="Scientific", role="Formulate hypotheses and experimental designs",
               scopes=["model.complete", "research.search", "memory.read", "simulation.run", "review.request"],
               tools=["calculator", "memory_search"],
               description="Proposes hypotheses labelled AURORA-generated; never marks them verified."),
    RosterSpec(key="programmer", name="Programmer", role="Write and test code in the sandbox",
               scopes=["model.complete", "sandbox.run", "memory.read", "tools.execute"],
               tools=["file_read", "calculator"],
               description="Generates code and runs it ONLY through the sandbox module."),
    RosterSpec(key="data_analyst", name="Data Analyst", role="Compute statistics over provided data",
               scopes=["model.complete", "memory.read", "tools.execute"],
               tools=["calculator", "memory_search", "file_read"],
               description="Real numeric summaries (numpy) over data passed in; reports n and uncertainty."),
    RosterSpec(key="reasoning", name="Reasoning", role="Step-by-step problem solving",
               scopes=["model.complete", "memory.read", "tools.execute"], tools=["calculator", "memory_search"],
               description="Structured reasoning with tool checks; exposes a trace SUMMARY, never raw chain of thought."),
    RosterSpec(key="planning", name="Planning", role="Decompose goals into steps",
               scopes=["model.complete", "memory.read", "policy.read"], tools=["memory_search"],
               description="Produces a bounded, validated plan (steps, owner agent, dependencies)."),
    RosterSpec(key="memory", name="Memory", role="Retrieve and curate knowledge",
               scopes=["memory.read", "memory.write_unverified", "document.search", "model.complete"],
               tools=["memory_search", "document_search"],
               description="Retrieval and unverified note-taking; verification stays human/source-driven."),
    RosterSpec(key="evaluation", name="Evaluation", role="Judge outputs against criteria",
               scopes=["model.complete", "memory.read", "review.request", "tools.execute"], tools=["calculator"],
               description="Scores outputs with explicit rubrics; flags conflicts to review."),
    RosterSpec(key="security", name="Security", role="Review actions and content for risk",
               scopes=["policy.read", "memory.read", "review.request", "model.complete"], tools=["memory_search"],
               description="Reads policy decisions and scanner results; advisory only, cannot grant permissions."),
    RosterSpec(key="innovation", name="Innovation", role="Generate and rank ideas",
               scopes=["model.complete", "memory.read", "research.search", "sandbox.run", "review.request"],
               tools=["memory_search", "document_search"],
               description="Ideas for the Innovation Lab; prototypes only via the sandbox; human review required."),
    RosterSpec(key="simulation", name="Simulation", role="Configure and run simulations",
               scopes=["model.complete", "simulation.run", "memory.read"], tools=["calculator"],
               description="Builds scenarios for sim_core and reports results with assumptions."),
    RosterSpec(key="supervisor", name="Supervisor", role="Coordinate agents (plan, delegate, collect, synthesise)",
               scopes=["model.complete", "delegate", "memory.read", "review.request", "policy.read"], tools=[],
               delegates_to=["researcher", "scientific", "programmer", "data_analyst", "reasoning", "planning",
                             "memory", "evaluation", "security", "innovation", "simulation"],
               description="Runs the bounded supervisor workflow; no tools of its own."),
)
ROSTER_KEYS: tuple[str, ...] = tuple(r.key for r in ROSTER)


class RosterEntryOut(Schema):
    key: str
    name: str
    role: str
    seeded: bool  # present in the registry for this tenant
    enabled: bool
    maturity: Maturity
    handler: str  # dotted path of the real handler
    scopes: list[str]
    tools: list[str]


class SeedOut(Schema):
    created: list[str]
    existing: list[str]


class InvokeIn(RequestSchema):
    input: str = Field(min_length=1, max_length=16_000)
    context: dict[str, Any] = Field(default_factory=dict)  # structured, validated per agent by the roster module
    run_id: uuid.UUID | None = None  # attach to an existing run (limits/counters apply); None = new single-agent run
    model_id: uuid.UUID | None = None


class InvokeOut(Schema):
    agent_key: str
    run_id: uuid.UUID
    status: str  # succeeded | failed | limit_exceeded | denied
    output: dict[str, Any]  # shape per agent; always includes `summary` and `confidence` (None when not derivable)
    tool_calls: int
    simulated: bool  # True when the model provider was the local deterministic fallback / test stub
    provider_label: str | None = None
    error: str | None = None
