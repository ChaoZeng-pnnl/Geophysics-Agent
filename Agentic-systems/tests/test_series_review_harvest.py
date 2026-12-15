"""Tests for harvesting review items out of a series result.

Batching the per-run tools into qc_series / fit_series / features_series moved
every flag one level down, and the harvest only understood the single-run
shape. The visible consequence: a col11_10mMNaCl fit series whose runs are known
to rest on optimizer bounds came back with an empty review panel, so the
acknowledge/dismiss gate never engaged. These tests pin the walk down.

Run with:
    LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib .venv/bin/python -m unittest tests.test_series_review_harvest
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utilities.review_harvest import harvest  # noqa: E402

TOOL = "characterization__fit_series"
SERIES = "col11_10mMNaCl"

BOUND_FLAG = {"kind": "shape", "parameter": "CC1.c", "value": 1.0,
              "edge": "upper", "bound": 1.0}


def _series(runs, n_failed=0):
    return {
        "series": SERIES,
        "operation": "pelton_cole_cole_fit",
        "n_runs": len(runs),
        "n_failed": n_failed,
        "failed_run_ids": [
            r["run_id"] for r in runs if isinstance(r, dict) and not r.get("ok")
        ],
        "runs": runs,
    }


class SeriesHarvestTests(unittest.TestCase):
    def test_every_flagged_run_yields_its_own_item(self):
        payload = _series([
            {"run_id": f"r{i}", "ok": True,
             "result": {"series": SERIES, "run_id": f"r{i}", "bound_flags": [BOUND_FLAG]}}
            for i in range(3)
        ])
        items = harvest(payload, TOOL)
        self.assertEqual(len(items), 3)
        self.assertTrue(all(i.category == "fit_unconstrained" for i in items))
        self.assertEqual({i.subject.run_id for i in items}, {"r0", "r1", "r2"})
        # Distinct ids, or the store would collapse them into one finding.
        self.assertEqual(len({i.review_id for i in items}), 3)

    def test_a_clean_series_yields_nothing(self):
        payload = _series([
            {"run_id": "r1", "ok": True,
             "result": {"series": SERIES, "run_id": "r1", "bound_flags": []}},
        ])
        self.assertEqual(harvest(payload, TOOL), [])

    def test_identity_is_supplied_by_the_wrapper_when_the_run_lacks_it(self):
        """KkCheckResult carries no series or run_id of its own."""
        payload = _series([
            {"run_id": "20240116T141345", "ok": True,
             "result": {"passed": False, "rms_residual_real_pct": 3.1, "n_outliers": 2,
                        "n_valid_points": 20, "n_total_points": 31}},
        ])
        item, = harvest(payload, "characterization__qc_series")
        self.assertEqual(item.category, "kk_failure")
        self.assertEqual(item.subject.series, SERIES)
        self.assertEqual(item.subject.run_id, "20240116T141345")

    def test_a_failed_run_is_itself_a_review_item(self):
        payload = _series([
            {"run_id": "r1", "ok": True,
             "result": {"series": SERIES, "run_id": "r1", "bound_flags": []}},
            {"run_id": "r2", "ok": False, "error": "RuntimeError: all guess sets failed"},
        ], n_failed=1)
        item, = harvest(payload, TOOL)
        self.assertEqual(item.category, "run_failed")
        self.assertEqual(item.subject.run_id, "r2")
        self.assertIn("all guess sets failed", item.detected)

    def test_mixed_findings_across_runs_are_all_reported(self):
        payload = _series([
            {"run_id": "r1", "ok": True,
             "result": {"series": SERIES, "run_id": "r1", "bound_flags": [BOUND_FLAG]}},
            {"run_id": "r2", "ok": True,
             "result": {"series": SERIES, "run_id": "r2",
                        "frequency_exclusion": {"n_excluded": 4, "n_total": 31,
                                                "reason": "kk_invalid",
                                                "kept_min_hz": 0.1, "kept_max_hz": 300.0}}},
            {"run_id": "r3", "ok": False, "error": "ValueError: no spectrum"},
        ], n_failed=1)
        categories = sorted(i.category for i in harvest(payload, TOOL))
        self.assertEqual(categories, ["fit_unconstrained", "frequency_exclusion", "run_failed"])

    def test_a_single_run_result_still_harvests_as_before(self):
        """The series walk must not change the shape it was built around."""
        single = {"series": SERIES, "run_id": "r1", "bound_flags": [BOUND_FLAG]}
        item, = harvest(single, "characterization__fit_pelton_cole_cole_model")
        self.assertEqual(item.category, "fit_unconstrained")

    def test_a_malformed_series_entry_is_skipped_not_fatal(self):
        payload = _series([
            "not a dict",
            {"run_id": "r1", "ok": True,
             "result": {"series": SERIES, "run_id": "r1", "bound_flags": [BOUND_FLAG]}},
        ])
        self.assertEqual(len(harvest(payload, TOOL)), 1)


if __name__ == "__main__":
    unittest.main()
