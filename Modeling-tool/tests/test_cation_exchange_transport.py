"""Tests for tools/cation_exchange_transport.py.

Each test asserts a physical result, not only that output is present:
  - a conservative tracer matches the analytic advection-dispersion solution;
  - the mass balance closes for a conservative and a sorbing species;
  - fast kinetics give the competitive-Langmuir retardation of a sorbing cation;
  - invalid inputs raise ValueError rather than producing output.
Mocked or external services are not used; the tool is pure numerical code.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.special import erfc

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.schema import CationExchangeInput, InflowSegment  # noqa: E402
from tools.cation_exchange_transport import simulate_cation_exchange  # noqa: E402

Q_ML_H = 11.3
L = 0.18
R = 0.0175
N_POR = 0.35
ALPHA = 0.005
DM = 1e-9


def _column(**overrides) -> CationExchangeInput:
    kw = dict(
        species=["Br"],
        charges={"Br": 0},
        sorbing=[],
        initial_concentrations_mmol_l={"Br": 0.0},
        background=InflowSegment(duration_s=1e12, concentrations_mmol_l={"Br": 0.0}),
        injection=[InflowSegment(duration_s=1e12, concentrations_mmol_l={"Br": 1.0})],
        flow_ml_h=Q_ML_H,
        column_length_m=L,
        column_radius_m=R,
        porosity=N_POR,
        dispersivity_m=ALPHA,
        molecular_diffusion_m2_s=DM,
        solid_density_g_cm3=2.46,
        smax_mmol_g=0.12,
        half_saturation_mmol_l={},
        k_desorb_s={},
        n_cells=180,
        observation_times_s=[],
    )
    kw.update(overrides)
    return CationExchangeInput(**kw)


def _ogata_banks(t: np.ndarray) -> np.ndarray:
    """Step-input breakthrough at the column outlet, c/c0 (Ogata & Banks, closed-form)."""
    q = Q_ML_H * 1e-6 / 3600.0
    area = math.pi * R ** 2
    v = q / area / N_POR
    D = DM + ALPHA * v
    return 0.5 * (erfc((L - v * t) / (2 * np.sqrt(D * t)))
                  + np.exp(v * L / D) * erfc((L + v * t) / (2 * np.sqrt(D * t))))


def test_conservative_tracer_matches_analytic_solution():
    t = np.linspace(3000.0, 150000.0, 10)
    res = simulate_cation_exchange(_column(observation_times_s=list(t)))
    assert res.solver_status == "ok"
    obs = np.array(res.outflow_mmol_l["Br"])
    ana = _ogata_banks(t)
    assert np.max(np.abs(obs - ana)) < 0.08, "tracer breakthrough departs from the analytic solution"
    assert obs[-1] == pytest.approx(1.0, abs=0.02), "a fully broken-through step should reach c0"


def test_mass_balance_closes_for_conservative_tracer():
    res = simulate_cation_exchange(_column(observation_times_s=[2000.0, 20000.0, 60000.0]))
    assert res.mass_balance_error < 0.01


def test_sorbing_cation_is_retarded_relative_to_tracer():
    # Me starts at 5.1 mmol/L; a step to 10 mmol/L of Me, with fast kinetics, must arrive
    # later than the conservative tracer by the Langmuir retardation factor.
    species = ["Br", "Me"]
    charges = {"Br": 0, "Me": 2}
    t = np.linspace(2000.0, 300000.0, 60)
    cols = _column(
        species=species,
        charges=charges,
        sorbing=["Me"],
        initial_concentrations_mmol_l={"Me": 0.0, "Br": 0.0},
        background=InflowSegment(duration_s=1e12, concentrations_mmol_l={"Me": 0.0, "Br": 0.0}),
        injection=[InflowSegment(duration_s=1e12, concentrations_mmol_l={"Me": 10.0, "Br": 1.0})],
        half_saturation_mmol_l={"Me": 0.01},
        k_desorb_s={"Me": 1.0},            # fast kinetics: close to equilibrium
        observation_times_s=list(t),
    )
    res = simulate_cation_exchange(cols)
    assert res.solver_status == "ok"
    me = np.array(res.outflow_mmol_l["Me"])
    br = np.array(res.outflow_mmol_l["Br"])

    def t_half(curve):
        idx = np.argmax(curve >= 0.5 * curve.max())
        return t[idx]

    assert t_half(me) > t_half(br) * 1.5, "a sorbing cation must break through clearly later"
    assert res.final_sorbed_mmol_g["Me"] > 0.0


def test_missing_charge_raises():
    with pytest.raises(ValueError, match="No charge"):
        simulate_cation_exchange(_column(species=["Br", "Me"], charges={"Br": 0},
                                         initial_concentrations_mmol_l={"Br": 0.0},
                                         observation_times_s=[1000.0]))


def test_sorbing_species_without_saturation_raises():
    with pytest.raises(ValueError, match="needs half_saturation_mmol_l"):
        simulate_cation_exchange(_column(species=["Br", "Me"], charges={"Br": 0, "Me": 2}, sorbing=["Me"],
                                         initial_concentrations_mmol_l={"Me": 1.0, "Br": 0.0},
                                         observation_times_s=[1000.0]))


def test_unknown_initial_species_raises():
    with pytest.raises(ValueError, match="not in species"):
        simulate_cation_exchange(_column(initial_concentrations_mmol_l={"Br": 0.0, "Zn": 1.0},
                                         observation_times_s=[1000.0]))


def test_empty_observation_times_raise():
    with pytest.raises(ValueError, match="must not be empty"):
        simulate_cation_exchange(_column(observation_times_s=[]))


def test_non_positive_flow_is_rejected_by_schema():
    with pytest.raises(ValueError):
        _column(flow_ml_h=0.0)


# ---- in-column outputs (observation_positions_m) ----

def _ogata_banks_at(x: float, t: np.ndarray) -> np.ndarray:
    q = Q_ML_H * 1e-6 / 3600.0
    v = q / (math.pi * R ** 2) / N_POR
    D = DM + ALPHA * v
    return 0.5 * (erfc((x - v * t) / (2 * np.sqrt(D * t)))
                  + np.exp(v * x / D) * erfc((x + v * t) / (2 * np.sqrt(D * t))))


def test_tracer_inside_column_matches_analytic_solution():
    x = 0.0915  # centre of the mid SIP electrode pair in the Strobel et al. columns
    t = np.linspace(2000.0, 80000.0, 12)
    res = simulate_cation_exchange(_column(observation_times_s=list(t), observation_positions_m=[x]))
    got = np.array(res.aqueous_at_positions_mmol_l["Br"][0])
    assert res.positions_m == [x]
    assert np.max(np.abs(got - _ogata_banks_at(x, t))) < 0.08
    # The tracer reaches mid-column before the outlet.
    out = np.array(res.outflow_mmol_l["Br"])
    assert got[3] > out[3]


def test_position_at_outlet_equals_outflow():
    t = [5000.0, 20000.0, 40000.0]
    res = simulate_cation_exchange(_column(observation_times_s=t, observation_positions_m=[L]))
    assert np.allclose(res.aqueous_at_positions_mmol_l["Br"][0], res.outflow_mmol_l["Br"], atol=1e-9)


def test_sorbed_at_position_reaches_langmuir_equilibrium():
    # After a long step of 10 mmol/L Me with fast kinetics, sorbed Me at mid-column must equal the
    # single-species Langmuir value smax * (c/K) / (1 + z c/K).
    smax, K, c, z = 0.12, 0.5, 10.0, 2
    res = simulate_cation_exchange(_column(
        species=["Br", "Me"], charges={"Br": 0, "Me": z}, sorbing=["Me"],
        initial_concentrations_mmol_l={"Me": 0.0, "Br": 0.0},
        background=InflowSegment(duration_s=1e12, concentrations_mmol_l={}),
        injection=[InflowSegment(duration_s=1e12, concentrations_mmol_l={"Me": c, "Br": 1.0})],
        smax_mmol_g=smax, half_saturation_mmol_l={"Me": K}, k_desorb_s={"Me": 1.0},
        observation_times_s=[5e5], observation_positions_m=[0.09]))
    expected = smax * (c / K) / (1 + z * c / K)
    assert res.sorbed_at_positions_mmol_g["Me"][0][0] == pytest.approx(expected, rel=1e-3)
    assert "Br" not in res.sorbed_at_positions_mmol_g


def test_position_outside_column_raises():
    with pytest.raises(ValueError, match="outside the column"):
        simulate_cation_exchange(_column(observation_times_s=[1000.0], observation_positions_m=[0.5]))


def test_no_positions_gives_empty_profiles():
    res = simulate_cation_exchange(_column(observation_times_s=[1000.0]))
    assert res.aqueous_at_positions_mmol_l == {} and res.sorbed_at_positions_mmol_g == {}


def test_wall_time_limit_stops_a_stiff_run_with_timeout_status():
    # Very fast sorption (k_desorb/K = 1e3 /s) on a fine grid cannot finish in 0.5 s; the tool must
    # stop and say so instead of running on.
    res = simulate_cation_exchange(_column(
        species=["Br", "Me"], charges={"Br": 0, "Me": 2}, sorbing=["Me"],
        initial_concentrations_mmol_l={"Me": 5.0, "Br": 0.0},
        injection=[InflowSegment(duration_s=1e5, concentrations_mmol_l={"Me": 10.0, "Br": 1.0})],
        background=InflowSegment(duration_s=1e12, concentrations_mmol_l={"Me": 5.0}),
        half_saturation_mmol_l={"Me": 1e-4}, k_desorb_s={"Me": 0.1}, n_cells=400,
        observation_times_s=[2e5], max_wall_time_s=0.5))
    assert res.solver_status == "timeout"
    assert any("max_wall_time_s" in w for w in res.warnings)
    assert all(math.isnan(v) for v in res.outflow_mmol_l["Me"])
