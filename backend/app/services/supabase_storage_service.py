"""
SupabaseStorageService: file storage in a private Supabase Storage bucket.

Requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY (server-only; bypasses RLS) and uses
SUPABASE_STORAGE_BUCKET (default ``uploads``), which must be private. Download links are
signed and short-lived. Key layout matches the other backends (see r2_service.py).
"""

import logging

from supabase import Client as SupabaseClient
from supabase import create_client

from app.config import get_settings
from app.services.storage import DOWNLOAD_URL_TTL_SECONDS

logger = logging.getLogger(__name__)

# Storage list and remove calls page at most this many entries.
_PAGE = 1000


class SupabaseStorageService:
    """Storage backed by one private Supabase Storage bucket."""

    def __init__(self, client: SupabaseClient | None = None) -> None:
        settings = get_settings()
        if client is None:
            if not (settings.supabase_url and settings.supabase_service_role_key):
                raise ValueError(
                    "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required when "
                    "STORAGE_BACKEND=supabase"
                )
            client = create_client(settings.supabase_url, settings.supabase_service_role_key)
        self._bucket_name = settings.supabase_storage_bucket
        self._base = settings.supabase_url.rstrip("/")
        self._client = client

    @property
    def _bucket(self):
        return self._client.storage.from_(self._bucket_name)

    def upload(self, key: str, data: bytes, content_type: str) -> str:
        """Upload bytes and return the object's API URL.

        The URL is an identifier only (the bucket is private); use get_presigned_url for
        a time-limited link.
        """
        self._bucket.upload(
            path=key,
            file=data,
            file_options={"content-type": content_type, "upsert": "true"},
        )
        return f"{self._base}/storage/v1/object/{self._bucket_name}/{key}"

    def delete(self, key: str) -> None:
        """Delete an object. Removing a missing key is not an error in Supabase."""
        self._bucket.remove([key])

    def list_keys(self, prefix: str) -> list[str]:
        """List every object key under ``prefix`` (a folder path ending in ``/``), recursively."""
        folder = prefix.rstrip("/")
        keys: list[str] = []
        offset = 0
        while True:
            entries = self._bucket.list(folder, {"limit": _PAGE, "offset": offset})
            for entry in entries:
                path = f"{folder}/{entry['name']}"
                # Folders are synthesized from key paths and have no id.
                if entry.get("id") is None:
                    keys.extend(self.list_keys(path + "/"))
                else:
                    keys.append(path)
            if len(entries) < _PAGE:
                return keys
            offset += _PAGE

    def delete_prefix(self, prefix: str) -> int:
        """Delete every object under ``prefix``. Returns the number deleted."""
        keys = self.list_keys(prefix)
        for i in range(0, len(keys), _PAGE):
            self._bucket.remove(keys[i : i + _PAGE])
        return len(keys)

    def get_presigned_url(self, key: str, expires_in: int = DOWNLOAD_URL_TTL_SECONDS) -> str:
        """Return a signed read URL valid for ``expires_in`` seconds."""
        result = self._bucket.create_signed_url(key, expires_in)
        url = result.get("signedURL") or result.get("signedUrl")
        if not url:
            raise RuntimeError(f"Failed to generate signed URL for key={key}")
        return url

    def exists(self, key: str) -> bool:
        return bool(self._bucket.exists(key))
