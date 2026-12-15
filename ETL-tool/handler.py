"""Lambda entrypoint — one S3 upload event, one run.

The frontend writes the sidecar first and the data file second, and the bucket
notification fires on data extensions only, so by the time this runs the
confirmed metadata is already in place. A missing sidecar is an error rather
than a licence to guess: the whole point of the confirmation step is that
nobody downstream has to wonder where a value came from.

Failures raise, so Lambda retries and then routes the event to the DLQ with
the object key intact.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.parse
from typing import Any, Dict, List

import boto3

from etl.pipeline import process
from etl.schema import IngestError, Sidecar
from etl.storage import Storage

_LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# The Lambda runtime installs a root handler before this module is imported, so
# logging.basicConfig() is silently a no-op there and every INFO line below —
# including the object keys this pipeline is required to log — is dropped. Set
# the level on the root logger directly when a handler is already present, and
# fall back to basicConfig when running outside Lambda (tests, local ingest).
_root = logging.getLogger()
if _root.handlers:
    _root.setLevel(_LOG_LEVEL)
else:
    logging.basicConfig(level=_LOG_LEVEL)

logger = logging.getLogger(__name__)
logger.setLevel(_LOG_LEVEL)

SIDECAR_SUFFIX = ".meta.json"
_s3 = boto3.client("s3")


def _load_sidecar(bucket: str, key: str) -> Sidecar:
    """Read the metadata the user confirmed alongside this upload."""
    sidecar_key = f"{key}{SIDECAR_SUFFIX}"
    try:
        body = _s3.get_object(Bucket=bucket, Key=sidecar_key)["Body"].read()
    except _s3.exceptions.NoSuchKey as exc:
        raise IngestError(
            f"No sidecar at s3://{bucket}/{sidecar_key}. The upload form writes it "
            "before the data file; this object was not uploaded through that path."
        ) from exc
    return Sidecar(**json.loads(body))


def lambda_handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    processed_root = os.environ["SIP_PROCESSED_URI"]
    processed = Storage(processed_root)

    results: List[Dict[str, Any]] = []
    for record in event.get("Records", []):
        s3_info = record["s3"]
        bucket = s3_info["bucket"]["name"]
        key = urllib.parse.unquote_plus(s3_info["object"]["key"])
        logger.info("ingest event for s3://%s/%s", bucket, key)

        if key.endswith(SIDECAR_SUFFIX):
            # The notification filter should exclude these; belt and braces.
            logger.info("skipping sidecar object %s", key)
            continue

        raw = _s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        sidecar = _load_sidecar(bucket, key)

        record = process(
            raw=raw,
            filename=key.rsplit("/", 1)[-1],
            sidecar=sidecar,
            processed=processed,
            raw_uri=f"s3://{bucket}/{key}",
        )
        outcome = {
            "key": key,
            "status": "skipped_duplicate" if record is None else "ingested",
            "series": record.series if record else None,
            "run_id": record.run_id if record else None,
        }
        if record is None:
            logger.info("skipped duplicate s3://%s/%s", bucket, key)
        else:
            logger.info(
                "ingested s3://%s/%s -> %s/%s (series=%s run_id=%s)",
                bucket, key, processed_root.rstrip("/"), record.part_key,
                record.series, record.run_id,
            )
        results.append(outcome)

    return {"processed": results}
