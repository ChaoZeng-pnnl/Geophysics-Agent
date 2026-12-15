"""The answer the reader sees must be the answer, not a repr of it.

Found by reading a live response after the Bedrock model was moved to Claude
5.x. The model returns its content as a list of blocks — a reasoning_content
block holding an empty text and a base64 signature, then the answer — and
main.py did str(msg.content). The frontend markdown-renders reply.text, so the
user got a Python list repr with a ~1 kB base64 signature where the answer
should have been. Nothing failed; the output was simply wrong to look at.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utilities.tools_result_parsing import message_text  # noqa: E402

# Shape copied from a real deployed response.
CLAUDE_5X_CONTENT = [
    {
        "type": "reasoning_content",
        "reasoning_content": {
            "type": "text",
            "text": "",
            "signature": "CAQSuQYKEggTEAEYAjgBQgh0aGlua2luZxIMVHmmAUxXL" * 8,
        },
    },
    {"type": "text", "text": "All three fits are physical and none rests on a bound."},
]


class MessageTextTests(unittest.TestCase):
    def test_claude_5x_blocks_yield_only_the_answer(self):
        text = message_text(CLAUDE_5X_CONTENT)
        self.assertEqual(
            text, "All three fits are physical and none rests on a bound."
        )

    def test_the_thinking_signature_never_reaches_the_reader(self):
        text = message_text(CLAUDE_5X_CONTENT)
        self.assertNotIn("signature", text)
        self.assertNotIn("reasoning_content", text)
        self.assertNotIn("CAQSuQ", text)

    def test_no_python_repr_leaks(self):
        """The exact symptom: the string began with "[{'type':"."""
        text = message_text(CLAUDE_5X_CONTENT)
        self.assertFalse(text.startswith("[{"))
        self.assertNotIn("'type':", text)

    def test_a_plain_string_is_passed_through(self):
        """Earlier models return a string; that path must not change."""
        self.assertEqual(message_text("a plain answer"), "a plain answer")

    def test_several_text_blocks_are_joined(self):
        content = [{"type": "text", "text": "first"}, {"type": "text", "text": "second"}]
        self.assertEqual(message_text(content), "first\nsecond")

    def test_a_tool_calling_turn_yields_nothing(self):
        """An assistant turn that only calls tools has no answer in it.

        main.py relies on this: it keeps the previous text rather than
        overwriting the answer with an empty string.
        """
        content = [{"type": "reasoning_content", "reasoning_content": {"text": ""}}]
        self.assertEqual(message_text(content), "")

    def test_empty_and_none_are_empty(self):
        self.assertEqual(message_text(""), "")
        self.assertEqual(message_text([]), "")
        self.assertEqual(message_text(None), "")

    def test_an_unknown_shape_still_shows_something(self):
        """Showing something odd beats showing nothing at all."""
        self.assertEqual(message_text({"unexpected": "shape"}), str({"unexpected": "shape"}))

    def test_bare_strings_inside_a_list_are_kept(self):
        self.assertEqual(message_text(["one", "two"]), "one\ntwo")


if __name__ == "__main__":
    unittest.main()
