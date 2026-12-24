"""
Validation stricte des fichiers envoyés.

On ne fait confiance ni à l'extension ni au type MIME annoncé par le
navigateur : on lit les premiers octets (« magic bytes ») et on fait décoder
les images par Pillow. Les images publiques sont ré-encodées, ce qui supprime
les métadonnées (EXIF, géolocalisation) et neutralise les fichiers piégés.
"""

import io
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 40_000_000  # protection contre les « bombes de décompression »

SIGNATURES = {
    ".jpg": [b"\xff\xd8\xff"],
    ".jpeg": [b"\xff\xd8\xff"],
    ".png": [b"\x89PNG\r\n\x1a\n"],
    ".webp": [b"RIFF"],
}


def _check_size(f) -> None:
    if f.size > settings.MAX_UPLOAD_SIZE:
        raise ValidationError(f"Fichier trop volumineux (maximum {settings.MAX_UPLOAD_SIZE // (1024 * 1024)} Mo).")


def _check_signature(f, allowed: set[str]) -> str:
    ext = Path(f.name).suffix.lower()
    if ext not in allowed:
        raise ValidationError(f"Format non accepté. Formats autorisés : {', '.join(sorted(allowed))}.")
    f.seek(0)
    head = f.read(16)
    f.seek(0)
    if not any(head.startswith(sig) for sig in SIGNATURES[ext]):
        raise ValidationError("Le contenu du fichier ne correspond pas à son extension.")
    return ext


def _check_image(f) -> None:
    try:
        f.seek(0)
        with Image.open(f) as img:
            img.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValidationError("Image illisible ou corrompue.") from exc
    finally:
        f.seek(0)


def sanitize_public_image(f, max_width: int = 1600) -> ContentFile:
    """Valide puis ré-encode une image publique en JPEG sans métadonnées."""
    _check_size(f)
    _check_signature(f, {".jpg", ".jpeg", ".png", ".webp"})
    _check_image(f)
    try:
        with Image.open(f) as img:
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGB")
            if img.width > max_width:
                ratio = max_width / img.width
                img = img.resize((max_width, int(img.height * ratio)), Image.Resampling.LANCZOS)
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=85, optimize=True)
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValidationError("Image illisible ou corrompue.") from exc
    return ContentFile(out.getvalue(), name="cover.jpg")
