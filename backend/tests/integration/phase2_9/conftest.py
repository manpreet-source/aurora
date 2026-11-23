"""Phase 2-9 end-to-end fixtures: the real app (all modules, real task engine, file-backed SQLite) with the shared
scripted `stub_llm` standing in for the model provider. Nothing here calls a network, a real model, a GPU, a quantum
device or a robot; every model output in these tests is the stub's and is asserted to be flagged `simulated`."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from aurora.config import Settings
from fastapi.testclient import TestClient

API = "/api/v1"
TASK_DONE = {"succeeded", "failed", "cancelled"}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(_env_file=None, env="test", database_url=f"sqlite:///{tmp_path / 'p29.db'}",
                    data_dir=tmp_path / "data", secret_key="test-secret-key-0123456789-abcdefghijklmnop",
                    log_level="WARNING", strict_modules=False)


def poll(fn: Callable[[], Any], ok: Callable[[Any], bool], what: str, timeout: float = 20.0) -> Any:
    end = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < end:
        last = fn()
        if ok(last):
            return last
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}; last={last}")


@pytest.fixture
def wait_task(authed_client: TestClient) -> Callable[..., dict[str, Any]]:
    def _wait(task_id: str, statuses: set[str] | None = None, timeout: float = 30.0) -> dict[str, Any]:
        want = statuses or TASK_DONE

        def get() -> dict[str, Any]:
            r = authed_client.get(f"{API}/tasks/{task_id}")
            assert r.status_code == 200, r.text
            return r.json()
        return poll(get, lambda t: t["status"] in want, f"task {task_id} in {want}", timeout)
    return _wait


@pytest.fixture(autouse=True)
def _all_modules_loaded(app: Any, client: TestClient) -> None:
    """Fail loudly (never skip) if any module did not boot: an integration run on a half-loaded app proves nothing."""
    bad = {m.name: m.detail for m in app.state.module_status if m.status != "loaded"}
    assert not bad, f"modules not loaded: {bad}"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Hard guard: any attempt to reach a non-loopback address fails the test (and is recorded). Adapters that hit the
    guard see an OSError and must report `offline`/`unavailable` honestly, which is itself the behaviour under test."""
    import socket

    attempts: list[str] = []
    real_connect, real_gai = socket.socket.connect, socket.getaddrinfo

    def _local(host: Any) -> bool:
        return host in (None, "", "localhost", "127.0.0.1", "::1", "testserver", "0.0.0.0")  # noqa: S104

    def connect(self: socket.socket, address: Any) -> Any:
        if self.family != socket.AF_UNIX and not (isinstance(address, tuple) and _local(address[0])):
            attempts.append(f"connect {address!r}")
            raise OSError("network disabled in integration tests")
        return real_connect(self, address)

    def getaddrinfo(host: Any, *a: Any, **kw: Any) -> Any:
        if not _local(host):
            attempts.append(f"dns {host!r}")
            raise socket.gaierror("network disabled in integration tests")
        return real_gai(host, *a, **kw)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    return attempts


@pytest.fixture
def with_notifications() -> None:
    """Marker fixture: a test requesting it keeps the in-process notification event handler subscribed."""


@pytest.fixture(autouse=True)
def _registry_isolation(client: TestClient, request: pytest.FixtureRequest) -> Any:
    """The service/plugin/event registry is process-global: restore it so one test's stubs never leak into another.

    The notification event handler opens a second SQLite write session inside the producer's request (see the GAP test
    in test_evolution_flow); on SQLite that stalls and drops the notification. Unless a test asks for
    `with_notifications`, it is unsubscribed so flows that merely emit events are not slowed or made flaky by it."""
    import copy

    from aurora import registry
    from aurora.notifications.hooks import on_event

    with registry._lock:
        services = dict(registry._services)
        plugins = copy.copy({k: dict(v) for k, v in registry._plugins.items()})
        handlers = {k: list(v) for k, v in registry._handlers.items()}
        if "with_notifications" not in request.fixturenames:
            for hs in registry._handlers.values():
                while on_event in hs:
                    hs.remove(on_event)
    yield
    with registry._lock:
        registry._services.clear()
        registry._services.update(services)
        registry._plugins.clear()
        registry._plugins.update(plugins)
        registry._handlers.clear()
        registry._handlers.update(handlers)


