"""Content-based upload validation: type sniffing, zip-bomb and page limits. DB-free."""

import io
import zipfile

import pytest
from fastapi import HTTPException, UploadFile

from app.services import upload_validation
from app.services.upload_validation import (
    DOCX_MIME,
    PDF_MIME,
    detect_email,
    detect_image,
    detect_resume,
    read_upload,
)

_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"\x00" * 32
_JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
_WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 32
_GIF = b"GIF89a" + b"\x00" * 32
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504


def _pdf(pages: int = 1, **save_options) -> bytes:
    import fitz

    doc = fitz.open()
    for n in range(pages):
        doc.new_page().insert_text((72, 72), f"Ada Lovelace page {n + 1}")
    data = doc.tobytes(**save_options)
    doc.close()
    return data


def _docx() -> bytes:
    import docx

    document = docx.Document()
    document.add_paragraph("Ada Lovelace - Software Engineer")
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def _rezip(base: bytes, extra: dict[str, bytes], *, replace: dict[str, bytes] | None = None):
    replace = replace or {}
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(base)) as src,
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst,
    ):
        for info in src.infolist():
            dst.writestr(info.filename, replace.get(info.filename, src.read(info.filename)))
        for name, data in extra.items():
            dst.writestr(name, data)
    return out.getvalue()


def _status(exc: pytest.ExceptionInfo[HTTPException]) -> int:
    return exc.value.status_code


# ── Resume sniffing ──────────────────────────────────────────────────────────


def test_real_pdf_is_detected() -> None:
    detected = detect_resume(_pdf(2))
    assert (detected.kind, detected.mime, detected.ext, detected.pages) == (
        "pdf",
        PDF_MIME,
        "pdf",
        2,
    )


def test_real_docx_is_detected() -> None:
    detected = detect_resume(_docx())
    assert (detected.kind, detected.mime, detected.ext) == ("docx", DOCX_MIME, "docx")


@pytest.mark.parametrize(
    "data", [_PNG, _JPEG, b"hello, I am a resume in plain text"], ids=["png", "jpeg", "text"]
)
def test_non_documents_are_rejected_as_unsupported(data: bytes) -> None:
    with pytest.raises(HTTPException) as exc:
        detect_resume(data)
    assert _status(exc) == 415
    assert exc.value.detail == upload_validation.UNSUPPORTED_RESUME


def test_legacy_doc_is_rejected() -> None:
    with pytest.raises(HTTPException) as exc:
        detect_resume(_OLE)
    assert _status(exc) == 415
    assert ".docx" in exc.value.detail


@pytest.mark.parametrize("data", [b"", b"   \n"])
def test_empty_file_is_rejected(data: bytes) -> None:
    with pytest.raises(HTTPException) as exc:
        detect_resume(data)
    assert _status(exc) == 422
    assert "empty" in exc.value.detail


def test_pdf_page_limit() -> None:
    assert detect_resume(_pdf(10)).pages == 10
    with pytest.raises(HTTPException) as exc:
        detect_resume(_pdf(11))
    assert _status(exc) == 422
    assert "at most 10 pages" in exc.value.detail


def test_truncated_pdf_is_rejected() -> None:
    data = _pdf()
    with pytest.raises(HTTPException) as exc:
        detect_resume(data[: data.rfind(b"%%EOF")])
    assert _status(exc) == 422
    assert exc.value.detail == upload_validation.DAMAGED_PDF


def test_garbage_pdf_is_rejected_without_internals() -> None:
    with pytest.raises(HTTPException) as exc:
        detect_resume(b"%PDF-1.7\nnot really a pdf\n%%EOF")
    assert _status(exc) == 422
    assert exc.value.detail == upload_validation.UNREADABLE_PDF


