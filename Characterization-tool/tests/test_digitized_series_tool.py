"""characterization__get_digitized_series: the effluent record must be reachable.

A live agent asked to interpret the apatite column stopped short of the time
axis, the measured fluid state and the forward fit, because the effluent curve
was stored as a digitized_series and no registered tool could read one. The
offline replay had hidden this by calling the registry loader directly. These
tests ingest the real digitized CSVs through the ETL pipeline and read them back
only through registered tools.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

CHAR_ROOT = Path(__file__).resolve().parents[1]
ETL_ROOT = CHAR_ROOT.parent / "ETL-tool"
DIGITIZED = CHAR_ROOT.parent / "report" / "digitized"

sys.path.insert(0, str(CHAR_ROOT))
sys.path.insert(0, str(ETL_ROOT))


@pytest.fixture()
def store(tmp_path, monkeypatch):
    from etl.pipeline import process
    from etl.schema import Sidecar
    from etl.storage import Storage

    storage = Storage(str(tmp_path))
    for name, series in (("effluent_digitized.csv", "apatite_effluent"),
                         ("sip_digitized.csv", "apatite_column")):
        path = DIGITIZED / name
        process(raw=path.read_bytes(), filename=name, sidecar=Sidecar(series=series),
                processed=storage, raw_uri=str(path))
    monkeypatch.setenv("SIP_PROCESSED_URI", str(tmp_path))
    return tmp_path


def _call(tool: str, args: dict):
    from mcp_server import mcp_app
    return json.loads(asyncio.run(mcp_app.call_tool(tool, args)).content[0].text)


def test_the_effluent_conductivity_is_returned_ready_for_the_inverse_loop(store):
    from tools.sip_loader import get_digitized_series

    out = get_digitized_series("apatite_effluent", curves=["solution_conductivity_uScm"])
    curve = out["curves"]["solution_conductivity_uScm"]
    assert curve["x_name"] == "pore_volumes"
    assert curve["n_points"] == 28 == len(curve["x_values"]) == len(curve["values"])
    assert curve["x_values"] == sorted(curve["x_values"]), "reconcile_time_axis needs x ascending"
    # The record starts at 2.37 PV; the timeline's refusal to extrapolate the
    # `pre` stage depends on that start being reported faithfully.
    assert curve["x_values"][0] == pytest.approx(2.37, abs=0.02)
    # Conductivity falls by an order of magnitude across the flush.
    assert max(curve["values"]) / min(curve["values"]) > 10


def test_every_curve_is_returned_when_none_is_named(store):
    from tools.sip_loader import get_digitized_series

    out = get_digitized_series("apatite_effluent")
    assert set(out["curves"]) == set(out["available_curves"]) == {
        "phosphate_recovery", "solution_conductivity_uScm"}


def test_digitization_provenance_is_kept_per_point(store):
    from tools.sip_loader import get_digitized_series

    for curve in get_digitized_series("apatite_effluent")["curves"].values():
        assert len(curve["digitization_methods"]) == curve["n_points"]
        assert curve["n_manual"] == sum(m.startswith("manual") for m in curve["digitization_methods"])


def test_an_unknown_curve_is_refused_with_the_available_names(store):
    from tools.sip_loader import get_digitized_series

    with pytest.raises(ValueError, match="solution_conductivity_uScm"):
        get_digitized_series("apatite_effluent", curves=["conductivity"])


def test_a_spectrum_series_is_refused(store):
    from tools.sip_loader import get_digitized_series

    with pytest.raises(ValueError, match="digitized"):
        get_digitized_series("apatite_column")


def test_the_monitoring_reader_redirects_to_this_tool(store):
    """The dead end the live agent hit: a bare rejection with nowhere to go."""
    from tools.sip_loader import get_monitoring_series

    with pytest.raises(ValueError, match="characterization__get_digitized_series"):
        get_monitoring_series("apatite_effluent")


def test_registered_and_reachable_through_mcp(store):
    out = _call("characterization__get_digitized_series",
                {"series": "apatite_effluent", "curves": ["solution_conductivity_uScm"]})
    assert out["curves"]["solution_conductivity_uScm"]["n_points"] == 28


def test_points_come_back_in_x_order_whatever_order_they_were_stored_in(store, monkeypatch):
    """Storage order is not a contract; reconcile_time_axis interpolates along x."""
    import tools.sip_loader as loader
    from tools.dataset_registry import load_digitized_series

    real = load_digitized_series

    def shuffled(series, run_id=None):
        table, run = real(series, run_id)
        return table.sample(frac=1.0, random_state=0).reset_index(drop=True), run

    monkeypatch.setattr(loader, "load_digitized_series", shuffled)
    curve = loader.get_digitized_series("apatite_effluent")["curves"]["solution_conductivity_uScm"]
    assert curve["x_values"] == sorted(curve["x_values"])
