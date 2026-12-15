"""The fluid chemistry a SIP prediction rests on must be supplied, not assumed.

couple_phreeqc_to_sip used to declare

    fluid_conductivity_sm: float = 0.1,
    ionic_strength_mol_l: float = 0.01,

so a caller that never mentioned the water still got a confident prediction,
computed from someone else's. The numbers matter more than a default usually
does, for two reasons.

First, they are wrong for the columns in this repository. Its raw data is three
series -- col32 in 1 mM NaCl, col2 and col11 in 10 mM NaCl -- and PHREEQC puts
1 mM NaCl at 123 uS/cm (0.0123 S/m) with I = 0.001 mol/L. Against the old
defaults that is a factor of 8 on conductivity and 10 on ionic strength. The
10 mM series happened to land near 0.1 S/m, so the default was right for two
series out of three by coincidence, which is the worst possible arrangement:
nothing in a 1 mM result said it had been computed for a different electrolyte.

Second, fluid conductivity is the denominator of the Dukhin number,
Du = Sigma_s / (sigma_w * r), which is what decides whether a response is
surface-conduction dominated. An 8x error there is not a rounding difference in
an output; it changes the mechanistic verdict.

So these tests require the values, and require the result to record which water
it describes -- measured, PHREEQC-derived or nominal. The source is recorded
rather than inferred because the three do not carry the same interpretive
weight, and a bare number cannot tell them apart.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.phreeqc_tools import (  # noqa: E402
    _specific_conductance_uS_cm,
    run_phreeqc_speciation,
)
from tools.openpnm_tools import (  # noqa: E402
    estimate_sip_parameters,
    require_fluid_chemistry,
    simulate_mineral_precipitation_effect,
)
from tools.sip_mechanistic import _M_MIN_IP, couple_phreeqc_to_sip  # noqa: E402

# Everything except the fluid chemistry, which is what each test varies.
GEOMETRY = dict(
    mineral="Mackinawite",
    moles_precipitated_mol_l=8.95e-05,
    baseline_pore_radius_m=1e-5,
    baseline_pore_radius_std_m=3e-6,
    baseline_porosity=0.35,
)

# What PHREEQC gives for the electrolytes actually used, in S/m and mol/L.
FLUID_1mM = dict(fluid_conductivity_sm=0.0123, ionic_strength_mol_l=0.001)
FLUID_10mM = dict(fluid_conductivity_sm=0.1176, ionic_strength_mol_l=0.010)
# The defaults this change removed.
OLD_DEFAULTS = dict(fluid_conductivity_sm=0.1, ionic_strength_mol_l=0.01)


class TestTheValuesAreRequired:
    def test_omitting_conductivity_raises(self):
        with pytest.raises(ValueError, match="fluid_conductivity_sm is required"):
            couple_phreeqc_to_sip(**GEOMETRY, ionic_strength_mol_l=0.001)

    def test_omitting_ionic_strength_raises(self):
        with pytest.raises(ValueError, match="ionic_strength_mol_l is required"):
            couple_phreeqc_to_sip(**GEOMETRY, fluid_conductivity_sm=0.0123)

    def test_omitting_both_raises(self):
        with pytest.raises(ValueError, match="is required"):
            couple_phreeqc_to_sip(**GEOMETRY)

    def test_the_error_says_where_to_get_the_value(self):
        """An error that does not route the caller anywhere just blocks them."""
        with pytest.raises(ValueError) as exc:
            couple_phreeqc_to_sip(**GEOMETRY)
        msg = str(exc.value)
        assert "simulate_equilibrium_precipitation" in msg
        assert "final_aqueous_state" in msg

    @pytest.mark.parametrize("bad", [0.0, -1.0])
    def test_a_non_positive_conductivity_is_refused(self, bad):
        with pytest.raises(ValueError, match="must be positive"):
            couple_phreeqc_to_sip(
                **GEOMETRY, fluid_conductivity_sm=bad, ionic_strength_mol_l=0.001
            )

    @pytest.mark.parametrize("bad", [0.0, -0.5])
    def test_a_non_positive_ionic_strength_is_refused(self, bad):
        with pytest.raises(ValueError, match="must be positive"):
            couple_phreeqc_to_sip(
                **GEOMETRY, fluid_conductivity_sm=0.0123, ionic_strength_mol_l=bad
            )


class TestTheResultRecordsWhatItUsed:
    def test_the_values_used_are_reported_back(self):
        result = couple_phreeqc_to_sip(**GEOMETRY, **FLUID_1mM)
        assert result.fluid_conductivity_sm_used == pytest.approx(0.0123)
        assert result.ionic_strength_mol_l_used == pytest.approx(0.001)

    def test_a_declared_source_is_carried_through(self):
        result = couple_phreeqc_to_sip(
            **GEOMETRY, **FLUID_1mM, fluid_chemistry_source="measured"
        )
        assert result.fluid_chemistry_source == "measured"
        assert any("are measured values" in lim for lim in result.limitations)

    def test_phreeqc_derived_is_flagged_as_a_model_of_the_influent(self):
        """The distinction the whole fix turns on, stated in the output."""
        result = couple_phreeqc_to_sip(
            **GEOMETRY, **FLUID_1mM, fluid_chemistry_source="phreeqc_derived"
        )
        assert result.fluid_chemistry_source == "phreeqc_derived"
        limitation = next(
            lim for lim in result.limitations if "PHREEQC" in lim and "influent" in lim
        )
        assert "not a measurement of the water in the column" in limitation

    def test_nominal_is_flagged_as_a_recipe(self):
        result = couple_phreeqc_to_sip(
            **GEOMETRY, **FLUID_10mM, fluid_chemistry_source="nominal"
        )
        assert result.fluid_chemistry_source == "nominal"
        assert any("batch recipe" in lim for lim in result.limitations)

    def test_an_undeclared_source_says_so_rather_than_guessing(self):
        result = couple_phreeqc_to_sip(**GEOMETRY, **FLUID_1mM)
        assert result.fluid_chemistry_source == "unspecified"
        assert any("without a declared source" in lim for lim in result.limitations)

    def test_an_unknown_source_is_refused(self):
        with pytest.raises(ValueError, match="fluid_chemistry_source must be one of"):
            couple_phreeqc_to_sip(
                **GEOMETRY, **FLUID_1mM, fluid_chemistry_source="probably fine"
            )


class TestTheElectrolyteChangesTheAnswer:
    """If the default were harmless this fix would not matter. It is not."""

    def test_tau_does_not_depend_on_the_fluid_at_all(self):
        """Worth pinning, because it says where the error does and does not go.

        Cole-Cole tau here is set by pore geometry and ion diffusivity, not by
        bulk conductivity. The spectrum's peak moves by under 1% across these
        electrolytes -- the fluid changes how strongly large and small pores
        polarize relative to each other, which shifts the peak slightly -- so a
        wrong sigma_w leaves tau essentially untouched. That is exactly why the
        old default was easy to miss: the headline relaxation time looked right
        no matter what water you claimed.
        """
        taus = [
            couple_phreeqc_to_sip(**GEOMETRY, **fluid).initial_tau_s
            for fluid in (FLUID_1mM, FLUID_10mM, OLD_DEFAULTS)
        ]
        assert max(taus) / min(taus) < 1.02, f"tau moved with the fluid: {taus}"

    def test_chargeability_does_depend_on_the_fluid(self):
        """Where the error goes instead, and it crosses a decision threshold.

        Baseline m is 0.0402 for 1 mM NaCl and 0.0160 at the old default, a
        factor of 2.5, and _M_MIN_IP (0.02) -- this module's own boundary for a
        meaningful IP signal -- sits between them.

        Precisely what that does and does not mean: the code applies _M_MIN_IP
        to the *observed* chargeability inside interpret_sip_mechanism, not to
        the modelled one, so a wrong sigma_w does not by itself flip a coded
        verdict. What it does is put the modelled baseline on the far side of
        the module's own meaningfulness threshold from where it belongs, so any
        modelled-against-observed comparison is read the wrong way round.
        """
        true_1mM = couple_phreeqc_to_sip(**GEOMETRY, **FLUID_1mM)
        defaulted = couple_phreeqc_to_sip(**GEOMETRY, **OLD_DEFAULTS)

        assert true_1mM.initial_chargeability == pytest.approx(0.0402, abs=5e-4)
        assert defaulted.initial_chargeability == pytest.approx(0.0160, abs=5e-4)
        assert defaulted.initial_chargeability < _M_MIN_IP < true_1mM.initial_chargeability, (
            "the whole point of requiring the fluid chemistry: at 1 mM the true "
            "chargeability is above this module's threshold for a meaningful IP "
            "signal and the defaulted one is below it"
        )

    def test_chargeability_falls_as_the_fluid_gets_saltier(self):
        """Direction check, so the coupling is not merely sensitive but right.

        Normalised chargeability tracks surface polarisation; raw m is diluted
        by bulk conduction, so a saltier pore fluid lowers m at fixed geometry.
        """
        m_by_salinity = [
            couple_phreeqc_to_sip(**GEOMETRY, **fluid).initial_chargeability
            for fluid in (FLUID_1mM, OLD_DEFAULTS, FLUID_10mM)
        ]
        assert m_by_salinity == sorted(m_by_salinity, reverse=True), (
            f"m should decrease with increasing fluid conductivity, got {m_by_salinity}"
        )

    def test_the_two_electrolytes_in_this_repository_are_distinguishable(self):
        one = couple_phreeqc_to_sip(**GEOMETRY, **FLUID_1mM)
        ten = couple_phreeqc_to_sip(**GEOMETRY, **FLUID_10mM)
        assert one.fluid_conductivity_sm_used != ten.fluid_conductivity_sm_used
        assert one.initial_chargeability != pytest.approx(ten.initial_chargeability), (
            "col32 (1 mM) and col2/col11 (10 mM) must not model to the same "
            "chargeability; one default for both is what this fix removes"
        )

    def test_the_ordinary_path_still_produces_a_prediction(self):
        """Requiring the inputs must not have broken the working case."""
        result = couple_phreeqc_to_sip(
            **GEOMETRY, **FLUID_1mM, fluid_chemistry_source="phreeqc_derived"
        )
        assert result.predicted_tau_s > 0
        assert result.hypothesis_statement
        assert result.volume_fraction_capped is False


class TestPhreeqcSuppliesTheConductivity:
    """The point of requiring it: the number is already computed upstream."""

    def test_speciation_reports_a_specific_conductance(self):
        result = run_phreeqc_speciation(ph=7.0, temp_c=25.0, na_mg_l=23.0, cl_mg_l=35.5)
        state = result.aqueous_state
        assert state.specific_conductance_uS_cm is not None
        assert state.specific_conductance_uS_cm > 0

    def test_the_converted_value_is_in_S_per_m(self):
        """uS/cm -> S/m is x1e-4, and getting it backwards is a 1e8 error."""
        result = run_phreeqc_speciation(ph=7.0, temp_c=25.0, na_mg_l=23.0, cl_mg_l=35.5)
        state = result.aqueous_state
        assert state.fluid_conductivity_S_m == pytest.approx(
            state.specific_conductance_uS_cm * 1e-4, rel=1e-6
        )

    def test_a_1mM_sodium_chloride_solution_lands_near_123_uS_cm(self):
        """Pins the unit against a textbook value rather than against itself.

        1 mM NaCl is 23.0 mg/L Na and 35.5 mg/L Cl, and its specific conductance
        at 25 C is about 123 uS/cm. A result near 0.123 or 1230 would mean the
        unit moved.
        """
        result = run_phreeqc_speciation(ph=7.0, temp_c=25.0, na_mg_l=23.0, cl_mg_l=35.5)
        state = result.aqueous_state
        assert state.specific_conductance_uS_cm == pytest.approx(123.0, rel=0.15)
        assert state.fluid_conductivity_S_m == pytest.approx(0.0123, rel=0.15)

    def test_the_value_is_the_one_the_coupling_tool_needs(self):
        """End to end: PHREEQC's number feeds the coupling without conversion."""
        result = run_phreeqc_speciation(ph=7.0, temp_c=25.0, na_mg_l=23.0, cl_mg_l=35.5)
        state = result.aqueous_state

        coupled = couple_phreeqc_to_sip(
            **GEOMETRY,
            fluid_conductivity_sm=state.fluid_conductivity_S_m,
            ionic_strength_mol_l=state.ionic_strength_mol_L,
            fluid_chemistry_source="phreeqc_derived",
        )
        assert coupled.fluid_conductivity_sm_used == pytest.approx(
            state.fluid_conductivity_S_m
        )
        assert coupled.predicted_tau_s > 0


