"""A file already in the system is reported before it is uploaded again.

Found 2026-11-10 preparing the demo: re-uploading the digitized SMI spectra the
day after their first upload would have ingested them a second time, because a
file without an instrument timestamp took its date from the form. The ETL now
skips repeated bytes whatever the date; the panel asks first and says where the
file already is. Run from frontend/ with:

    LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib .venv/bin/python -m unittest tests.test_known_upload -v
"""
import hashlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from components import upload_panel  # noqa: E402
from services import s3_uploader  # noqa: E402

RAW = b"pair,stage,frequency_Hz,sigma_imag_uScm\n1,pre,0.01,0.31\n"
SHA = hashlib.sha256(RAW).hexdigest()


def _row(sha, series="smi100_digitizedFig348", run_id=None):
    buf = io.BytesIO()
    pd.DataFrame([{"sha256": sha, "series": series,
                   "run_id": run_id or f"20261109T000000_{sha[:8]}",
                   "ingested_at": "2026-11-09T23:10:00+00:00"}]).to_parquet(buf)
    return buf.getvalue()


class _FakeS3:
    """Runs table with one matching row and unrelated rows."""

    def __init__(self, objects):
        self.objects = objects
        self.reads = []

    def get_paginator(self, _name):
        objects = self.objects

        class _P:
            def paginate(self, **_kw):
                return [{"Contents": [{"Key": k} for k in objects]}]
        return _P()

    def get_object(self, Bucket, Key):
        self.reads.append(Key)
        return {"Body": io.BytesIO(self.objects[Key])}


class FindRunTests(unittest.TestCase):
    def _find(self, objects, sha=SHA):
        fake = _FakeS3(objects)
        with patch.dict(os.environ, {"SIP_PROCESSED_URI": "s3://bucket/processed"}), \
                patch.object(s3_uploader, "_client", return_value=fake):
            return s3_uploader.find_run(sha), fake

    def test_finds_the_run_and_reads_only_rows_whose_key_carries_the_hash(self):
        other = hashlib.sha256(b"other").hexdigest()
        objects = {
            f"processed/sip_runs/dt=2026-11-01/run-col32_1mMNaCl-20261101T000000_{other[:8]}.parquet": _row(other),
            f"processed/sip_runs/dt=2026-11-09/run-smi100_digitizedFig348-20261109T000000_{SHA[:8]}.parquet": _row(SHA),
        }
        run, fake = self._find(objects)
        self.assertEqual(run["series"], "smi100_digitizedFig348")
        self.assertEqual(len(fake.reads), 1)
        self.assertIn(SHA[:8], fake.reads[0])

    def test_a_matching_short_hash_with_a_different_full_hash_is_not_a_match(self):
        impostor = SHA[:8] + "0" * 56
        key = f"processed/sip_runs/dt=2026-11-09/run-x-20261109T000000_{SHA[:8]}.parquet"
        run, _ = self._find({key: _row(impostor)})
        self.assertIsNone(run)


class PanelTests(unittest.TestCase):
    def test_the_note_names_the_series_and_run(self):
        html = upload_panel._known_note("fig3_48_spectra.csv", {
            "series": "smi100_digitizedFig348", "run_id": "20261109T000000_ab12cd34",
            "ingested_at": "2026-11-09T23:10:00+00:00"})
        self.assertIn("smi100_digitizedFig348", html)
        self.assertIn("20261109T000000_ab12cd34", html)
        self.assertIn("2026-11-09", html)
        self.assertIn("Nothing will be uploaded", html)

    def test_the_card_uses_classes_the_dialog_styles(self):
        """Demo test 2026-11-10: with sidebar-only classes the card rendered as
        run-together text in pale grey inside the dialog."""
        html = upload_panel._known_note("f.csv", {"series": "s", "run_id": "r"})
        theme = (Path(__file__).resolve().parents[1] / "components" / "theme.py").read_text()
        for cls in ("up-known", "up-known-badge", "up-known-file", "up-known-note"):
            self.assertIn(f"class='{cls}'", html)
            self.assertIn(f".{cls} {{{{", theme)              # a rule of its own, not sidebar-scoped
        self.assertNotIn("up-note", html)

    def test_the_lookup_is_asked_once_per_file(self):
        state = {}
        with patch.object(upload_panel.st, "session_state", state), \
                patch.object(upload_panel, "find_run", return_value={"series": "s"}) as find:
            for _ in range(3):
                self.assertEqual(upload_panel._already_ingested(SHA), {"series": "s"})
        self.assertEqual(find.call_count, 1)

    def test_a_known_file_is_not_queued_for_upload(self):
        src = (Path(__file__).resolve().parents[1] / "components" / "upload_panel.py").read_text()
        loop = src.split("for uploaded in files:", 1)[1].split("if known:", 1)[0]
        self.assertLess(loop.index("_already_ingested(digest)"), loop.index("pending.append("))


if __name__ == "__main__":
    unittest.main()