@pytest.fixture(autouse=True)
def _short_busy_timeout(app: Any, client: TestClient) -> Any:
    """SQLite write-lock waits default to 30 s (aurora.db). Code that opens a second write session inside a request
    (see the notification GAP test) would stall that long per call; bound it to 1.5 s so such a bug costs seconds, not
    half a minute, and is still observable."""
    from sqlalchemy import event

    engine = app.state.engine

    def _set(dbapi_conn: Any, _rec: Any) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA busy_timeout=1500")
        cur.close()

    event.listen(engine, "connect", _set)
    engine.dispose()  # drop pooled connections so new ones pick the shorter timeout up
    yield
    event.remove(engine, "connect", _set)


@pytest.fixture
def wait_task_real() -> Callable[..., dict[str, Any]]:
    """Task waiter for an explicit client (e.g. the cookie-authenticated `registered_client`)."""
    def _wait(c: TestClient, task_id: str, statuses: set[str] | None = None, timeout: float = 30.0) -> dict[str, Any]:
        want = statuses or TASK_DONE

        def get() -> dict[str, Any]:
            r = c.get(f"{API}/tasks/{task_id}")
            assert r.status_code == 200, r.text
            return r.json()
        return poll(get, lambda t: t["status"] in want, f"task {task_id} in {want}", timeout)
    return _wait


@pytest.fixture
def real_client(client: TestClient) -> TestClient:
    """Real cookie login through /auth/register (the shared `registered_client` uses a reserved example.test address
    that the current email validator rejects, so this suite registers its own user)."""
    body = {"email": "owner@example.com", "password": "correct-horse-battery", "display_name": "Owner",
            "tenant_name": "Integration Tenant"}
    r = client.post(f"{API}/auth/register", json=body)
    assert r.status_code == 201, r.text
    client.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    return client


ATOM_FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/" xmlns:arxiv="http://arxiv.org/schemas/atom">
<opensearch:totalResults>2</opensearch:totalResults>
<entry><id>http://arxiv.org/abs/2401.00001v1</id><published>2024-01-02T00:00:00Z</published><title>[synthetic fixture] Sparse routing in mixture models</title><summary>Sparse routing reduces cost in mixture models. Synthetic test fixture, not a real paper.</summary><author><name>A. Fixture</name></author><arxiv:primary_category term="cs.LG"/></entry>
<entry><id>http://arxiv.org/abs/2401.00002v1</id><published>2024-01-03T00:00:00Z</published><title>[synthetic fixture] Retrieval with citations</title><summary>Retrieval with citations improves auditability. Synthetic test fixture, not a real paper.</summary><author><name>B. Fixture</name></author></entry>
</feed>"""


@pytest.fixture
def offline_sources(app: Any, client: TestClient) -> dict[str, Any]:
    """All four research adapters, none able to reach the network: arXiv is the REAL adapter over an
    httpx.MockTransport serving a synthetic Atom feed; the others are the real adapters switched off (`enabled=False`).
    Registered both on app.state (HTTP routes) and as `research_source` plugins (agents, discovery)."""
    import httpx
    from aurora import registry
    from aurora.research_sources.arxiv import ArxivSource
    from aurora.research_sources.crossref import CrossrefSource
    from aurora.research_sources.openalex import OpenAlexSource
    from aurora.research_sources.pubmed import PubMedSource

    class FastArxiv(ArxivSource):
        rate_per_second = 1000.0  # real arXiv spacing is 3 s; irrelevant to an offline transport

    import re

    def feed(req: httpx.Request) -> httpx.Response:
        want = req.url.params.get("id_list")  # id lookup returns just that entry, search returns both
        if not want:
            return httpx.Response(200, content=ATOM_FEED.encode())
        entries = re.findall(r"<entry>.*?</entry>", ATOM_FEED, re.S)
        keep = [e for e in entries if f"/abs/{want}v" in e]
        head, tail = ATOM_FEED.split("<entry>", 1)[0], "</feed>"
        return httpx.Response(200, content=(head + "".join(keep) + tail).encode())

    srcs: dict[str, Any] = {
        "arxiv": FastArxiv(transport=httpx.MockTransport(feed)),
        "crossref": CrossrefSource(enabled=False), "openalex": OpenAlexSource(enabled=False), "pubmed": PubMedSource(enabled=False)}
    app.state.research_sources = srcs
    for name, impl in srcs.items():
        registry.register_plugin("research_source", name, impl)
    return srcs
