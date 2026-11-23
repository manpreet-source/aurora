"""Rate limits: limiter semantics, per-principal keying, 429 contract, login throttling, no unauthenticated bucket burning."""

from __future__ import annotations

import pytest
from aurora.errors import RateLimited
from aurora.security import router as sec_router
from aurora.security.ratelimit import RateLimiter

from .conftest import PW, P, World


class FakeClock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture(autouse=True)
def _reset():  # noqa: ANN202
    sec_router.scan_limiter.reset()
    sec_router.evaluate_limiter.reset()
    yield
    sec_router.scan_limiter.reset()
    sec_router.evaluate_limiter.reset()


def test_limiter_window_and_denials_do_not_extend_lockout() -> None:
    clk = FakeClock()
    rl = RateLimiter(3, 10, clock=clk)
    assert [rl.check("k").allowed for _ in range(3)] == [True, True, True]
    assert rl.check("k").allowed is False
    clk.t += 9
    for _ in range(20):  # hammering while limited must not push the window out
        assert rl.check("k").allowed is False
    clk.t += 1.01
    assert rl.check("k").allowed is True


def test_limiter_keys_are_independent_and_bounded() -> None:
    clk = FakeClock()
    rl = RateLimiter(1, 60, max_keys=5, clock=clk)
    assert rl.check("a").allowed and not rl.check("a").allowed
    assert rl.check("b").allowed  # another principal is unaffected
    for i in range(50):  # key flood cannot grow memory unboundedly
        rl.check(f"flood-{i}")
    assert len(rl._hits) <= 5


def test_enforce_raises_429_with_retry_after() -> None:
    rl = RateLimiter(1, 30, clock=FakeClock())
    rl.enforce("k")
    with pytest.raises(RateLimited) as ei:
        rl.enforce("k")
    assert ei.value.headers and int(ei.value.headers["Retry-After"]) >= 1


@pytest.mark.parametrize(("limiter", "path", "body"), [
    ("scan_limiter", "/security/scan", {"text": "hello"}),
    ("evaluate_limiter", "/security/evaluate", {"action": "chat.generate"}),
])
def test_endpoint_limits_are_per_user_and_return_contract_429(
        world: World, monkeypatch: pytest.MonkeyPatch, limiter: str, path: str, body: dict) -> None:
    monkeypatch.setattr(sec_router, limiter, RateLimiter(2, 60))
    c, a, b = world.client, world.h["analyst"], world.h["operator"]
    assert [c.post(P + path, headers=a, json=body).status_code for _ in range(2)] == [200, 200]
    r = c.post(P + path, headers=a, json=body)
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
    assert int(r.headers["Retry-After"]) >= 1
    assert c.post(P + path, headers=b, json=body).status_code == 200  # other user, same tenant: independent
    assert c.post(P + path, headers=world.b_owner, json=body).status_code == 200  # other tenant: independent


def test_unauthenticated_and_forbidden_calls_do_not_consume_a_victims_budget(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sec_router, "scan_limiter", RateLimiter(2, 60))
    c = world.client
    for _ in range(10):
        assert c.post(f"{P}/security/scan", json={"text": "x"}).status_code == 401
    assert c.post(f"{P}/security/scan", headers=world.h["analyst"], json={"text": "x"}).status_code == 200


def test_login_throttle_is_per_account_and_does_not_leak_existence(world: World) -> None:
    c = world.client
    bad = {"email": "viewer-a@example.com", "password": "definitely-wrong-1"}
    codes = [c.post(f"{P}/auth/login", json=bad).status_code for _ in range(5)]
    assert codes[:4] == [401] * 4
    r = c.post(f"{P}/auth/login", json={"email": "viewer-a@example.com", "password": PW})  # correct pw is also blocked
    assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited" and int(r.headers["Retry-After"]) > 0
    assert c.post(f"{P}/auth/login", json={"email": "analyst-a@example.com", "password": PW}).status_code == 200
    c.cookies.clear()
    # unknown accounts are throttled the same way (no oracle for account existence)
    ghost = {"email": "ghost@example.com", "password": "definitely-wrong-1"}
    seq = [c.post(f"{P}/auth/login", json=ghost).status_code for _ in range(6)]
    assert seq[-1] == 429 and set(seq[:4]) == {401}
