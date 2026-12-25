"""ReportLab-based print-ready PDF export for BarCode Studio."""

from __future__ import annotations

import io
from datetime import datetime, timezone

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from barcode_studio.validators import ValidatedBarcodeRequest
from config import BARCODE_STANDARDS


def generate_pdf(png_bytes: bytes, width_px: int, height_px: int, req: ValidatedBarcodeRequest) -> bytes:
    """Create a clean, print-ready A4 PDF containing the barcode and specification metadata."""
    buffer = io.BytesIO()
    page_width, page_height = A4
    pdf = canvas.Canvas(buffer, pagesize=A4)

    standard_meta = BARCODE_STANDARDS[req.standard]
    pdf.setTitle(f"BarCode Studio - {standard_meta['name']} - {req.normalized_data}")
    pdf.setAuthor("BarCode Studio")

    margin = 20 * mm
    content_width = page_width - 2 * margin

    # Header bar
    pdf.setFillColor(colors.HexColor("#0F172A"))
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(margin, page_height - 24 * mm, "BarCode Studio")

    pdf.setFillColor(colors.HexColor("#64748B"))
    pdf.setFont("Helvetica", 9.5)
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    pdf.drawRightString(page_width - margin, page_height - 24 * mm, f"Generated {timestamp}")

    # Subtle divider
    pdf.setStrokeColor(colors.HexColor("#E2E8F0"))
    pdf.setLineWidth(0.75)
    pdf.line(margin, page_height - 29 * mm, page_width - margin, page_height - 29 * mm)

    # Specification block
    y_cursor = page_height - 40 * mm
    pdf.setFillColor(colors.HexColor("#0F172A"))
    pdf.setFont("Helvetica-Bold", 12)
    pdf.drawString(margin, y_cursor, f"Standard: {standard_meta['name']}")

    badge_color = "#0284C7" if standard_meta["classification"] == "gs1" else "#475569"
    pdf.setFillColor(colors.HexColor(badge_color))
    pdf.setFont("Helvetica-Bold", 9.5)
    pdf.drawRightString(page_width - margin, y_cursor, standard_meta["classification_label"].upper())

    y_cursor -= 7 * mm
    pdf.setFillColor(colors.HexColor("#334155"))
    pdf.setFont("Helvetica", 10.5)
    if req.checksum_enabled and req.checksum_char is not None:
        pdf.drawString(margin, y_cursor, f"Original Input: {req.normalized_data}")
        y_cursor -= 5.5 * mm
        pdf.drawString(margin, y_cursor, f"Encoded Value: {req.encoded_data}")
        y_cursor -= 5.5 * mm
        pdf.drawString(margin, y_cursor, f"Modulo-43 Checksum: {req.checksum_char}")
    else:
        pdf.drawString(margin, y_cursor, f"Encoded Value: {req.normalized_data}")

        if req.check_digit is not None:
            y_cursor -= 5.5 * mm
            pdf.drawString(margin, y_cursor, f"Verified Check Digit: {req.check_digit}")

    y_cursor -= 5.5 * mm
    pdf.setFillColor(colors.HexColor("#64748B"))
    pdf.setFont("Helvetica", 9)
    pdf.drawString(
        margin,
        y_cursor,
        (
            f"Module Width: {req.module_width} mm  |  Height: {req.module_height} mm  |  "
            f"Quiet Zone: {req.quiet_zone} mm  |  Resolution: {req.dpi} DPI"
        ),
    )

    # Barcode preview card
    card_top = y_cursor - 12 * mm
    card_height = 95 * mm
    card_bottom = card_top - card_height

    pdf.setFillColor(colors.HexColor("#F8FAFC"))
    pdf.setStrokeColor(colors.HexColor("#E2E8F0"))
    pdf.setLineWidth(1)
    pdf.roundRect(margin, card_bottom, content_width, card_height, 4 * mm, stroke=1, fill=1)

    # Compute scaled image dimensions fitting comfortably inside the card
    max_img_w = content_width - 24 * mm
    max_img_h = card_height - 20 * mm
    aspect = width_px / max(height_px, 1)

    draw_w = min(max_img_w, (width_px / req.dpi) * 25.4 * mm)
    draw_h = draw_w / aspect
    if draw_h > max_img_h:
        draw_h = max_img_h
        draw_w = draw_h * aspect

    img_x = margin + (content_width - draw_w) / 2
    img_y = card_bottom + (card_height - draw_h) / 2

    img_reader = ImageReader(io.BytesIO(png_bytes))
    pdf.drawImage(img_reader, img_x, img_y, width=draw_w, height=draw_h, preserveAspectRatio=True, mask="auto")

    # Notice / Disclaimer
    notice_y = card_bottom - 12 * mm
    pdf.setFillColor(colors.HexColor("#475569"))
    pdf.setFont("Helvetica-Bold", 9)
    pdf.drawString(margin, notice_y, "Standard & Compliance Note:")
    pdf.setFont("Helvetica", 8.5)
    pdf.drawString(margin, notice_y - 5 * mm, standard_meta["gs1_notice"][:115])
    if len(standard_meta["gs1_notice"]) > 115:
        pdf.drawString(margin, notice_y - 9.5 * mm, standard_meta["gs1_notice"][115:].strip())

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
