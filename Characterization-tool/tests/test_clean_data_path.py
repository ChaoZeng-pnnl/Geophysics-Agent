"""The characterization tools must produce the same science from clean data.

Datasets are ingested by the ETL pipeline into a temporary store, then read
back through the registry. The fits and QC results are compared against the
same computation run on arrays taken straight from the raw file, so a change in
where data comes from cannot quietly change what the tools conclude.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pytest

CHAR_ROOT = Path(__file__).resolve().parents[1]
ETL_ROOT = CHAR_ROOT.parent / "ETL-tool"
DATA_DIR = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/Legacy-code/DRT/data")
SIP_MVP_RAW = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/sip_mvp/data/raw")

sys.path.insert(0, str(CHAR_ROOT))
sys.path.insert(0, str(ETL_ROOT))

PSIP_FILES = sorted(DATA_DIR.glob("*.csv"))


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    """Ingest the real files once, and point the registry at the result."""
    from etl.pipeline import process
    from etl.schema import Sidecar
    from etl.storage import Storage

    root = tmp_path_factory.mktemp("processed")
    storage = Storage(str(root))
    runs = {}
    for path in PSIP_FILES:
        record = process(
            raw=path.read_bytes(),
            filename=path.name,
            sidecar=Sidecar(),
            processed=storage,
            raw_uri=str(path),
        )
        runs[path.stem] = record.run_id

    monitoring = process(
        raw=(SIP_MVP_RAW / "example_geochem.csv").read_bytes(),
        filename="example_geochem.csv",
        sidecar=Sidecar(measured_at=None),
        processed=storage,
        raw_uri=str(SIP_MVP_RAW / "example_geochem.csv"),
    )
    runs["monitoring_series"] = monitoring.series
    runs["monitoring_run"] = monitoring.run_id

    os.environ["SIP_PROCESSED_URI"] = str(root)
    return runs


@pytest.fixture()
def outputs(tmp_path, monkeypatch):
    monkeypatch.setenv("SIP_OUTPUT_DIR", str(tmp_path))
    return tmp_path


def reference_spectrum(path: Path):
    """Frequency and impedance read directly from the raw file, mean over loops."""
    from etl.parsers import oe_psip

    parsed = oe_psip.parse_psip_csv(path.read_text(encoding="utf-8-sig"))
    arrays = oe_psip.records_to_arrays(parsed["columns"], parsed["records"])
    loops = np.unique(arrays["loop"])
    stack = [arrays["impedance_ohm"][arrays["loop"] == lid] for lid in loops]
    freq = arrays["frequency_hz"][arrays["loop"] == loops[0]]
    z_mean = np.mean(np.vstack(stack), axis=0)
    order = np.argsort(freq)
    return freq[order], z_mean[order]


def test_registry_presents_the_series_as_one_dataset(store):
    """Three uploads are one dataset with three runs, not three datasets."""
    from tools.dataset_registry import list_datasets, list_runs

    sweeps = list_datasets(kind="sip_sweep")
    assert len(sweeps) == 1
    series = sweeps[0]
    assert series["series"] == "col32_1mMNaCl"
    assert series["n_runs"] == len(PSIP_FILES)
    assert series["first_measured_at"] < series["last_measured_at"]

    runs = list_runs(series="col32_1mMNaCl")
    assert len(runs) == len(PSIP_FILES)
    # Ordered along the timeline, which is what makes them a series.
    assert [r["measured_at"] for r in runs] == sorted(r["measured_at"] for r in runs)
    assert list_datasets(series="nothing_like_this") == []


def test_loaded_dataset_matches_the_raw_file(store):
    from tools.dataset_registry import load_clean_dataset

    ds, _ = load_clean_dataset(
        "col32_1mMNaCl", store["20240828_col32_1mMNaCl"], loop_mode="mean"
    )
    freq, z = reference_spectrum(DATA_DIR / "20240828_col32_1mMNaCl.csv")

    order = np.argsort(ds.frequency_hz)
    np.testing.assert_allclose(np.asarray(ds.frequency_hz)[order], freq)
    np.testing.assert_allclose(np.asarray(ds.impedance_ohm)[order], z)


def test_kk_check_reproduces_the_raw_file_result(store, outputs):
    from src.drt.sip_kk import run_kk_test
    from tools.sip_qc import run_kk_check

    result = run_kk_check(
        series="col32_1mMNaCl", run_id=store["20240828_col32_1mMNaCl"]
    )

    freq, z = reference_spectrum(DATA_DIR / "20240828_col32_1mMNaCl.csv")
    expected = run_kk_test(freq, z)

    assert result.n_total_points == len(freq)
    assert result.n_outliers == int(expected.outlier_index.size)
    assert result.f_min_hz == pytest.approx(expected.f_lim[0])
    assert result.f_max_hz == pytest.approx(expected.f_lim[1])


def test_pelton_fit_reproduces_the_raw_file_result(store, outputs):
    """The tool's fit must equal the same fit run on arrays from the raw file."""
    from tools.sip_fitting import _best_pelton_fit, fit_pelton_cole_cole_model

    result = fit_pelton_cole_cole_model(
        series="col32_1mMNaCl",
        run_id=store["20240828_col32_1mMNaCl"],
        n_elements=1,
        apply_kk_first=False,
    )

    freq, z = reference_spectrum(DATA_DIR / "20240828_col32_1mMNaCl.csv")
    _, expected_metrics, _ = _best_pelton_fit(freq, z, 1)  # metrics is a plain dict

    assert result.metrics.rss == pytest.approx(expected_metrics["rss"], rel=1e-6)
    assert np.isfinite(result.metrics.rss)


