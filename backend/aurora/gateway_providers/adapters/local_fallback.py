"""Deterministic offline fallback. NOT an LLM: rule-based echo/summary of the input, never reasoning."""

from __future__ import annotations

import re
from collections.abc import Iterator

from aurora.contracts.gateway import (
    LOCAL_FALLBACK_LABEL,
    CompletionChunk,
    CompletionRequest,
    CompletionResult,
    ModelInfo,
    ProviderKind,
    ProviderStatus,
    Usage,
)

MODEL_NAME = "local-fallback-v1"
_SENT = re.compile(r"(?<=[.!?])\s+")


def _tokens(text: str) -> int:
    return len(text.split())


def render(req: CompletionRequest) -> str:
    """Pure function of the request: same input -> same output."""
    user = [m.content for m in req.messages if m.role == "user"]
    header = f"[{LOCAL_FALLBACK_LABEL}]"
    if not user or not user[-1].strip():
        return f"{header}\nNo user message to respond to."
    last = user[-1].strip()
    sentences = [s for s in _SENT.split(last) if s]
    lines = [header,
             "No language model is connected, so this is a rule-based reply that only restates your input.",
             f"Your last message: {len(last.split())} word(s), {len(sentences)} sentence(s), "
             f"{len(user)} user turn(s) in this conversation.",
             f"First sentence: {sentences[0][:200]}"]
    if len(sentences) > 1:
        lines.append(f"Last sentence: {sentences[-1][:200]}")
    if last.rstrip().endswith("?"):
        lines.append("Your message is a question; answering it requires a real model provider.")
    lines.append("Configure a provider (for example vLLM or Ollama) under Models to get real answers.")
    return "\n".join(lines)


class LocalFallbackAdapter:
    kind = ProviderKind.local_fallback

    def _result(self, req: CompletionRequest) -> tuple[str, str, Usage]:
        text = render(req)
        finish = "stop"
        if req.max_tokens and _tokens(text) > req.max_tokens:
            text, finish = "".join(re.findall(r"\S+\s*", text)[: req.max_tokens]).rstrip(), "length"
        p = sum(_tokens(m.content) for m in req.messages)
        return text, finish, Usage(prompt_tokens=p, completion_tokens=_tokens(text), total_tokens=p + _tokens(text))

    def complete(self, req: CompletionRequest) -> CompletionResult:
        text, finish, usage = self._result(req)
        return CompletionResult(text=text, finish_reason=finish, usage=usage, model=MODEL_NAME,
                                provider_kind=self.kind, simulated=True, label=LOCAL_FALLBACK_LABEL)

    def stream(self, req: CompletionRequest) -> Iterator[CompletionChunk]:
        text, finish, usage = self._result(req)
        for piece in re.findall(r"\S+\s*", text):
            yield CompletionChunk(delta=piece)
        yield CompletionChunk(finish_reason=finish, usage=usage)

    def list_models(self) -> list[ModelInfo]:
        return [ModelInfo(name=MODEL_NAME, capabilities=["chat"])]

    def health(self) -> tuple[ProviderStatus, str]:
        return ProviderStatus.healthy, f"{LOCAL_FALLBACK_LABEL}; always available, offline"
