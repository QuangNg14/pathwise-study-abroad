"""
R2Service — Cloudflare R2 file storage via boto3 (S3-compatible API).

R2 has zero egress fees, making it ~6x cheaper than S3 or Supabase Storage
for a read-heavy workload like resume previews.

Key layout:
  resumes/uploads/{user_id}/{resume_id}.{ext}   — uploaded originals (PDF/DOCX)
  resumes/exports/{user_id}/{resume_id}.pdf      — compiled export PDFs
  examples/{track}/{slug}.pdf                    — example resume library

STORAGE_KEY_PREFIX (e.g. ``dev/``) namespaces every key so another environment can share the
bucket without mixing data; callers always pass and receive unprefixed keys.
"""

import logging
from io import BytesIO

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import get_settings
from app.services.storage import DOWNLOAD_URL_TTL_SECONDS

logger = logging.getLogger(__name__)


class R2Service:
    """Thin wrapper around boto3 for Cloudflare R2."""

    def __init__(self) -> None:
        settings = get_settings()
        self._bucket = settings.r2_bucket_name
        self._public_base = settings.r2_public_url.rstrip("/")
        prefix = settings.storage_key_prefix.strip("/")
        self._prefix = f"{prefix}/" if prefix else ""
        self._client = boto3.client(
            "s3",
            endpoint_url=f"https://{settings.r2_account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=settings.r2_access_key_id,
            aws_secret_access_key=settings.r2_secret_access_key,
            config=Config(signature_version="s3v4"),
            region_name="auto",
        )

    def upload(self, key: str, data: bytes, content_type: str) -> str:
        """Upload bytes to R2. Returns the public URL (or S3 API URL if no public base set).

        Counts as 1 Class A operation. Callers in async context should follow with:
            await UsageService(db).track_r2_write(bytes_delta=len(data))
        """
        self._client.put_object(
            Bucket=self._bucket,
            Key=self._prefix + key,
            Body=BytesIO(data),
            ContentType=content_type,
        )
        if self._public_base:
            return f"{self._public_base}/{self._prefix}{key}"
        return f"{self._client.meta.endpoint_url}/{self._bucket}/{self._prefix}{key}"

    def delete(self, key: str) -> None:
        """Delete an object. Silently ignores 404."""
        try:
            self._client.delete_object(Bucket=self._bucket, Key=self._prefix + key)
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
        skip = len(self._prefix)
        return [obj["Key"][skip:] for obj in self._list_objects(self._prefix + prefix)]

    def bucket_bytes(self) -> int:
        """Total size of every object in the bucket, across all key prefixes."""
        return sum(obj["Size"] for obj in self._list_objects(""))

    def _list_objects(self, prefix: str) -> list[dict]:
        objects: list[dict] = []
        token: str | None = None
        while True:
            kwargs = {"Bucket": self._bucket, "Prefix": prefix}
            if token:
                kwargs["ContinuationToken"] = token
            resp = self._client.list_objects_v2(**kwargs)
            objects.extend(resp.get("Contents", []))
            if not resp.get("IsTruncated"):
                return objects
            token = resp.get("NextContinuationToken")
            if not token:
                return objects

    def delete_prefix(self, prefix: str) -> int:
        """Delete every object under ``prefix``. Returns the number deleted."""
        keys = self.list_keys(prefix)
        for i in range(0, len(keys), 1000):
            batch = keys[i : i + 1000]
            self._client.delete_objects(
                Bucket=self._bucket,
                Delete={"Objects": [{"Key": self._prefix + k} for k in batch], "Quiet": True},
            )
        return len(keys)

    def get_presigned_url(self, key: str, expires_in: int = DOWNLOAD_URL_TTL_SECONDS) -> str:
        """Return a time-limited presigned URL (useful for private buckets)."""
        return self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket, "Key": self._prefix + key},
            ExpiresIn=expires_in,
        )

    def exists(self, key: str) -> bool:
        try:
            self._client.head_object(Bucket=self._bucket, Key=self._prefix + key)
            return True
        except ClientError:
            return False
