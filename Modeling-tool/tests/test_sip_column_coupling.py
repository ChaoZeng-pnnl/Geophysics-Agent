"""Tests for tools/sip_column_coupling.py: each asserts a physical or numerical property."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.openpnm_tools import estimate_sip_parameters  # noqa: E402
from tools.sip_column_coupling import (  # noqa: E402
    _chargeability, calibrate_sip_reference, fit_sorbed_surface_sensitivity, predict_sip_from_column_state,
)

REF = dict(reference_tau_s=0.12, reference_c=0.65, reference_chargeability=0.019,
           reference_fluid_conductivity_s_m=0.0808, reference_ionic_strength_mol_l=0.019,
           reference_sigma0_us_cm=347.0, porosity=0.6)


@pytest.fixture(scope="module")
def cal():
    return calibrate_sip_reference(**REF)


def test_vectorised_chargeability_matches_estimate_sip_parameters():
    for ss, sw in [(1e-9, 0.08), (5e-9, 0.2), (2e-8, 0.05)]:
        est = estimate_sip_parameters(mean_pore_radius_m=2e-5, std_pore_radius_m=0.3 * 2e-5,
                                      fluid_conductivity_sm=sw, ionic_strength_mol_l=0.02,
                                      surface_conductance_s=ss)
        got = _chargeability(np.array([ss]), np.array([sw]), 2e-5, 0.3)[0]
        assert got == pytest.approx(est.chargeability_mean, rel=1e-6)


def test_calibration_reproduces_reference_tau_and_chargeability(cal):
    est = estimate_sip_parameters(mean_pore_radius_m=cal.mean_pore_radius_m,
                                  std_pore_radius_m=0.3 * cal.mean_pore_radius_m,
                                  fluid_conductivity_sm=REF["reference_fluid_conductivity_s_m"],
                                  ionic_strength_mol_l=REF["reference_ionic_strength_mol_l"],
                                  surface_conductance_s=cal.surface_conductance_ref_s)
    assert est.tau_peak_s == pytest.approx(REF["reference_tau_s"], rel=1e-3)
    assert est.chargeability_mean == pytest.approx(REF["reference_chargeability"], rel=1e-3)
    assert cal.formation_factor == pytest.approx(808.0 / 347.0, rel=1e-9)


def test_reference_state_gives_zero_change_and_saltier_water_lowers_m(cal):
    p = predict_sip_from_column_state(cal, [0.0, 1.0], [0.0808, 0.18], [0.019, 0.019],
                                      {"Zn": [0.0, 0.0]}, {}, salinity_exponent=0.0)
    assert p.delta_sigma_imag_us_cm[0] == pytest.approx(0.0, abs=1e-12)
    assert p.chargeability[1] < p.chargeability[0]          # fluid conduction outgrows the surface
    assert p.delta_sigma_imag_us_cm[1] > 0                  # but sigma'' still rises with sigma_0


def test_negative_kappa_with_zn_on_sites_lowers_sigma_imag(cal):
    base = predict_sip_from_column_state(cal, [0.0, 1.0], [0.0808] * 2, [0.019] * 2,
                                         {"Zn": [0.0, 0.4]}, {"Zn": 0.0}, 0.25)
    neg = predict_sip_from_column_state(cal, [0.0, 1.0], [0.0808] * 2, [0.019] * 2,
                                        {"Zn": [0.0, 0.4]}, {"Zn": -1.0}, 0.25)
    assert base.delta_sigma_imag_us_cm[1] == pytest.approx(0.0, abs=1e-12)
    assert neg.delta_sigma_imag_us_cm[1] < -0.05


def test_fit_recovers_known_sensitivity(cal):
    t = np.linspace(0, 3e5, 80)
    fluid = 0.0808 + 0.1 * (t > 2e4) * (t < 2e5)
    ionic = 0.019 + 0.02 * (t > 2e4) * (t < 2e5)
    theta = np.clip((t - 2e4) / 2e5, 0, 0.5)
    truth = predict_sip_from_column_state(cal, list(t), list(fluid), list(ionic), {"Zn": list(theta)},
                                          {"Zn": -1.3}, 0.25)
    rng = np.random.default_rng(0)
    obs = np.array(truth.delta_sigma_imag_us_cm) + rng.normal(0, 0.005, t.size)
    fit = fit_sorbed_surface_sensitivity([cal], [list(t)], [list(fluid)], [list(ionic)], [{"Zn": list(theta)}],
                                         [list(obs)], [0.25], ["Zn"])
    assert fit.sensitivity["Zn"] == pytest.approx(-1.3, abs=0.05)
    assert fit.rmse_us_cm < fit.rmse_fluid_only_us_cm
    assert fit.rmse_us_cm == pytest.approx(0.005, rel=0.3)


def test_inputs_are_validated(cal):
    with pytest.raises(ValueError, match="entries for"):
        predict_sip_from_column_state(cal, [0.0, 1.0], [0.08], [0.02, 0.02], {}, {}, 0.0)
    with pytest.raises(ValueError, match="no site_fraction_change"):
        predict_sip_from_column_state(cal, [0.0], [0.08], [0.02], {}, {"Zn": 1.0}, 0.0)
    with pytest.raises(ValueError, match="above -1"):
        predict_sip_from_column_state(cal, [0.0], [0.08], [0.02], {"Zn": [0.5]}, {"Zn": -3.0}, 0.0)
    with pytest.raises(ValueError, match="No pore radius"):
        calibrate_sip_reference(**{**REF, "reference_tau_s": 1e9})


from tools.sip_column_coupling import electrode_segment_positions, predict_sip_over_electrode_segment  # noqa: E402


def test_segment_length_follows_from_geometric_factor():
    x = electrode_segment_positions(0.0915, 2.14, 0.0175, n_points=5)
    assert x[-1] - x[0] == pytest.approx(np.pi * 1.75 ** 2 / 2.14 / 100.0, rel=1e-9)
    assert np.mean(x) == pytest.approx(0.0915)
    with pytest.raises(ValueError):
        electrode_segment_positions(0.09, 0.0, 0.0175)


def test_uniform_segment_equals_point_prediction(cal):
    t = [0.0, 1.0, 2.0]
    fl, io, th = [0.0808, 0.15, 0.2], [0.019, 0.03, 0.04], [0.0, 0.1, 0.3]
    point = predict_sip_from_column_state(cal, t, fl, io, {"Zn": th}, {"Zn": -0.5}, 0.25)
    seg = predict_sip_over_electrode_segment(cal, t, [0.0, 0.01, 0.02], [fl] * 3, [io] * 3, {"Zn": [th] * 3},
                                             {"Zn": -0.5}, 0.25)
    assert np.allclose(seg.delta_sigma_imag_us_cm, point.delta_sigma_imag_us_cm, atol=1e-12)


def test_front_inside_segment_raises_sigma_imag_above_layer_mean(cal):
    # Half the segment fresh, half saline: series averaging weights sigma'' toward the fresh side with
    # weights summing above one, so the measured value exceeds the arithmetic mean of the two layers.
    fresh, salt = 0.0808, 0.20
    pf = predict_sip_from_column_state(cal, [0.0], [fresh], [0.019], {}, {}, 0.25).sigma_imag_us_cm[0]
    ps = predict_sip_from_column_state(cal, [0.0], [salt], [0.045], {}, {}, 0.25).sigma_imag_us_cm[0]
    x = list(np.linspace(0, 0.04, 41))
    fl = [[fresh] if xi < 0.02 else [salt] for xi in x]
    io = [[0.019] if xi < 0.02 else [0.045] for xi in x]
    seg = predict_sip_over_electrode_segment(cal, [0.0], x, fl, io, {}, {}, 0.25).sigma_imag_us_cm[0]
    assert seg > 0.5 * (pf + ps)


def test_segment_shape_is_checked(cal):
    with pytest.raises(ValueError, match="expected"):
        predict_sip_over_electrode_segment(cal, [0.0, 1.0], [0.0, 0.01], [[0.08, 0.08]], [[0.02, 0.02]] * 2, {}, {}, 0.0)


from tools.sip_column_coupling import fit_tau_salinity_exponent  # noqa: E402


def test_tau_exponent_recovered_from_synthetic_series():
    rng = np.random.default_rng(1)
    f = np.concatenate([np.full(10, 0.08), np.linspace(0.08, 0.2, 30), np.full(20, 0.2)])
    tau = 0.12 * (f / 0.08) ** -1.2 * np.exp(rng.normal(0, 0.03, f.size))
    fit = fit_tau_salinity_exponent(list(tau), list(f), 0.12, 0.08)
    assert fit.exponent_q == pytest.approx(1.2, abs=0.05)
    assert fit.rms_log_residual == pytest.approx(0.03, rel=0.3)
    with pytest.raises(ValueError, match="barely varies"):
        fit_tau_salinity_exponent([0.1, 0.11, 0.12], [0.08, 0.08, 0.0801], 0.12, 0.08)


def test_shorter_tau_at_high_salinity_moves_sigma_imag(cal):
    # q > 0 shortens tau in saltier water, which moves the relaxation peak above 1 Hz and lowers sigma''(1 Hz)
    # relative to fixed tau (the reference sits near the peak).
    fixed = predict_sip_from_column_state(cal, [0.0, 1.0], [0.0808, 0.2], [0.019, 0.045], {}, {}, 0.25)
    moved = predict_sip_from_column_state(cal, [0.0, 1.0], [0.0808, 0.2], [0.019, 0.045], {}, {}, 0.25,
                                          tau_salinity_exponent=1.2)
    assert moved.delta_sigma_imag_us_cm[0] == pytest.approx(0.0, abs=1e-12)
    assert moved.delta_sigma_imag_us_cm[1] != pytest.approx(fixed.delta_sigma_imag_us_cm[1], rel=1e-3)
    seg = predict_sip_over_electrode_segment(cal, [0.0, 1.0], [0.0, 0.01], [[0.0808, 0.2]] * 2, [[0.019, 0.045]] * 2,
                                             {}, {}, 0.25, tau_salinity_exponent=1.2)
    assert np.allclose(seg.delta_sigma_imag_us_cm, moved.delta_sigma_imag_us_cm, atol=1e-12)


from tools.sip_column_coupling import _relax  # noqa: E402


def test_relaxation_zero_is_identity_and_step_follows_exponential():
    t = np.arange(0.0, 40.0, 1.0)
    x = np.where(t >= 1.0, 2.0, 1.0)                     # ramp 0->1 s, then held
    assert np.array_equal(_relax(x, t, 0.0), x)
    y = _relax(x, t, 5.0)
    assert y[0] == 1.0 and y[1] < 1.2                     # lags the ramp
    # after the ramp the gap decays as exp(-dt/T)
    assert (2.0 - y[20]) / (2.0 - y[10]) == pytest.approx(np.exp(-10 / 5.0), rel=1e-9)
    assert np.all(np.diff(y) >= 0) and y[-1] < 2.0


def test_relaxation_does_not_depend_on_sampling():
    tf = np.linspace(0.0, 10.0, 1001)
    xf = np.sin(tf)
    yf = _relax(xf, tf, 2.0)
    tc = tf[::50]
    yc = _relax(np.sin(tc), tc, 2.0)
    assert yc == pytest.approx(yf[::50], abs=0.02)         # within the h^2/8 = 0.03 error of linear interpolation
    with pytest.raises(ValueError):
        _relax(xf, tf[::-1], 2.0)
    with pytest.raises(ValueError):
        _relax(xf, tf, -1.0)


def test_surface_relaxation_delays_the_sigma_imag_drop_on_a_flush(cal):
    t = list(np.arange(0.0, 12.0, 0.25) * 3600)
    fluid = [0.0808 if h < 1 else (0.30 if h < 6 else 0.0808) for h in np.arange(0.0, 12.0, 0.25)]
    ionic = [0.019 if f == 0.0808 else 0.06 for f in fluid]
    kw = dict(site_fraction_change={}, sorbed_sensitivity={}, salinity_exponent=0.5)
    fast = predict_sip_from_column_state(cal, t, fluid, ionic, **kw)
    slow = predict_sip_from_column_state(cal, t, fluid, ionic, surface_relaxation_time_s=2 * 3600, **kw)
    assert fast.surface_relaxation_time_s == 0.0 and slow.surface_relaxation_time_s == 7200.0
    i_after = int(6.5 / 0.25)                             # 30 min into the flush
    assert slow.surface_conductance_s[i_after] > fast.surface_conductance_s[i_after]
    assert slow.delta_sigma_imag_us_cm[i_after] > fast.delta_sigma_imag_us_cm[i_after]
    assert slow.delta_sigma_imag_us_cm[0] == pytest.approx(0.0, abs=1e-12)
    seg = predict_sip_over_electrode_segment(cal, t, [0.0, 0.01], [fluid, fluid], [ionic, ionic], {}, {}, 0.5,
                                             surface_relaxation_time_s=7200.0)
    assert seg.sigma_imag_us_cm == pytest.approx(slow.sigma_imag_us_cm, rel=1e-9)


from tools.sip_column_coupling import (  # noqa: E402
    _debye_spectrum, calibrate_sip_reference_spectrum, predict_sip_spectrum_from_column_state,
)

F_SPEC = list(np.logspace(-1, 3, 41))
SPEC_REF = dict(reference_sigma0_us_cm=347.0, reference_fluid_conductivity_s_m=0.0808, reference_ionic_strength_mol_l=0.019)


def _synthetic(ss=1.2e-7, r=1.5e-4, w=1.8):
    return _debye_spectrum([347.0], [0.0808], [ss], [1.0], r, w, 1.3e-9, np.asarray(F_SPEC))[0]


def test_narrow_distribution_reduces_to_a_single_debye_term():
    f = np.logspace(-1, 2, 7)
    r, ss, sw, s0, d = 2e-5, 5e-9, 0.08, 340.0, 1.3e-9
    got = _debye_spectrum([s0], [sw], [ss], [1.0], r, 1e-4, d, f)[0]
    m = ss / (sw * r / 3 + ss)
    x = 1j * 2 * np.pi * f * r ** 2 / (2 * d)
    assert got == pytest.approx(np.imag(s0 + s0 * m / (1 - m) * x / (1 + x)), rel=1e-3)


def test_spectral_calibration_recovers_a_synthetic_reference_and_logs_exclusions():
    y = _synthetic()
    cal = calibrate_sip_reference_spectrum(F_SPEC, list(y), max_frequency_hz=50.0, **SPEC_REF)
    assert cal.rmse_us_cm < 1e-3 * float(np.max(y))
    assert cal.ln_width == pytest.approx(1.8, rel=0.02)
    assert cal.median_pore_radius_m == pytest.approx(1.5e-4, rel=0.05)
    assert min(cal.frequencies_excluded_hz) > 50.0 and len(cal.frequencies_excluded_hz) == sum(f > 50 for f in F_SPEC)
    assert cal.formation_factor == pytest.approx(808.0 / 347.0, rel=1e-9)


def test_spectral_calibration_honours_fixed_shape_and_rejects_short_spectra():
    y = _synthetic()
    cal = calibrate_sip_reference_spectrum(F_SPEC, list(1.1 * y), fixed_median_radius_m=1.5e-4, fixed_ln_width=1.8, **SPEC_REF)
    assert cal.median_pore_radius_m == 1.5e-4 and cal.ln_width == 1.8 and cal.width_fixed
    with pytest.raises(ValueError):
        calibrate_sip_reference_spectrum([0.1, 1.0, 10.0], [1.0, 1.0, 1.0], **SPEC_REF)


@pytest.fixture(scope="module")
def spec_cal():
    return calibrate_sip_reference_spectrum(F_SPEC, list(_synthetic()), **SPEC_REF)


def test_spectrum_prediction_zero_at_reference_and_tau_shift_tilts_the_change(spec_cal):
    fr = [0.1, 1.0, 30.0]
    kw = dict(site_fraction_change={}, sorbed_sensitivity={}, salinity_exponent=0.5)
    p0 = predict_sip_spectrum_from_column_state(spec_cal, [0.0], fr, [0.0808], [0.019], **kw)
    assert np.allclose(p0.delta_sigma_imag_us_cm[0], 0.0, atol=1e-12)
    flat = predict_sip_spectrum_from_column_state(spec_cal, [0.0], fr, [0.2], [0.05], **kw)
    tilt = predict_sip_spectrum_from_column_state(spec_cal, [0.0], fr, [0.2], [0.05], tau_salinity_exponent=1.3, **kw)
    d_flat, d_tilt = np.array(flat.delta_sigma_imag_us_cm[0]), np.array(tilt.delta_sigma_imag_us_cm[0])
    assert (d_tilt[2] - d_tilt[0]) > (d_flat[2] - d_flat[0])          # shorter tau moves the gain to high f


def test_negative_kappa_lowers_sigma_imag_at_every_frequency(spec_cal):
    fr = [0.1, 1.0, 10.0, 50.0]
    base = predict_sip_spectrum_from_column_state(spec_cal, [0.0], fr, [0.0808], [0.019], {"Zn": [0.8]}, {"Zn": 0.0}, 0.5)
    neg = predict_sip_spectrum_from_column_state(spec_cal, [0.0], fr, [0.0808], [0.019], {"Zn": [0.8]}, {"Zn": -0.25}, 0.5)
    assert np.all(np.array(neg.sigma_imag_us_cm[0]) < np.array(base.sigma_imag_us_cm[0]))
    with pytest.raises(ValueError):
        predict_sip_spectrum_from_column_state(spec_cal, [0.0], [], [0.0808], [0.019], {}, {}, 0.5)


def test_zn_on_sites_shortens_tau_and_tau_lag_delays_the_shift(spec_cal):
    fr = [0.1, 1.0, 30.0]
    t = list(np.arange(0.0, 20.0, 0.5) * 3600)
    fluid = [0.0808 if h < 1 else 0.2 for h in np.arange(0.0, 20.0, 0.5)]
    ionic = [0.019 if v == 0.0808 else 0.05 for v in fluid]
    kw = dict(site_fraction_change={"Zn": [0.0] * len(t)}, sorbed_sensitivity={}, salinity_exponent=0.5, tau_salinity_exponent=1.4)
    instant = predict_sip_spectrum_from_column_state(spec_cal, t, fr, fluid, ionic, **kw)
    lagged = predict_sip_spectrum_from_column_state(spec_cal, t, fr, fluid, ionic, tau_relaxation_time_s=3 * 3600, **kw)
    i = 4                                                    # 1 h after the fluid step
    hi_inst, hi_lag = instant.delta_sigma_imag_us_cm[i][2], lagged.delta_sigma_imag_us_cm[i][2]
    assert hi_lag < hi_inst                                  # tau has not yet shortened, less gain at high f
    assert lagged.delta_sigma_imag_us_cm[-1] == pytest.approx(instant.delta_sigma_imag_us_cm[-1], abs=0.01)  # ~6 lags later
    shorter = predict_sip_spectrum_from_column_state(spec_cal, [0.0], fr, [0.0808], [0.019],
                                                     {"Zn": [0.8]}, {}, 0.5, tau_site_sensitivity={"Zn": -1.0})
    plain = predict_sip_spectrum_from_column_state(spec_cal, [0.0], fr, [0.0808], [0.019], {"Zn": [0.8]}, {}, 0.5)
    d_s, d_p = np.array(shorter.delta_sigma_imag_us_cm[0]), np.array(plain.delta_sigma_imag_us_cm[0])
    assert (d_s[2] - d_s[0]) > (d_p[2] - d_p[0]) and shorter.tau_site_sensitivity == {"Zn": -1.0}


def test_measured_sigma0_replaces_the_fluid_input(spec_cal):
    fr = [0.1, 1.0, 10.0]
    a = predict_sip_spectrum_from_column_state(spec_cal, [0.0], fr, [0.2], [0.05], {}, {}, 0.5)
    b = predict_sip_spectrum_from_column_state(spec_cal, [0.0], fr, [0.0808], [0.05], {}, {}, 0.5,
                                               measured_sigma0_us_cm=[a.sigma0_us_cm[0]])
    assert b.sigma_imag_us_cm[0] == pytest.approx(a.sigma_imag_us_cm[0], rel=1e-9) and b.sigma0_source == "measured"
    with pytest.raises(ValueError):
        predict_sip_spectrum_from_column_state(spec_cal, [0.0], fr, [0.2], [0.05], {}, {}, 0.5, measured_sigma0_us_cm=[-1.0])


def test_tau_exponent_below_reference_acts_only_on_fresher_fluid(spec_cal):
    fr = [0.1, 1.0, 10.0]
    kw = dict(site_fraction_change={}, sorbed_sensitivity={}, salinity_exponent=0.5, tau_salinity_exponent=1.5)
    for fluid, same in ((0.2, True), (0.06, False)):
        one = predict_sip_spectrum_from_column_state(spec_cal, [0.0], fr, [fluid], [0.03], **kw)
        two = predict_sip_spectrum_from_column_state(spec_cal, [0.0], fr, [fluid], [0.03], tau_salinity_exponent_below=3.0, **kw)
        assert (one.sigma_imag_us_cm[0] == pytest.approx(two.sigma_imag_us_cm[0], rel=1e-12)) is same
    assert two.tau_salinity_exponent_below == 3.0


def test_two_populations_recover_a_flat_spectrum_one_cannot():
    f = np.logspace(-1, np.log10(40.0), 30)
    second = (0.4, 3e-3, 0.8)
    y = _debye_spectrum([347.0], [0.0808], [1e-8], [1.0], 2e-5, 0.6, 1.3e-9, f, second=second)[0]
    one = calibrate_sip_reference_spectrum(list(f), list(y), **SPEC_REF)
    two = calibrate_sip_reference_spectrum(list(f), list(y), n_populations=2, **SPEC_REF)
    assert two.n_populations == 2 and two.rmse_us_cm < 0.2 * one.rmse_us_cm
    assert two.second_median_pore_radius_m > two.median_pore_radius_m
    back = predict_sip_spectrum_from_column_state(two, [0.0], list(f), [SPEC_REF["reference_fluid_conductivity_s_m"]],
                                                  [SPEC_REF["reference_ionic_strength_mol_l"]], {}, {}, 0.5)
    assert np.allclose(back.delta_sigma_imag_us_cm[0], 0.0, atol=1e-12)
    assert np.sqrt(np.mean((np.array(back.sigma_imag_us_cm[0]) - y) ** 2)) == pytest.approx(two.rmse_us_cm, rel=1e-6)
    with pytest.raises(ValueError):
        calibrate_sip_reference_spectrum(list(f), list(y), n_populations=2, fixed_ln_width=1.0, **SPEC_REF)
    with pytest.raises(ValueError):
        calibrate_sip_reference_spectrum(list(f), list(y), n_populations=3, **SPEC_REF)


def test_tau_shift_on_one_population_only():
    f = np.logspace(-1, np.log10(40.0), 30)
    y = _debye_spectrum([347.0], [0.0808], [1e-8], [1.0], 2e-5, 0.6, 1.3e-9, f, second=(0.4, 3e-3, 0.8))[0]
    cal = calibrate_sip_reference_spectrum(list(f), list(y), n_populations=2, **SPEC_REF)
    args = (cal, [0.0, 1.0], list(f), [0.0808, 0.2], [0.019, 0.05], {}, {}, 0.0)
    full = predict_sip_spectrum_from_column_state(*args, tau_salinity_exponent=1.0)
    one = predict_sip_spectrum_from_column_state(*args, tau_salinity_exponent=1.0, tau_shift_population=1)
    none = predict_sip_spectrum_from_column_state(*args, tau_salinity_exponent=0.0)
    d_full, d_one = np.abs(full.delta_sigma_imag_us_cm[1]), np.abs(one.delta_sigma_imag_us_cm[1])
    assert 0 < d_one.max() < d_full.max() and np.allclose(none.delta_sigma_imag_us_cm[1], 0, atol=1e-12)
    with pytest.raises(ValueError):
        predict_sip_spectrum_from_column_state(*args, tau_shift_population=3)


from tools.sip_column_coupling import _log_radius_grid  # noqa: E402


@pytest.mark.parametrize("c", [0.2, 0.5, 0.8])
def test_cole_cole_grid_reproduces_the_analytic_cole_cole_response(c):
    r0, d = 2e-4, 1.3e-9
    r, w = _log_radius_grid(r0, c, "cole_cole")
    tau, tau0 = r ** 2 / (2 * d), r0 ** 2 / (2 * d)
    om = 2 * np.pi * np.logspace(-3, 3, 25) / tau0
    grid = np.sum(w[None, :] / (1 + 1j * om[:, None] * tau[None, :]), axis=1)
    exact = 1 / (1 + (1j * om * tau0) ** c)
    assert np.max(np.abs(grid - exact)) < 3e-3


def test_cole_cole_distribution_recovers_its_exponent_and_round_trips():
    f = np.logspace(-1, np.log10(40.0), 30)
    y = _debye_spectrum([347.0], [0.0808], [1e-8], [1.0], 2e-4, 0.45, 1.3e-9, f, shape="cole_cole")[0]
    logn = calibrate_sip_reference_spectrum(list(f), list(y), **SPEC_REF)
    cc = calibrate_sip_reference_spectrum(list(f), list(y), distribution="cole_cole", **SPEC_REF)
    assert cc.distribution == "cole_cole" and logn.distribution == "lognormal"
    assert cc.ln_width == pytest.approx(0.45, rel=0.02) and cc.median_pore_radius_m == pytest.approx(2e-4, rel=0.05)
    assert cc.rmse_us_cm < 0.1 * logn.rmse_us_cm
    back = predict_sip_spectrum_from_column_state(cc, [0.0], list(f), [SPEC_REF["reference_fluid_conductivity_s_m"]],
                                                  [SPEC_REF["reference_ionic_strength_mol_l"]], {}, {}, 0.5)
    assert np.allclose(back.delta_sigma_imag_us_cm[0], 0.0, atol=1e-12)
    assert np.sqrt(np.mean((np.array(back.sigma_imag_us_cm[0]) - y) ** 2)) == pytest.approx(cc.rmse_us_cm, rel=1e-6)
    with pytest.raises(ValueError):
        calibrate_sip_reference_spectrum(list(f), list(y), distribution="cole_cole", n_populations=2, **SPEC_REF)
    with pytest.raises(ValueError):
        calibrate_sip_reference_spectrum(list(f), list(y), distribution="gamma", **SPEC_REF)
    with pytest.raises(ValueError):
        _log_radius_grid(2e-4, 1.2, "cole_cole")


def test_std_weighting_follows_the_precise_points():
    f = np.logspace(-1, np.log10(40.0), 30)
    y = _debye_spectrum([347.0], [0.0808], [1e-8], [1.0], 2e-5, 0.6, 1.3e-9, f, second=(0.4, 3e-3, 0.8))[0]
    sd = np.full(f.shape, 1e-3); sd[:10] = 1.0                 # low frequencies imprecise
    plain = calibrate_sip_reference_spectrum(list(f), list(y), **SPEC_REF)
    wtd = calibrate_sip_reference_spectrum(list(f), list(y), sigma_imag_std_us_cm=list(sd), **SPEC_REF)
    mod = lambda c: _debye_spectrum([347.0], [0.0808], [c.surface_conductance_ref_s], [1.0], c.median_pore_radius_m,  # noqa: E731
                                    c.ln_width, 1.3e-9, f)[0]
    hi_err = lambda c: np.sqrt(np.mean((mod(c) - y)[10:] ** 2))  # noqa: E731
    assert hi_err(wtd) < 0.5 * hi_err(plain)
    with pytest.raises(ValueError):
        calibrate_sip_reference_spectrum(list(f), list(y), sigma_imag_std_us_cm=list(sd[:-1]), **SPEC_REF)
    with pytest.raises(ValueError):
        calibrate_sip_reference_spectrum(list(f), list(y), sigma_imag_std_us_cm=[0.0] * len(f), **SPEC_REF)
