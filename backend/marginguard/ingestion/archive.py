"""Private S3 archive for original CSV uploads.

The bucket must be provisioned by reviewed IaC with Block Public Access, encryption,
versioning, TLS-only access and a lifecycle/retention policy. This adapter creates
objects only; it never creates buckets or changes bucket policy.
"""
from __future__ import annotations

import re
from typing import Any

from .errors import RepositoryError


class S3RawUploadArchive:
    def __init__(self, client: Any, bucket: str, kms_key_id: str | None = None) -> None:
        if not bucket or not bucket.strip():
            raise ValueError("S3 archive bucket is required")
        self._client = client
        self._bucket = bucket
        self._kms_key_id = kms_key_id

    def archive(self, tenant_id: str, batch_id: str, payload: bytes, sha256: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", tenant_id):
            raise ValueError("invalid tenant identifier for archive key")
        if not re.fullmatch(r"[a-f0-9]{64}", sha256):
            raise ValueError("invalid upload SHA-256")
        key = f"tenants/{tenant_id}/imports/{batch_id}/{sha256}.csv"
        request = {
            "Bucket": self._bucket,
            "Key": key,
            "Body": payload,
            "ContentType": "text/csv",
            "ContentDisposition": 'attachment; filename="source-import.csv"',
            "Metadata": {"sha256": sha256, "import-batch-id": batch_id},
            "ServerSideEncryption": "aws:kms" if self._kms_key_id else "AES256",
        }
        if self._kms_key_id:
            request["SSEKMSKeyId"] = self._kms_key_id
        try:
            self._client.put_object(**request)
        except Exception as exc:
            raise RepositoryError("private source upload archive failed") from exc
        return f"s3://{self._bucket}/{key}"
