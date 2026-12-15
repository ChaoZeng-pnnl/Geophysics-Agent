"""Where datasets are read from and written to — S3 in the cloud, a directory locally.

Both backends satisfy the same three operations the pipeline needs, so the
whole ETL runs offline in tests with no AWS involved. The URI form decides
which backend is used, the same convention the characterization tool already
follows for SIP_DATA_ROOT.
"""
from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)


class Storage:
    """A destination for dataset artifacts, addressed by relative key."""

    def __init__(self, root: str):
        self.root = root.rstrip("/")
        self.is_s3 = self.root.startswith("s3://")
        if self.is_s3:
            without_scheme = self.root[len("s3://") :]
            self.bucket, _, prefix = without_scheme.partition("/")
            self.prefix = prefix.strip("/")
            if not self.bucket:
                raise ValueError(f"Malformed S3 root {root!r}; expected s3://<bucket>[/<prefix>]")
            import boto3  # imported lazily so local runs need no AWS SDK

            self._client = boto3.client("s3")
        else:
            self.base = Path(self.root)

    # -- addressing ---------------------------------------------------------
    def _s3_key(self, key: str) -> str:
        return f"{self.prefix}/{key}" if self.prefix else key

    def uri(self, key: str) -> str:
        if self.is_s3:
            return f"s3://{self.bucket}/{self._s3_key(key)}"
        return str(self.base / key)

    # -- operations ---------------------------------------------------------
    def exists(self, key: str) -> bool:
        if self.is_s3:
            from botocore.exceptions import ClientError

            try:
                self._client.head_object(Bucket=self.bucket, Key=self._s3_key(key))
                return True
            except ClientError as exc:
                if exc.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
                    return False
                raise
        return (self.base / key).exists()

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        if self.is_s3:
            self._client.put_object(
                Bucket=self.bucket, Key=self._s3_key(key), Body=data, ContentType=content_type
            )
        else:
            path = self.base / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        logger.info("wrote %s (%d bytes)", self.uri(key), len(data))
        return self.uri(key)

    def put_json(self, key: str, payload: Any) -> str:
        text = payload if isinstance(payload, str) else json.dumps(payload, indent=2, default=str)
        return self.put_bytes(key, text.encode("utf-8"), "application/json")

    def put_file(self, key: str, path: Path) -> str:
        if self.is_s3:
            self._client.upload_file(str(path), self.bucket, self._s3_key(key))
            logger.info("uploaded %s -> %s", path, self.uri(key))
            return self.uri(key)
        destination = self.base / key
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, destination)
        return self.uri(key)

    def list_keys(self, prefix: str) -> list[str]:
        """Every key under a prefix, relative to the storage root."""
        if self.is_s3:
            full = self._s3_key(prefix)
            paginator = self._client.get_paginator("list_objects_v2")
            keys: list[str] = []
            for page in paginator.paginate(Bucket=self.bucket, Prefix=full):
                for item in page.get("Contents", []):
                    key = item["Key"]
                    keys.append(key[len(self.prefix) + 1 :] if self.prefix else key)
            return sorted(keys)

        base = self.base / prefix
        if not base.exists():
            return []
        return sorted(
            str(p.relative_to(self.base)) for p in base.rglob("*") if p.is_file()
        )

    def get_bytes(self, key: str) -> Optional[bytes]:
        """Return the object's bytes, or None when it does not exist."""
        if self.is_s3:
            from botocore.exceptions import ClientError

            try:
                return self._client.get_object(Bucket=self.bucket, Key=self._s3_key(key))[
                    "Body"
                ].read()
            except ClientError as exc:
                if exc.response["Error"]["Code"] in ("404", "NoSuchKey"):
                    return None
                raise
        path = self.base / key
        return path.read_bytes() if path.exists() else None
