"""
AzureBlobService: Azure Blob Storage via azure-storage-blob and DefaultAzureCredential.

Authentication is Entra ID only, because the storage account has shared key access
disabled: a managed identity in Azure (AZURE_CLIENT_ID selects a user-assigned one),
the developer's ``az login`` locally. The container is private, so download links are
user delegation SAS URLs, the only SAS kind that can be signed without an account key.

Key layout matches the other backends (see r2_service.py).
"""

import logging
from datetime import UTC, datetime, timedelta

from azure.core.exceptions import ResourceNotFoundError
from azure.identity import DefaultAzureCredential
from azure.storage.blob import (
    BlobSasPermissions,
    BlobServiceClient,
    ContentSettings,
    generate_blob_sas,
)

from app.config import get_settings

logger = logging.getLogger(__name__)

DOWNLOAD_URL_TTL_SECONDS = 15 * 60
# Blob batch requests accept at most 256 sub-requests.
_BATCH_LIMIT = 256
# SAS start is backdated so a client clock slightly ahead of Azure still accepts the link.
_CLOCK_SKEW = timedelta(minutes=5)


class AzureBlobService:
    """Thin wrapper around the Azure Blob SDK for a single private container."""

    def __init__(self, service_client: BlobServiceClient | None = None) -> None:
        settings = get_settings()
        if service_client is None:
            if not settings.azure_storage_account_url:
                raise ValueError("AZURE_STORAGE_ACCOUNT_URL is required when STORAGE_BACKEND=azure")
            credential = DefaultAzureCredential(
                managed_identity_client_id=settings.azure_client_id or None
            )
            service_client = BlobServiceClient(
                settings.azure_storage_account_url, credential=credential
            )
        self._service = service_client
        self._container_name = settings.azure_storage_container
        self._container = service_client.get_container_client(self._container_name)

    def upload(self, key: str, data: bytes, content_type: str) -> str:
        """Upload bytes and return the blob URL.

        The URL is not directly readable (the container is private); it identifies the
        object. Use get_download_url for a time-limited link.
        """
        blob = self._container.get_blob_client(key)
        blob.upload_blob(
            data,
            overwrite=True,
            content_settings=ContentSettings(content_type=content_type),
        )
        return blob.url

    def delete(self, key: str) -> None:
        """Delete a blob and its snapshots. Silently ignores 404."""
        try:
            self._container.delete_blob(key, delete_snapshots="include")
        except ResourceNotFoundError:
            pass

    def list_keys(self, prefix: str) -> list[str]:
        """List every blob name under ``prefix`` (the SDK pager follows continuation)."""
        return [blob.name for blob in self._container.list_blobs(name_starts_with=prefix)]

    def delete_prefix(self, prefix: str) -> int:
        """Delete every blob under ``prefix``. Returns the number deleted."""
        keys = self.list_keys(prefix)
        for i in range(0, len(keys), _BATCH_LIMIT):
            self._container.delete_blobs(*keys[i : i + _BATCH_LIMIT], delete_snapshots="include")
        return len(keys)

    def get_download_url(self, key: str, expires_in: int = DOWNLOAD_URL_TTL_SECONDS) -> str:
        """Return a read-only user delegation SAS URL, valid for ``expires_in`` seconds."""
        now = datetime.now(UTC)
        start = now - _CLOCK_SKEW
        expiry = now + timedelta(seconds=expires_in)
        delegation_key = self._service.get_user_delegation_key(
            key_start_time=start, key_expiry_time=expiry
        )
        sas = generate_blob_sas(
            account_name=self._service.account_name or "",
            container_name=self._container_name,
            blob_name=key,
            user_delegation_key=delegation_key,
            permission=BlobSasPermissions(read=True),
            start=start,
            expiry=expiry,
            protocol="https",
        )
        return f"{self._container.get_blob_client(key).url}?{sas}"

    def get_presigned_url(self, key: str, expires_in: int = DOWNLOAD_URL_TTL_SECONDS) -> str:
        """Alias for parity with the R2/S3/Supabase services."""
        return self.get_download_url(key, expires_in)

    def exists(self, key: str) -> bool:
        return bool(self._container.get_blob_client(key).exists())
