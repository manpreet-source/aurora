"""A STOP-state read that races with engage/release must not repopulate the cache with the stale state."""

from __future__ import annotations

import pytest
from aurora.contracts.common import AuthContext
from aurora.contracts.security import StopStateOut
from aurora.security import service
from sqlalchemy.orm import Session


def test_stale_load_that_races_with_a_change_is_not_cached(db: Session, owner_ctx: AuthContext,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    service.clear_stop_cache()
    calls = {"n": 0}
    real = service._load_stop

    def racing_load(session: Session, tenant_id):  # noqa: ANN001
        calls["n"] += 1
        stale = real(session, tenant_id)
        if calls["n"] == 1:
            service.clear_stop_cache()  # an engage/release lands between our read and our cache write
        return stale

    monkeypatch.setattr(service, "_load_stop", racing_load)
    first = service.stop_state(db, owner_ctx, use_cache=True)
    assert isinstance(first, StopStateOut) and calls["n"] == 1
    service.stop_state(db, owner_ctx, use_cache=True)
    assert calls["n"] == 2, "the racing (possibly stale) result must not have been cached"
    service.stop_state(db, owner_ctx, use_cache=True)
    assert calls["n"] == 2, "a clean load is cached"
