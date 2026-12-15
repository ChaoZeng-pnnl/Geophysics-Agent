"""A PHREEQC tool call must come back, and say so when it does not.

CLAUDE.md requires a timeout on every PHREEQC call; there was none. What a
timeout can be here is limited and worth stating plainly: phreeqpython drives
the PHREEQC 3 engine in-process, so there is no subprocess to kill, and the
engine holds the GIL inside its C solver, so nothing in Python runs while one
solve is in progress.

What the budget does cover is where these calls actually spend their time.
simulate_equilibrium_precipitation makes one add_solution, then an equalize plus
four total() lookups for each allowed mineral, then an si() for each of ten
target minerals -- tens of engine calls per tool call, any of which can be slow
to converge. The deadline is checked between them, stops the walk, and names
the stage it stopped at. It cannot interrupt a single hung solve, and the tests
below assert that the code says so rather than implying a guarantee it does not
provide.
"""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.phreeqc_tools as pt  # noqa: E402
from tools.phreeqc_tools import PhreeqcTimeout, _Deadline, _timeout_s  # noqa: E402

# Enough iron and sulfide to precipitate Mackinawite, so the walk has work to do.
SOLUTION = dict(ph=7.2, temp_c=25.0, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=3.0)


class TestTheBudgetIsConfigured:
    def test_the_default_is_used_when_nothing_is_set(self, monkeypatch):
        monkeypatch.delenv("PHREEQC_TIMEOUT_S", raising=False)
        assert _timeout_s() == pt._DEFAULT_TIMEOUT_S

    def test_a_blank_value_falls_back_to_the_default(self, monkeypatch):
        """An unset env var in a container arrives as "", not as absent."""
        monkeypatch.setenv("PHREEQC_TIMEOUT_S", "")
        assert _timeout_s() == pt._DEFAULT_TIMEOUT_S

    def test_an_explicit_value_is_honoured(self, monkeypatch):
        monkeypatch.setenv("PHREEQC_TIMEOUT_S", "12.5")
        assert _timeout_s() == 12.5

    def test_a_non_numeric_value_fails_loudly(self, monkeypatch):
        """Not a silent fallback: a typo here disables the guard."""
        monkeypatch.setenv("PHREEQC_TIMEOUT_S", "sixty")
        with pytest.raises(RuntimeError, match="must be a number"):
            _timeout_s()

    def test_a_non_positive_value_fails_loudly(self, monkeypatch):
        monkeypatch.setenv("PHREEQC_TIMEOUT_S", "0")
        with pytest.raises(RuntimeError, match="must be positive"):
            _timeout_s()


class TestTheDeadlineItself:
    def test_a_fresh_deadline_does_not_fire(self):
        _Deadline(60.0).check("initial speciation")   # must not raise

    def test_an_exceeded_deadline_fires(self):
        deadline = _Deadline(0.01)
        time.sleep(0.05)
        with pytest.raises(PhreeqcTimeout):
            deadline.check("equilibration with Mackinawite")

    def test_the_error_names_the_stage_it_stopped_at(self):
        """Which mineral was being solved is the whole diagnostic value."""
        deadline = _Deadline(0.01)
        time.sleep(0.05)
        with pytest.raises(PhreeqcTimeout) as exc:
            deadline.check("equilibration with Siderite")
        msg = str(exc.value)
        assert "equilibration with Siderite" in msg
        assert "PHREEQC_TIMEOUT_S" in msg

    def test_the_error_admits_what_it_cannot_interrupt(self):
        """A guard that overstates itself is worse than none."""
        deadline = _Deadline(0.01)
        time.sleep(0.05)
        with pytest.raises(PhreeqcTimeout) as exc:
            deadline.check("saturation index for Pyrite")
        assert "between engine calls" in str(exc.value)

    def test_a_timeout_is_a_runtime_error(self):
        """Callers that already catch RuntimeError keep working."""
        assert issubclass(PhreeqcTimeout, RuntimeError)


def _already_expired(monkeypatch):
    """Make every deadline in this call start 10 s in the past.

    Not a tiny budget: the engine is cached across a test session, so a warm
    add_solution plus ten si() calls can finish inside a millisecond -- which is
    how the first version of this test failed. Whether the guard fires must not
    depend on how fast the solver happens to be.
    """
    real_init = _Deadline.__init__

    def init(self, budget_s):
        real_init(self, budget_s)
        self.started -= budget_s + 10.0   # relative to the budget, whatever it is

    monkeypatch.setattr(_Deadline, "__init__", init)


class TestTheToolsEnforceIt:
    def test_speciation_stops_when_the_budget_is_spent(self, monkeypatch):
        _already_expired(monkeypatch)
        with pytest.raises(PhreeqcTimeout):
            pt.run_phreeqc_speciation(**SOLUTION)

    def test_precipitation_stops_when_the_budget_is_spent(self, monkeypatch):
        _already_expired(monkeypatch)
        with pytest.raises(PhreeqcTimeout):
            pt.simulate_equilibrium_precipitation(**SOLUTION)

    def test_speciation_reports_the_stage_it_died_at(self, monkeypatch):
        """An overrun has to be attributable, not just fatal."""
        _already_expired(monkeypatch)
        with pytest.raises(PhreeqcTimeout, match="initial speciation"):
            pt.run_phreeqc_speciation(**SOLUTION)

    def test_the_mineral_walk_is_checked_per_mineral(self, monkeypatch):
        """The check has to be inside the loop, not only around it."""
        stages = []
        real_check = _Deadline.check

        def recording_check(self, stage):
            stages.append(stage)
            return real_check(self, stage)

        monkeypatch.setattr(_Deadline, "check", recording_check)
        pt.simulate_equilibrium_precipitation(
            **SOLUTION, minerals_to_allow=["Mackinawite", "Siderite"]
        )

        assert "equilibration with Mackinawite" in stages
        assert "equilibration with Siderite" in stages
        assert sum(s.startswith("saturation index") for s in stages) >= 2

    def test_a_generous_budget_lets_a_real_run_finish(self, monkeypatch):
        """The guard must not have broken the ordinary path."""
        monkeypatch.setenv("PHREEQC_TIMEOUT_S", "60")
        result = pt.simulate_equilibrium_precipitation(
            **SOLUTION, minerals_to_allow=["Mackinawite"]
        )
        assert result.amounts_precipitated_mol_L["Mackinawite"] is not None

    def test_speciation_finishes_within_a_generous_budget(self, monkeypatch):
        monkeypatch.setenv("PHREEQC_TIMEOUT_S", "60")
        result = pt.run_phreeqc_speciation(**SOLUTION)
        assert result.saturation_indices or result.saturation_indices_unavailable
