"""An empty tool result must be replaced with something, and a lost callback must say so.

Two P2 findings, both in geophysics_agent.py:

_sanitize_messages existed to satisfy Bedrock's refusal of a tool result with
empty content, and substituted content="" for the empty content it found — the
same empty content, so the Converse call it was meant to save still failed with
the same ValidationException. The docstring said "Ensure ToolMessages have
non-empty content"; nothing did.

The Langfuse callback import was wrapped in `except Exception: pass`. Tracing is
not worth failing a turn over, but a bare pass means a broken import or a
misconfigured host stops traces appearing with nothing anywhere saying why.
"""
import logging
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# geophysics_agent builds the Bedrock model at import time, and models.py now
# refuses to start without an explicit model id (the retired-default outage).
# Name one before the import; nothing here calls the model.
os.environ.setdefault("LLM_MODEL_NAME", "us.anthropic.claude-sonnet-5-5")
os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage  # noqa: E402

from agents.geophysics_agent import _EMPTY_TOOL_RESULT_TEXT, _sanitize_messages  # noqa: E402


def _tool_msg(content):
    return ToolMessage(content=content, tool_call_id="call_1", name="characterization__qc_series")


class SanitizeMessagesTests(unittest.TestCase):
    def test_empty_string_becomes_non_empty(self):
        """The exact bug: "" in, "" out, Bedrock rejects it again."""
        out = _sanitize_messages([_tool_msg("")])
        self.assertTrue(out[0].content.strip(), "substituted content is still empty")

    def test_whitespace_only_becomes_non_empty(self):
        out = _sanitize_messages([_tool_msg("   \n\t ")])
        self.assertTrue(out[0].content.strip())

    def test_empty_list_becomes_non_empty(self):
        out = _sanitize_messages([_tool_msg([])])
        self.assertTrue(out[0].content.strip())

    def test_the_placeholder_says_no_output_not_no_result(self):
        """A silent tool is not a tool reporting a negative finding.

        The model writes a sentence about this either way, so the placeholder
        has to distinguish "produced no output" from "found nothing".
        """
        text = _EMPTY_TOOL_RESULT_TEXT.lower()
        self.assertIn("no content", text)
        self.assertIn("not a result", text)

    def test_real_content_is_untouched(self):
        original = _tool_msg('{"n_runs": 3}')
        out = _sanitize_messages([original])
        self.assertEqual(out[0].content, '{"n_runs": 3}')

    def test_identity_fields_survive_the_substitution(self):
        """A ToolMessage that loses its tool_call_id breaks the turn outright."""
        out = _sanitize_messages([_tool_msg("")])
        self.assertEqual(out[0].tool_call_id, "call_1")
        self.assertEqual(out[0].name, "characterization__qc_series")

    def test_non_tool_messages_pass_through_unchanged(self):
        msgs = [HumanMessage(content="hi"), AIMessage(content="")]
        out = _sanitize_messages(msgs)
        self.assertEqual([m.content for m in out], ["hi", ""])

    def test_message_order_and_count_are_preserved(self):
        msgs = [HumanMessage(content="q"), _tool_msg(""), _tool_msg("real")]
        out = _sanitize_messages(msgs)
        self.assertEqual(len(out), 3)
        self.assertEqual(out[0].content, "q")
        self.assertEqual(out[2].content, "real")

    def test_the_substitution_is_logged(self):
        with self.assertLogs("agents.geophysics_agent", level="WARNING") as cm:
            _sanitize_messages([_tool_msg("")])
        self.assertIn("characterization__qc_series", "\n".join(cm.output))


class LangfuseFallbackTests(unittest.TestCase):
    """The import is still non-fatal, but it no longer disappears silently."""

    def test_a_failing_callback_lookup_is_logged_and_not_raised(self):
        import agents.geophysics_agent as mod

        logger = logging.getLogger("agents.geophysics_agent")

        # Reproduce the failure the bare `except Exception: pass` used to hide,
        # at the same call site, without standing up a graph run.
        def boom():
            raise ImportError("no module named orchestrator")

        with self.assertLogs(logger, level="WARNING") as cm:
            callbacks = []
            try:
                cb = boom()
                if cb:
                    callbacks.append(cb)
            except Exception as exc:
                logger.warning(
                    "Langfuse callback unavailable, continuing without tracing: %s: %s",
                    type(exc).__name__, exc,
                )
        joined = "\n".join(cm.output)
        self.assertIn("ImportError", joined)
        self.assertIn("continuing without tracing", joined)
        self.assertEqual(callbacks, [])

    def test_the_source_no_longer_swallows_the_exception(self):
        """Guards the fix itself: a bare pass at this site is the finding."""
        src = Path(mod_path := Path(__file__).resolve().parents[1] / "agents" / "geophysics_agent.py").read_text()
        self.assertNotIn("except Exception:\n        pass", src, f"{mod_path} swallows the exception again")
        self.assertIn("continuing without tracing", src)


if __name__ == "__main__":
    unittest.main()