class TestEveryEntryPointRequiresIt:
    """Three tools took a pore fluid, all three defaulted it, all three are
    registered as MCP tools the agent can call directly. Fixing only the
    coupling tool would have left two doors to the same wrong number."""

    def test_estimate_sip_parameters_requires_the_fluid(self):
        with pytest.raises(ValueError, match="fluid_conductivity_sm is required"):
            estimate_sip_parameters(mean_pore_radius_m=1e-5, ionic_strength_mol_l=0.001)

    def test_estimate_sip_parameters_requires_the_ionic_strength(self):
        with pytest.raises(ValueError, match="ionic_strength_mol_l is required"):
            estimate_sip_parameters(mean_pore_radius_m=1e-5, fluid_conductivity_sm=0.0123)

    def test_precipitation_effect_requires_the_fluid(self):
        with pytest.raises(ValueError, match="fluid_conductivity_sm is required"):
            simulate_mineral_precipitation_effect(
                mineral="Mackinawite",
                volume_fraction_precipitated=0.01,
                ionic_strength_mol_l=0.001,
            )

    def test_precipitation_effect_requires_the_ionic_strength(self):
        with pytest.raises(ValueError, match="ionic_strength_mol_l is required"):
            simulate_mineral_precipitation_effect(
                mineral="Mackinawite",
                volume_fraction_precipitated=0.01,
                fluid_conductivity_sm=0.0123,
            )

    def test_both_still_work_when_told(self):
        estimate = estimate_sip_parameters(mean_pore_radius_m=1e-5, **FLUID_1mM)
        assert estimate.tau_mean_s > 0

        effect = simulate_mineral_precipitation_effect(
            mineral="Mackinawite", volume_fraction_precipitated=0.01, **FLUID_1mM
        )
        assert effect.final_porosity < effect.initial_porosity

    def test_the_helper_is_the_single_source_of_the_rule(self):
        """All three share one message, so the guidance cannot drift apart."""
        with pytest.raises(ValueError) as direct:
            require_fluid_chemistry(None, 0.001)
        with pytest.raises(ValueError) as via_tool:
            estimate_sip_parameters(mean_pore_radius_m=1e-5, ionic_strength_mol_l=0.001)
        assert str(direct.value) == str(via_tool.value)


class TestAnUnusableConductanceIsReportedAbsent:
    """A non-positive conductivity is not a measurement; None says so."""

    @pytest.mark.parametrize("value", [0.0, -5.0, float("nan"), float("inf")])
    def test_a_nonsense_value_becomes_none(self, value):
        class Sol:
            sc = value

        assert _specific_conductance_uS_cm(Sol()) is None

    def test_a_non_numeric_value_becomes_none(self):
        class Sol:
            sc = "not a number"

        assert _specific_conductance_uS_cm(Sol()) is None

    def test_a_missing_attribute_becomes_none(self):
        class Sol:
            pass

        assert _specific_conductance_uS_cm(Sol()) is None

    def test_a_good_value_passes_through(self):
        class Sol:
            sc = 123.2

        assert _specific_conductance_uS_cm(Sol()) == pytest.approx(123.2)
