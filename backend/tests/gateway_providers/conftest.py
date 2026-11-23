from __future__ import annotations

from collections.abc import Iterator

import pytest
from aurora.gateway_providers.adapters import set_transport


@pytest.fixture(autouse=True)
def _reset_transport() -> Iterator[None]:
    yield
    set_transport(None)
