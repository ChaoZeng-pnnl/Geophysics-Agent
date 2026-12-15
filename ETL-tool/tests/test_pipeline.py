"""Ingest tests, anchored on the three real PSIP files in Legacy-code/DRT/data.

The parity test is the important one: clean data that does not reproduce what
the previous loader returned is a regression, however tidy it looks.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from etl.naming import parse_filename
from etl.parsers import oe_psip
from etl.pipeline import process
from etl.schema import IngestError, Sidecar
from etl.storage import Storage

DATA_DIR = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/Legacy-code/DRT/data")
SIP_MVP_RAW = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/sip_mvp/data/raw")


PSIP_FILES = sorted(DATA_DIR.glob("*.csv"))


@pytest.fixture(scope="session")
def legacy_load():
    """The loader this pipeline replaces, vendored in tests/legacy_dataload.py."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from legacy_dataload import load_oe_psip_dataset

    return load_oe_psip_dataset


@pytest.fixture()
def store(tmp_path) -> Storage:
    return Storage(str(tmp_path / "processed"))


def ingest(path: Path, store: Storage, sidecar: Sidecar | None = None):
    return process(
        raw=path.read_bytes(),
        filename=path.name,
        sidecar=sidecar or Sidecar(),
        processed=store,
        raw_uri=str(path),
    )


def read_table(store: Storage, record) -> pd.DataFrame:
    """The measurements this run wrote, followed by the key it recorded."""
    return pq.read_table(Path(store.base) / record.part_key).to_pandas()


def read_runs(store: Storage) -> pd.DataFrame:
    """The runs table, as a reader would assemble it from the flat prefix."""
    keys = [k for k in store.list_keys("sip_runs") if k.endswith(".parquet")]
    if not keys:
        return pd.DataFrame()
    return pd.concat(
        [pq.read_table(Path(store.base) / k).to_pandas() for k in keys], ignore_index=True
    ).sort_values("measured_at").reset_index(drop=True)


# ---------------------------------------------------------------------------
# Parity with the loader being replaced
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("path", PSIP_FILES, ids=lambda p: p.stem)
def test_clean_table_matches_legacy_loader(path, store, legacy_load):
    """Every per-loop array must survive the round trip through Parquet."""
    manifest = ingest(path, store)
    table = read_table(store, manifest)
    legacy = legacy_load(path, loop_mode="all")

    for loop_id, loop in legacy.loops.items():
        rows = table[table["loop"] == loop_id].sort_values("frequency_hz")
        order = np.argsort(loop.frequency_hz)

        np.testing.assert_allclose(rows["frequency_hz"], loop.frequency_hz[order])
        np.testing.assert_allclose(rows["magnitude_ratio"], loop.magnitude_ratio[order])
        np.testing.assert_allclose(rows["phase_rad"], loop.phase_rad[order])
        np.testing.assert_allclose(rows["phase_mrad"], loop.phase_mrad[order])
        np.testing.assert_allclose(rows["impedance_real_ohm"], np.real(loop.impedance_ohm[order]))
        np.testing.assert_allclose(rows["impedance_imag_ohm"], np.imag(loop.impedance_ohm[order]))
        np.testing.assert_allclose(rows["admittance_real_s"], np.real(loop.admittance_siemens[order]))
        np.testing.assert_allclose(rows["admittance_imag_s"], np.imag(loop.admittance_siemens[order]))
        np.testing.assert_allclose(rows["timestamp_sec"], loop.timestamp_sec[order])


def test_phase_sign_convention_is_preserved(store, legacy_load):
    """Phase is the negated Phase_Shift column; fits depend on it."""
    path = PSIP_FILES[0]
    manifest = ingest(path, store)
    table = read_table(store, manifest)
    legacy = legacy_load(path, loop_mode="all")

    loop_id = sorted(legacy.loops)[0]
    rows = table[table["loop"] == loop_id].sort_values("frequency_hz")
    order = np.argsort(legacy.loops[loop_id].frequency_hz)
    np.testing.assert_allclose(rows["phase_rad"], legacy.loops[loop_id].phase_rad[order])
    # Non-trivially signed: a spectrum of all zeros would pass vacuously.
    assert np.any(rows["phase_rad"] != 0)


# ---------------------------------------------------------------------------
# Manifest extraction
# ---------------------------------------------------------------------------
def test_manifest_captures_instrument_date_and_conditions(store):
    manifest = ingest(DATA_DIR / "20240828_col32_1mMNaCl.csv", store)

    # DD/MM/YYYY, not the US reading.
    assert manifest.measured_at == datetime(2024, 8, 28, 10, 49, 7)
    assert manifest.instrument_version == "1.0.1"
    assert manifest.instrument_instance == "02"
    assert manifest.operator == "psip_user"

    conditions = json.loads(manifest.conditions)
    assert conditions["Amplitude(Volts)"] == 2.0
    assert conditions["Number of Steps"] == 36.0
    assert conditions["Frequency Sweep(in Hz)"] == ["Start", 10000.0, "Stop", 0.001]

    assert manifest.kind == "sip_sweep"
    assert manifest.freq_min_hz == pytest.approx(0.001)
    assert manifest.freq_max_hz == pytest.approx(10000.0)


