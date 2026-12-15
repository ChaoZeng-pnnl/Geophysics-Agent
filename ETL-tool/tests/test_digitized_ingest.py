"""Ingesting data digitized from a figure, without pretending it is an instrument export."""
from __future__ import annotations

import pytest

from etl.parsers import digitized
from etl.parsers.registry import detect
from etl.schema import IngestError

SIP_CSV = b"""pair,stage,frequency_Hz,sigma_imag_uScm,sigma_real_level_uScm,marker_pixels
1,pre,0.01,0.31,28,25
1,pre,0.1,0.42,28,24
1,pre,1.0,0.55,28,23
1,pre,10.0,0.63,28,22
2,day7,0.01,0.45,720,21
2,day7,0.1,0.52,720,20
2,day7,1.0,0.69,720,19
2,day7,10.0,0.61,720,18
"""

XY_CSV = b"""series,pore_volumes,value,marker_pixels,method
solution_conductivity_uScm,2.37,6800.0,127,color_centroid
solution_conductivity_uScm,3.45,2051.0,125,color_centroid
solution_conductivity_uScm,5.69,521.0,121,manual_center_occluded
phosphate_recovery,2.37,0.91,138,color_centroid
phosphate_recovery,5.69,0.07,38,manual_merged_or_occluded
"""


class TestDetection:
    def test_a_digitized_spectrum_file_is_not_a_monitoring_sheet(self):
        """Before this, any .csv without PSIP markers fell through to 'monitoring'
        and was rejected for having no time column -- which is true but useless."""
        assert detect("sip_digitized.csv", SIP_CSV) == ("sip_spectrum", "digitized_sip_csv")

    def test_a_digitized_xy_file_is_recognised(self):
        assert detect("effluent.csv", XY_CSV) == ("digitized_series", "digitized_series_csv")

    def test_a_real_monitoring_sheet_still_routes_to_monitoring(self):
        sheet = b"timestamp,pH,conductivity_uS_cm\n2024-01-01,7.1,350\n2024-01-02,7.2,360\n"
        assert detect("monitoring.csv", sheet) == ("monitoring", "table_csv")

    def test_an_unknown_file_is_still_refused(self):
        with pytest.raises(IngestError, match="Unsupported file"):
            detect("notes.txt", b"nothing structured here")


class TestSpectrumParsing:
    def test_each_stage_becomes_its_own_group(self):
        table, info = digitized.parse_sip_spectra(digitized.read_table(SIP_CSV, "s.csv"))
        assert info["n_spectra"] == 2
        assert set(table["stage"]) == {"pre", "day7"}
        assert table["sigma_real_level"].notna().all()

    def test_the_real_conductivity_level_survives(self):
        """It is read from a differently-spelled header than the others, and a
        silent miss here leaves chargeability uncomputable downstream."""
        table, _ = digitized.parse_sip_spectra(digitized.read_table(SIP_CSV, "s.csv"))
        assert set(table.loc[table["stage"] == "pre", "sigma_real_level"]) == {28.0}

    def test_unusable_rows_are_excluded_and_recorded(self):
        bad = SIP_CSV + b"1,pre,0,0.4,28,10\n1,pre,-5,0.4,28,10\n"
        table, info = digitized.parse_sip_spectra(digitized.read_table(bad, "s.csv"))
        assert len(info["exclusions"]) == 2
        assert (table["frequency_hz"] > 0).all()

    def test_a_file_with_no_usable_rows_raises(self):
        empty = b"pair,stage,frequency_Hz,sigma_imag_uScm\n1,pre,0,nan\n"
        with pytest.raises(IngestError, match="No usable"):
            digitized.parse_sip_spectra(digitized.read_table(empty, "s.csv"))


class TestProvenanceIsKept:
    def test_hand_placed_points_are_distinguishable_from_clean_ones(self):
        """The whole reason for carrying the method column: a marker placed by
        hand over an occluded blob is not the same measurement as a clean
        centroid, and a fit that cannot tell them apart understates its error."""
        table, info = digitized.parse_xy_series(digitized.read_table(XY_CSV, "e.csv"))
        counts = table["digitization_method"].value_counts().to_dict()
        assert counts["color_centroid"] == 3
        assert counts["manual_center_occluded"] == 1
        assert counts["manual_merged_or_occluded"] == 1
        assert any("placed by hand" in w for w in info["warnings"])

    def test_a_file_without_a_method_column_says_unspecified_not_clean(self):
        table, info = digitized.parse_sip_spectra(digitized.read_table(SIP_CSV, "s.csv"))
        assert set(table["digitization_method"]) == {"unspecified"}
        assert any("unspecified" in w for w in info["warnings"])

    def test_the_x_axis_keeps_its_own_name(self):
        """pore_volumes is not a timestamp, and converting it to one needs a flow
        rate the figure does not carry."""
        table, info = digitized.parse_xy_series(digitized.read_table(XY_CSV, "e.csv"))
        assert info["x_name"] == "pore_volumes"
        assert set(table["x_name"]) == {"pore_volumes"}
