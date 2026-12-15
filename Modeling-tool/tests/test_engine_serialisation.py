"""Only one caller may be inside PHREEQC at a time.

IPhreeqc is a single-instance C library with global state, and the engine is
cached, so every tool in this service shares one. FastMCP serves requests
concurrently and the model issues tool calls in parallel.

This is not a performance concern. Two concurrent calls segfault the library:
the container exits 139 and every in-flight request dies with it. That happened
in production -- three concurrent calls across
modeling_fluid_state_from_conductivity and modeling_run_phreeqc_speciation took
the service down and ECS restarted it.

The test records how many threads are inside the engine at once rather than
actually racing the C library, because a regression here would crash the test
runner rather than fail a test.
"""
from __future__ import annotations

import threading
import time

import pytest

import tools.phreeqc_tools as phreeqc_tools
from tools.phreeqc_tools import serialise_engine


class _ConcurrencyRecorder:
    """Stands in for the engine and notices overlapping entry."""

    def __init__(self) -> None:
        self.inside = 0
        self.max_inside = 0
        self._guard = threading.Lock()

    def enter(self) -> None:
        with self._guard:
            self.inside += 1
            self.max_inside = max(self.max_inside, self.inside)

    def leave(self) -> None:
        with self._guard:
            self.inside -= 1


def _hammer(target, n=8, timeout=30):
    threads = [threading.Thread(target=target) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout)
    assert all(not t.is_alive() for t in threads), "a thread never finished; likely deadlock"


class TestTheEngineIsEnteredOneAtATime:
    def test_a_decorated_function_never_overlaps_with_itself(self):
        recorder = _ConcurrencyRecorder()

        @serialise_engine
        def uses_engine():
            recorder.enter()
            time.sleep(0.02)      # long enough that unsynchronised threads would overlap
            recorder.leave()

        _hammer(uses_engine)
        assert recorder.max_inside == 1, (
            f"{recorder.max_inside} callers were inside the engine at once; "
            f"concurrent entry segfaults IPhreeqc"
        )

    def test_two_different_decorated_functions_exclude_each_other(self):
        """The real case: separate tools, one engine."""
        recorder = _ConcurrencyRecorder()

        @serialise_engine
        def speciation_like():
            recorder.enter(); time.sleep(0.02); recorder.leave()

        @serialise_engine
        def fluid_state_like():
            recorder.enter(); time.sleep(0.02); recorder.leave()

        threads = [threading.Thread(target=f)
                   for f in (speciation_like, fluid_state_like) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        assert all(not t.is_alive() for t in threads)
        assert recorder.max_inside == 1

    def test_the_lock_is_released_when_the_body_raises(self):
        """A tool that raises must not strand the engine for everyone else."""
        @serialise_engine
        def explodes():
            raise ValueError("boom")

        for _ in range(3):
            with pytest.raises(ValueError, match="boom"):
                explodes()

        done = []

        @serialise_engine
        def afterwards():
            done.append(True)

        afterwards()
        assert done == [True], "the lock was not released after an exception"

    def test_it_is_reentrant_so_one_tool_may_call_another(self):
        @serialise_engine
        def inner():
            return "inner"

        @serialise_engine
        def outer():
            return inner()

        assert outer() == "inner"

    def test_the_real_entry_points_are_decorated(self):
        """Guards the thing that actually matters: that the decorator is applied."""
        for name in ("run_phreeqc_speciation", "simulate_equilibrium_precipitation"):
            fn = getattr(phreeqc_tools, name)
            assert getattr(fn, "__wrapped__", None) is not None, (
                f"{name} is not wrapped by serialise_engine, so it can enter the "
                f"engine concurrently with another tool"
            )

    def test_the_conductivity_solver_is_decorated_too(self):
        from tools.inverse import fluid_state_from_conductivity

        assert getattr(fluid_state_from_conductivity, "__wrapped__", None) is not None