def test_date_parsing_rejects_ambiguous_us_reading():
    """03/04/2024 is 3 April. Reading it as March 4th must not happen silently."""
    assert oe_psip.parse_measured_at({"Date": "03/04/2024", "Time": "08:00:00"}) == datetime(
        2024, 4, 3, 8, 0, 0
    )
    with pytest.raises(IngestError, match="DD/MM/YYYY"):
        oe_psip.parse_measured_at({"Date": "2024-04-03", "Time": "08:00:00"})


# ---------------------------------------------------------------------------
# Filename convention and series grouping
# ---------------------------------------------------------------------------
def test_parse_filename_yields_series_key():
    parsed = parse_filename("20240911_col32_1mMNaCl.csv")
    assert parsed.measured_on.isoformat() == "2024-09-11"
    assert parsed.column_id == "col32"
    assert parsed.condition == "1mMNaCl"
    assert parsed.series_key == "col32_1mMNaCl"
    assert parsed.missing == []


def test_parse_filename_reads_a_trailing_replicate_index():
    parsed = parse_filename("20231120_col2_10mMNaCl_3.csv")
    assert parsed.measured_on.isoformat() == "2023-11-20"
    assert parsed.column_id == "col2"
    assert parsed.condition == "10mMNaCl"
    assert parsed.replicate == 3
    assert parsed.missing == []


def test_replicates_of_one_condition_share_a_series_key():
    """The replicate index must not fragment a series into one series per repeat."""
    keys = {
        parse_filename(n).series_key
        for n in (
            "20231114_col2_10mMNaCl_1.csv",
            "20231116_col2_10mMNaCl_10.csv",
            "20231120_col2_10mMNaCl_2.csv",
        )
    }
    assert keys == {"col2_10mMNaCl"}


def test_condition_ending_in_digits_is_not_read_as_a_replicate():
    """Only an underscore-separated trailing number is a replicate."""
    parsed = parse_filename("20240911_col32_1mMNaCl.csv")
    assert parsed.condition == "1mMNaCl"
    assert parsed.replicate is None


def test_parse_filename_reports_what_it_cannot_read():
    parsed = parse_filename("random_export.csv")
    assert parsed.series_key == ""
    assert "measured_on" in parsed.missing and "column_id" in parsed.missing


def test_a_series_is_runs_sharing_one_value_in_two_flat_prefixes(store):
    """Ten sweeps must cost twenty objects in two prefixes, not thirty in ten folders."""
    records = [ingest(p, store) for p in PSIP_FILES]
    assert {r.series for r in records} == {"col32_1mMNaCl"}
    assert len({r.run_id for r in records}) == len(PSIP_FILES)

    keys = store.list_keys("")
    prefixes = {k.split("/")[0] for k in keys}
    assert prefixes == {"sip_runs", "sip_sweeps"}
    assert len(keys) == 2 * len(PSIP_FILES)
    # Partitioned by measurement date, so Athena can prune on it.
    assert all(re.match(r"(sip_runs|sip_sweeps)/dt=\d{4}-\d{2}-\d{2}/", k) for k in keys)

    runs = read_runs(store)
    assert list(runs["run_id"]) == [r.run_id for r in sorted(records, key=lambda r: r.measured_at)]


def test_adding_a_run_rewrites_nothing(store):
    """Appending to a series must not touch the objects already there."""
    first = ingest(PSIP_FILES[0], store)
    before = {k: (Path(store.base) / k).stat().st_mtime_ns for k in store.list_keys("")}

    second = ingest(PSIP_FILES[1], store)
    after = {k: (Path(store.base) / k).stat().st_mtime_ns for k in store.list_keys("")}

    assert first.series == second.series
    for key, mtime in before.items():
        assert after[key] == mtime, f"{key} was rewritten by a later upload"
    assert len(after) == len(before) + 2


def test_instrument_timestamp_outranks_the_forms_date(store):
    """The form pre-fills a date from the filename; the header knows the time.

    Letting the sidecar win here would round every sweep to midnight and throw
    away a measured value in favour of one derived from a filename.
    """
    sidecar = Sidecar(measured_at=datetime(2024, 8, 28))  # date only, as the form sends it
    manifest = ingest(DATA_DIR / "20240828_col32_1mMNaCl.csv", store, sidecar)
    assert manifest.measured_at == datetime(2024, 8, 28, 10, 49, 7)


