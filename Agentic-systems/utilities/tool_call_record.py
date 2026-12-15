"""What the agent sent to each tool, recovered from its own tool calls.

A live query once called modeling_estimate_forward_parameters twenty times with
the same failing argument and nothing anywhere recorded what that argument was:
the tool services log only their errors, the API returned only output previews,
and tracing was down. The arguments are already in the model's AIMessages, so
this pairs them with each ToolMessage by tool_call_id, logs one structured line
per call, and lets the API return them.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, Iterable, Optional

logger = logging.getLogger("tool_calls")

# Enough to read a timeline or a set of arrays; a log line is not the place for
# more, and CLAUDE.md rules out logging bulk content.
MAX_LOGGED_ARG_CHARS = 4000

_SECRET_KEY = re.compile(r"(api[_-]?key|token|secret|password|credential|authorization)", re.I)


def tool_call_arguments(messages: Iterable[Any]) -> Dict[str, Dict[str, Any]]:
    """Map tool_call_id -> the arguments the model sent, across these messages."""
    out: Dict[str, Dict[str, Any]] = {}
    for msg in messages:
        if getattr(msg, "type", None) != "ai":
            continue
        for call in getattr(msg, "tool_calls", None) or []:
            call_id = call.get("id")
            if call_id:
                out[call_id] = call.get("args") or {}
    return out


def redact(args: Any) -> Any:
    """Replace the value of any credential-looking key, at any depth."""
    if isinstance(args, dict):
        return {
            k: ("[redacted]" if _SECRET_KEY.search(str(k)) else redact(v))
            for k, v in args.items()
        }
    if isinstance(args, list):
        return [redact(v) for v in args]
    return args


def is_error_output(content: Any) -> bool:
    """MCP tool failures come back as content that starts with 'Error:'."""
    text = content if isinstance(content, str) else json.dumps(content, default=str)
    return text.lstrip().startswith("Error")


def log_tool_call(
    thread_id: str,
    tool_name: str,
    tool_call_id: Optional[str],
    args: Optional[Dict[str, Any]],
    ok: bool,
) -> Dict[str, Any]:
    """Emit one JSON line for a completed tool call and return the record."""
    serialised = json.dumps(redact(args or {}), default=str, sort_keys=True)
    record = {
        "event": "tool_call",
        "thread_id": thread_id,
        "tool": tool_name,
        "tool_call_id": tool_call_id,
        "status": "ok" if ok else "error",
        "args_chars": len(serialised),
        "args_truncated": len(serialised) > MAX_LOGGED_ARG_CHARS,
        "args": serialised[:MAX_LOGGED_ARG_CHARS],
    }
    logger.info(json.dumps(record))
    return record
