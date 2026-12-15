"""Per-thread store of review items, harvested from tool results.

Deliberately a side store rather than a field on ``AgentState``. State on the
graph is only as durable as the checkpointer, and this deployment runs
``InMemorySaver`` behind an ALB with up to two tasks and no sticky session
honoured by the client — so graph state is already lossy between turns. Keeping
review items beside the artifact store means they follow the same lifecycle as
the tool outputs they were derived from, and can be lifted to a durable backend
later without touching the graph.

Being honest about the current guarantee: this store is process-local and does
not survive a task restart, exactly like ``ArtifactManager``. Durability comes
from the two places every harvested item is *also* written — the structured log
line (CloudWatch, via the ECS awslogs driver) and the Langfuse trace. Those are
the record; this is the working set.
"""
from __future__ import annotations

import json
import logging
import threading
from copy import deepcopy
from typing import Any, Iterable

from utilities.review_schema import ReviewDecision, ReviewItem

logger = logging.getLogger(__name__)


class ReviewStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._store: dict[str, dict[str, ReviewItem]] = {}

    # -- writing ----------------------------------------------------------

    def add(self, thread_id: str, items: Iterable[ReviewItem]) -> list[ReviewItem]:
        """Insert items, deduped on review_id. Returns the ones that were new.

        A re-run of the same fit produces identical ids, so repeating an analysis
        must not multiply the findings. An existing item keeps whatever status a
        human already gave it — re-detection is not grounds to reopen a decision.
        """
        added: list[ReviewItem] = []
        with self._lock:
            bucket = self._store.setdefault(thread_id, {})
            for item in items:
                if item.review_id in bucket:
                    continue
                bucket[item.review_id] = item
                added.append(item)

        for item in added:
            # The durable record. Structured so it can be grepped or parsed out
            # of CloudWatch without re-deriving anything.
            logger.info(
                "review_item %s",
                json.dumps(
                    {
                        "thread_id": thread_id,
                        "review_id": item.review_id,
                        "category": item.category,
                        "severity": item.severity,
                        "subject": item.subject.model_dump(exclude_none=True),
                        "detected": item.detected,
                        "evidence": item.evidence,
                    },
                    default=str,
                ),
            )
        return added

    def apply_decisions(self, thread_id: str, decisions: Iterable[ReviewDecision]) -> int:
        """Record human rulings. Returns how many items were updated."""
        updated = 0
        with self._lock:
            bucket = self._store.get(thread_id, {})
            for decision in decisions:
                item = bucket.get(decision.review_id)
                if item is None:
                    logger.warning(
                        "Decision for unknown review_id=%s on thread_id=%s; ignoring.",
                        decision.review_id,
                        thread_id,
                    )
                    continue
                item.status = decision.status
                item.reviewer = decision.reviewer
                item.justification = decision.justification
                updated += 1
                logger.info(
                    "review_decision %s",
                    json.dumps(
                        {
                            "thread_id": thread_id,
                            "review_id": decision.review_id,
                            "status": decision.status,
                            "reviewer": decision.reviewer,
                            "justification": decision.justification,
                        },
                        default=str,
                    ),
                )
        return updated

    # -- reading ----------------------------------------------------------

    def list(self, thread_id: str) -> list[ReviewItem]:
        """Every item for the thread, newest last. Includes decided ones.

        Returning the whole thread rather than just this turn's is deliberate:
        the point is a running list a scientist can work through, and it sidesteps
        the stale message slicing the response builder does.
        """
        with self._lock:
            return [deepcopy(i) for i in self._store.get(thread_id, {}).values()]

    def open_items(self, thread_id: str, severity: str | None = None) -> list[ReviewItem]:
        items = [i for i in self.list(thread_id) if i.status == "open"]
        if severity:
            items = [i for i in items if i.severity == severity]
        return items

    def clear(self, thread_id: str) -> None:
        with self._lock:
            self._store.pop(thread_id, None)


review_store = ReviewStore()
