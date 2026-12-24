"""Pillow-based image processing and PNG export helpers."""

from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image

from barcode_studio.validators import ValidatedBarcodeRequest


@dataclass(frozen=True)
class ProcessedImage:
    """Processed PNG bytes along with pixel dimensions."""

    data: bytes
    width_px: int
    height_px: int


def process_png(raw_png: bytes, req: ValidatedBarcodeRequest) -> ProcessedImage:
    """Normalize color mode, embed DPI metadata, and optimize PNG output."""
    with Image.open(io.BytesIO(raw_png)) as img:
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")
        width_px, height_px = img.size

        output = io.BytesIO()
        img.save(
            output,
            format="PNG",
            optimize=True,
            dpi=(req.dpi, req.dpi),
        )
        return ProcessedImage(
            data=output.getvalue(),
            width_px=width_px,
            height_px=height_px,
        )
