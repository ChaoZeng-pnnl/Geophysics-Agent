"""Tool-call arguments are recovered, redacted, logged and bounded."""
from __future__ import annotations

import json
import logging

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from utilities.tool_call_record import (
    MAX_LOGGED_ARG_CHARS,
    is_error_output,
    log_tool_call,
    redact,
    tool_call_arguments,
)


def _conversation():
    return [
        HumanMessage(content="fit it"),
        AIMessage(content="", tool_calls=[
            {"id": "c1", "name": "modeling_fit_forward_to_stages",
             "args": {"column": "k1", "pore_volumes_per_day": 0.058}},
            {"id": "c2", "name": "characterization__list_datasets", "args": {}},
        ]),
        ToolMessage(content="{}", tool_call_id="c1", name="modeling_fit_forward_to_stages"),
        ToolMessage(content="[]", tool_call_id="c2", name="characterization__list_datasets"),
        AIMessage(content="", tool_calls=[
            {"id": "c3", "name": "modeling_fit_forward_to_stages",
             "args": {"column": "k2", "pore_volumes_per_day": 0.058}},
        ]),
    ]


def test_every_call_is_paired_with_its_own_arguments():
    args = tool_call_arguments(_conversation())
    assert args == {
        "c1": {"column": "k1", "pore_volumes_per_day": 0.058},
        "c2": {},
        "c3": {"column": "k2", "pore_volumes_per_day": 0.058},
    }


def test_credentials_are_redacted_at_any_depth():
    out = redact({"api_key": "x", "nested": {"Authorization": "y", "keep": 1},
                  "items": [{"session_token": "z"}]})
    assert out == {"api_key": "[redacted]", "nested": {"Authorization": "[redacted]", "keep": 1},
                   "items": [{"session_token": "[redacted]"}]}


def test_a_failed_call_is_recognised():
    assert is_error_output('Error: ToolException("No timepoint carries fluid chemistry")')
    assert not is_error_output('{"parameters": []}')


def test_the_log_line_is_structured_and_bounded(caplog):
    big = {"values": list(range(5000)), "password": "hunter2"}
    with caplog.at_level(logging.INFO, logger="tool_calls"):
        record = log_tool_call("t1", "modeling_fit_forward_to_stages", "c1", big, ok=False)
    line = json.loads(caplog.records[-1].getMessage())
    assert line["event"] == "tool_call" and line["status"] == "error"
    assert line["tool"] == "modeling_fit_forward_to_stages" and line["thread_id"] == "t1"
    assert line["args_truncated"] is True
    assert len(line["args"]) == MAX_LOGGED_ARG_CHARS < line["args_chars"]
    assert "hunter2" not in caplog.text
    assert record == line
