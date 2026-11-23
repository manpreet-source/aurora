"""Fakes for sibling modules (conversations, gateway_routing, security, memory) injected via integrations.override."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from aurora.chat_stream import integrations as ext
from aurora.chat_stream import service
from aurora.clock import utcnow
from aurora.contracts.gateway import CompletionChunk, CompletionResult, ProviderKind, Usage
from aurora.errors import NotFound, SystemStopped


class FakeConversations:
    def __init__(self) -> None:
        self.convs: dict[uuid.UUID, SimpleNamespace] = {}
        self.msgs: list[SimpleNamespace] = []
        self._tick = 0

    def create(self, db: Any, ctx: Any, *, title: Any = None, model_id: Any = None,
               system_prompt: Any = None) -> SimpleNamespace:
        c = SimpleNamespace(id=uuid.uuid4(), title="New chat", model_id=model_id, system_prompt=None,
                            tenant_id=ctx.tenant_id, user_id=ctx.user_id)
        self.convs[c.id] = c
        return c

    def get_owned(self, db: Any, ctx: Any, cid: uuid.UUID) -> SimpleNamespace:
        c = self.convs.get(cid)
        if not c or c.tenant_id != ctx.tenant_id or c.user_id != ctx.user_id:
            raise NotFound("Conversation not found")
        return c

    def add_message(self, db: Any, ctx: Any, cid: uuid.UUID, role: str, content: str, **meta: Any) -> SimpleNamespace:
        self._tick += 1
        m = SimpleNamespace(id=uuid.uuid4(), conversation_id=cid, role=role, content=content, tenant_id=ctx.tenant_id,
                            status="complete", parent_id=None, model_name=None, provider_kind=None, simulated=False,
                            created_at=utcnow() + timedelta(seconds=self._tick), attachments=[], **{
                                k: v for k, v in meta.items() if k not in ("status", "parent_id", "model_name",
                                                                           "provider_kind", "simulated",
                                                                           "attachments")})
        for k in ("status", "parent_id", "model_name", "provider_kind", "simulated", "attachments"):
            if k in meta:
                setattr(m, k, meta[k])
        self.msgs.append(m)
        return m

    def update_message(self, db: Any, ctx: Any, mid: uuid.UUID, **fields: Any) -> None:
        m = self.get_message(db, ctx, mid)
        for k, v in fields.items():
            setattr(m, k, v)

    def get_message(self, db: Any, ctx: Any, mid: uuid.UUID) -> SimpleNamespace:
        for m in self.msgs:
            if m.id == mid and m.tenant_id == ctx.tenant_id:
                return m
        raise NotFound("Message not found")

    def list_messages(self, db: Any, ctx: Any, cid: uuid.UUID, *, limit: Any = None, cursor: Any = None) -> Any:
        self.get_owned(db, ctx, cid)
        return SimpleNamespace(items=[m for m in self.msgs if m.conversation_id == cid], next_cursor=None)


class FakeStream:
    """Stand-in for RoutedStream. `gate` (Event) blocks iteration after the first chunk until set."""

    def __init__(self, chunks: list[CompletionChunk | Exception], *, simulated: bool = True,
                 gate: threading.Event | None = None, finish: str = "stop") -> None:
        self.decision = SimpleNamespace(model_id=uuid.uuid4(), provider_id=uuid.uuid4(),
                                        provider_kind=ProviderKind.local_fallback if simulated
                                        else ProviderKind.openai_compatible,
                                        model_name="fake-model", simulated=simulated)
        self._chunks, self._gate, self.closed = chunks, gate, False
        self.result = CompletionResult(text="", finish_reason=finish, model="fake-model",
                                       provider_kind=self.decision.provider_kind, simulated=simulated,
                                       usage=Usage(prompt_tokens=7, completion_tokens=3, total_tokens=10))

    def __iter__(self) -> Iterator[CompletionChunk]:
        for i, c in enumerate(self._chunks):
            if i == 1 and self._gate is not None:
                self._gate.wait(5)
            if isinstance(c, Exception):
                raise c
            yield c

    def close(self) -> None:
        self.closed = True


class FakeGateway:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.next: FakeStream | Exception = FakeStream([CompletionChunk(delta="Hello "), CompletionChunk(delta="world")])

    def stream(self, db: Any, ctx: Any, messages: list[Any], **kw: Any) -> FakeStream:
        self.calls.append({"messages": messages, **kw})
        if isinstance(self.next, Exception):
            raise self.next
        return self.next


class FakeSecurity:
    def __init__(self) -> None:
        self.stopped = False
        self.verdicts: dict[str, str] = {}  # substring -> verdict

    def assert_not_stopped(self, db: Any, ctx: Any, scope: Any = None) -> None:
        if self.stopped:
            raise SystemStopped("STOP engaged")

    def require_allowed(self, db: Any, ctx: Any, action: str, *a: Any, **k: Any) -> None:
        return None

    def scan_text(self, db: Any, ctx: Any, text: str, source: str) -> Any:
        verdict = next((v for k, v in self.verdicts.items() if k in text), "clean")
        return SimpleNamespace(verdict=verdict, findings=[])


class FakeMemory:
    def __init__(self) -> None:
        self.hits: list[Any] = []

    def search(self, db: Any, ctx: Any, body: Any) -> list[Any]:
        return self.hits


def mem_hit(content: str, *, score: float = 0.9, status: str = "active") -> Any:
    rec = SimpleNamespace(id=uuid.uuid4(), content=content, kind="fact", verification="user_verified",
                          status=status, trust_score=0.8)
    return SimpleNamespace(record=rec, score=score)


@pytest.fixture
def fakes() -> Iterator[SimpleNamespace]:
    f = SimpleNamespace(conv=FakeConversations(), gw=FakeGateway(), sec=FakeSecurity(), mem=FakeMemory())
    ext.override("conversations", f.conv)
    ext.override("gateway_routing", f.gw)
    ext.override("security", f.sec)
    ext.override("memory", f.mem)
    ext.override("budgets", SimpleNamespace(check=lambda *a, **k: None))
    ext.override("audit", SimpleNamespace(record=lambda *a, **k: None))
    yield f
    ext.clear_overrides()
    assert service.registry.active_count() == 0


@pytest.fixture
def api(authed_client: Any, fakes: SimpleNamespace) -> Any:
    return authed_client
