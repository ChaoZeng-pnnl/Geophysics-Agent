"""Follow-up questions failed: earlier turns' thinking blocks no longer matched the history.

Found while recording the frontend demo (2026-11-10). Claude 5.x signs every
thinking block against the conversation before it. Between turns this harness
replaces large tool results with stored summaries and trims old turns, so a
block replayed from turn 1 no longer matches and Bedrock rejects turn 2:

    ValidationException ... Invalid `signature` in `thinking` block. The block is
    bound to a different conversation ... Content before this block differs ...

Single-question regression cases never saw it; every second question in a
conversation failed. The fix drops thinking blocks from finished turns before the
next model call, which the API allows.
"""
import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("LLM_MODEL_NAME", "us.anthropic.claude-sonnet-5-5")
os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage  # noqa: E402

import agents.geophysics_agent as ga  # noqa: E402

SIGNED = {"type": "reasoning_content",
          "reasoning_content": {"type": "text", "text": "", "signature": "CAQSuQYKEggTEAEYAjgB" * 6}}


def _turn_one():
    """A finished turn as it sits in the checkpoint: thinking + tool call, the
    compressed tool result, then thinking + the answer."""
    return [
        HumanMessage("What is in the uploaded series?"),
        AIMessage(content=[SIGNED], tool_calls=[{"name": "characterization__list_datasets", "args": {}, "id": "t1"}]),
        ToolMessage(content="Stored characterization__list_datasets result as ref_1. Preview: ...",
                    tool_call_id="t1", name="characterization__list_datasets"),
        AIMessage(content=[SIGNED, {"type": "text", "text": "Seven stages; five are usable."}]),
    ]


class DropPriorReasoningTests(unittest.TestCase):
    def test_thinking_blocks_from_finished_turns_are_removed(self):
        out = ga._drop_prior_reasoning(_turn_one() + [HumanMessage("Which pore water did each stage see?")])
        for msg in out:
            if isinstance(msg, AIMessage) and isinstance(msg.content, list):
                self.assertFalse(any(b.get("type") == "reasoning_content" for b in msg.content))

    def test_answer_text_and_tool_calls_are_kept(self):
        out = ga._drop_prior_reasoning(_turn_one())
        self.assertEqual(out[1].tool_calls[0]["id"], "t1")
        self.assertEqual(out[1].content, [])
        self.assertEqual(out[3].content, [{"type": "text", "text": "Seven stages; five are usable."}])

    def test_a_message_left_empty_gets_a_placeholder_not_dropped(self):
        out = ga._drop_prior_reasoning([HumanMessage("q"), AIMessage(content=[SIGNED])])
        self.assertEqual(len(out), 2)
        self.assertEqual(out[1].content, [{"type": "text", "text": ga._NO_TEXT_PLACEHOLDER}])

    def test_other_messages_and_string_content_pass_through_unchanged(self):
        msgs = [HumanMessage("q"), AIMessage(content="plain text answer"),
                ToolMessage(content="x", tool_call_id="t", name="n")]
        self.assertEqual(ga._drop_prior_reasoning(msgs), msgs)

    def test_the_stored_history_is_not_mutated(self):
        history = _turn_one()
        ga._drop_prior_reasoning(history)
        self.assertEqual(history[3].content[0], SIGNED)


class FollowUpTurnTests(unittest.TestCase):
    """The node, given a two-turn history, must send no earlier thinking block."""

    def test_second_turn_reaches_the_model_without_earlier_thinking(self):
        seen = {}

        async def capture(tools, messages, system_prompt, thread_id, callbacks):
            seen["messages"] = messages
            return {"messages": [AIMessage(content="ok")], "tool_metadata": {}}

        state = mock.MagicMock()
        state.messages = _turn_one() + [HumanMessage("Which pore water did each stage see?")]
        state.thread_id = "t-two-turns"
        state.expertise_level.value = "technical"
        with mock.patch.object(ga.tools_client, "get_tools", mock.AsyncMock(return_value=[])), \
             mock.patch.object(ga, "_run_agent", side_effect=capture), \
             mock.patch.object(ga, "make_progress_callback", return_value=None), \
             mock.patch.object(ga, "make_capture_callback", return_value=None):
            try:
                asyncio.run(ga.geophysics_agent_node(state))
            except Exception:
                pass    # what the node does after the model call is not under test here
        sent = seen["messages"]
        self.assertEqual(sent[-1].content, "Which pore water did each stage see?")
        for msg in sent:
            if isinstance(msg, AIMessage) and isinstance(msg.content, list):
                self.assertFalse(any(isinstance(b, dict) and b.get("type") == "reasoning_content"
                                     for b in msg.content), msg)


if __name__ == "__main__":
    unittest.main()
