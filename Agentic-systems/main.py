"""main.py — FastAPI service for the Geophysics Agent."""

import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Configure logging before any other imports that might log.
_log_path = os.getenv("LOG_FILE_PATH")
_log_format = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
if _log_path:
    _resolved = Path(_log_path).expanduser()
    if not _resolved.is_absolute():
        _resolved = (Path.cwd() / _resolved).resolve()
    _resolved.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format=_log_format,
        handlers=[logging.FileHandler(_resolved, mode="a"), logging.StreamHandler()],
        force=True,
    )
    logging.getLogger(__name__).info("Logging to file: %s", _resolved)
else:
    logging.basicConfig(level=logging.INFO, format=_log_format, force=True)

from fastapi import APIRouter, FastAPI
from langchain_core.messages import HumanMessage
from langgraph.errors import GraphRecursionError

from orchestrator import geophysics_app, langfuse_client, get_langfuse_callback
from utilities.models import mark_model_used, refresh_model_client_if_idle
from utilities.progress_store import progress_store
from utilities.tool_call_record import (
    is_error_output,
    log_tool_call,
    redact,
    tool_call_arguments,
)
from utilities.review_store import review_store
from utilities.api_schema import (
    AssistantReply,
    ChatResponse,
    Error,
    QueryResponseExample,
    ToolResult,
    UserQuery,
)
from utilities.artifact_manager import artifact_manager
from utilities.tools_result_parsing import (
    evidence_images,
    message_text,
    is_rag_tool,
    is_viz_tool,
    number_citations,
    parse_citations,
    parse_viz_images,
    rag_call_output,
)

_query_log_path = os.getenv("QUERY_RESPONSE_LOG_PATH")


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.info("Geophysics Agent API starting up.")
    yield
    if langfuse_client is not None:
        langfuse_client.flush()
        logging.info("Langfuse client flushed.")
    logging.info("Geophysics Agent API shutting down.")


app = FastAPI(
    title="Geophysics SIP Analysis Agent",
    description="REST interface for the Geophysics SIP LangGraph agent.",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/agent/docs",
    redoc_url="/agent/redoc",
    openapi_url="/agent/openapi.json",
)

router = APIRouter(prefix="/agent")


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/progress/{thread_id}")
async def progress_endpoint(thread_id: str):
    """Which tool this thread is running, for a client waiting on /query.

    Best-effort and process-local (see utilities/progress_store): a client that
    gets an empty snapshot shows elapsed time instead. Never fails the caller.
    """
    return progress_store.snapshot(thread_id)


