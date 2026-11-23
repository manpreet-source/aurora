"""In-process, thread-safe registry of active generations (stop endpoint + one-stream-per-conversation)."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field

from aurora.errors import Conflict


@dataclass
class ActiveGeneration:
    message_id: uuid.UUID
    conversation_id: uuid.UUID
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    cancel: threading.Event = field(default_factory=threading.Event)
    reason: str | None = None
    started: float = field(default_factory=time.monotonic)


class GenerationRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_message: dict[uuid.UUID, ActiveGeneration] = {}

    def conversation_busy(self, tenant_id: uuid.UUID, conversation_id: uuid.UUID) -> bool:
        with self._lock:
            return any(g.conversation_id == conversation_id and g.tenant_id == tenant_id
                       for g in self._by_message.values())

    def register(self, gen: ActiveGeneration) -> None:
        with self._lock:
            if any(g.conversation_id == gen.conversation_id and g.tenant_id == gen.tenant_id
                   for g in self._by_message.values()):
                raise Conflict("A generation is already in progress for this conversation")
            self._by_message[gen.message_id] = gen

    def unregister(self, message_id: uuid.UUID) -> None:
        with self._lock:
            self._by_message.pop(message_id, None)

    def stop(self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID | None,
             message_id: uuid.UUID | None, reason: str = "user") -> list[ActiveGeneration]:
        """Signal matching generations owned by (tenant, user). Returns those signalled."""
        with self._lock:
            hits = [g for g in self._by_message.values()
                    if g.tenant_id == tenant_id and g.user_id == user_id
                    and (message_id is None or g.message_id == message_id)
                    and (conversation_id is None or g.conversation_id == conversation_id)]
        for g in hits:
            g.reason = g.reason or reason
            g.cancel.set()
        return hits

    def active_count(self) -> int:
        with self._lock:
            return len(self._by_message)


registry = GenerationRegistry()
