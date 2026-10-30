import logging
import uuid
from functools import partial
from io import BytesIO

from django.core.files.base import ContentFile
from django.db import transaction
from PIL import Image, UnidentifiedImageError, features
from rest_framework.exceptions import ValidationError

from apps.users.models import User
from apps.users.services import UserService
from core.storage import get_avatars_storage

logger = logging.getLogger("trans")

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 4096 * 4096
OUTPUT_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}


def _encode_image(upload):
    if upload.size > MAX_BYTES:
        raise ValidationError({"avatar": ["Avatar must be 5 MB or smaller."]})
    try:
        upload.seek(0)
        with Image.open(upload) as image:
            if image.width * image.height > MAX_PIXELS:
                raise ValidationError({"avatar": ["The image is too large."]})
            image_format = (image.format or "").upper()
            if image_format not in OUTPUT_FORMATS:
                raise ValidationError(
                    {
                        "avatar": [
                            f"Unsupported image format: {image_format or 'unknown'}."
                        ]
                    }
                )
            image.load()
            extension = OUTPUT_FORMATS[image_format]
            if extension == "webp" and not features.check("webp"):
                extension = "jpg"
            if extension == "jpg" and (
                image.mode in ("RGBA", "LA") or "transparency" in image.info
            ):
                rgba = image.convert("RGBA")
                converted = Image.new("RGB", image.size, (255, 255, 255))
                converted.paste(rgba, mask=rgba.getchannel("A"))
            else:
                converted = image.convert("RGB")
            clean = Image.new(converted.mode, converted.size)
            clean.paste(converted)
            buffer = BytesIO()
            output_format = "JPEG" if extension == "jpg" else extension.upper()
            clean.save(buffer, format=output_format, quality=85, optimize=True)
            return ContentFile(buffer.getvalue()), extension
    except Image.DecompressionBombError as exc:
        raise ValidationError({"avatar": ["The image is too large."]}) from exc
    except UnidentifiedImageError as exc:
        raise ValidationError(
            {"avatar": ["The uploaded file is not a readable image."]}
        ) from exc
    except (OSError, ValueError) as exc:
        raise ValidationError({"avatar": ["The image could not be decoded."]}) from exc


def _delete_object(storage, key):
    try:
        storage.delete(key)
    except Exception:
        logger.warning("Avatar object cleanup failed", exc_info=True)


class AvatarService:
    @classmethod
    def upload(cls, user, upload):
        content, extension = _encode_image(upload)
        storage = get_avatars_storage()
        name = f"{user.pk.hex[:16]}/{uuid.uuid4().hex}.{extension}"
        max_length = User._meta.get_field("avatar_key").max_length
        key = storage.save(name, content, max_length=max_length)
        try:
            with transaction.atomic():
                current = User.objects.select_for_update().get(pk=user.pk)
                previous = current.avatar_key
                current.avatar_key = key
                current.save(update_fields=["avatar_key", "updated_at"])
                UserService.invalidate_profile_details(current)
                if previous:
                    transaction.on_commit(partial(_delete_object, storage, previous))
        except Exception:
            _delete_object(storage, key)
            raise
        return current

    @classmethod
    def remove(cls, user):
        with transaction.atomic():
            current = User.objects.select_for_update().get(pk=user.pk)
            previous = current.avatar_key
            if previous:
                current.avatar_key = ""
                current.save(update_fields=["avatar_key", "updated_at"])
                UserService.invalidate_profile_details(current)
                storage = get_avatars_storage()
                transaction.on_commit(partial(_delete_object, storage, previous))
        return current
