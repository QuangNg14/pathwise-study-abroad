"""Content-based validation for user uploads (resumes and interview proof files).

The client-declared MIME type and filename are never trusted: the real type is sniffed
from the bytes, archives are bounded against zip bombs, and PDFs are page-limited before
any parsing, AI call or credit charge happens.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass

from fastapi import HTTPException, UploadFile

MAX_RESUME_BYTES = 10 * 1024 * 1024
MAX_PROOF_BYTES = 8_000_000
MAX_RESUME_PAGES = 10

ZIP_MAX_ENTRIES = 2000
ZIP_MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
ZIP_MAX_RATIO = 100
# Small archive members can legitimately compress extremely well; only judge real payloads.
_ZIP_RATIO_FLOOR_BYTES = 1024 * 1024

_CHUNK_BYTES = 64 * 1024
_PDF_TAIL_BYTES = 2048

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
EMAIL_MIME = "message/rfc822"

_OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ZIP_SIGNATURE = b"PK\x03\x04"
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_JPEG_SIGNATURE = b"\xff\xd8\xff"
_ZIP_ERRORS = (
    zipfile.BadZipFile,
    zipfile.LargeZipFile,
    ValueError,
    NotImplementedError,
    RuntimeError,
    OSError,
    EOFError,
)

UNSUPPORTED_RESUME = "Unsupported file type. Upload a PDF (.pdf) or Word document (.docx)."
LEGACY_WORD = (
    "Legacy .doc and password-protected Word files aren't supported. "
    "Save the file as .docx or PDF and try again."
)
MACRO_WORD = (
    "Word files with macros aren't accepted. Save the file as a regular .docx or PDF and try again."
)
UNREADABLE_DOCX = "We couldn't read this Word document. Save it as .docx or PDF and try again."
COMPLEX_DOCX = "This document is too complex to process. Save it as PDF and try again."
UNREADABLE_PDF = "We couldn't read this PDF. Export it again and try again."
DAMAGED_PDF = "This PDF looks incomplete or damaged. Export it again and try again."
LOCKED_PDF = "Password-protected PDFs aren't supported. Remove the password and try again."
UNSUPPORTED_IMAGE = "Unsupported image type. Upload the screenshot as a PNG, JPEG or WEBP image."
UNSUPPORTED_EMAIL = "Upload the email as a .eml or .txt file, or paste the email text instead."


@dataclass(frozen=True)
class DetectedFile:
    kind: str  # "pdf" | "docx" | "png" | "jpeg" | "webp" | "email"
    mime: str
    ext: str
    pages: int | None = None


def _megabytes(limit: int) -> int:
    return round(limit / (1024 * 1024))


async def read_upload(file: UploadFile, max_bytes: int, label: str = "File") -> bytes:
    """Read an upload in chunks, stopping as soon as it exceeds ``max_bytes``."""
    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(_CHUNK_BYTES):
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"{label} is too large. Maximum size is {_megabytes(max_bytes)} MB.",
            )
        chunks.append(chunk)
    return ensure_not_empty(b"".join(chunks), label)


def ensure_not_empty(data: bytes, label: str = "File") -> bytes:
    if not data.strip():
        raise HTTPException(status_code=422, detail=f"{label} is empty.")
    return data


def detect_resume(data: bytes, max_pages: int = MAX_RESUME_PAGES) -> DetectedFile:
    """Accept only a real PDF (page-limited) or DOCX, whatever the client claimed."""
    ensure_not_empty(data)
    if b"%PDF-" in data[:1024]:
        return _check_pdf(data, max_pages)
    if data.startswith(_ZIP_SIGNATURE):
        return _check_docx(data)
    if data.startswith(_OLE_SIGNATURE):
        # python-docx cannot read the binary .doc format; encrypted .docx is also OLE-wrapped.
        raise HTTPException(status_code=415, detail=LEGACY_WORD)
    raise HTTPException(status_code=415, detail=UNSUPPORTED_RESUME)


def detect_image(data: bytes) -> DetectedFile:
    ensure_not_empty(data, "Screenshot")
    if data.startswith(_PNG_SIGNATURE):
        return DetectedFile("png", "image/png", "png")
    if data.startswith(_JPEG_SIGNATURE):
        return DetectedFile("jpeg", "image/jpeg", "jpg")
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return DetectedFile("webp", "image/webp", "webp")
    raise HTTPException(status_code=415, detail=UNSUPPORTED_IMAGE)


def detect_email(data: bytes) -> DetectedFile:
    """Accept a raw email (.eml) or plain text export: UTF-8 text, never a binary document."""
    ensure_not_empty(data, "Email file")
    binary = (_ZIP_SIGNATURE, _OLE_SIGNATURE, _PNG_SIGNATURE, _JPEG_SIGNATURE, b"%PDF-", b"RIFF")
    if b"\x00" in data or data.startswith(binary):
        raise HTTPException(status_code=415, detail=UNSUPPORTED_EMAIL)
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=415, detail=UNSUPPORTED_EMAIL) from None
    return DetectedFile("email", EMAIL_MIME, "eml")


def _check_pdf(data: bytes, max_pages: int) -> DetectedFile:
    if b"%%EOF" not in data[-_PDF_TAIL_BYTES:]:
        raise HTTPException(status_code=422, detail=DAMAGED_PDF)

    import fitz  # pymupdf

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=422, detail=UNREADABLE_PDF) from None
    try:
        if doc.needs_pass:
            raise HTTPException(status_code=422, detail=LOCKED_PDF)
        pages = doc.page_count
    finally:
        doc.close()
    if pages < 1:
        raise HTTPException(status_code=422, detail=UNREADABLE_PDF)
    if pages > max_pages:
        raise HTTPException(
            status_code=422,
            detail=f"Resumes can be at most {max_pages} pages. Upload a shorter version.",
        )
    return DetectedFile("pdf", PDF_MIME, "pdf", pages=pages)


def _check_docx(data: bytes) -> DetectedFile:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            _check_archive_bounds(infos)
            names = {info.filename for info in infos}
            if any(name.lower().endswith("vbaproject.bin") for name in names):
                raise HTTPException(status_code=422, detail=MACRO_WORD)
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                raise HTTPException(status_code=415, detail=UNSUPPORTED_RESUME)
            content_types = archive.read("[Content_Types].xml")
    except HTTPException:
        raise
    except _ZIP_ERRORS:
        raise HTTPException(status_code=422, detail=UNREADABLE_DOCX) from None
    if b"macroenabled" in content_types.lower():
        raise HTTPException(status_code=422, detail=MACRO_WORD)
    return DetectedFile("docx", DOCX_MIME, "docx")


def _check_archive_bounds(infos: list[zipfile.ZipInfo]) -> None:
    if len(infos) > ZIP_MAX_ENTRIES:
        raise HTTPException(status_code=422, detail=COMPLEX_DOCX)
    total = 0
    for info in infos:
        if info.flag_bits & 0x1:
            raise HTTPException(status_code=415, detail=LEGACY_WORD)
        total += info.file_size
        if info.file_size > _ZIP_RATIO_FLOOR_BYTES and info.file_size > ZIP_MAX_RATIO * max(
            info.compress_size, 1
        ):
            raise HTTPException(status_code=422, detail=COMPLEX_DOCX)
    if total > ZIP_MAX_UNCOMPRESSED_BYTES:
        raise HTTPException(
            status_code=413,
            detail=(
                f"This document expands to more than "
                f"{_megabytes(ZIP_MAX_UNCOMPRESSED_BYTES)} MB. Upload a smaller file."
            ),
        )