@router.post("/query", response_model=ChatResponse | Error)
async def query_endpoint(request: UserQuery):
    """Submit a question or task to the geophysics agent."""
    langfuse_handler = get_langfuse_callback()

    config: dict = {
        "configurable": {"thread_id": request.thread_id},
        "recursion_limit": int(os.getenv("AGENT_RECURSION_LIMIT", "50")),
        "run_name": "geophysics-query",
        "metadata": {
            "langfuse_session_id": request.thread_id,
            "langfuse_tags": ["geophysics", request.expertise_level.value],
            "expertise_level": request.expertise_level.value,
        },
    }
    if langfuse_handler:
        config["callbacks"] = [langfuse_handler]

    # Only the turn's boundaries are marked here; the tool-level callback is
    # registered inside the agent node, because the inner agent runs with a
    # config of its own that does not inherit this one.
    progress_store.start_turn(request.thread_id)
    # After idle minutes the model's pooled connections are dead; see utilities/models.py.
    refresh_model_client_if_idle()

    if request.review_decisions:
        applied = review_store.apply_decisions(request.thread_id, request.review_decisions)
        logging.info(
            "Applied %d/%d review decisions for thread_id=%s",
            applied, len(request.review_decisions), request.thread_id,
        )

    try:
        result = await geophysics_app.ainvoke(
            {
                "messages": [HumanMessage(content=request.query)],
                "expertise_level": request.expertise_level,
                "thread_id": request.thread_id,
            },
            config=config,
        )
    except GraphRecursionError:
        limit = int(os.getenv("AGENT_RECURSION_LIMIT", "50"))
        logging.warning("Recursion limit (%d) hit for thread_id=%s", limit, request.thread_id)
        return Error(
            error="429 Too Many Steps",
            message=(
                "The agent reached its step limit before finishing. "
                "Try a more specific question or break it into smaller parts."
            ),
            details=f"GRAPH_RECURSION_LIMIT exceeded (limit={limit}).",
        )
    except Exception as exc:
        exc_type = type(exc).__name__
        logging.error("Agent failed [%s]: %s", exc_type, exc, exc_info=True)
        return Error(
            error="500 Internal Server Error",
            message=f"Agent invocation failed ({exc_type}). See server logs.",
            details=str(exc),
        )
    finally:
        # The turn is over either way; a client polling progress must not be
        # left watching a tool that is no longer running.
        progress_store.end_turn(request.thread_id)
        mark_model_used()

    # -----------------------------------------------------------------------
    # Process new messages into API response objects.
    # -----------------------------------------------------------------------
    message_count = result.get("message_count", 0)
    tool_metadata = result.get("tool_metadata", {})
    new_messages = result.get("messages", [])[message_count:]

    reply_text = ""
    reply_citations: list = []
    reply_images: list = []
    reply_tool_results: list = []
    call_args = tool_call_arguments(new_messages)

    for msg in new_messages:
        role = msg.type if hasattr(msg, "type") else "unknown"
        content = str(msg.content) if hasattr(msg, "content") else str(msg)
        logging.info("%s: %s", role, content[:200])

        if role == "ai":
            # Not str(msg.content): on Claude 5.x the content is a list of
            # blocks — a reasoning_content block carrying an empty text and a
            # base64 signature, then the answer — and stringifying the list put
            # a Python repr and that signature in front of the reader.
            text = message_text(getattr(msg, "content", ""))
            if text:
                reply_text = text

        elif role == "tool":
            tool_name = getattr(msg, "name", "unknown_tool")
            meta = tool_metadata.get(tool_name, {})

            if is_rag_tool(tool_name):
                found = parse_citations(msg)
                reply_citations.extend(found)
                call_id = getattr(msg, "tool_call_id", None)
                args = redact(call_args.get(call_id)) if call_id in call_args else None
                output = rag_call_output(msg, found)
                log_tool_call(request.thread_id, tool_name, call_id, args,
                              ok=not is_error_output(output))
                reply_tool_results.append(
                    ToolResult(
                        tool_name=tool_name,
                        tool_title=meta.get("title", "Literature search"),
                        tool_description=meta.get("description", ""),
                        tool_call_id=call_id,
                        tool_input=args,
                        output=output,
                    )
                )

            elif is_viz_tool(tool_name):
                # Hydrate the stored artifact so we get the full visual_artifacts list.
                full_artifact = artifact_manager.get_tool_message_artifact(
                    request.thread_id, msg
                )
                hydrated_msg = type(msg)(
                    content=getattr(msg, "content", ""),
                    tool_call_id=getattr(msg, "tool_call_id", None),
                    name=tool_name,
                    artifact=full_artifact,
                    id=getattr(msg, "id", None),
                )
                images = parse_viz_images(hydrated_msg)
                if images:
                    reply_images.extend(images)
                    logging.info("Extracted %d image(s) from visualization_engine", len(images))
                # Also add as a ToolResult so the frontend has the stdout/metadata.
                full_content = artifact_manager.get_tool_message_content(
                    request.thread_id, msg
                )
                reply_tool_results.append(
                    ToolResult(
                        tool_name=tool_name,
                        tool_title=meta.get("title", "Visualization"),
                        tool_description=meta.get("description", ""),
                        tool_call_id=getattr(msg, "tool_call_id", None),
                        output=(
                            full_artifact.get("structured_content", {})
                            if isinstance(full_artifact, dict)
                            else full_content
                        ),
                    )
                )

            else:
                full_artifact = artifact_manager.get_tool_message_artifact(
                    request.thread_id, msg
                )
                full_content = artifact_manager.get_tool_message_content(
                    request.thread_id, msg
                )
                call_id = getattr(msg, "tool_call_id", None)
                args = redact(call_args.get(call_id)) if call_id in call_args else None
                log_tool_call(request.thread_id, tool_name, call_id, args,
                              ok=not is_error_output(full_content))
                reply_tool_results.append(
                    ToolResult(
                        tool_name=tool_name,
                        tool_title=meta.get("title", ""),
                        tool_description=meta.get("description", ""),
                        tool_call_id=call_id,
                        tool_input=args,
                        output=(
                            full_artifact.get("structured_content", {})
                            if isinstance(full_artifact, dict)
                            else full_content
                        ),
                        full_output=(
                            full_content if request.include_full_tool_outputs else None
                        ),
                    )
                )

    # One numbering across every search in the turn, repeats dropped.
    filtered_citations = number_citations(reply_citations)

    # Figures and tables from the cited sources travel alongside the agent's
    # own visuals; source_chunk_id keeps the two provenances distinguishable.
    cited_visuals = evidence_images(filtered_citations)
    if cited_visuals:
        reply_images.extend(cited_visuals)
        logging.info("Extracted %d visual(s) from cited sources", len(cited_visuals))

    reply = AssistantReply(
        text=reply_text.strip() or None,
        citations=filtered_citations or None,
        images=reply_images or None,
        tool_results=reply_tool_results or None,
        review_items=review_store.list(request.thread_id) or None,
    )
    response = ChatResponse(thread_id=request.thread_id, reply=reply)

    if _query_log_path:
        with open(_query_log_path, "a") as f:
            f.write(
                json.dumps(
                    QueryResponseExample(
                        query=request.query,
                        response=response.model_dump(),
                        timestamp=datetime.now().isoformat(),
                    ).model_dump()
                )
                + "\n"
            )

    return response


app.include_router(router)
