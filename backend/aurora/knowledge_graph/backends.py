"""Graph backends. `sql` is the real one; `neo4j` is an interface boundary only and always reports unavailable."""

from __future__ import annotations

from typing import Any, Protocol

from ..contracts.common import Availability
from ..contracts.knowledge_graph import GraphBackendOut
from ..errors import Unavailable


class GraphBackend(Protocol):
    name: str

    def availability(self) -> tuple[Availability, str]: ...
    def neighbours(self, tenant_id: Any, entity_id: Any, depth: int) -> Any: ...
    def shortest_path(self, tenant_id: Any, source: Any, target: Any, max_depth: int) -> Any: ...


class Neo4jBackend:
    """No driver, no connection: every operation raises Unavailable. Exists so a real adapter can implement it later."""

    name = "neo4j"

    def availability(self) -> tuple[Availability, str]:
        return Availability.unavailable, "Neo4j adapter is an interface only; no driver or server is configured."

    def neighbours(self, tenant_id: Any, entity_id: Any, depth: int) -> Any:
        raise Unavailable("Neo4j backend is unavailable")

    def shortest_path(self, tenant_id: Any, source: Any, target: Any, max_depth: int) -> Any:
        raise Unavailable("Neo4j backend is unavailable")


def list_backends() -> list[GraphBackendOut]:
    out = [GraphBackendOut(name="sql", availability=Availability.available,
                           detail="Entities and relationships stored in the application database; BFS traversal in Python.")]
    a, d = Neo4jBackend().availability()
    out.append(GraphBackendOut(name="neo4j", availability=a, detail=d))
    return out
