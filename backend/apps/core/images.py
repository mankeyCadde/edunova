"""Validated, re-encoded image uploads (moved here from courses/uploads.py in Phase 14 so that the
accounts app (avatars) and core (platform logo) can share it without importing a later app).

Every image:
  * is read with a byte limit; empty files are refused;
  * must really be a JPEG, PNG or WebP (Pillow header + verify(); the name and content type are ignored).
    SVG is never accepted (it can carry scripts);
  * is checked against a pixel budget BEFORE decoding (decompression-bomb guard, thread-safe);
  * is RE-ENCODED (JPEG, or PNG when transparent), optionally centre-cropped to a square and resized:
    EXIF/metadata (e.g. GPS) and anything appended to the original bytes are dropped;
  * is returned as a new ContentFile; callers store it under a random name.
"""
import io

from django.core.files.base import ContentFile
from PIL import Image, UnidentifiedImageError
from rest_framework.exceptions import ValidationError

FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_PIXELS = 40_000_000
MAX_SIDE = 6000


def _read_all(upload, limit):
    if upload.size is not None and upload.size > limit:
        raise ValidationError({"file": [f"The file is larger than {limit // (1024 * 1024)} MB."]})
    data = upload.read(limit + 1)
    if len(data) > limit:
        raise ValidationError({"file": [f"The file is larger than {limit // (1024 * 1024)} MB."]})
    if not data:
        raise ValidationError({"file": ["The file is empty."]})
    return data


def process_image(upload, *, max_bytes, min_size, output_width, name, square=False) -> ContentFile:
    """Validate and re-encode an uploaded image. `square` centre-crops to a square of `output_width`."""
    data = _read_all(upload, max_bytes)
    error = ValidationError({"file": ["Upload a JPEG, PNG or WebP image."]})
    too_large = ValidationError({"file": [f"The image is too large (max {MAX_SIDE} px per side)."]})
    try:
        with Image.open(io.BytesIO(data)) as probe:  # reads the header only; no pixels decoded yet
            if probe.format not in FORMATS:
                raise error
            w, h = probe.size
            if w * h > MAX_PIXELS or max(w, h) > MAX_SIDE:
                raise too_large
            probe.verify()
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            width, height = image.size
            if width * height > MAX_PIXELS or max(width, height) > MAX_SIDE:
                raise too_large
            if width < min_size[0] or height < min_size[1]:
                raise ValidationError({"file": [f"The image must be at least {min_size[0]}x{min_size[1]} pixels."]})
            has_alpha = image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info)
            image = image.convert("RGBA" if has_alpha else "RGB")
            if square:
                side = min(width, height)
                left, top = (width - side) // 2, (height - side) // 2
                image = image.crop((left, top, left + side, top + side))
                if side > output_width:
                    image = image.resize((output_width, output_width), Image.LANCZOS)
            elif width > output_width:
                image = image.resize((output_width, round(height * output_width / width)), Image.LANCZOS)
            out = io.BytesIO()
            if has_alpha:
                image.save(out, format="PNG", optimize=True)
                ext = "png"
            else:
                image.save(out, format="JPEG", quality=85, optimize=True)
                ext = "jpg"
    except ValidationError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        raise error
    return ContentFile(out.getvalue(), name=f"{name}.{ext}")
