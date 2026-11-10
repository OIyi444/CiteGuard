"""Validate account pictures and keep one private, re-encoded avatar per student."""

from io import BytesIO
import os
from pathlib import Path
import tempfile

from PIL import Image, ImageOps, UnidentifiedImageError


MAX_AVATAR_BYTES = 2 * 1024 * 1024
MAX_AVATAR_PIXELS = 16_000_000
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


class InvalidAvatar(ValueError):
    """图片格式、实际内容或尺寸不符合 Profile 上传规则。"""


class AvatarTooLarge(InvalidAvatar):
    """上传原始图片超过 2 MB。"""


def avatar_path(instance_path, student_id):
    """文件名仅从已验证 Session 的 immutable student_id 产生。"""

    return Path(instance_path) / "avatars" / f"{int(student_id)}.webp"


def save_avatar(storage, instance_path, student_id):
    """解码图片后重新编码；原文件名、EXIF 和其他 metadata 不进入储存文件。"""

    if Path(storage.filename or "").suffix.lower() not in ALLOWED_EXTENSIONS:
        raise InvalidAvatar("Choose a JPG, PNG or WebP picture.")
    data = storage.stream.read(MAX_AVATAR_BYTES + 1)
    if len(data) > MAX_AVATAR_BYTES:
        raise AvatarTooLarge("Choose a picture no larger than 2 MB.")
    if not data:
        raise InvalidAvatar("Choose a valid picture.")
    try:
        with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as source:
            if source.format not in ALLOWED_FORMATS or source.width * source.height > MAX_AVATAR_PIXELS:
                raise InvalidAvatar("Choose a valid picture under 16 million pixels.")
            source.load()
            # Correct camera orientation before discarding source metadata.
            picture = ImageOps.exif_transpose(source).convert("RGBA")
            # Square pixels match the circular preview; center crop avoids stretching a portrait or landscape upload.
            side = min(picture.width, picture.height, 512)
            picture = ImageOps.fit(picture, (side, side), method=Image.Resampling.LANCZOS)
            encoded = BytesIO()
            picture.save(encoded, format="WEBP", quality=85, exif=b"", icc_profile=None)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as error:
        if isinstance(error, InvalidAvatar):
            raise
        raise InvalidAvatar("Choose a valid JPG, PNG or WebP picture.") from error

    destination = avatar_path(instance_path, student_id)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".webp", delete=False) as output:
            temporary = Path(output.name)
            output.write(encoded.getvalue())
        os.replace(temporary, destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
