"""Storage facade helpers, the Supabase Storage backend and private-by-default upload URLs."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services import r2_service, storage, supabase_storage_service
from app.services.storage import DOWNLOAD_URL_TTL_SECONDS
from app.services.supabase_storage_service import SupabaseStorageService

BASE = "https://proj.supabase.co"


def _settings(**overrides) -> SimpleNamespace:
    values = {
        "storage_backend": "supabase",
        "supabase_url": BASE,
        "supabase_service_role_key": "service-role",
        "supabase_storage_bucket": "uploads",
        "r2_bucket_name": "",
        "r2_account_id": "",
        "aws_s3_bucket": "",
        "azure_storage_account_url": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


# ── facade helpers ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, True),
        ({"supabase_service_role_key": ""}, False),
        ({"storage_backend": "r2"}, False),
        ({"storage_backend": "r2", "r2_bucket_name": "b", "r2_account_id": "a"}, True),
        ({"storage_backend": "azure", "azure_storage_account_url": "https://x"}, True),
        ({"storage_backend": "none"}, False),
    ],
)
def test_storage_configured(overrides, expected) -> None:
    with patch.object(storage, "get_settings", return_value=_settings(**overrides)):
        assert storage.storage_configured() is expected


def test_user_file_prefixes_cover_uploads_and_contributions() -> None:
    assert storage.user_file_prefixes("u1") == ["resumes/uploads/u1/", "contributions/u1/"]


def test_list_user_files_signs_every_key() -> None:
    backend = MagicMock()
    backend.list_keys.side_effect = lambda p: [f"{p}a.pdf"]
    backend.get_presigned_url.side_effect = lambda k: f"signed:{k}"
    with (
        patch.object(storage, "get_settings", return_value=_settings()),
        patch.object(storage, "get_storage", return_value=backend),
    ):
        files = storage.list_user_files("u1")
    assert files == [
        {"key": "resumes/uploads/u1/a.pdf", "download_url": "signed:resumes/uploads/u1/a.pdf"},
        {"key": "contributions/u1/a.pdf", "download_url": "signed:contributions/u1/a.pdf"},
    ]


def test_list_user_files_is_empty_without_storage() -> None:
    with (
        patch.object(storage, "get_settings", return_value=_settings(storage_backend="none")),
        patch.object(storage, "get_storage") as get,
    ):
        assert storage.list_user_files("u1") == []
    get.assert_not_called()


# ── Supabase backend ─────────────────────────────────────────────────────────


@pytest.fixture
def supa():
    client = MagicMock()
    bucket = client.storage.from_.return_value
    with patch.object(supabase_storage_service, "get_settings", return_value=_settings()):
        yield SupabaseStorageService(client=client), bucket, client


def test_supabase_requires_url_and_key() -> None:
    with (
        patch.object(
            supabase_storage_service,
            "get_settings",
            return_value=_settings(supabase_service_role_key=""),
        ),
        pytest.raises(ValueError, match="SUPABASE_SERVICE_ROLE_KEY"),
    ):
        SupabaseStorageService()


def test_supabase_upload_returns_identifier_not_public_url(supa) -> None:
    svc, bucket, client = supa
    url = svc.upload("resumes/uploads/u1/a.pdf", b"%PDF", "application/pdf")
    assert url == f"{BASE}/storage/v1/object/uploads/resumes/uploads/u1/a.pdf"
    client.storage.from_.assert_called_with("uploads")
    kwargs = bucket.upload.call_args.kwargs
    assert kwargs["file_options"]["content-type"] == "application/pdf"
    bucket.get_public_url.assert_not_called()


def test_supabase_signed_url_defaults_to_short_ttl(supa) -> None:
    svc, bucket, _ = supa
    bucket.create_signed_url.return_value = {"signedURL": "https://signed", "signedUrl": None}
    assert svc.get_presigned_url("k") == "https://signed"
    bucket.create_signed_url.assert_called_with("k", DOWNLOAD_URL_TTL_SECONDS)
    assert DOWNLOAD_URL_TTL_SECONDS <= 15 * 60


def test_supabase_signed_url_failure_raises(supa) -> None:
    svc, bucket, _ = supa
    bucket.create_signed_url.return_value = {"signedURL": None, "signedUrl": None}
    with pytest.raises(RuntimeError):
        svc.get_presigned_url("k")


def test_supabase_list_keys_recurses_and_pages(supa, monkeypatch) -> None:
    svc, bucket, _ = supa
    monkeypatch.setattr(supabase_storage_service, "_PAGE", 2)
    pages = {
        ("contributions/u1", 0): [{"name": "a.png", "id": "1"}, {"name": "sub", "id": None}],
        ("contributions/u1", 2): [{"name": "b.eml", "id": "2"}],
        ("contributions/u1/sub", 0): [{"name": "c.pdf", "id": "3"}],
    }
    bucket.list.side_effect = lambda path, opts: pages[(path, opts["offset"])]
    assert svc.list_keys("contributions/u1/") == [
        "contributions/u1/a.png",
        "contributions/u1/sub/c.pdf",
        "contributions/u1/b.eml",
    ]


def test_supabase_delete_prefix_removes_in_batches(supa, monkeypatch) -> None:
    svc, bucket, _ = supa
    monkeypatch.setattr(svc, "list_keys", lambda _p: ["a", "b", "c"])
    monkeypatch.setattr(supabase_storage_service, "_PAGE", 2)
    assert svc.delete_prefix("p/") == 3
    assert [c.args[0] for c in bucket.remove.call_args_list] == [["a", "b"], ["c"]]


def test_factory_builds_supabase_backend(monkeypatch) -> None:
    monkeypatch.setattr(storage, "_storage", None)
    with (
        patch.object(storage, "get_settings", return_value=_settings()),
        patch.object(supabase_storage_service, "get_settings", return_value=_settings()),
        patch.object(supabase_storage_service, "create_client") as create,
    ):
        backend = storage.get_storage()
    assert isinstance(backend, SupabaseStorageService)
    create.assert_called_once_with(BASE, "service-role")
    monkeypatch.setattr(storage, "_storage", None)


# ── R2: no long-lived links persisted ────────────────────────────────────────


def test_r2_upload_without_public_base_returns_unsigned_identifier() -> None:
    settings = SimpleNamespace(
        r2_bucket_name="bkt",
        r2_public_url="",
        r2_account_id="acct",
        r2_access_key_id="id",
        r2_secret_access_key="secret",
        storage_key_prefix="",
    )
    with patch.object(r2_service, "get_settings", return_value=settings):
        svc = r2_service.R2Service()
    svc._client = MagicMock()
    svc._client.meta.endpoint_url = "https://acct.r2.cloudflarestorage.com"
    url = svc.upload("resumes/uploads/u1/a.pdf", b"%PDF", "application/pdf")
    assert url == "https://acct.r2.cloudflarestorage.com/bkt/resumes/uploads/u1/a.pdf"
    svc._client.generate_presigned_url.assert_not_called()


def _r2(prefix: str = "") -> r2_service.R2Service:
    settings = SimpleNamespace(
        r2_bucket_name="bkt",
        r2_public_url="",
        r2_account_id="acct",
        r2_access_key_id="id",
        r2_secret_access_key="secret",
        storage_key_prefix=prefix,
    )
    with patch.object(r2_service, "get_settings", return_value=settings):
        svc = r2_service.R2Service()
    svc._client = MagicMock()
    svc._client.meta.endpoint_url = "https://acct.r2.cloudflarestorage.com"
    return svc


def test_r2_key_prefix_namespaces_every_operation() -> None:
    svc = _r2("dev")
    url = svc.upload("resumes/uploads/u1/a.pdf", b"%PDF", "application/pdf")
    assert url == "https://acct.r2.cloudflarestorage.com/bkt/dev/resumes/uploads/u1/a.pdf"
    assert svc._client.put_object.call_args.kwargs["Key"] == "dev/resumes/uploads/u1/a.pdf"

    svc.get_presigned_url("k.pdf")
    assert svc._client.generate_presigned_url.call_args.kwargs["Params"]["Key"] == "dev/k.pdf"
    svc.delete("k.pdf")
    svc._client.delete_object.assert_called_with(Bucket="bkt", Key="dev/k.pdf")

    svc._client.list_objects_v2.return_value = {
        "Contents": [{"Key": "dev/contributions/u1/a.png", "Size": 3}],
        "IsTruncated": False,
    }
    assert svc.list_keys("contributions/u1/") == ["contributions/u1/a.png"]
    assert svc._client.list_objects_v2.call_args.kwargs["Prefix"] == "dev/contributions/u1/"
    assert svc.delete_prefix("contributions/u1/") == 1
    deleted = svc._client.delete_objects.call_args.kwargs["Delete"]["Objects"]
    assert deleted == [{"Key": "dev/contributions/u1/a.png"}]


def test_r2_bucket_bytes_counts_all_prefixes() -> None:
    svc = _r2("dev/")
    svc._client.list_objects_v2.side_effect = [
        {"Contents": [{"Key": "a", "Size": 5}], "IsTruncated": True, "NextContinuationToken": "t"},
        {"Contents": [{"Key": "dev/b", "Size": 7}], "IsTruncated": False},
    ]
    assert svc.bucket_bytes() == 12
    assert svc._client.list_objects_v2.call_args_list[0].kwargs["Prefix"] == ""


# ── R2 free-tier upload guard ────────────────────────────────────────────────


def _guard_settings(**overrides) -> SimpleNamespace:
    values = {
        "storage_backend": "r2",
        "r2_bucket_name": "bkt",
        "r2_account_id": "acct",
        "r2_max_class_a_ops": 1_000_000,
        "r2_max_storage_gb": 10.0,
        "aws_s3_bucket": "",
        "supabase_url": "",
        "supabase_service_role_key": "",
        "azure_storage_account_url": "",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.fixture
def guard(monkeypatch):
    from app.services import usage_service

    usage = MagicMock()
    usage.monthly_totals = AsyncMock(return_value={"r2": {"class_a_ops": 10}})
    usage.alert_limit_reached = AsyncMock()
    monkeypatch.setattr(usage_service, "UsageService", lambda _db: usage)
    monkeypatch.setattr(storage, "_bucket_size", None)
    backend = MagicMock()
    backend.bucket_bytes.return_value = 1024**3
    monkeypatch.setattr(storage, "get_storage", lambda: backend)
    return usage, backend


async def test_upload_guard_allows_under_limits(guard) -> None:
    usage, _ = guard
    with patch.object(storage, "get_settings", return_value=_guard_settings()):
        await storage.ensure_upload_capacity(MagicMock(), 1000)
    usage.alert_limit_reached.assert_not_called()


@pytest.mark.parametrize(
    ("class_a", "stored_gb"),
    [(1_000_000, 1), (10, 10)],
)
async def test_upload_guard_rejects_and_alerts_at_limit(guard, class_a, stored_gb) -> None:
    from fastapi import HTTPException

    usage, backend = guard
    usage.monthly_totals.return_value = {"r2": {"class_a_ops": class_a}}
    backend.bucket_bytes.return_value = stored_gb * 1024**3
    with (
        patch.object(storage, "get_settings", return_value=_guard_settings()),
        pytest.raises(HTTPException) as exc,
    ):
        await storage.ensure_upload_capacity(MagicMock(), 1)
    assert exc.value.status_code == 507
    assert exc.value.detail == storage.STORAGE_FULL_DETAIL
    usage.alert_limit_reached.assert_awaited_once()


async def test_upload_guard_caches_bucket_size_and_fails_open(guard) -> None:
    usage, backend = guard
    with patch.object(storage, "get_settings", return_value=_guard_settings()):
        await storage.ensure_upload_capacity(MagicMock(), 1)
        await storage.ensure_upload_capacity(MagicMock(), 1)
        assert backend.bucket_bytes.call_count == 1

        storage._bucket_size = None
        backend.bucket_bytes.side_effect = RuntimeError("list failed")
        await storage.ensure_upload_capacity(MagicMock(), 1)
    usage.alert_limit_reached.assert_not_called()


async def test_upload_guard_skips_other_backends(guard) -> None:
    usage, _ = guard
    with patch.object(
        storage, "get_settings", return_value=_guard_settings(storage_backend="azure")
    ):
        await storage.ensure_upload_capacity(MagicMock(), 10**12)
    usage.monthly_totals.assert_not_called()
