"""orchestrator.py — LangGraph state graph for the Geophysics Agent.

Load .env before importing this module.
"""

import logging
import os
from typing import Annotated

from langchain_core.messages import BaseMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel

from agents.geophysics_agent import geophysics_agent_node
from utilities.api_schema import ExpertiseLevel

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Langfuse (optional — disabled when keys are not set)
# ---------------------------------------------------------------------------

_langfuse_enabled = bool(
    os.getenv("LANGFUSE_SECRET_KEY") and os.getenv("LANGFUSE_PUBLIC_KEY")
)

if _langfuse_enabled:
    try:
        from langfuse import get_client as _get_langfuse_client
        langfuse_client = _get_langfuse_client()
        logger.info("Langfuse observability enabled.")
    except Exception as exc:
        logger.warning("Langfuse init failed, disabling: %s", exc)
        langfuse_client = None
        _langfuse_enabled = False
else:
    langfuse_client = None
    logger.info("Langfuse not configured — observability disabled.")


def get_langfuse_callback():
    """Return a per-request Langfuse CallbackHandler, or None if disabled."""
    if not _langfuse_enabled:
        return None
    try:
        from langfuse.langchain import CallbackHandler
        return CallbackHandler()
    except Exception as exc:
        logger.warning("Could not create Langfuse callback: %s", exc)
        return None


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

class AgentState(BaseModel):
    messages: Annotated[list[BaseMessage], add_messages]
    expertise_level: ExpertiseLevel = ExpertiseLevel.technical
    message_count: int = 0
    thread_id: str = "1"
    tool_metadata: dict = {}


# ---------------------------------------------------------------------------
# Graph
# ---------------------------------------------------------------------------

def _count_messages(state: AgentState) -> dict:
    return {"message_count": len(state.messages)}


builder = StateGraph(AgentState)
builder.add_node("count_messages", _count_messages)
builder.add_node("geophysics_agent", geophysics_agent_node)
builder.add_edge(START, "count_messages")
builder.add_edge("count_messages", "geophysics_agent")
builder.add_edge("geophysics_agent", END)

checkpointer = InMemorySaver()
geophysics_app = builder.compile(checkpointer=checkpointer)

logger.info("Geophysics agent graph compiled.")