def test_sidecar_supplies_the_date_when_the_file_has_none(store):
    """A monitoring sheet has no header, so the confirmed date is all there is."""
    manifest = ingest(
        SIP_MVP_RAW / "example_geochem.csv", store, Sidecar(measured_at=datetime(2024, 8, 28))
    )
    assert manifest.measured_at == datetime(2024, 8, 28)


def test_sidecar_overrides_inference_and_is_recorded(store):
    sidecar = Sidecar(column_id="col99", condition="10mMNaCl", operator="chao")
    record = ingest(PSIP_FILES[0], store, sidecar)
    assert record.column_id == "col99"
    assert record.operator == "chao"
    # Only genuinely inferred fields are flagged as such.
    inferred = json.loads(record.inferred_fields)
    assert "column_id" not in inferred
    assert "condition" not in inferred


# ---------------------------------------------------------------------------
# Monitoring sheets
# ---------------------------------------------------------------------------
def test_monitoring_sheet_round_trips_variables_with_units(store):
    path = SIP_MVP_RAW / "example_geochem.csv"
    manifest = ingest(path, store, Sidecar(measured_at=datetime(2024, 8, 28)))
    table = read_table(store, manifest)

    assert manifest.kind == "monitoring"
    variables = json.loads(manifest.variables)
    names = {v["name"] for v in variables}
    assert {"pH", "temp_C", "Fe2_mg_L", "fluid_conductivity_mS_cm"} <= names

    units = {v["name"]: v["unit"] for v in variables}
    assert units["Fe2_mg_L"] == "mg/L"
    assert units["fluid_conductivity_mS_cm"] == "mS/cm"
    assert units["temp_C"] == "°C"
    assert units["pH"] == ""  # dimensionless, and not invented

    # Elapsed-day axis anchored to the supplied start date.
    assert manifest.time_basis == "elapsed_days"
    assert set(table.columns) >= {"timestamp", "sample_id", "variable", "value", "unit"}
    ph = table[table["variable"] == "pH"].sort_values("time_value")
    assert ph["value"].tolist() == [7.2, 7.0]
    assert "unit:Fe2_mg_L" in json.loads(manifest.inferred_fields)


def test_sheet_whose_only_time_axis_is_a_label_needs_the_user_to_say_so(store):
    """EXP002/geochem.csv has just sample_id ("EXP002_day1") — a label, not a date.

    Reading a day number out of that string would be a guess, so ingest refuses
    and points at the form field that resolves it.
    """
    path = SIP_MVP_RAW / "EXP002" / "geochem.csv"
    with pytest.raises(IngestError, match="No time column"):
        ingest(path, store)

    manifest = ingest(path, store, Sidecar(time_column="sample_id"))
    assert manifest.kind == "monitoring"
    assert manifest.time_basis == "sample_label"
    # No absolute date was available and none was invented.
    assert manifest.measured_at is None

    table = read_table(store, manifest)
    assert table["timestamp"].isna().all()
    assert set(table["variable"]) >= {"pH", "Fe2_mg_L", "conductivity_mS_cm"}


def test_sheet_with_no_time_column_is_rejected(store, tmp_path):
    path = tmp_path / "no_time.csv"
    path.write_text("alpha,beta\n1,2\n3,4\n")
    with pytest.raises(IngestError, match="No time column"):
        ingest(path, store)


