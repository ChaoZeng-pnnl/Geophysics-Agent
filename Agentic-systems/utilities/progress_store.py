"""Per-thread record of which tool the agent is running right now.

A tool-heavy turn takes minutes behind one blocking POST /agent/query, and the
client has no way to tell a long PHREEQC run from a hung service. This store is
what the frontend polls in the meantime.

Like ``review_store``, it is deliberately process-local and not durable: it is a
liveness signal with the lifetime of the request that produces it, not a record.
The record of what ran is the structured log line and the Langfuse trace. Under
the ALB the poll rides the same sticky session as the query, so it reaches the
task actually doing the work.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Optional

_MAX_COMPLETED = 40


class ProgressStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._store: dict[str, dict[str, Any]] = {}

    def start_turn(self, thread_id: str) -> None:
        """Clear the previous turn's trail and start timing this one."""
        with self._lock:
            self._store[thread_id] = {
                "running": None,
                "completed": [],
                "started_at": time.time(),
            }

    def tool_started(self, thread_id: str, tool_name: str) -> None:
        with self._lock:
            state = self._store.setdefault(
                thread_id, {"running": None, "completed": [], "started_at": time.time()}
            )
            state["running"] = tool_name

    def tool_finished(self, thread_id: str, tool_name: str, ok: bool = True) -> None:
        with self._lock:
            state = self._store.get(thread_id)
            if state is None:
                return
            completed = state["completed"]
            completed.append({"tool": tool_name, "ok": ok})
            # Bounded: a runaway loop must not grow this without limit.
            del completed[:-_MAX_COMPLETED]
            if state.get("running") == tool_name:
                state["running"] = None

    def end_turn(self, thread_id: str) -> None:
        with self._lock:
            state = self._store.get(thread_id)
            if state is not None:
                state["running"] = None
                state["finished_at"] = time.time()

    def snapshot(self, thread_id: str) -> dict[str, Any]:
        with self._lock:
            state = self._store.get(thread_id)
            if state is None:
                return {"running": None, "completed": [], "started_at": None}
            return {
                "running": state.get("running"),
                "completed": list(state.get("completed") or []),
                "started_at": state.get("started_at"),
                "finished_at": state.get("finished_at"),
            }


progress_store = ProgressStore()


def make_progress_callback(thread_id: str) -> Optional[Any]:
    """A LangChain callback that reports tool starts and stops into the store.

    Returns None if the callback base class cannot be imported, so a progress
    feature can never be the reason a query fails.
    """
    try:
        from langchain_core.callbacks import BaseCallbackHandler
    except ImportError:  # pragma: no cover - langchain_core is a hard dependency
        return None

    class _ProgressCallback(BaseCallbackHandler):
        """on_tool_end carries no tool name, only the run_id it started with,
        so the name is remembered here for the life of the call."""

        def __init__(self) -> None:
            self._names: dict[Any, str] = {}

        def _name_for(self, kwargs: dict) -> str:
            return self._names.pop(kwargs.get("run_id"), None) or kwargs.get("name") or "tool"

        def on_tool_start(self, serialized, input_str, **kwargs):
            name = (serialized or {}).get("name") or kwargs.get("name") or "tool"
            self._names[kwargs.get("run_id")] = name
            progress_store.tool_started(thread_id, name)

        def on_tool_end(self, output, **kwargs):
            progress_store.tool_finished(thread_id, self._name_for(kwargs), ok=True)

        def on_tool_error(self, error, **kwargs):
            progress_store.tool_finished(thread_id, self._name_for(kwargs), ok=False)

    return _ProgressCallback()
