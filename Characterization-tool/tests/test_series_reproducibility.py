"""Run-to-run scatter, and why it is the uncertainty that matters for a series."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import series_reproducibility as mod  # noqa: E402


def _run(run_id, tau, tau_std, m, m_std, physical=True, at_bound=False, ok=True):
    return {
        "run_id": run_id,
        "ok": ok,
        "result": {
            "is_physical": physical,
            "parameters_at_bound": at_bound,
            "elements": [{
                "tau_s": tau, "tau_s_std": tau_std,
                "chargeability": m, "chargeability_std": m_std,
            }],
        } if ok else None,
    }


def _patch(monkeypatch, runs):
    import tools.sip_series as sip_series
    monkeypatch.setattr(sip_series, "fit_series", lambda **kw: {"runs": runs})


class TestItMeasuresScatterNotFitQuality:
    def test_between_run_scatter_is_the_spread_of_the_values(self, monkeypatch):
        """Three runs agreeing to 0.001 each but spread over 0.10 are reproducible
        to 0.10, not to 0.001."""
        _patch(monkeypatch, [
            _run("a", 0.050, 0.001, 0.10, 0.001),
            _run("b", 0.051, 0.001, 0.20, 0.001),
            _run("c", 0.052, 0.001, 0.30, 0.001),
        ])
        r = mod.series_reproducibility("s")
        m = next(p for p in r.parameters if p.parameter == "chargeability")
        assert m.between_run_std == pytest.approx(0.1, rel=1e-6)
        assert m.median_within_fit_std == pytest.approx(0.001)
        assert m.inflation_factor == pytest.approx(100.0, rel=1e-3)

    def test_it_says_when_the_within_fit_error_was_adequate(self, monkeypatch):
        _patch(monkeypatch, [
            _run("a", 0.050, 0.001, 0.200, 0.010),
            _run("b", 0.050, 0.001, 0.205, 0.010),
            _run("c", 0.050, 0.001, 0.195, 0.010),
        ])
        r = mod.series_reproducibility("s")
        m = next(p for p in r.parameters if p.parameter == "chargeability")
        assert m.inflation_factor < 1.5
        assert "comparable" in r.interpretation


class TestBadFitsAreExcludedBeforeAveraging:
    def test_an_unconverged_tau_does_not_widen_the_scatter(self, monkeypatch):
        """A run returning tau with a standard error larger than half its value is
        not a measurement; including it would report noise as reproducibility."""
        good = [_run("a", 0.050, 0.001, 0.20, 0.001), _run("b", 0.051, 0.001, 0.21, 0.001),
                _run("c", 0.052, 0.001, 0.22, 0.001)]
        _patch(monkeypatch, good + [_run("bad", 1.6e-07, 1.6e-06, 0.88, 1.59)])
        r = mod.series_reproducibility("s")
        assert r.n_runs_used == 3 and r.n_runs_total == 4
        assert "bad" in r.excluded_run_ids
        assert "did not converge" in r.exclusion_reasons["bad"]
        m = next(p for p in r.parameters if p.parameter == "chargeability")
        assert m.between_run_std < 0.02

    @pytest.mark.parametrize("kw,fragment", [
        ({"physical": False}, "unphysical"),
        ({"at_bound": True}, "bound"),
        ({"ok": False}, "failed"),
    ])
    def test_each_exclusion_carries_its_reason(self, monkeypatch, kw, fragment):
        base = [_run("a", 0.05, 0.001, 0.2, 0.001), _run("b", 0.051, 0.001, 0.21, 0.001)]
        _patch(monkeypatch, base + [_run("x", 0.05, 0.001, 0.2, 0.001, **kw)])
        r = mod.series_reproducibility("s")
        assert "x" in r.excluded_run_ids
        assert fragment in r.exclusion_reasons["x"]

    def test_fewer_than_two_usable_runs_raises(self, monkeypatch):
        """One value has no scatter, and reporting zero would read as perfect
        reproducibility."""
        _patch(monkeypatch, [_run("a", 0.05, 0.001, 0.2, 0.001),
                             _run("bad", 1e-07, 1e-06, 0.5, 0.9)])
        with pytest.raises(ValueError, match="no run-to-run scatter"):
            mod.series_reproducibility("s")


class TestItSaysWhatItCannotTell:
    def test_a_short_series_is_flagged(self, monkeypatch):
        _patch(monkeypatch, [_run("a", 0.05, 0.001, 0.2, 0.001),
                             _run("b", 0.051, 0.001, 0.21, 0.001)])
        r = mod.series_reproducibility("s")
        assert any("poorly" in l for l in r.limitations)

    def test_real_change_is_not_separated_from_repeatability(self, monkeypatch):
        _patch(monkeypatch, [_run(c, 0.05, 0.001, 0.2, 0.001) for c in "abcd"])
        r = mod.series_reproducibility("s")
        assert any("upper bound" in l for l in r.limitations)


class TestTheSpectralWidthIsReportedToo:
    def test_c_scatter_is_measured_when_the_fits_report_c(self, monkeypatch):
        """The forward fit can constrain the pore-size spread from c, but only
        with c's own run-to-run scatter as its uncertainty."""
        runs = [_run(k, 0.05, 0.001, 0.2, 0.01) for k in "abc"]
        for run, c in zip(runs, (0.55, 0.57, 0.59)):
            run["result"]["elements"][0].update({"c": c, "c_std": 0.005})
        _patch(monkeypatch, runs)
        r = mod.series_reproducibility("s")
        c = next(p for p in r.parameters if p.parameter == "c")
        assert c.median == pytest.approx(0.57)
        assert c.between_run_std == pytest.approx(0.02, rel=1e-6)

    def test_it_is_omitted_when_the_fits_do_not_report_c(self, monkeypatch):
        _patch(monkeypatch, [_run(k, 0.05, 0.001, 0.2, 0.01) for k in "abc"])
        r = mod.series_reproducibility("s")
        assert "c" not in {p.parameter for p in r.parameters}
