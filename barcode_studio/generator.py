"""Core barcode generation logic using python-barcode."""

from __future__ import annotations

import io
from typing import Any

import barcode
from barcode.writer import ImageWriter, SVGWriter

from barcode_studio.validators import ValidatedBarcodeRequest


def _build_writer_options(req: ValidatedBarcodeRequest, include_dpi: bool = False) -> dict[str, Any]:
    """Build python-barcode writer options from a validated request."""
    options: dict[str, Any] = {
        "module_width": req.module_width,
        "module_height": req.module_height,
        "quiet_zone": req.quiet_zone,
        "font_size": req.font_size,
        "text_distance": req.text_distance,
        "background": req.background,
        "foreground": req.foreground,
        "write_text": req.show_text,
    }
    if include_dpi:
        options["dpi"] = req.dpi
    return options


def _instantiate_barcode(req: ValidatedBarcodeRequest, writer: Any) -> Any:
    """Create the appropriate python-barcode instance for the requested standard."""
    barcode_cls = barcode.get_barcode_class(req.standard)
    if req.standard == "code39":
        return barcode_cls(req.normalized_data, writer=writer, add_checksum=req.add_checksum)
    return barcode_cls(req.normalized_data, writer=writer)


def generate_svg(req: ValidatedBarcodeRequest) -> str:
    """Generate a clean UTF-8 SVG string for the validated barcode request."""
    buffer = io.BytesIO()
    writer = SVGWriter()
    instance = _instantiate_barcode(req, writer)
    instance.write(buffer, options=_build_writer_options(req, include_dpi=False))
    return buffer.getvalue().decode("utf-8")


def generate_raw_png(req: ValidatedBarcodeRequest) -> bytes:
    """Generate raw PNG bytes via python-barcode ImageWriter."""
    buffer = io.BytesIO()
    writer = ImageWriter()
    instance = _instantiate_barcode(req, writer)
    instance.write(buffer, options=_build_writer_options(req, include_dpi=True))
    return buffer.getvalue()
