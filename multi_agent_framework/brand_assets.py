"""Load approved brand assets for the app's generated files."""

from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image


_LOGO_PATH = (
    Path(__file__).resolve().parents[1]
    / "visual-identity"
    / "src-visual-identity-brainstorm"
    / "Banamex-logos-nuevos.webp"
)


@lru_cache(maxsize=1)
def banamex_logo_png() -> bytes:
    with Image.open(_LOGO_PATH) as source:
        logo = source.convert("RGBA")
    bounds = logo.getbbox()
    if bounds is None:
        raise ValueError("El logo de Banamex está vacío.")
    cropped = logo.crop(bounds)
    buffer = BytesIO()
    cropped.save(buffer, format="PNG")
    return buffer.getvalue()
