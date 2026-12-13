"""Secure handling of uploaded course files (Phase 6).

Thumbnails (public)
  * at most 5 MB, at most 40 megapixels (decompression-bomb guard), at least 320x180, at most 6000 px a side;
  * must really be a JPEG, PNG or WebP image (Pillow verify() + reload; the name and the browser's
    content type are ignored);
  * always RE-ENCODED (JPEG, or PNG when transparent) and resized to max 1600 px wide: this strips
    EXIF/metadata (e.g. GPS) and destroys anything appended or embedded in the original bytes;
  * stored under a random name in public media.

Learning materials (private)
  * at most 25 MB, 20 per lesson;
  * extension allowlist, and the CONTENT must match the extension (PDF magic, ZIP-based formats —
    Office files must contain their main part, ZIPs over 1 GB unpacked or 10 000 entries are refused —,
    real images, UTF-8 text without NUL bytes). Executables, SVG, HTML-with-binary etc. are refused;
  * `validate_upload()` is shared with assignment files (Phase 9);
  * stored under a random name in private storage (no public URL; downloads go through a
    permission-checked view from Phase 7, always as attachments).
"""
import io
import os
import zipfile

from django.core.files.base import ContentFile
from django.utils.text import get_valid_filename
from PIL import Image, UnidentifiedImageError
from rest_framework.exceptions import ValidationError

from apps.core.images import process_image

THUMBNAIL_MAX_BYTES = 5 * 1024 * 1024
THUMBNAIL_MAX_PIXELS = 40_000_000
THUMBNAIL_MIN_SIZE = (320, 180)
THUMBNAIL_MAX_SIDE = 6000
THUMBNAIL_OUTPUT_WIDTH = 1600
THUMBNAIL_FORMATS = {"JPEG", "PNG", "WEBP"}

RESOURCE_MAX_BYTES = 25 * 1024 * 1024
RESOURCES_PER_LESSON = 20
TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".html", ".css", ".js", ".py", ".sql"}
OFFICE_EXTENSIONS = {".docx", ".pptx", ".xlsx"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
RESOURCE_EXTENSIONS = {".pdf", ".zip"} | TEXT_EXTENSIONS | OFFICE_EXTENSIONS | IMAGE_EXTENSIONS
KIND_BY_EXTENSION = {".pdf": "pdf", ".zip": "zip", ".html": "html"}


def _read_all(upload, limit):
    if upload.size is not None and upload.size > limit:
        raise ValidationError({"file": [f"The file is larger than {limit // (1024 * 1024)} MB."]})
    data = upload.read(limit + 1)
    if len(data) > limit:
        raise ValidationError({"file": [f"The file is larger than {limit // (1024 * 1024)} MB."]})
    if not data:
        raise ValidationError({"file": ["The file is empty."]})
    return data


def process_thumbnail(upload) -> ContentFile:
    """Validate and re-encode an uploaded course thumbnail (shared implementation: apps/core/images.py)."""
    return process_image(upload, max_bytes=THUMBNAIL_MAX_BYTES, min_size=THUMBNAIL_MIN_SIZE,
                         output_width=THUMBNAIL_OUTPUT_WIDTH, name="thumbnail")


def _looks_like_text(data: bytes) -> bool:
    if b"\x00" in data:
        return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


ZIP_MAX_MEMBERS = 10_000
ZIP_MAX_UNCOMPRESSED = 1024 * 1024 * 1024  # 1 GB: refuse "zip bombs" before decompressing anything


def _is_zip(data: bytes, required_member: str | None = None) -> bool:
    if not (data.startswith(b"PK\x03\x04") or data.startswith(b"PK\x05\x06")):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            members = zf.infolist()
            if len(members) > ZIP_MAX_MEMBERS or sum(m.file_size for m in members) > ZIP_MAX_UNCOMPRESSED:
                return False
            if required_member and required_member not in zf.namelist():
                return False
            return zf.testzip() is None
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, ValueError, OSError):
        return False


def _is_image(data: bytes) -> bool:
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format not in {"JPEG", "PNG", "WEBP"}:
                return False
            probe.verify()
        return True
    except Exception:
        return False


# Office formats are ZIP containers; each must hold its main part (a renamed .zip is refused).
OFFICE_MAIN_PART = {".docx": "word/document.xml", ".pptx": "ppt/presentation.xml", ".xlsx": "xl/workbook.xml"}


def content_matches(ext: str, data: bytes) -> bool:
    """True when the bytes really are a file of this extension (the name alone is never trusted)."""
    if ext == ".pdf":
        return data.startswith(b"%PDF-")
    if ext == ".zip":
        return _is_zip(data)
    if ext in OFFICE_EXTENSIONS:
        return _is_zip(data, OFFICE_MAIN_PART[ext])
    if ext in IMAGE_EXTENSIONS:
        return _is_image(data)
    if ext in TEXT_EXTENSIONS:
        return _looks_like_text(data)
    return False


def validate_upload(upload, extensions, max_bytes) -> tuple[bytes, str, str]:
    """Shared checks for private uploads: extension allowlist, size, content matches the extension.
    Returns (data, safe original name, extension). Raises ValidationError({"file": [...]})."""
    original = get_valid_filename(os.path.basename(upload.name or "file"))[:150] or "file"
    ext = os.path.splitext(original)[1].lower()
    if ext not in extensions:
        allowed = ", ".join(sorted(e.lstrip(".") for e in extensions))
        raise ValidationError({"file": [f"This file type is not allowed. Allowed: {allowed}."]})
    data = _read_all(upload, max_bytes)
    if not content_matches(ext, data):
        raise ValidationError({"file": [f"The file's content does not match its .{ext.lstrip('.')} extension."]})
    return data, original, ext


def process_resource(upload) -> tuple[ContentFile, dict]:
    """Validate an uploaded learning material. Returns (file to save, {kind, original_name, size_bytes})."""
    data, original, ext = validate_upload(upload, RESOURCE_EXTENSIONS, RESOURCE_MAX_BYTES)
    meta = {"kind": KIND_BY_EXTENSION.get(ext, "other"), "original_name": original, "size_bytes": len(data)}
    return ContentFile(data, name=f"resource{ext}"), meta
