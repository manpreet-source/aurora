"""The shared in-memory SQLite connection serialises transactions across threads (no interleaved savepoints)."""

from __future__ import annotations

import threading
import time

from aurora.db import SerializedStaticPool, make_engine
from sqlalchemy import text


def test_in_memory_engine_uses_serialized_pool() -> None:
    assert isinstance(make_engine("sqlite://").pool, SerializedStaticPool)


def test_second_thread_waits_for_first_transaction() -> None:
    eng = make_engine("sqlite://")
    order: list[str] = []
    first_in = threading.Event()

    def holder() -> None:
        with eng.connect() as c:
            c.execute(text("select 1"))
            order.append("holder-in")
            first_in.set()
            time.sleep(0.3)
            order.append("holder-out")

    t = threading.Thread(target=holder)
    t.start()
    first_in.wait(5)
    with eng.connect() as c:  # blocks until the holder checks in
        c.execute(text("select 1"))
        order.append("main")
    t.join()
    assert order == ["holder-in", "holder-out", "main"]


def test_same_thread_is_reentrant_and_wait_is_bounded() -> None:
    eng = make_engine("sqlite://")
    with eng.connect() as a, eng.connect() as b:  # same thread: no self-deadlock
        a.execute(text("select 1"))
        b.execute(text("select 1"))
    SerializedStaticPool.wait_seconds, old = 0.2, SerializedStaticPool.wait_seconds
    try:
        done = threading.Event()
        with eng.connect():
            def other() -> None:
                with eng.connect() as c:  # holder never releases within 0.2s: proceeds unserialised, no deadlock
                    c.execute(text("select 1"))
                done.set()

            th = threading.Thread(target=other)
            th.start()
            assert done.wait(5)
            th.join()
    finally:
        SerializedStaticPool.wait_seconds = old