def test_feature_extraction_runs_from_clean_data(store, outputs):
    from tools.sip_features import extract_sip_features

    features = extract_sip_features(
        series="col32_1mMNaCl", run_id=store["20240828_col32_1mMNaCl"]
    )
    assert features.phase_peak_mrad is None or np.isfinite(features.phase_peak_mrad)
    assert Path(features.metadata_path).exists()


def test_export_writes_arrays_for_the_plotting_sandbox(store, outputs):
    import json

    from tools.sip_loader import export_sip_spectrum

    export = export_sip_spectrum(
        series="col32_1mMNaCl", run_id=store["20240828_col32_1mMNaCl"]
    )
    payload = json.loads(Path(export.metadata_path).read_text())

    freq, z = reference_spectrum(DATA_DIR / "20240828_col32_1mMNaCl.csv")
    assert export.n_frequencies == len(freq)
    np.testing.assert_allclose(payload["freq_hz"], freq)
    np.testing.assert_allclose(payload["impedance_ohm"]["real"], np.real(z))


def test_run_metadata_exposes_conditions_and_flags_inference(store):
    from tools.sip_loader import get_run_metadata

    run = get_run_metadata("col32_1mMNaCl", store["20240828_col32_1mMNaCl"])
    assert run["instrument_version"] == "1.0.1"
    assert run["conditions"]["Amplitude(Volts)"] == 2.0
    assert run["measured_at"].startswith("2024-08-28T10:49:07")
    # Column and condition came from the filename, and say so.
    assert "column_id" in run["inferred_fields"]


def test_omitting_the_run_uses_the_latest_and_says_which(store):
    """A series has many measurements; the caller must learn which one it got."""
    from tools.dataset_registry import load_clean_dataset
    from tools.sip_loader import get_run_metadata

    latest = get_run_metadata("col32_1mMNaCl")
    assert latest["run_id"] == store["20240911_col32_1mMNaCl"]

    _, run = load_clean_dataset("col32_1mMNaCl")
    assert run["run_id"] == latest["run_id"]


def test_unknown_run_lists_the_runs_that_exist(store):
    from tools.dataset_registry import get_run

    with pytest.raises(FileNotFoundError, match="has no run"):
        get_run("col32_1mMNaCl", "not_a_run")


def test_monitoring_series_tool_returns_values_with_units(store, outputs):
    from tools.sip_loader import get_monitoring_series

    result = get_monitoring_series(series=store["monitoring_series"], variables=["pH"])
    assert result["variables"]["pH"]["values"] == [7.2, 7.0]
    assert result["variables"]["pH"]["unit"] == ""
    assert Path(result["metadata_path"]).exists()


def test_analysis_tools_refuse_a_monitoring_dataset(store):
    from tools.sip_qc import run_kk_check

    with pytest.raises(ValueError, match="sip_sweep"):
        run_kk_check(series=store["monitoring_series"])


def test_unknown_series_lists_what_is_available(store):
    from tools.dataset_registry import get_run

    with pytest.raises(FileNotFoundError, match="Available"):
        get_run("does_not_exist")
