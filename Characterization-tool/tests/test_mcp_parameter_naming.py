"""Every MCP tool parameter must be pure lower-case snake_case.

langchain-mcp-adapters lower-cases JSON schema property names on the way in, so
a parameter spelled `specific_conductance_uS_cm` arrives as
`specific_conductance_us_cm` and pydantic rejects the call with "Missing
required argument" plus "Unexpected keyword argument" for what is the same
name in two cases.

This is not hypothetical: it reached production. A live query against the
deployed agent failed on exactly that, in a tool added the same day, and the
model only recovered because another route to the same number happened to
exist. The rule was already written down in phreeqc_tools.py; nothing enforced
it.

Nested models count too. A schema passed INTO a tool -- an ObservationTimeline,
say -- has its field names in the input schema as well, so they are lower-cased
the same way.
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import mcp_server  # noqa: E402


def _walk(node, defs, seen, prefix=""):
    """Collect every property name carrying upper case, however deeply nested.

    FastMCP inlines nested models rather than emitting \ for them, so a
    timeline's point fields appear at
    properties.timeline.properties.points.items.properties -- several levels
    down and with no reference to follow. A walker that only chased     found nothing and passed happily while the bug was still there.
    """
    bad = []
    if not isinstance(node, dict):
        return bad

    ref = node.get("")
    if ref:
        key = ref.rsplit("/", 1)[-1]
        if key not in seen and key in defs:
            seen.add(key)
            bad.extend(_walk(defs[key], defs, seen, prefix))

    for name, spec in (node.get("properties") or {}).items():
        if any(c.isupper() for c in name):
            bad.append(f"{prefix}{name}")
        bad.extend(_walk(spec, defs, seen, f"{prefix}{name}."))

    for key in ("items", "additionalProperties", "not"):
        bad.extend(_walk(node.get(key), defs, seen, prefix))
    for key in ("anyOf", "oneOf", "allOf", "prefixItems"):
        for option in node.get(key) or []:
            bad.extend(_walk(option, defs, seen, prefix))
    return bad


def _tools():
    return asyncio.run(mcp_server.mcp_app.list_tools())


def test_there_are_tools_to_check():
    """Guards the guard: an empty list would make every assertion below vacuous."""
    assert len(_tools()) > 0


@pytest.mark.parametrize("tool", _tools(), ids=lambda t: t.name)
def test_no_tool_parameter_carries_upper_case(tool):
    # FastMCP exposes the input JSON schema as .parameters, not .inputSchema.
    schema = tool.parameters or {}
    defs = schema.get("$defs") or schema.get("definitions") or {}
    bad = _walk(schema, defs, set())
    assert not bad, (
        f"{tool.name} has parameter(s) with upper case: {bad}. "
        f"langchain-mcp-adapters lower-cases these, so the call arrives with a "
        f"name pydantic does not recognise and fails at validation."
    )
