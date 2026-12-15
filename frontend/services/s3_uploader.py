"""Put uploaded files into the landing bucket, where the ETL picks them up.

Two objects go up per upload: the confirmed metadata first, then the data file.
The bucket notification fires on data extensions only, so by the time the ETL
Lambda runs the sidecar it needs is already there. Reversing that order would
race the event.

Credentials come from the ECS task role in the cluster and from AWS_PROFILE
locally; nothing is passed in here.
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

SIDECAR_SUFFIX = ".meta.json"
UPLOAD_PREFIX = "uploads"


class UploadError(RuntimeError):
    """The upload could not be completed. The message is shown to the user."""


@dataclass
class UploadResult:
    key: str
    uri: str
    sidecar_uri: str


def _bucket() -> str:
    bucket = os.getenv("SIP_LANDING_BUCKET", "")
    if not bucket:
        raise UploadError(
            "Uploads are not configured: SIP_LANDING_BUCKET is unset. "
            "Set it to the landing bucket name."
        )
    return bucket


def _client():
    try:
        import boto3
    except ImportError as exc:  # pragma: no cover - dependency is declared
        raise UploadError("boto3 is not installed, so files cannot be uploaded.") from exc
    return boto3.client("s3")


def _json_default(value: Any) -> str:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    raise TypeError(f"Cannot serialise {type(value).__name__} into the sidecar")


def upload(filename: str, data: bytes, sidecar: Dict[str, Any], session_id: str) -> UploadResult:
    """Upload one file plus its confirmed metadata, sidecar first.

    ``session_id`` namespaces the key so two people uploading the same filename
    do not collide in the landing bucket. It has no bearing on the dataset id,
    which the ETL derives from the file's content.
    """
    from botocore.exceptions import BotoCoreError, ClientError

    bucket = _bucket()
    client = _client()
    key = f"{UPLOAD_PREFIX}/{session_id}/{filename}"

    payload = {k: v for k, v in sidecar.items() if v not in (None, "", {}, [])}
    try:
        client.put_object(
            Bucket=bucket,
            Key=f"{key}{SIDECAR_SUFFIX}",
            Body=json.dumps(payload, default=_json_default).encode("utf-8"),
            ContentType="application/json",
        )
        client.put_object(Bucket=bucket, Key=key, Body=data)
    except (BotoCoreError, ClientError) as exc:
        raise UploadError(f"Could not upload {filename} to s3://{bucket}: {exc}") from exc

    logger.info("uploaded s3://%s/%s (%d bytes)", bucket, key, len(data))
    return UploadResult(
        key=key,
        uri=f"s3://{bucket}/{key}",
        sidecar_uri=f"s3://{bucket}/{key}{SIDECAR_SUFFIX}",
    )


def uploads_configured() -> bool:
    """Whether the panel can offer uploads at all."""
    return bool(os.getenv("SIP_LANDING_BUCKET"))


def find_run(sha256: str) -> Optional[Dict[str, Any]]:
    """Look for the run produced from an uploaded file.

    Ingest is asynchronous, so the panel polls the runs table for the row the
    ETL writes once the measurements are in place. Matching on the content hash
    rather than the key means it works regardless of where the file landed.
    Returns None while the upload is still being processed.

    Also asked before an upload, to say a file is already in the system. Run
    keys end with ``_<first 8 hex of the sha256>.parquet`` (etl.pipeline.run_id_for),
    so only those rows are read; the full hash in the row decides.
    """
    root = os.getenv("SIP_PROCESSED_URI", "")
    if not root.startswith("s3://"):
        return None

    import io

    import pandas as pd
    from botocore.exceptions import ClientError

    without_scheme = root[len("s3://") :].rstrip("/")
    bucket, _, prefix = without_scheme.partition("/")
    key_prefix = f"{prefix}/sip_runs/" if prefix else "sip_runs/"

    client = _client()
    paginator = client.get_paginator("list_objects_v2")
    try:
        for page in paginator.paginate(Bucket=bucket, Prefix=key_prefix):
            for item in page.get("Contents", []):
                if not item["Key"].endswith(f"_{sha256[:8]}.parquet"):
                    continue
                body = client.get_object(Bucket=bucket, Key=item["Key"])["Body"].read()
                row = pd.read_parquet(io.BytesIO(body))
                if not row.empty and row.iloc[0].get("sha256") == sha256:
                    return {k: v for k, v in row.iloc[0].items()}
    except ClientError as exc:
        logger.warning("could not scan the runs table: %s", exc)
        return None
    return None
