"""The shared stub model fixture used by Phase 2-9 tests."""

from __future__ import annotations

from aurora.contracts.gateway import ChatMessage


def test_stub_llm_is_scripted_labelled_and_records_calls(stub_llm):
    from aurora.gateway_routing import invoke

    stub_llm.script(["one", "two"])
    msgs = [ChatMessage(role="user", content="hi")]
    r1, d1 = invoke.complete(None, None, msgs)
    r2, _ = invoke.complete(None, None, msgs)
    r3, _ = invoke.complete(None, None, msgs)
    assert [r1.text, r2.text, r3.text] == ["one", "two", "two"]
    assert r1.simulated and d1.simulated and "not an LLM" in (r1.label or "")
    assert len(stub_llm.calls) == 3
