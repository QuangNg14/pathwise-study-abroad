"""AzureBlobService and the STORAGE_BACKEND=azure factory branch, with the Azure SDK mocked."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

import pytest
from azure.core.exceptions import ResourceNotFoundError
from azure.storage.blob import UserDelegationKey

from app.services import azure_blob_service, storage
from app.services.azure_blob_service import DOWNLOAD_URL_TTL_SECONDS, AzureBlobService

ACCOUNT_URL = "https://stdevtest.blob.core.windows.net"


def _settings(**overrides: str) -> SimpleNamespace:
    values = {
        "storage_backend": "azure",
        "azure_storage_account_url": ACCOUNT_URL,
        "azure_storage_container": "uploads",
        "azure_client_id": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _delegation_key() -> UserDelegationKey:
    key = UserDelegationKey()
    key.signed_oid = "00000000-0000-0000-0000-000000000001"
    key.signed_tid = "00000000-0000-0000-0000-000000000002"
    key.signed_start = "2026-01-01T00:00:00Z"
    key.signed_expiry = "2026-01-01T01:00:00Z"
    key.signed_service = "b"
    key.signed_version = "2025-01-05"
    key.value = "dGVzdC1rZXktbm90LWEtc2VjcmV0"  # gitleaks:allow (fake test value)
    return key


@pytest.fixture
def service_client() -> MagicMock:
    client = MagicMock()
    client.account_name = "stdevtest"
    container = client.get_container_client.return_value

    def _blob(key: str) -> MagicMock:
        blob = MagicMock()
        blob.url = f"{ACCOUNT_URL}/uploads/{key}"
        return blob

    container.get_blob_client.side_effect = _blob
    client.get_user_delegation_key.return_value = _delegation_key()
    return client


@pytest.fixture
def svc(service_client: MagicMock) -> AzureBlobService:
    with patch.object(azure_blob_service, "get_settings", return_value=_settings()):
        return AzureBlobService(service_client=service_client)


def test_upload_sets_content_type_and_returns_blob_url(
    svc: AzureBlobService, service_client: MagicMock
) -> None:
    container = service_client.get_container_client.return_value
    blob = MagicMock(url=f"{ACCOUNT_URL}/uploads/resumes/uploads/u/r.pdf")
    container.get_blob_client.side_effect = None
    container.get_blob_client.return_value = blob

    url = svc.upload("resumes/uploads/u/r.pdf", b"%PDF", "application/pdf")

    service_client.get_container_client.assert_called_once_with("uploads")
    container.get_blob_client.assert_called_once_with("resumes/uploads/u/r.pdf")
    _, kwargs = blob.upload_blob.call_args
    assert blob.upload_blob.call_args.args == (b"%PDF",)
    assert kwargs["overwrite"] is True
    assert kwargs["content_settings"].content_type == "application/pdf"
    assert url == f"{ACCOUNT_URL}/uploads/resumes/uploads/u/r.pdf"


def test_delete_ignores_missing_blob(svc: AzureBlobService, service_client: MagicMock) -> None:
    container = service_client.get_container_client.return_value
    container.delete_blob.side_effect = ResourceNotFoundError("gone")

    svc.delete("missing.pdf")

    container.delete_blob.assert_called_once_with("missing.pdf", delete_snapshots="include")


def test_delete_prefix_batches_at_256(svc: AzureBlobService, service_client: MagicMock) -> None:
    container = service_client.get_container_client.return_value
    names = [f"resumes/uploads/u/{i}.pdf" for i in range(300)]
    container.list_blobs.return_value = [SimpleNamespace(name=n) for n in names]

    deleted = svc.delete_prefix("resumes/uploads/u/")

    assert deleted == 300
    container.list_blobs.assert_called_once_with(name_starts_with="resumes/uploads/u/")
    batches = [c.args for c in container.delete_blobs.call_args_list]
    assert [len(b) for b in batches] == [256, 44]
    assert list(batches[0] + batches[1]) == names


def test_get_download_url_is_read_only_user_delegation_sas(
    svc: AzureBlobService, service_client: MagicMock
) -> None:
    before = datetime.now(UTC)
    url = svc.get_download_url("samples/qa-candidate.pdf")

    _, kwargs = service_client.get_user_delegation_key.call_args
    assert kwargs["key_expiry_time"] - before <= timedelta(seconds=DOWNLOAD_URL_TTL_SECONDS + 5)
    assert kwargs["key_expiry_time"] - before >= timedelta(seconds=DOWNLOAD_URL_TTL_SECONDS - 5)

    parsed = urlparse(url)
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == (
        f"{ACCOUNT_URL}/uploads/samples/qa-candidate.pdf"
    )
    query = parse_qs(parsed.query)
    assert query["sp"] == ["r"]
    assert query["spr"] == ["https"]
    assert query["skoid"] == ["00000000-0000-0000-0000-000000000001"]
    assert "sig" in query
    expiry = datetime.strptime(query["se"][0], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    assert expiry - before <= timedelta(minutes=15, seconds=5)


def test_default_ttl_is_fifteen_minutes() -> None:
    assert DOWNLOAD_URL_TTL_SECONDS == 900


def test_constructor_uses_default_credential_with_user_assigned_identity() -> None:
    settings = _settings(azure_client_id="11111111-2222-3333-4444-555555555555")
    with (
        patch.object(azure_blob_service, "get_settings", return_value=settings),
        patch.object(azure_blob_service, "DefaultAzureCredential") as cred,
        patch.object(azure_blob_service, "BlobServiceClient") as bsc,
    ):
        AzureBlobService()

    cred.assert_called_once_with(managed_identity_client_id="11111111-2222-3333-4444-555555555555")
    bsc.assert_called_once_with(ACCOUNT_URL, credential=cred.return_value)


def test_constructor_without_client_id_uses_credential_chain() -> None:
    with (
        patch.object(azure_blob_service, "get_settings", return_value=_settings()),
        patch.object(azure_blob_service, "DefaultAzureCredential") as cred,
        patch.object(azure_blob_service, "BlobServiceClient"),
    ):
        AzureBlobService()

    cred.assert_called_once_with(managed_identity_client_id=None)


def test_constructor_requires_account_url() -> None:
    with (
        patch.object(
            azure_blob_service, "get_settings", return_value=_settings(azure_storage_account_url="")
        ),
        pytest.raises(ValueError, match="AZURE_STORAGE_ACCOUNT_URL"),
    ):
        AzureBlobService()


def test_factory_selects_azure_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(storage, "_storage", None)
    sentinel = object()
    with (
        patch.object(storage, "get_settings", return_value=_settings()),
        patch.object(azure_blob_service, "AzureBlobService", return_value=sentinel),
    ):
        assert storage.get_storage() is sentinel
    monkeypatch.setattr(storage, "_storage", None)