def test_password_protected_pdf_is_rejected() -> None:
    import fitz

    data = _pdf(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner")
    with pytest.raises(HTTPException) as exc:
        detect_resume(data)
    assert exc.value.detail == upload_validation.LOCKED_PDF


def test_docm_with_macro_project_is_rejected() -> None:
    with pytest.raises(HTTPException) as exc:
        detect_resume(_rezip(_docx(), {"word/vbaProject.bin": b"\x00macro"}))
    assert _status(exc) == 422
    assert exc.value.detail == upload_validation.MACRO_WORD


def test_macro_enabled_content_type_is_rejected() -> None:
    base = _docx()
    with zipfile.ZipFile(io.BytesIO(base)) as archive:
        types = archive.read("[Content_Types].xml").replace(
            b"wordprocessingml.document.main+xml",
            b"ms-word.document.macroEnabled.main+xml",
        )
    with pytest.raises(HTTPException) as exc:
        detect_resume(_rezip(base, {}, replace={"[Content_Types].xml": types}))
    assert exc.value.detail == upload_validation.MACRO_WORD


def test_zip_bomb_compression_ratio_is_rejected() -> None:
    bomb = _rezip(_docx(), {"word/media/filler.bin": b"\x00" * (5 * 1024 * 1024)})
    assert len(bomb) < 100_000
    with pytest.raises(HTTPException) as exc:
        detect_resume(bomb)
    assert _status(exc) == 422
    assert exc.value.detail == upload_validation.COMPLEX_DOCX


def test_zip_total_uncompressed_size_is_capped() -> None:
    # 1 MiB members stay under the per-entry ratio floor; the total cap still applies.
    chunk = b"\x00" * (1024 * 1024)
    big = _rezip(_docx(), {f"word/media/part{n}.bin": chunk for n in range(51)})
    with pytest.raises(HTTPException) as exc:
        detect_resume(big)
    assert _status(exc) == 413


def test_zip_entry_count_is_capped() -> None:
    many = _rezip(_docx(), {f"word/media/{n}.xml": b"x" for n in range(2001)})
    with pytest.raises(HTTPException) as exc:
        detect_resume(many)
    assert exc.value.detail == upload_validation.COMPLEX_DOCX


def test_zip_without_word_document_is_unsupported() -> None:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("[Content_Types].xml", b"<Types/>")
        archive.writestr("xl/workbook.xml", b"<workbook/>")
    with pytest.raises(HTTPException) as exc:
        detect_resume(out.getvalue())
    assert _status(exc) == 415


def test_corrupt_zip_is_rejected() -> None:
    with pytest.raises(HTTPException) as exc:
        detect_resume(b"PK\x03\x04" + b"\x00" * 64)
    assert _status(exc) == 422
    assert exc.value.detail == upload_validation.UNREADABLE_DOCX


# ── Proof files ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("data", "mime", "ext"),
    [(_PNG, "image/png", "png"), (_JPEG, "image/jpeg", "jpg"), (_WEBP, "image/webp", "webp")],
)
def test_images_are_detected(data: bytes, mime: str, ext: str) -> None:
    detected = detect_image(data)
    assert (detected.mime, detected.ext) == (mime, ext)


@pytest.mark.parametrize(
    "data", [_GIF, _pdf(), b"<svg onload=alert(1)></svg>"], ids=["gif", "pdf", "svg"]
)
def test_non_screenshot_images_are_rejected(data: bytes) -> None:
    with pytest.raises(HTTPException) as exc:
        detect_image(data)
    assert _status(exc) == 415


def test_email_text_is_accepted() -> None:
    raw = "From: Recruiter <jobs@google.com>\nSubject: Interview\n\nHi Ada, xin chào".encode()
    assert detect_email(raw).mime == "message/rfc822"


@pytest.mark.parametrize(
    "data",
    [_pdf(), _PNG, b"From: a\x00b", b"\xff\xfe\xfa bad utf8"],
    ids=["pdf", "png", "nul-byte", "not-utf8"],
)
def test_binary_email_files_are_rejected(data: bytes) -> None:
    with pytest.raises(HTTPException) as exc:
        detect_email(data)
    assert _status(exc) == 415


async def test_read_upload_enforces_cap_and_emptiness() -> None:
    ok = UploadFile(file=io.BytesIO(b"x" * 100), filename="a.pdf")
    assert await read_upload(ok, 100) == b"x" * 100

    with pytest.raises(HTTPException) as exc:
        await read_upload(UploadFile(file=io.BytesIO(b"x" * 101), filename="a.pdf"), 100)
    assert _status(exc) == 413

    with pytest.raises(HTTPException) as exc:
        await read_upload(UploadFile(file=io.BytesIO(b""), filename="a.pdf"), 100, "Resume")
    assert (_status(exc), exc.value.detail) == (422, "Resume is empty.")


# ── POST /resumes/upload: rejected files never cost credits ──────────────────


# ── POST /resume-profiles/contribute: proof and resume files ─────────────────


_CLAIM = {"claimed_company": "Google", "claimed_name": "Ada Lovelace"}
