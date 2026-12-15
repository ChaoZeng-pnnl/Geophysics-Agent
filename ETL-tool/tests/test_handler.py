"""The Lambda's event handling, with S3 stubbed out.

What matters here is not the parsing (covered in test_pipeline) but the
contract with S3: which events are acted on, where the sidecar is read from,
and what happens when it is missing.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import handler
from etl.schema import IngestError

DATA_DIR = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/Legacy-code/DRT/data")
SWEEP = DATA_DIR / "20240828_col32_1mMNaCl.csv"


class FakeS3:
    """Just enough S3 to serve objects and report a missing key like boto3 does."""

    class exceptions:
        class NoSuchKey(Exception):
            pass

    def __init__(self, objects: dict[str, bytes]):
        self.objects = objects
        self.requested: list[str] = []

    def get_object(self, Bucket: str, Key: str):  # noqa: N803 - boto3 signature
        self.requested.append(Key)
        if Key not in self.objects:
            raise FakeS3.exceptions.NoSuchKey(Key)
        return {"Body": io.BytesIO(self.objects[Key])}


def s3_event(bucket: str, key: str) -> dict:
    return {"Records": [{"s3": {"bucket": {"name": bucket}, "object": {"key": key}}}]}


@pytest.fixture()
def stub(monkeypatch, tmp_path):
    monkeypatch.setenv("SIP_PROCESSED_URI", str(tmp_path / "processed"))

    def install(objects):
        fake = FakeS3(objects)
        monkeypatch.setattr(handler, "_s3", fake)
        return fake

    return install


def test_upload_with_sidecar_produces_a_dataset(stub):
    key = "uploads/session-1/20240828_col32_1mMNaCl.csv"
    fake = stub(
        {
            key: SWEEP.read_bytes(),
            f"{key}.meta.json": json.dumps({"operator": "chao", "condition": "1mMNaCl"}).encode(),
        }
    )

    result = handler.lambda_handler(s3_event("sip-landing", key))
    entry = result["processed"][0]

    assert entry["status"] == "ingested"
    assert entry["run_id"].startswith("20240828T104907_")
    assert entry["series"] == "col32_1mMNaCl"
    # Sidecar is read before the pipeline runs, from the key + suffix.
    assert f"{key}.meta.json" in fake.requested


def test_sidecar_values_reach_the_manifest(stub, tmp_path):
    key = "uploads/session-1/20240828_col32_1mMNaCl.csv"
    stub(
        {
            key: SWEEP.read_bytes(),
            f"{key}.meta.json": json.dumps({"operator": "someone else"}).encode(),
        }
    )
    handler.lambda_handler(s3_event("sip-landing", key))

    import pandas as pd
    runs = list((tmp_path / "processed" / "sip_runs").rglob("*.parquet"))
    assert len(runs) == 1
    row = pd.read_parquet(runs[0]).iloc[0]
    assert row["operator"] == "someone else"
    assert row["raw_uri"] == f"s3://sip-landing/{key}"


def test_missing_sidecar_fails_loudly(stub):
    """Without confirmed metadata there is nothing to fall back on but guesswork."""
    key = "uploads/session-1/20240828_col32_1mMNaCl.csv"
    stub({key: SWEEP.read_bytes()})

    with pytest.raises(IngestError, match="No sidecar"):
        handler.lambda_handler(s3_event("sip-landing", key))


def test_sidecar_object_does_not_trigger_its_own_ingest(stub):
    """The bucket filter excludes .json, but a stray event must not be acted on."""
    key = "uploads/session-1/20240828_col32_1mMNaCl.csv.meta.json"
    fake = stub({key: b"{}"})

    result = handler.lambda_handler(s3_event("sip-landing", key))
    assert result["processed"] == []
    assert fake.requested == []


def test_redelivered_event_does_not_duplicate_the_dataset(stub):
    """S3 delivers at least once; the second run must be a no-op."""
    key = "uploads/session-1/20240828_col32_1mMNaCl.csv"
    stub({key: SWEEP.read_bytes(), f"{key}.meta.json": b"{}"})

    first = handler.lambda_handler(s3_event("sip-landing", key))
    second = handler.lambda_handler(s3_event("sip-landing", key))

    assert first["processed"][0]["status"] == "ingested"
    assert second["processed"][0]["status"] == "skipped_duplicate"
    assert second["processed"][0]["run_id"] is None


def test_url_encoded_keys_are_decoded(stub):
    """S3 event keys arrive percent-encoded; a space becomes '+'."""
    key = "uploads/session-1/20240828 col32.csv"
    stub({key: SWEEP.read_bytes(), f"{key}.meta.json": b"{}"})

    result = handler.lambda_handler(
        s3_event("sip-landing", "uploads/session-1/20240828+col32.csv")
    )
    assert result["processed"][0]["status"] == "ingested"
