"""Tables: gateway_model, gateway_routing_policy, gateway_circuit, gateway_usage (all tenant-scoped)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from aurora.db import Base, IdMixin, TenantMixin, TimestampMixin


class GatewayModel(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "gateway_model"
    __table_args__ = (UniqueConstraint("tenant_id", "provider_id", "name", name="uq_gateway_model_provider_name"),)

    provider_id: Mapped[uuid.UUID] = mapped_column(index=True)  # no FK: providers table belongs to gateway_providers
    provider_name: Mapped[str] = mapped_column(default="")  # snapshot; refreshed from the provider when known
    provider_kind: Mapped[str] = mapped_column(default="openai_compatible")
    name: Mapped[str]  # provider-native
    display_name: Mapped[str]
    capabilities: Mapped[list[str]] = mapped_column(JSON, default=list)
    context_window: Mapped[int | None] = mapped_column(default=None)
    input_cost_per_1k: Mapped[float] = mapped_column(default=0.0)
    output_cost_per_1k: Mapped[float] = mapped_column(default=0.0)
    enabled: Mapped[bool] = mapped_column(default=True)
    simulated: Mapped[bool] = mapped_column(default=False)
    source: Mapped[str] = mapped_column(default="manual")  # discovered | manual | builtin
    discovered_at: Mapped[datetime | None] = mapped_column(default=None)
    # registry metadata from the brief. Only values that are actually known are stored (None = unknown).
    version: Mapped[str | None] = mapped_column(default=None)
    licence: Mapped[str | None] = mapped_column(default=None)
    deployment_type: Mapped[str] = mapped_column(default="cloud")  # local | cloud | simulated (derived from provider)
    quantisation: Mapped[str | None] = mapped_column(default=None)
    resources: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    evals: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(default="active")  # lifecycle: active | deprecated


class RoutingPolicy(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "gateway_routing_policy"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_gateway_policy_tenant"),)

    strategy: Mapped[str] = mapped_column(default="local_first")
    default_model_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    preference: Mapped[list[str]] = mapped_column(JSON, default=list)  # ranked model ids (strings)
    allow_simulated_fallback: Mapped[bool] = mapped_column(default=True)


class CircuitRow(IdMixin, TimestampMixin, TenantMixin, Base):
    __tablename__ = "gateway_circuit"
    __table_args__ = (UniqueConstraint("tenant_id", "provider_id", name="uq_gateway_circuit_provider"),)

    provider_id: Mapped[uuid.UUID]
    state: Mapped[str] = mapped_column(default="closed")
    consecutive_failures: Mapped[int] = mapped_column(default=0)
    opened_at: Mapped[datetime | None] = mapped_column(default=None)
    next_probe_at: Mapped[datetime | None] = mapped_column(default=None)
    last_error: Mapped[str | None] = mapped_column(default=None)


class UsageRow(IdMixin, TenantMixin, Base):
    __tablename__ = "gateway_usage"
    __table_args__ = (Index("ix_gateway_usage_tenant_created", "tenant_id", "created_at"),)

    created_at: Mapped[datetime] = mapped_column(index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    model_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    model_name: Mapped[str] = mapped_column(default="")
    provider_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    provider_name: Mapped[str] = mapped_column(default="")
    task_type: Mapped[str] = mapped_column(default="chat")
    prompt_tokens: Mapped[int] = mapped_column(default=0)
    completion_tokens: Mapped[int] = mapped_column(default=0)
    tokens_estimated: Mapped[bool] = mapped_column(default=False)  # True when upstream reported no usage
    cost_usd: Mapped[float] = mapped_column(default=0.0)
    latency_ms: Mapped[float] = mapped_column(default=0.0)
    ok: Mapped[bool] = mapped_column(default=True)
    error: Mapped[str | None] = mapped_column(default=None)  # short code/class name, never message bodies
    simulated: Mapped[bool] = mapped_column(default=False)
    task_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
