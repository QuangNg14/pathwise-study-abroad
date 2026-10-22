"""
S3Service — AWS S3 file storage via boto3.

Mirrors R2Service's interface so the two can be swapped via STORAGE_BACKEND env var.
S3 charges egress fees unlike R2, but offers broader region coverage and better
enterprise integrations.

Key layout:
  resumes/uploads/{user_id}/{resume_id}.{ext}   — uploaded originals (PDF/DOCX)
  resumes/exports/{user_id}/{resume_id}.pdf      — compiled export PDFs
  examples/{track}/{slug}.pdf                    — example resume library
"""

import logging
from io import BytesIO

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import get_settings
from app.services.storage import DOWNLOAD_URL_TTL_SECONDS

logger = logging.getLogger(__name__)


class S3Service:
    """Thin wrapper around boto3 for AWS S3."""

    def __init__(self) -> None:
        settings = get_settings()
        self._bucket = settings.aws_s3_bucket
        self._public_base = settings.aws_s3_public_url.rstrip("/")
        self._client = boto3.client(
            "s3",
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=settings.aws_secret_access_key,
            region_name=settings.aws_region,
            config=Config(signature_version="s3v4"),
        )

    def upload(self, key: str, data: bytes, content_type: str) -> str:
        """Upload bytes to S3. Returns the public URL (or S3 API URL if no public base set)."""
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=BytesIO(data),
            ContentType=content_type,
        )
        if self._public_base:
            return f"{self._public_base}/{key}"
        return f"{self._client.meta.endpoint_url}/{self._bucket}/{key}"

    def delete(self, key: str) -> None:
        """Delete an object. Silently ignores 404."""
        try:
            self._client.delete_object(Bucket=self._bucket, Key=key)
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "NoSuchKey":
                raise

    def list_keys(self, prefix: str) -> list[str]:
        """List every object key under ``prefix``, following pagination.

        Needed for account deletion: the upload key embeds a random uuid
        (``resumes/uploads/<user_id>/<uuid>.<ext>``) that is not recoverable from
        the stored public URL, so the only way to find a user's files is to list
        their prefix.
        """
        keys: list[str] = []
        token: str | None = None
        while True:
            kwargs = {"Bucket": self._bucket, "Prefix": prefix}
            if token:
                kwargs["ContinuationToken"] = token
            resp = self._client.list_objects_v2(**kwargs)
            keys.extend(obj["Key"] for obj in resp.get("Contents", []))
            if not resp.get("IsTruncated"):
                return keys
            token = resp.get("NextContinuationToken")
            if not token:
                return keys

    def delete_prefix(self, prefix: str) -> int:
        """Delete every object under ``prefix``. Returns the number deleted."""
        keys = self.list_keys(prefix)
        for i in range(0, len(keys), 1000):
            batch = keys[i : i + 1000]
            self._client.delete_objects(
                Bucket=self._bucket,
                Delete={"Objects": [{"Key": k} for k in batch], "Quiet": True},
            )
        return len(keys)

    def get_presigned_url(self, key: str, expires_in: int = DOWNLOAD_URL_TTL_SECONDS) -> str:
        """Return a time-limited presigned URL."""
        return self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket, "Key": key},
            ExpiresIn=expires_in,
        )

    def exists(self, key: str) -> bool:
        try:
            self._client.head_object(Bucket=self._bucket, Key=key)
            return True
        except ClientError:
            return False
