"""API schema for the Geophysics Agent — frontend ↔ backend contract."""

from enum import Enum
from typing import Any, List, Optional, Union

from pydantic import BaseModel, Field

from utilities.review_schema import ReviewDecision, ReviewItem


class ExpertiseLevel(str, Enum):
    beginner = "Beginner"
    technical = "Technical"
    expert = "Expert"


# ---------------------------------------------------------------------------
# Request
# ---------------------------------------------------------------------------

class UserQuery(BaseModel):
    query: str = Field(..., description="User's question or task")
    thread_id: str = Field("1", description="Conversation / session id")
    expertise_level: ExpertiseLevel = Field(
        ExpertiseLevel.technical,
        description="Tailors response depth",
    )
    include_full_tool_outputs: bool = Field(
        False,
        description="Return each tool's complete output alongside the preview. For "
        "regression checks and debugging; responses get much larger.",
    )
    review_decisions: Optional[List[ReviewDecision]] = Field(
        None,
        description="Human rulings on outstanding review items, applied before the turn runs. "
        "The prose of the query is for the model; this is for the system, so a decision is "
        "recorded even if the model never mentions it.",
    )


# ---------------------------------------------------------------------------
# Response building blocks
# ---------------------------------------------------------------------------

class Citation(BaseModel):
    chunk_id: str
    title: str = ""
    authors: str = ""
    publish_year: int = 0
    full_text: str = ""
    tag_number: Optional[int] = None
    document_id: str = ""
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    doi: Optional[str] = None
    journal: Optional[str] = None
    score: Optional[float] = None
    # Retrieval provenance. Figure/table chunks point at artifacts in the
    # geophysics-corpus-assets bucket; text chunks leave these empty.
    chunk_type: str = ""            # "text" | "figure" | "table"
    figure_caption: str = ""
    figure_image_url: str = ""
    table_caption: str = ""
    table_file_url: str = ""


class Image(BaseModel):
    id: str
    mime_type: Optional[str] = None
    data_base64: Optional[str] = None
    url: Optional[str] = None
    html: Optional[str] = None
    title: Optional[str] = None
    # Set when the visual came from a cited source rather than from the agent's
    # own visualization run, so the frontend can attribute and place it.
    source_chunk_id: Optional[str] = None


class Link(BaseModel):
    title: str
    url: str


class ToolResult(BaseModel):
    tool_name: str
    tool_title: str = ""
    tool_description: str = ""
    tool_call_id: Optional[str] = None
    tool_input: Optional[dict] = Field(
        None,
        description="The arguments the agent sent, credentials redacted. Without these a "
        "repeated failing call cannot be told apart from different calls that fail alike.",
    )
    output: Union[dict, list, str, int, float, bool, None]
    full_output: Union[dict, list, str, int, float, bool, None] = Field(
        None,
        description="The complete tool output, present only when the query set "
        "include_full_tool_outputs. `output` holds a preview capped at 2000 characters.",
    )


class AssistantReply(BaseModel):
    text: Optional[str] = None
    citations: Optional[List[Citation]] = None
    images: Optional[List[Image]] = None
    links: Optional[List[Link]] = None
    tool_results: Optional[List[ToolResult]] = None
    review_items: Optional[List[ReviewItem]] = Field(
        None,
        description="Every review item raised on this thread so far, including ones already "
        "decided. Deliberately the whole thread rather than just this turn: it is a running "
        "list a scientist works through, not a per-turn notification.",
    )


class ChatResponse(BaseModel):
    thread_id: str
    reply: AssistantReply


class Error(BaseModel):
    error: str
    message: str
    details: Optional[Union[dict, list, str, None]] = None


class QueryResponseExample(BaseModel):
    query: str
    response: dict
    timestamp: Optional[str] = None
