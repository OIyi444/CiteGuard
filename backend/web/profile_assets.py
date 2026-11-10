"""Validate pictures and keep one private re-encoded avatar per student. / 验证图片，并为每名学生私有保存一张重新编码的头像。"""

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
    """Signal a picture with unsupported format, content or dimensions. / 表示图片格式、内容或尺寸不符合上传规则。"""


class AvatarTooLarge(InvalidAvatar):
    """Signal an uploaded source picture larger than 2 MB. / 表示上传原图超过 2 MB。"""


def avatar_path(instance_path, student_id):
    """Derive the avatar path from the verified immutable student_id only. / 头像路径只由已验证且不可变的 student_id 产生。"""

    return Path(instance_path) / "avatars" / f"{int(student_id)}.webp"


def save_avatar(storage, instance_path, student_id):
    """Decode and re-encode without source filename, EXIF or other metadata. / 解码后重新编码，不将原文件名、EXIF 或其他资料写入头像。"""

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
            # Apply camera orientation before removing source metadata. / 清除原图 metadata 前先修正拍摄方向。
            picture = ImageOps.exif_transpose(source).convert("RGBA")
            # Center-crop to a square so portrait and landscape pictures fit a circular avatar without stretching. / 居中裁成正方形，使纵向或横向图片在圆形头像中不变形。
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
