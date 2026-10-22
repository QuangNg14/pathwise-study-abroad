"""
Unified storage facade — selects the active backend based on STORAGE_BACKEND env var.

Supported backends:
  - "r2"       Cloudflare R2 (default, zero egress fees)
  - "s3"       AWS S3
  - "supabase" Supabase Storage (via supabase-py SDK)
  - "azure"    Azure Blob Storage (Entra ID auth, used by the dev environment)

Every backend is private: ``upload`` returns an identifier, not a readable link, and
``get_presigned_url`` issues a short-lived read link on demand.
"""

import asyncio
import logging
import time
import uuid

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings

logger = logging.getLogger(__name__)

# Default lifetime of signed download links across all backends.
DOWNLOAD_URL_TTL_SECONDS = 15 * 60

STORAGE_FULL_DETAIL = (
    "File uploads are temporarily paused because storage has reached its monthly limit. "
    "Please try again later."
)
# Measuring the bucket is a LIST (Class A) per 1,000 objects, so the size is cached.
_BUCKET_SIZE_TTL_SECONDS = 60 * 60
_bucket_size: tuple[float, int] | None = None

_storage = None


def storage_configured() -> bool:
    """True when the selected backend has the settings it needs to store files."""
    s = get_settings()
    return bool(
        {
            "r2": s.r2_bucket_name and s.r2_account_id,
            "s3": s.aws_s3_bucket,
            "supabase": s.supabase_url and s.supabase_service_role_key,
            "azure": s.azure_storage_account_url,
        }.get(s.storage_backend)
    )


def user_file_prefixes(user_id: uuid.UUID | str) -> list[str]:
    """Every object prefix holding files a user uploaded (resume originals, contribution proof)."""
    return [f"resumes/uploads/{user_id}/", f"contributions/{user_id}/"]


def list_user_files(user_id: uuid.UUID | str) -> list[dict[str, str]]:
    """Keys of a user's stored files with short-lived download links (personal data export)."""
    if not storage_configured():
        return []
    storage = get_storage()
    if not hasattr(storage, "list_keys"):
        return []
    return [
        {"key": key, "download_url": storage.get_presigned_url(key)}
        for prefix in user_file_prefixes(user_id)
        for key in storage.list_keys(prefix)
    ]


def _cached_bucket_bytes() -> int | None:
    """Total bytes in the R2 bucket (all prefixes; the free tier is per account), cached."""
    global _bucket_size
    now = time.monotonic()
    if _bucket_size is not None and now - _bucket_size[0] < _BUCKET_SIZE_TTL_SECONDS:
        return _bucket_size[1]
    try:
        size = get_storage().bucket_bytes()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not measure R2 bucket size: %s", exc)
        return None
    _bucket_size = (now, size)
    return size


async def ensure_upload_capacity(db: AsyncSession, incoming_bytes: int) -> None:
    """Reject a new upload (HTTP 507) once R2 usage reaches the configured free-tier limits.

    Only writes are blocked: reads use locally signed URLs and keep working. Admins are
    alerted through the usage alert channels when an upload is refused.
    """
    s = get_settings()
    if s.storage_backend != "r2" or not storage_configured():
        return

    from app.services.usage_service import UsageService

    usage = UsageService(db)
    totals = await usage.monthly_totals()
    class_a = totals["r2"]["class_a_ops"]
    limit_bytes = int(s.r2_max_storage_gb * 1024**3)
    stored = await asyncio.to_thread(_cached_bucket_bytes)

    reason = None
    if class_a >= s.r2_max_class_a_ops:
        reason = f"R2 Class A ops {class_a:,} reached the {s.r2_max_class_a_ops:,}/month limit"
    elif stored is not None and stored + incoming_bytes > limit_bytes:
        reason = f"R2 storage {stored / 1024**3:.2f} GB reached the {s.r2_max_storage_gb} GB limit"
    if reason is None:
        return

    await usage.alert_limit_reached("r2_uploads_blocked", f"{reason}; new uploads are rejected")
    raise HTTPException(status_code=507, detail=STORAGE_FULL_DETAIL)


def get_storage():
    """Return the active storage service singleton."""
    global _storage
    if _storage is not None:
        return _storage

    settings = get_settings()
    backend = settings.storage_backend

    if backend == "s3":
        from app.services.s3_service import S3Service

        _storage = S3Service()
        logger.info("Storage backend: AWS S3 (bucket=%s)", settings.aws_s3_bucket)
    elif backend == "supabase":
        from app.services.supabase_storage_service import SupabaseStorageService

        _storage = SupabaseStorageService()
        logger.info("Storage backend: Supabase Storage")
    elif backend == "azure":
        from app.services.azure_blob_service import AzureBlobService

        _storage = AzureBlobService()
        logger.info("Storage backend: Azure Blob (container=%s)", settings.azure_storage_container)
    else:
        from app.services.r2_service import R2Service

        _storage = R2Service()
        logger.info("Storage backend: Cloudflare R2 (bucket=%s)", settings.r2_bucket_name)

    return _storage
