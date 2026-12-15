"""Review items — findings a tool detected that a scientist should adjudicate.

A review item is always produced by deterministic code inside a tool, never by
the model. The model may narrate an item; it may not invent one, and it may not
suppress one. That split is what makes these usable as a record: ``evidence``
carries numbers a tool computed, so an item is reproducible from the data.

This exists because of a concrete failure. On the col11_10mMNaCl series, 8 of 11
Cole-Cole fits put the shape parameter c exactly on its upper bound of 1.0 — the
signature of an unconstrained fit — and every one of them passed the physical
admissibility check, because that check only asks whether a value lies inside the
admissible interval. They were reported as strong polarization. Nothing in the
system recorded that anything was wrong, and the finding existed only as prose in
a chat reply that vanished with the turn.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class ReviewSubject(BaseModel):
    """What the item is about, so it can be traced back to the data."""
    series: Optional[str] = None
    run_id: Optional[str] = None
    loop_id: Optional[int] = None
    tool_name: Optional[str] = None


class ReviewItem(BaseModel):
    """One finding awaiting human judgement."""

    review_id: str = Field(
        description="Stable identity derived from category + subject + detail. Re-running "
        "the same analysis reproduces the same id, so the store dedupes instead of "
        "accumulating a copy per retry."
    )
    category: str = Field(
        description="fit_unconstrained | degenerate_element | frequency_exclusion | "
        "kk_failure | acquisition_change | model_admissibility"
    )
    severity: str = Field(description="high | medium | low")
    subject: ReviewSubject
    detected: str = Field(description="What the tool found. Mechanical, one sentence, no interpretation.")
    evidence: Dict[str, Any] = Field(
        default_factory=dict,
        description="The numbers behind the finding, as the tool computed them.",
    )
    suggested_action: str = Field("", description="What a human could do about it.")
    status: str = Field("open", description="open | acknowledged | dismissed")
    reviewer: Optional[str] = Field(None, description="Set when a human records a decision.")
    justification: Optional[str] = Field(None, description="Required in practice when dismissing.")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @staticmethod
    def make_id(category: str, subject: "ReviewSubject", detail: str) -> str:
        """Deterministic id.

        Hashed rather than concatenated because ``detail`` can carry parameter
        names and float reprs, and the id ends up in prompts, logs and URLs.
        """
        basis = "|".join(
            [
                category,
                subject.series or "",
                subject.run_id or "",
                str(subject.loop_id if subject.loop_id is not None else ""),
                detail,
            ]
        )
        digest = hashlib.sha256(basis.encode("utf-8")).hexdigest()[:12]
        return f"{category}:{digest}"


class ReviewDecision(BaseModel):
    """A human's ruling on one item, submitted alongside a follow-up query."""
    review_id: str
    status: str = Field(description="acknowledged | dismissed")
    reviewer: Optional[str] = None
    justification: Optional[str] = None
