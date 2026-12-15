"""The prompt rules for reasoning about digitized data stay in the prompt.

Found 2026-11-10 reading the agent's answers on the SMI column (PNNL-30440):
- it never said its fit was a Cole-Cole fit of sigma'' or why no Kramers-Kronig
  check ran, so the analysis looked as if those steps were missing;
- it derived pore water from bulk sigma' and then said the fluid "could account
  for" the sigma' change, which is true by construction;
- it quoted errors and a delta BIC from resampled points as if they were readings;
- it "corrected" a statement that was right.
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# The agent module builds its Bedrock model at import; nothing here calls it.
os.environ.setdefault("LLM_MODEL_NAME", "us.anthropic.claude-sonnet-5-5")
os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")

from agents.geophysics_agent import SYSTEM_PROMPT  # noqa: E402


class DigitizedReasoningRules(unittest.TestCase):
    def test_methods_and_checks_not_run_are_named(self):
        self.assertIn("Name the methods behind every number", SYSTEM_PROMPT)
        self.assertIn("no\n  Kramers-Kronig check is possible", SYSTEM_PROMPT)

    def test_resampled_points_are_not_read_as_evidence(self):
        self.assertIn("`error_scale` > 1", SYSTEM_PROMPT)
        self.assertIn("fitting device", SYSTEM_PROMPT)
        self.assertIn("`main_term_ambiguous`", SYSTEM_PROMPT)

    def test_derived_fluid_is_not_used_to_explain_the_change(self):
        self.assertIn("by construction", SYSTEM_PROMPT)
        self.assertIn("that is circular", SYSTEM_PROMPT)

    def test_an_interval_without_measured_fluid_is_undetermined(self):
        self.assertIn("no fluid was measured", SYSTEM_PROMPT)
        self.assertIn("undetermined for that interval", SYSTEM_PROMPT)

    def test_trends_start_and_end_at_usable_stages(self):
        # Demo test 2026-11-10: "m rises sevenfold from day 15" after excluding day 15.
        self.assertIn("Quote a change, trend or fold factor only between usable stages", SYSTEM_PROMPT)

    def test_figures_drop_off_axis_bars_and_overlapping_labels(self):
        self.assertIn("NO error bar when the bar would run off the axis", SYSTEM_PROMPT)
        self.assertIn("instead of writing text over text", SYSTEM_PROMPT)

    def test_a_different_follow_up_question_gets_its_own_figure(self):
        # Demo test 2026-11-10: Q3 (surface or fluid?) skipped its figure as a "repeat".
        self.assertIn("A follow-up\n  that asks a DIFFERENT question gets the figure", SYSTEM_PROMPT)

    def test_the_ranking_tool_needs_a_calibrated_estimate(self):
        # Demo test 2026-11-10: Q5 ran it twice on defaults and an invented axis rate.
        self.assertIn("With generic defaults its ranking means nothing: do not call", SYSTEM_PROMPT)
        self.assertIn("Never invent an input to\n  make a tool run", SYSTEM_PROMPT)

    def test_corrections_are_checked_first(self):
        self.assertIn("Do not retract a statement you cannot show was wrong", SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()
