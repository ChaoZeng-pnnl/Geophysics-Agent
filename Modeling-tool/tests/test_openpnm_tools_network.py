import numpy as np
import pytest

from tools.openpnm_tools import build_pore_network


def test_2d_network_with_conduction_solve():
    r = build_pore_network(n_side=12, n_layers=1, mean_pore_diam_um=20, std_pore_diam_um=5, spacing_um=50,
                           solve_conduction=True, return_geometry=True)
    assert r.n_pores == 144 and r.n_layers == 1
    assert r.formation_factor > 1.0
    v = np.asarray(r.geometry["pore_potential"])
    x = np.asarray(r.geometry["pore_coords_m"])[:, 0]
    assert v[x == x.min()].min() == pytest.approx(1.0) and v[x == x.max()].max() == pytest.approx(0.0)
    assert np.all((v >= -1e-9) & (v <= 1 + 1e-9))


def test_wider_throats_lower_formation_factor():
    f = [build_pore_network(n_side=10, n_layers=1, throat_diam_fraction=t, solve_conduction=True).formation_factor
         for t in (0.3, 0.7)]
    assert f[1] < f[0]


def test_overlapping_pores_raise():
    with pytest.raises(ValueError):
        build_pore_network(n_side=6, n_layers=1, mean_pore_diam_um=60, std_pore_diam_um=5, spacing_um=50,
                           solve_conduction=True)
