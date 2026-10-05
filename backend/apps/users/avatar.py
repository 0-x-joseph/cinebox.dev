"""Avatar upload handling.

* **The uploaded bytes are re-encoded, never trusted.**
* **Only the key is stored.**

Objects land under ``avatars/<user uuid>/`` in the bucket's public ``avatars/``
prefix. That is the same prefix nginx proxies at ``/avatars/``.
"""

import uuid

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from PIL import Image, UnidentifiedImageError, features
from rest_framework.exceptions import ValidationError

from core.storage import get_avatars_storage

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 4096 * 4096

OUTPUT_FORMATS = {
    "JPEG": ("jpg", "image/jpeg"),
    "PNG": ("png", "image/png"),
    "WEBP": ("webp", "image/webp"),
}
FALLBACK = ("jpg", "image/jpeg")


def _decode(upload: UploadedFile) -> Image.Image:
    """Decode the upload, refusing anything that is not really an image."""
    try:
        upload.seek(0)
        image = Image.open(upload)
        image.load()
    except UnidentifiedImageError as exc:
        raise ValidationError(
            {"avatar": ["The uploaded file is not a readable image."]}
        ) from exc
    except (OSError, ValueError) as exc:
        raise ValidationError({"avatar": ["The image could not be decoded."]}) from exc

    fmt = (image.format or "").upper()
    if fmt not in OUTPUT_FORMATS:
        raise ValidationError(
            {"avatar": [f"Unsupported image format: {fmt or 'unknown'}."]}
        )
    if image.width * image.height > MAX_PIXELS:
        raise ValidationError({"avatar": ["The image is too large."]})
    return image


def store_avatar(upload: UploadedFile, user) -> str:
    """Validate, re-encode, upload, and return the new object key."""
    if not upload:
        raise ValidationError({"avatar": ["No file was uploaded."]})
    if upload.size > MAX_BYTES:
        raise ValidationError(
            {"avatar": [f"Avatar must be {MAX_BYTES // (1024 * 1024)} MB or smaller."]}
        )

    image = _decode(upload)
    ext, _ = OUTPUT_FORMATS.get((image.format or "").upper(), FALLBACK)

    # Flatten transparency onto a solid background: JPEG cannot carry an alpha
    # channel and saving one raises.
    if image.mode in ("RGBA", "LA", "P") and ext == "jpg":
        from io import BytesIO

        background = Image.new("RGB", image.size, (255, 255, 255))
        background.paste(image, mask=image.getchannel("A"))
        image = background
    elif image.mode not in ("RGB", "L"):
        image = image.convert("RGB")

    # Re-encoding rather than uploading the original bytes to strip exif metadata
    from io import BytesIO

    buffer = BytesIO()
    if ext == "jpg":
        image.save(buffer, format="JPEG", quality=85, optimize=True)
    elif ext == "webp" and not features.check("webp"):
        # Pillow lacks webp support in this build; JPEG is a safe substitute.
        image.convert("RGB").save(buffer, format="JPEG", quality=85, optimize=True)
        ext, _ = FALLBACK
    else:
        image.save(buffer, format=ext.upper(), optimize=True)

    buffer.seek(0)
    storage = get_avatars_storage()
    # uuid4 per upload: a new key means a new URL, so caches cannot serve the
    # previous image after a replace.
    key = f"{user.pk}/{uuid.uuid4().hex}.{ext}"
    storage.save(key, ContentFile(buffer.getvalue()), max_length=MAX_BYTES)

    previous = user.avatar_key
    user.avatar_key = key
    user.save(update_fields=["avatar_key", "updated_at"])
    if previous:
        # An orphaned object is not worth failing the upload over.
        try:
            storage.delete(previous)
        except Exception:
            pass
    return key


def delete_avatar(user) -> None:
    """Remove the stored avatar, if any, and clear the key."""
    if not user.avatar_key:
        return
    storage = get_avatars_storage()
    try:
        storage.delete(user.avatar_key)
    except Exception:
        pass
    user.avatar_key = ""
    user.save(update_fields=["avatar_key", "updated_at"])
