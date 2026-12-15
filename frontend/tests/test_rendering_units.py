"""Unit tests for the pure helpers behind the transcript and the upload panel.

No Streamlit runtime here — these are the string-level decisions (what counts as
maths, what a filename means) that the AppTest suite is too coarse to pin down.
Run with:

    LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib .venv/bin/python -m unittest tests.test_rendering_units -v
"""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from components.chat_page import normalise_math  # noqa: E402
from components.upload_panel import _parse_filename, _summary_row  # noqa: E402


class NormaliseMathTests(unittest.TestCase):
    def test_inline_backslash_parens_become_dollars(self):
        self.assertEqual(
            normalise_math(r"the relaxation time \(\tau\) controls the peak"),
            r"the relaxation time $\tau$ controls the peak",
        )

    def test_display_brackets_become_double_dollars_on_their_own_lines(self):
        out = normalise_math(r"Pelton: \[ \rho(\omega) = \rho_0 \] done")
        self.assertIn("$$\n\\rho(\\omega) = \\rho_0\n$$", out)

    def test_existing_dollar_math_is_left_alone(self):
        text = r"$\sigma''$ peaks at $f_c = 1/(2\pi\tau)$"
        self.assertEqual(normalise_math(text), text)

    def test_code_fences_are_not_touched(self):
        text = "```python\nre.match(r'\\(x\\)', s)\n```"
        self.assertEqual(normalise_math(text), text)

    def test_prose_around_a_fence_is_still_converted(self):
        out = normalise_math("before \\(a\\)\n```\n\\(b\\)\n```\nafter \\(c\\)")
        self.assertIn("before $a$", out)
        self.assertIn("\\(b\\)", out)      # inside the fence, untouched
        self.assertIn("after $c$", out)


class ParseFilenameTests(unittest.TestCase):
    def test_convention_is_read_into_all_three_fields(self):
        parsed = _parse_filename("20240911_col32_1mMNaCl.csv")
        self.assertEqual(parsed["measured_on"], date(2024, 9, 11))
        self.assertEqual(parsed["column_id"], "col32")
        self.assertEqual(parsed["condition"], "1mMNaCl")
        self.assertEqual(parsed["inferred"], ["date", "column", "condition"])

    def test_spreadsheet_suffixes_are_stripped_too(self):
        self.assertEqual(_parse_filename("20240911_col32_pH8.xlsx")["condition"], "pH8")

    def test_impossible_date_leaves_the_date_uninferred(self):
        parsed = _parse_filename("20241332_col32_1mMNaCl.csv")
        self.assertIsNone(parsed["measured_on"])
        self.assertEqual(parsed["inferred"], ["column", "condition"])

    def test_off_convention_name_infers_nothing(self):
        parsed = _parse_filename("monitoring sheet final(2).csv")
        self.assertEqual(parsed["inferred"], [])
        self.assertEqual(parsed["column_id"], "")

    def test_summary_row_flags_the_files_that_need_values(self):
        good = _summary_row("20240911_col32_1mMNaCl.csv", _parse_filename("20240911_col32_1mMNaCl.csv"), 12.0)
        bad = _summary_row("sheet.csv", _parse_filename("sheet.csv"), 12.0)
        self.assertIn("read", good)
        self.assertIn("col32", good)
        self.assertIn("needs values", bad)

    def test_summary_row_escapes_the_filename(self):
        row = _summary_row("<script>.csv", _parse_filename("<script>.csv"), 1.0)
        self.assertNotIn("<script>", row)
        self.assertIn("&lt;script&gt;", row)


if __name__ == "__main__":
    unittest.main()
