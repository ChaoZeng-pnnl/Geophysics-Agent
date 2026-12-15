"""The cell-constant warning has to reach the caller, not just exist.

resolve_geometric_factor raises a warning when a supplied k disagrees with the
one recorded for the run at upload. That disagreement is the signature of the
k-versus-1/k mix-up the module exists to prevent — wrong by k^2, a factor of
~8 for the PNNL columns, in the plausible direction.

The warning was computed and then dropped. Only one tool put it anywhere, and
only into the local metadata JSON, which the schema itself documents as None in
the deployed service. So in production the single most important provenance
signal about a conductivity number was discarded. These tests follow it from
_geometry all the way into the tool results.
"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools._geometry import resolve_geometric_factor  # noqa: E402
import tools.sip_qc as sip_qc  # noqa: E402
import tools.sip_fitting as sip_fitting  # noqa: E402

# A plausible single-relaxation spectrum, enough for a KK check and a 1-element
# fit. Values are not the point here; the provenance travelling with them is.
_FREQ = np.logspace(-2, 4, 31)


def _spectrum():
    omega = 2 * np.pi * _FREQ
    z = 4.0e4 + 1.2e4 / (1 + (1j * omega * 2.5e-3) ** 0.6)
    return _FREQ, z


def _fake_loader(warnings):
    """Stand in for _load_single_spectrum, carrying a chosen geometry dict."""
    freq, z = _spectrum()
    geometry = {
        "geometric_factor_cm": 2.85,
        "geometric_factor_cm_inv": 1 / 2.85,
        "source": "supplied as k in cm",
        "warnings": list(warnings),
    }
    run = {"run_id": "20240828T104907_574a0ecb"}

    def loader(*args, **kwargs):
        return freq, z, -1, run, geometry

    return loader


class TestTheWarningIsRaisedAtAll:
    def test_supplied_k_disagreeing_with_the_record_warns(self):
        run = {"geometric_factor_cm": 0.351}      # K = 1/k stored by mistake
        _, provenance = resolve_geometric_factor(run, geometric_factor_cm=2.85)

        assert provenance["warnings"], (
            "a supplied k of 2.85 cm against a recorded 0.351 cm is the k/1-over-k "
            "mix-up; it must warn"
        )
        assert "differs from" in provenance["warnings"][0]
        # The supplied value is the one used, and it says so.
        assert provenance["geometric_factor_cm"] == 2.85

    def test_agreeing_values_do_not_warn(self):
        run = {"geometric_factor_cm": 2.85}
        _, provenance = resolve_geometric_factor(run, geometric_factor_cm=2.85)
        assert provenance["warnings"] == []

    def test_no_warning_when_the_value_came_from_the_record(self):
        run = {"geometric_factor_cm": 2.85}
        _, provenance = resolve_geometric_factor(run)
        assert provenance["warnings"] == []
        assert provenance["source"].startswith("run metadata")


class TestTheWarningReachesTheResult:
    """The actual P1: every tool that resolves k must pass the warning on."""

    WARNING = [
        "the supplied cell constant (k=2.85 cm) differs from the one recorded "
        "for this run at upload (k=0.351 cm); the supplied value was used"
    ]

    def test_kk_check_reports_it(self, monkeypatch):
        monkeypatch.setattr(sip_qc, "_load_single_spectrum", _fake_loader(self.WARNING))
        result = sip_qc.run_kk_check("col32_1mMNaCl", geometric_factor_cm=2.85)

        assert result.geometric_factor_warnings == self.WARNING
        assert result.geometric_factor_cm == 2.85
        assert result.geometric_factor_source == "supplied as k in cm"

    def test_cole_cole_fit_reports_it(self, monkeypatch):
        monkeypatch.setattr(
            sip_fitting, "_load_single_spectrum", _fake_loader(self.WARNING)
        )
        result = sip_fitting.fit_cole_cole_model(
            "col32_1mMNaCl", n_elements=1, geometric_factor_cm=2.85
        )

        assert result.geometric_factor_warnings == self.WARNING
        assert result.geometric_factor_cm == 2.85

    def test_pelton_fit_reports_it(self, monkeypatch):
        monkeypatch.setattr(
            sip_fitting, "_load_single_spectrum", _fake_loader(self.WARNING)
        )
        result = sip_fitting.fit_pelton_cole_cole_model(
            "col32_1mMNaCl", n_elements=1, geometric_factor_cm=2.85
        )
        assert result.geometric_factor_warnings == self.WARNING

    def test_a_clean_resolution_carries_an_empty_list(self, monkeypatch):
        """No warning must mean an empty list, never a missing field."""
        monkeypatch.setattr(sip_qc, "_load_single_spectrum", _fake_loader([]))
        result = sip_qc.run_kk_check("col32_1mMNaCl", geometric_factor_cm=2.85)

        assert result.geometric_factor_warnings == []
        assert "geometric_factor_warnings" in result.model_dump()


class TestEveryGeometryBearingResultHasTheField:
    """A result that reports a conductivity must be able to qualify it."""

    @pytest.mark.parametrize("model_name", [
        "SipSpectrumExport", "KkCheckResult", "ColeColeResult",
        "ModelSelectionResult", "SipFeatures", "PeltonColeColeResult",
        "HavriliakNegamiResult",
    ])
    def test_model_carries_geometry_provenance(self, model_name):
        from src import schema

        model = getattr(schema, model_name)
        fields = model.model_fields
        for field in ("geometric_factor_cm", "geometric_factor_source",
                      "geometric_factor_warnings"):
            assert field in fields, f"{model_name} is missing {field}"
