"""modeling_column_calibration: the calibration has to arrive whole.

The calibration first lived in an MCP resource the agent cannot read, and the
live agent applied only the radius it had been told in its prompt. A calibration
applied in part fails silently -- no error, just a forward model that disagrees
with the data for reasons that look physical -- so these tests pin that the tool
hands back every input the fit fixed, under the forward tools' own argument
names, and that those inputs reproduce the measurements.
"""
from __future__ import annotations

import asyncio
import inspect

import pytest

from mcp_server import mcp_app
from tools.calibration import _CALIBRATIONS, column_calibration
from tools.openpnm_tools import estimate_sip_parameters
from tools.sip_mechanistic import couple_phreeqc_to_sip

# Medians over the runs in each series (characterization__series_reproducibility
# on the real processed zone, 2026-11-05) and the fluid PHREEQC computes for the
# measured effluent conductivity.
OBSERVED = {
    "col32_1mMNaCl": dict(tau_s=2.522e-3, chargeability=0.3795, chargeability_scatter=0.0197,
                          fluid=dict(fluid_conductivity_sm=0.010948, ionic_strength_mol_l=0.001)),
    "col11_10mMNaCl": dict(tau_s=5.926e-2, chargeability=0.1820, chargeability_scatter=0.118,
                           fluid=dict(fluid_conductivity_sm=0.104527, ionic_strength_mol_l=0.01)),
}


def _call(tool: str, args: dict) -> dict:
    import json
    result = asyncio.run(mcp_app.call_tool(tool, args))
    return json.loads(result.content[0].text)


class TestTheCalibrationArrivesWhole:
    @pytest.mark.parametrize("column", sorted(OBSERVED))
    def test_the_estimate_arguments_reproduce_the_measurements(self, column):
        obs = OBSERVED[column]
        args = column_calibration(column).estimate_sip_parameters_arguments
        pred = estimate_sip_parameters(**args, **obs["fluid"])
        assert pred.tau_peak_s == pytest.approx(obs["tau_s"], rel=0.05)
        assert abs(pred.chargeability_mean - obs["chargeability"]) < obs["chargeability_scatter"]

    def test_the_distribution_width_is_included_because_omitting_it_distorts_tau(self):
        obs = OBSERVED["col32_1mMNaCl"]
        args = column_calibration("col32_1mMNaCl").estimate_sip_parameters_arguments
        assert args["std_pore_radius_m"] == pytest.approx(0.3 * args["mean_pore_radius_m"])
        partial = {k: v for k, v in args.items() if k != "std_pore_radius_m"}
        without = estimate_sip_parameters(**partial, **obs["fluid"])
        # The 3 um default on a 2.8 um radius is a very broad population, whose
        # spectrum peaks far earlier: tau comes out ~3.7x short.
        assert without.tau_peak_s < obs["tau_s"] / 3, (
            "the forward default width no longer distorts tau; this test's premise changed"
        )

    def test_the_surface_conductance_is_included_because_omitting_it_misses_m(self):
        obs = OBSERVED["col32_1mMNaCl"]
        args = column_calibration("col32_1mMNaCl").estimate_sip_parameters_arguments
        partial = {k: v for k, v in args.items() if k != "surface_conductance_s"}
        without = estimate_sip_parameters(**partial, **obs["fluid"])
        assert abs(without.chargeability_mean - obs["chargeability"]) > 5 * obs["chargeability_scatter"]

    def test_the_fit_uncertainty_is_not_offered_as_the_distribution_width(self):
        cal = column_calibration("col32_1mMNaCl")
        width = cal.estimate_sip_parameters_arguments["std_pore_radius_m"]
        assert width != pytest.approx(cal.calibration.pore_radius_std_m)

    @pytest.mark.parametrize("column", sorted(OBSERVED))
    def test_the_coupling_arguments_give_the_same_baseline(self, column):
        obs = OBSERVED[column]
        cal = column_calibration(column)
        est = estimate_sip_parameters(**cal.estimate_sip_parameters_arguments, **obs["fluid"])
        coupled = couple_phreeqc_to_sip(
            **cal.couple_phreeqc_to_sip_arguments, **obs["fluid"],
            mineral="Calcite", moles_precipitated_mol_l=0.0,
        )
        assert coupled.initial_tau_s == pytest.approx(est.tau_peak_s, rel=1e-3)
        assert coupled.initial_chargeability == pytest.approx(est.chargeability_mean, rel=1e-3)

    @pytest.mark.parametrize("block,fn", [
        ("estimate_sip_parameters_arguments", estimate_sip_parameters),
        ("couple_phreeqc_to_sip_arguments", couple_phreeqc_to_sip),
    ])
    def test_every_argument_name_is_one_the_target_tool_accepts(self, block, fn):
        accepted = set(inspect.signature(fn).parameters)
        for column in _CALIBRATIONS:
            names = set(getattr(column_calibration(column), block))
            assert names <= accepted, names - accepted


class TestNoSilentDefault:
    def test_an_unknown_column_returns_no_arguments_and_lists_the_known_ones(self):
        r = column_calibration("col99_unknown")
        assert r.found is False and r.calibration is None
        assert r.estimate_sip_parameters_arguments == {}
        assert r.couple_phreeqc_to_sip_arguments == {}
        assert r.available_columns == sorted(_CALIBRATIONS)
        assert "not a calibration for this column" in r.interpretation

    def test_no_column_lists_what_exists(self):
        r = column_calibration()
        assert r.found is False and r.available_columns == sorted(_CALIBRATIONS)

    def test_the_held_parameter_is_stated(self):
        r = column_calibration("col32_1mMNaCl")
        assert r.calibration.held_parameter == "surface_diffusivity_m2_s"
        assert any("held" in note and "not recovered" in note for note in r.limitations)


class TestThroughMcp:
    def test_registered_and_blocks_pass_straight_into_the_forward_tool(self):
        cal = _call("modeling_column_calibration", {"column": "col32_1mMNaCl"})
        assert cal["found"] is True
        pred = _call("modeling_estimate_sip_parameters",
                     {**cal["estimate_sip_parameters_arguments"],
                      **OBSERVED["col32_1mMNaCl"]["fluid"]})
        assert pred["tau_peak_s"] == pytest.approx(OBSERVED["col32_1mMNaCl"]["tau_s"], rel=0.05)
