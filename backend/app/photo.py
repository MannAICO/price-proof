"""Opens a product photo safely. It stays in memory and is never saved."""
from __future__ import annotations

import io

from PIL import Image, ImageOps

from . import config

Image.MAX_IMAGE_PIXELS = 40_000_000


class BadImage(ValueError):
    pass


def as_png(data: bytes) -> bytes:
    if len(data) > config.MAX_BYTES:
        raise BadImage("The photo must be smaller than 6 MB")
    try:
        img = Image.open(io.BytesIO(data))
        if img.format not in ("PNG", "JPEG", "WEBP"):
            raise BadImage("Please use a PNG, JPG or WebP photo")
        img = ImageOps.exif_transpose(img).convert("RGB")
    except BadImage:
        raise
    except Exception as e:
        raise BadImage("This file isn't a readable picture") from e
    if min(img.size) < 150:
        raise BadImage("The photo is too small to read")
    img.thumbnail((1600, 1600), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()
