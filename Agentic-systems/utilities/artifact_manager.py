"""Out-of-band artifact store — keeps large tool outputs out of the LLM context."""

import json
import logging
import os
import threading
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from langchain_core.messages import ToolMessage


# Threads whose artifacts may be found from any bucket. The sandbox tools take
# thread_id from the model and it defaults to this placeholder, so an artifact
# stored under the real thread has to stay reachable or every push fails. Any
# other thread_id is a real conversation and is answered from its own bucket
# only — one user's tool output is not another's to read.
_PLACEHOLDER_THREAD_IDS = frozenset({"", "shared-session-id"})


class ArtifactManager:
    """Out-of-band store for tool results, bounded in both directions.

    The bounds are not decoration. This runs in a long-lived ECS task: every
    tool result was deep-copied in and nothing was ever evicted, so the process
    grew with traffic until it was restarted. The caps below are deliberately
    generous compared with one turn's working set (a multi-run analysis stores
    perhaps a dozen artifacts) and still bound the process.
    """

    def __init__(
        self,
        max_artifacts_per_thread: int | None = None,
        max_threads: int | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._store: dict[str, dict[str, dict[str, Any]]] = {}
        self._max_preview_items = 7
        self._max_preview_depth = 4
        self._max_preview_chars = 2000
        self._max_content_preview_chars = 2000
        self._max_artifacts_per_thread = int(
            max_artifacts_per_thread
            if max_artifacts_per_thread is not None
            else os.getenv("ARTIFACT_MAX_PER_THREAD", "60")
        )
        self._max_threads = int(
            max_threads if max_threads is not None
            else os.getenv("ARTIFACT_MAX_THREADS", "200")
        )

    def _new_id(self) -> str:
        return f"artifact_{uuid4().hex[:12]}"

    def _truncate(self, value: str, limit: int | None = None) -> str:
        lim = limit or self._max_preview_chars
        return value if len(value) <= lim else value[: max(0, lim - 3)] + "..."

    def _summarize(self, value: Any, depth: int = 0) -> Any:
        if depth >= self._max_preview_depth:
            return {"type": type(value).__name__, "truncated": True}
        if isinstance(value, dict):
            keys = list(value.keys())
            sample = keys[: self._max_preview_items]
            omitted = len(keys) - len(sample)
            return {
                "type": "object",
                "num_keys": len(keys),
                "keys": sample,
                "has_more_keys": omitted > 0,
                "omitted_keys": omitted,
                "sample": {k: self._summarize(value[k], depth + 1) for k in sample},
            }
        if isinstance(value, list):
            sample = value[: self._max_preview_items]
            omitted = len(value) - len(sample)
            return {
                "type": "array",
                "length": len(value),
                "has_more_items": omitted > 0,
                "omitted_items": omitted,
                "sample": [self._summarize(v, depth + 1) for v in sample],
            }
        if isinstance(value, str):
            preview = self._truncate(value)
            return {"type": "string", "length": len(value), "preview": preview, "preview_truncated": len(preview) < len(value)}
        if isinstance(value, (int, float, bool)) or value is None:
            return {"type": type(value).__name__, "value": value}
        return {"type": type(value).__name__, "repr": self._truncate(repr(value))}

    def _normalize_content(self, content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return self._truncate(json.dumps(content, default=str), self._max_content_preview_chars)
        return self._truncate(str(content), self._max_content_preview_chars)

    def _summary_for(self, stored: dict[str, Any]) -> dict[str, Any]:
        return {
            "artifact_ref_id": stored["id"],
            "tool_name": stored["tool_name"],
            "created_at": stored["created_at"],
            "content_preview": self._truncate(
                self._normalize_content(stored["content"]), self._max_content_preview_chars
            ),
            "artifact_summary": self._summarize(stored["artifact"]),
        }

    def store_tool_result(self, thread_id: str, tool_name: str, content: Any, artifact: Any) -> dict[str, Any]:
        """Store one tool result and return its summary.

        Storing the same result twice returns the first copy rather than making
        a second. Each tool output passes through here twice — once from the
        capture callback as the call finishes, once from the compression pass
        when the graph returns — so without this every artifact was held, and
        deep-copied, in duplicate.
        """
        with self._lock:
            existing = self._find_duplicate(thread_id, tool_name, content, artifact)
            if existing is not None:
                return self._summary_for(existing)

        artifact_id = self._new_id()
        stored = {
            "id": artifact_id,
            "tool_name": tool_name,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "content": deepcopy(content),
            "artifact": deepcopy(artifact),
        }
        with self._lock:
            bucket = self._store.setdefault(thread_id, {})
            bucket[artifact_id] = stored
            self._evict_locked(thread_id)
        return {
            "artifact_ref_id": artifact_id,
            "tool_name": tool_name,
            "created_at": stored["created_at"],
            "content_preview": self._truncate(self._normalize_content(content), self._max_content_preview_chars),
            "artifact_summary": self._summarize(artifact),
        }

    def _find_duplicate(
        self, thread_id: str, tool_name: str, content: Any, artifact: Any
    ) -> dict[str, Any] | None:
        """The newest entry for this tool holding exactly this result, if any.

        Only the newest is compared: the duplicate we are guarding against is
        the same result arriving twice for one tool call, not an identical
        result from a call made much earlier.
        """
        bucket = self._store.get(thread_id)
        if not bucket:
            return None
        for stored in reversed(list(bucket.values())):
            if stored["tool_name"] != tool_name:
                continue
            if stored["content"] == content and stored["artifact"] == artifact:
                return stored
            return None
        return None

    def _evict_locked(self, thread_id: str) -> None:
        """Drop the oldest artifacts, and the least-recently-written threads.

        Called with the lock held. Eviction is by insertion order, which is the
        order a conversation produced its tool results, so what goes is always
        the oldest thing a turn could still want.
        """
        bucket = self._store.get(thread_id, {})
        while len(bucket) > self._max_artifacts_per_thread:
            oldest = next(iter(bucket))
            bucket.pop(oldest, None)
            logging.getLogger(__name__).info(
                "evicted artifact %s from thread %s (per-thread cap %d)",
                oldest, thread_id, self._max_artifacts_per_thread,
            )

        while len(self._store) > self._max_threads:
            for candidate in self._store:
                if candidate != thread_id:
                    self._store.pop(candidate, None)
                    logging.getLogger(__name__).info(
                        "evicted artifact bucket for thread %s (thread cap %d)",
                        candidate, self._max_threads,
                    )
                    break
            else:
                break

    def _searchable_buckets(self, thread_id: str) -> list[dict[str, Any]]:
        """Artifacts a lookup for this thread may see.

        A real thread sees its own and nothing else. Only the sandbox
        placeholder falls back across threads, because that is the one case
        where the asked-for thread is known not to be the storing thread. The
        fallback used to apply to any thread with an empty bucket, which in a
        multi-user service meant one conversation could read — and list —
        another's tool output.
        """
        own = list(self._store.get(thread_id, {}).values())
        if own or thread_id not in _PLACEHOLDER_THREAD_IDS:
            return own
        return [item for bucket in self._store.values() for item in bucket.values()]

    def _get(self, thread_id: str, artifact_id: str, field: str) -> Any | None:
        with self._lock:
            item = self._store.get(thread_id, {}).get(artifact_id)
            if item:
                return deepcopy(item.get(field))
            # Cross-thread fallback, for the sandbox placeholder only.
            if thread_id in _PLACEHOLDER_THREAD_IDS:
                for bucket in self._store.values():
                    if artifact_id in bucket:
                        return deepcopy(bucket[artifact_id].get(field))
        return None

    def resolve_ref(self, thread_id: str, hint: str) -> str | None:
        """Find the artifact a caller meant, from an id or from a near miss.

        The exact ref id is the contract, but the model reliably reaches for
        whatever string looks like a handle in the tool output it just read —
        a metadata_path, its basename, a run id, the tool's own name. Those all
        identify the artifact unambiguously in practice, so they are accepted
        here rather than bounced back: a rejected push costs a whole turn and
        the fallback (plotting from memory) is worse than the wrong-shaped key.

        Resolution order, newest first within each step:
          1. the exact id
          2. the tool name (``export_sip_spectrum``)
          3. the hint appearing in the stored content (a path, a run id, …)
        Returns None when nothing matches, or when step 2 or 3 is ambiguous
        across different tools — an ambiguous guess is worse than an error.
        """
        if not hint:
            return None
        with self._lock:
            # The sandbox tools carry a thread_id the model fills in, and it
            # defaults to a placeholder — so the bucket asked for is routinely
            # not the bucket the artifact went into. That placeholder, and only
            # it, searches every thread (see _searchable_buckets).
            items = self._searchable_buckets(thread_id)
        if not items:
            return None

        for item in items:
            if item["id"] == hint:
                return item["id"]

        # A truncated or over-typed id still names one artifact.
        prefixed = [i for i in items if i["id"].startswith(hint) or hint.startswith(i["id"])]
        if len(prefixed) == 1:
            return prefixed[0]["id"]

        stem = hint.rsplit("/", 1)[-1]
        for stem_candidate in (stem, stem.rsplit(".", 1)[0]):
            if not stem_candidate:
                continue
            by_tool = [i for i in items if stem_candidate in (i["tool_name"] or "")]
            if by_tool:
                return by_tool[-1]["id"]

            by_content = [
                i for i in items
                if stem_candidate in self._normalize_content(i.get("content"))
            ]
            if by_content:
                tools = {i["tool_name"] for i in by_content}
                if len(tools) == 1:
                    return by_content[-1]["id"]
        return None

    def list_refs(self, thread_id: str) -> list[dict[str, str]]:
        """What is stored for this thread: ref id, tool and time, newest last.

        Handed back when a lookup misses, so a caller that guessed a filename
        instead of a ref can see the real ones rather than guessing again.

        Scoped like resolve_ref: a real thread lists only its own artifacts, so
        a miss cannot turn into an inventory of someone else's tool calls.
        """
        with self._lock:
            items = self._searchable_buckets(thread_id)
            return [
                {"artifact_ref_id": item["id"], "tool_name": item["tool_name"],
                 "created_at": item["created_at"]}
                for item in items
            ]

    def get_artifact(self, thread_id: str, artifact_id: str) -> Any | None:
        return self._get(thread_id, artifact_id, "artifact")

    def get_content(self, thread_id: str, artifact_id: str) -> Any | None:
        return self._get(thread_id, artifact_id, "content")

    def extract_artifact_ref_id(self, artifact: Any) -> str | None:
        if not isinstance(artifact, dict):
            return None
        result = artifact.get("structured_content", {}).get("result", {})
        if not isinstance(result, dict):
            return None
        ref_id = result.get("artifact_ref_id")
        return ref_id if isinstance(ref_id, str) and ref_id else None

    def get_tool_message_artifact(self, thread_id: str, msg: ToolMessage) -> Any:
        artifact = getattr(msg, "artifact", None)
        ref_id = self.extract_artifact_ref_id(artifact)
        if ref_id:
            stored = self.get_artifact(thread_id, ref_id)
            if stored is not None:
                return stored
        return artifact

    def get_tool_message_content(self, thread_id: str, msg: ToolMessage) -> Any:
        artifact = getattr(msg, "artifact", None)
        ref_id = self.extract_artifact_ref_id(artifact)
        if ref_id:
            stored = self.get_content(thread_id, ref_id)
            if stored is not None:
                return stored
        return getattr(msg, "content", "")


artifact_manager = ArtifactManager()


def make_capture_callback(thread_id: str):
    """A LangChain callback that stores each tool result as it completes.

    Without this the store is only filled after the graph run returns, from the
    compression pass in ``_run_agent`` — which is too late for anything inside
    the same turn. That is why loading a tool result into the sandbox always
    reported an empty store: the arrays existed, but not yet here.

    Returns None if the callback base class cannot be imported, so capture can
    never be the reason a query fails.
    """
    try:
        from langchain_core.callbacks import BaseCallbackHandler
    except ImportError:  # pragma: no cover - langchain_core is a hard dependency
        return None

    class _CaptureCallback(BaseCallbackHandler):
        def __init__(self) -> None:
            self._names: dict[Any, str] = {}

        def on_tool_start(self, serialized, input_str, **kwargs):
            name = (serialized or {}).get("name") or kwargs.get("name") or "tool"
            self._names[kwargs.get("run_id")] = name

        def on_tool_end(self, output, **kwargs):
            name = self._names.pop(kwargs.get("run_id"), None) or kwargs.get("name") or "tool"
            # The sandbox tools' own results are not data to load back.
            if name in {"push_artifact_to_sandbox", "load_tool_result_into_sandbox",
                        "analysis_engine", "visualization_engine",
                        "list_available_libraries"}:
                return
            content = getattr(output, "content", output)
            artifact = getattr(output, "artifact", None)
            try:
                artifact_manager.store_tool_result(thread_id, name, content, artifact)
            except Exception:  # pragma: no cover - capture must never break a turn
                logging.getLogger(__name__).warning(
                    "could not capture %s result for thread %s", name, thread_id
                )

    return _CaptureCallback()
