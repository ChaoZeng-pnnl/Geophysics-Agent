"""Headless UI tests for the review-item panel and decision form.

Runs the real Streamlit script through AppTest and mocks only the network call
(components.chat_page.query_agent), per "mock external APIs where possible" —
everything else, including the form widgets and session-state wiring, is the
actual app code. No pytest in this venv, so this is stdlib unittest; run with:

    LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib .venv/bin/python -m unittest tests.test_review_panel -v

from the frontend/ directory.
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from streamlit.testing.v1 import AppTest  # noqa: E402

from components import chat_page  # noqa: E402

APP_PY = str(Path(__file__).resolve().parents[1] / "app.py")


def _reply(review_items=None, text="Fitted the requested runs."):
    return {
        "text": text,
        "citations": None,
        "images": None,
        "links": None,
        "tool_results": None,
        "review_items": review_items,
    }


_OPEN_ITEMS = [
    {
        "review_id": "fit_unconstrained:aaa111",
        "category": "fit_unconstrained",
        "severity": "high",
        "subject": {"series": "col11_10mMNaCl", "run_id": "20240116T141345_1a563ee9"},
        "detected": "RQ1.c rests on its upper bound of 1.0.",
        "evidence": {},
        "suggested_action": "Treat as an optimizer artifact, not a measurement.",
        "status": "open",
        "reviewer": None,
        "justification": None,
    },
    {
        "review_id": "degenerate_element:bbb222",
        "category": "degenerate_element",
        "severity": "medium",
        "subject": {"series": "col11_10mMNaCl", "run_id": "20240116T141345_1a563ee9"},
        "detected": "RQ2.R_ohm rests on its lower bound.",
        "evidence": {},
        "suggested_action": "Refit with fewer elements.",
        "status": "open",
        "reviewer": None,
        "justification": None,
    },
]


class ReviewPanelTests(unittest.TestCase):
    def test_no_panel_when_there_are_no_review_items(self):
        at = AppTest.from_file(APP_PY, default_timeout=30)
        at.run()
        at.session_state["thread_id"] = "t-empty"
        at.session_state["messages"] = [
            {"role": "user", "content": "hello"},
            {"role": "assistant", "reply": _reply(review_items=None)},
        ]
        at.run()
        self.assertEqual(at.exception, [])
        panel_markdown = [m.value for m in at.markdown if "🔎 Review items" in (m.value or "")]
        self.assertEqual(panel_markdown, [])

    def test_open_items_render_with_correct_severity_and_counts(self):
        at = AppTest.from_file(APP_PY, default_timeout=30)
        at.run()
        at.session_state["thread_id"] = "t-open"
        at.session_state["messages"] = [
            {"role": "user", "content": "fit run 20240116..."},
            {"role": "assistant", "reply": _reply(review_items=_OPEN_ITEMS)},
        ]
        at.run()
        self.assertEqual(at.exception, [])

        panel = next(m.value for m in at.markdown if "🔎 Review items" in (m.value or ""))
        self.assertIn("2 open", panel)
        self.assertIn("review-item-high", panel)
        self.assertIn("review-item-medium", panel)
        self.assertIn("fit_unconstrained", panel)
        self.assertIn("degenerate_element", panel)
        self.assertIn("col11_10mMNaCl", panel)

        # The gate: a form to record decisions must be present for open items.
        self.assertTrue(any(r.label.startswith("[HIGH]") for r in at.radio))
        self.assertTrue(any(r.label.startswith("[MEDIUM]") for r in at.radio))

    def test_acknowledging_an_item_sends_structured_decision_and_updates_the_panel(self):
        at = AppTest.from_file(APP_PY, default_timeout=30)
        at.run()
        at.session_state["thread_id"] = "t-decide"
        at.session_state["messages"] = [
            {"role": "user", "content": "fit run 20240116..."},
            {"role": "assistant", "reply": _reply(review_items=_OPEN_ITEMS)},
        ]
        at.run()

        # Fill the form: acknowledge the high-severity item, leave the other open.
        high_radio = next(r for r in at.radio if r.label.startswith("[HIGH]"))
        high_radio.set_value("Acknowledge")
        reviewer = next(t for t in at.text_input if t.key == "review_reviewer")
        reviewer.set_value("C. Zeng")

        decided_items = [dict(_OPEN_ITEMS[0], status="acknowledged", reviewer="C. Zeng",
                              justification=None), _OPEN_ITEMS[1]]

        with patch.object(chat_page, "query_agent") as mocked:
            mocked.return_value = _reply(review_items=decided_items, text="Understood.")
            submit = next(b for b in at.button if b.label == "Record decisions and continue")
            submit.click()
            at.run()

        self.assertEqual(at.exception, [])
        self.assertEqual(mocked.call_count, 1)
        _, kwargs = mocked.call_args
        self.assertEqual(len(kwargs["review_decisions"]), 1)
        decision = kwargs["review_decisions"][0]
        self.assertEqual(decision["review_id"], "fit_unconstrained:aaa111")
        self.assertEqual(decision["status"], "acknowledged")
        self.assertEqual(decision["reviewer"], "C. Zeng")

        # The follow-up query is also queued as a normal user turn with a
        # machine-readable decision line, so it survives even if the reviewer
        # never reads the structured field back.
        user_texts = [m["content"] for m in at.session_state["messages"] if m["role"] == "user"]
        self.assertTrue(any("ACKNOWLEDGED" in t for t in user_texts))

        panel = next(m.value for m in at.markdown if "🔎 Review items" in (m.value or ""))
        self.assertIn("1 open", panel)
        self.assertIn("review-item-decided", panel)
        self.assertIn("Acknowledged by C. Zeng", panel)

    def test_dismiss_without_a_choice_warns_instead_of_sending_nothing(self):
        at = AppTest.from_file(APP_PY, default_timeout=30)
        at.run()
        at.session_state["thread_id"] = "t-noop"
        at.session_state["messages"] = [
            {"role": "user", "content": "fit run ..."},
            {"role": "assistant", "reply": _reply(review_items=_OPEN_ITEMS)},
        ]
        at.run()

        with patch.object(chat_page, "query_agent") as mocked:
            submit = next(b for b in at.button if b.label == "Record decisions and continue")
            submit.click()
            at.run()

        mocked.assert_not_called()
        self.assertTrue(len(at.warning) >= 1)

    def test_ordinary_chat_turn_is_unaffected_by_the_review_wiring(self):
        """Regression: the plain chat_input -> pending -> query_agent path must
        still work now that pending_review_decisions rides along."""
        at = AppTest.from_file(APP_PY, default_timeout=30)
        at.run()
        at.session_state["thread_id"] = "t-plain"

        with patch.object(chat_page, "query_agent") as mocked:
            mocked.return_value = _reply(review_items=None, text="Sure — here is an overview.")
            at.chat_input[0].set_value("Give me an overview of the corpus.").run()

        self.assertEqual(at.exception, [])
        mocked.assert_called_once()
        _, kwargs = mocked.call_args
        self.assertIsNone(kwargs.get("review_decisions"))
        roles = [m["role"] for m in at.session_state["messages"]]
        self.assertEqual(roles, ["user", "assistant"])


if __name__ == "__main__":
    unittest.main()
