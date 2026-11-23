"""Registers the `agent_directory` service consumed by agent_messages (enabled flag + delegation allow-list)."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import FastAPI
from sqlalchemy.orm import Session

from .. import registry
from ..contracts.common import AuthContext
from . import service

SERVICE_DIRECTORY = "agent_directory"


@dataclass(frozen=True)
class DirectoryEntry:
    enabled: bool
    may_delegate_to: frozenset[str]


class AgentDirectory:
    def lookup(self, db: Session, ctx: AuthContext) -> dict[str, DirectoryEntry]:
        out: dict[str, DirectoryEntry] = {}
        for row in service._tenant_rows(db, ctx.tenant_id):
            collab = row.collaboration or {}
            out[row.key] = DirectoryEntry(row.status == "enabled", frozenset(collab.get("may_delegate_to") or ()))
        return out


def install(app: FastAPI) -> None:
    if registry.get_service(SERVICE_DIRECTORY) is None:  # never displace an explicitly registered provider
        registry.register_service(SERVICE_DIRECTORY, AgentDirectory())