# ---------------------------------------------------------------------------
# Failure and idempotency
# ---------------------------------------------------------------------------
def test_unrecognised_file_is_refused(store, tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("just some notes")
    with pytest.raises(IngestError, match="Unsupported file"):
        ingest(path, store)


def test_truncated_psip_export_names_the_problem(store, tmp_path):
    original = (DATA_DIR / "20240828_col32_1mMNaCl.csv").read_text()
    path = tmp_path / "20240828_col32_1mMNaCl.csv"
    path.write_text(original.split("***End_Of_Header***")[0])
    with pytest.raises(IngestError, match="End_Of_Header"):
        ingest(path, store)


def test_psip_export_missing_a_column_is_rejected(store, tmp_path):
    lines = (DATA_DIR / "20240828_col32_1mMNaCl.csv").read_text().splitlines()
    header = next(i for i, line in enumerate(lines) if "Frequency[Hz]" in line)
    lines[header] = lines[header].replace("Impedance[Ohms]", "Impedance[Ohms]_renamed")
    path = tmp_path / "20240828_col32_1mMNaCl.csv"
    path.write_text("\n".join(lines))
    with pytest.raises(IngestError, match="Impedance"):
        ingest(path, store)


def test_reingesting_the_same_file_is_a_no_op(store):
    path = PSIP_FILES[0]
    first = ingest(path, store)
    assert first is not None
    assert ingest(path, store) is None, "a duplicate upload must not create a second dataset"


def test_malformed_filename_with_complete_sidecar_joins_the_right_series(store, tmp_path):
    """A name the parser cannot read must not spawn its own series when the
    confirmed sidecar says which column and condition it is."""
    raw = PSIP_FILES[0].read_bytes()
    # Missing a digit in the date, so parse_filename matches neither pattern.
    bad = tmp_path / "2024010_col11_10mMNaCl_1.csv"
    bad.write_bytes(raw)

    record = ingest(bad, store, Sidecar(column_id="col11", condition="10mMNaCl", replicate=1))
    assert record.series == "col11_10mMNaCl"
    assert record.column_id == "col11"
    assert record.replicate == 1
    assert "series" in json.loads(record.inferred_fields)


def test_same_bytes_reingested_under_a_different_series_is_a_no_op(store, tmp_path):
    """Idempotency is on content: re-uploading an already-ingested measurement
    must be skipped even if the second upload resolves to a different series."""
    first = ingest(PSIP_FILES[0], store, Sidecar(column_id="col32", condition="1mMNaCl"))
    assert first is not None
    keys_before = set(store.list_keys(""))

    same = tmp_path / "totally_different_name.csv"
    same.write_bytes(PSIP_FILES[0].read_bytes())
    second = ingest(same, store, Sidecar(column_id="colX", condition="9mMKCl"))

    assert second is None, "same bytes must not be ingested twice under a new series"
    assert set(store.list_keys("")) == keys_before, "a skipped duplicate wrote objects"


DIGITIZED_SPECTRA = (
    b"pair,stage,frequency_Hz,sigma_imag_uScm,sigma_real_level_uScm\n"
    b"1,pre,0.01,0.31,28\n1,pre,0.1,0.42,28\n1,pre,1.0,0.55,28\n1,pre,10.0,0.63,28\n"
)


def test_a_file_without_a_timestamp_reuploaded_on_another_day_is_a_no_op(store, tmp_path):
    """A digitized figure has no instrument time, so its date comes from the
    upload form. Re-uploading it the next day put it in another date partition
    and ingested it again (found 2026-11-10 preparing the demo)."""
    path = tmp_path / "fig3_48_spectra.csv"
    path.write_bytes(DIGITIZED_SPECTRA)
    first = ingest(path, store, Sidecar(column_id="smi100", condition="digitizedFig348",
                                        measured_at=datetime(2026, 11, 9)))
    assert first is not None
    keys_before = set(store.list_keys(""))

    second = ingest(path, store, Sidecar(column_id="smi100", condition="digitizedFig348",
                                         measured_at=datetime(2026, 11, 10),
                                         user_comment="uploaded again"))
    assert second is None, "the same bytes on another date must not be ingested twice"
    assert set(store.list_keys("")) == keys_before


def test_find_ingested_names_the_existing_run_and_only_for_identical_bytes(store, tmp_path):
    from etl.pipeline import find_ingested

    path = tmp_path / "fig3_48_spectra.csv"
    path.write_bytes(DIGITIZED_SPECTRA)
    assert find_ingested(store, DIGITIZED_SPECTRA) is None
    record = ingest(path, store, Sidecar(column_id="smi100", condition="digitizedFig348",
                                         measured_at=datetime(2026, 11, 9)))
    found = find_ingested(store, DIGITIZED_SPECTRA)
    assert found is not None and found.endswith(f"{record.run_id}.parquet")
    assert "smi100_digitizedFig348" in found
    assert find_ingested(store, DIGITIZED_SPECTRA + b"1,pre,100.0,0.60,28\n") is None


def test_qc_log_records_every_exclusion(store, tmp_path):
    """A duplicated frequency row is dropped, and says so in the log."""
    lines = (DATA_DIR / "20240828_col32_1mMNaCl.csv").read_text().splitlines()
    last = len(lines) - 1
    while not lines[last].strip():
        last -= 1
    lines.append(lines[last])  # exact duplicate row
    path = tmp_path / "20240828_col32_1mMNaCl.csv"
    path.write_text("\n".join(lines))

    record = ingest(path, store)
    assert record.n_excluded_rows == 1
    assert record.n_rows == record.n_input_rows - 1
    assert any("duplicate" in e["reason"] for e in json.loads(record.exclusions))


def test_run_row_is_written_after_its_measurements(store):
    """Readers list the runs table, so a listed run's data must already exist."""
    record = ingest(PSIP_FILES[0], store)
    run_key = next(k for k in store.list_keys("sip_runs"))
    assert (Path(store.base) / run_key).stat().st_mtime_ns >= (
        Path(store.base) / record.part_key
    ).stat().st_mtime_ns
