"""A4 Printable Label Sheet Designer using ReportLab."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from barcode_studio.generator import generate_raw_png
from barcode_studio.image_service import process_png
from barcode_studio.qr_service import generate_qr_png, validate_qr_request
from barcode_studio.validators import ValidationError, validate_request_payload
from config import BARCODE_STANDARDS, LABEL_LAYOUTS

ALLOWED_LABEL_STANDARDS = set(BARCODE_STANDARDS.keys()) | {"qr"}
MAX_TOTAL_LABELS = 200
MIN_A4_MARGIN_MM = 5.0


@dataclass(frozen=True)
class LabelItem:
    """Single validated label entry for an A4 sheet."""

    standard: str
    value: str
    normalized_value: str
    title: str


@dataclass(frozen=True)
class LabelSheetGeometry:
    """Exact physical A4 grid geometry in ReportLab points."""

    page_w: float
    page_h: float
    cols: int
    rows: int
    cell_w: float
    cell_h: float
    gap_x: float
    gap_y: float
    margin_x: float
    margin_y: float

    def cell_rect(self, slot: int) -> tuple[float, float, float, float]:
        """Return (x, y, width, height) in ReportLab points for a 0-indexed page slot."""
        row_idx = slot // self.cols
        col_idx = slot % self.cols
        x = self.margin_x + col_idx * (self.cell_w + self.gap_x)
        y = self.page_h - self.margin_y - (row_idx + 1) * self.cell_h - row_idx * self.gap_y
        return x, y, self.cell_w, self.cell_h


def compute_label_sheet_geometry(
    layout: dict[str, Any],
    min_margin_mm: float = MIN_A4_MARGIN_MM,
) -> LabelSheetGeometry:
    """Compute exact centered A4 label sheet geometry from configured physical dimensions."""
    cols = int(layout["cols"])
    rows = int(layout["rows"])
    label_w_mm = float(layout["label_width_mm"])
    label_h_mm = float(layout["label_height_mm"])
    gap_x_mm = float(layout.get("gap_x_mm", 0.0))
    gap_y_mm = float(layout.get("gap_y_mm", 0.0))

    if cols < 1 or rows < 1 or label_w_mm <= 0 or label_h_mm <= 0 or gap_x_mm < 0 or gap_y_mm < 0:
        raise ValidationError("Label layout dimensions must be positive.", field="layout")

    page_w, page_h = A4
    cell_w = label_w_mm * mm
    cell_h = label_h_mm * mm
    gap_x = gap_x_mm * mm
    gap_y = gap_y_mm * mm

    grid_w = cols * cell_w + (cols - 1) * gap_x
    grid_h = rows * cell_h + (rows - 1) * gap_y

    margin_x = (page_w - grid_w) / 2.0
    margin_y = (page_h - grid_h) / 2.0
    min_margin = min_margin_mm * mm

    if margin_x < min_margin:
        raise ValidationError(
            (
                f"Layout '{layout.get('id', '')}' width ({grid_w / mm:.2f} mm) exceeds A4 printable width "
                f"with {min_margin_mm:.1f} mm margins."
            ),
            field="layout",
        )
    if margin_y < min_margin:
        raise ValidationError(
            (
                f"Layout '{layout.get('id', '')}' height ({grid_h / mm:.2f} mm) exceeds A4 printable height "
                f"with {min_margin_mm:.1f} mm margins."
            ),
            field="layout",
        )

    return LabelSheetGeometry(
        page_w=page_w,
        page_h=page_h,
        cols=cols,
        rows=rows,
        cell_w=cell_w,
        cell_h=cell_h,
        gap_x=gap_x,
        gap_y=gap_y,
        margin_x=margin_x,
        margin_y=margin_y,
    )


def validate_label_sheet_items(
    items: list[dict[str, Any]],
    default_standard: str,
    layout_id: str,
    fill_sheet: bool = False,
) -> tuple[dict[str, Any], list[LabelItem]]:
    """Validate layout and expand label items with optional sheet-fill repetition."""
    if layout_id not in LABEL_LAYOUTS:
        raise ValidationError(f"Unsupported label layout '{layout_id}'.", field="layout")
    if default_standard not in ALLOWED_LABEL_STANDARDS:
        raise ValidationError(f"Unsupported barcode standard '{default_standard}'.", field="standard")
    if not isinstance(items, list) or not items:
        raise ValidationError("Add at least one barcode item to generate a label sheet.", field="items")

    layout = LABEL_LAYOUTS[layout_id]
    expanded: list[LabelItem] = []

    for idx, entry in enumerate(items, start=1):
        if not isinstance(entry, dict):
            raise ValidationError(f"Label item #{idx} is invalid.", field="items")
        raw_val = str(entry.get("value", "")).strip()
        title = str(entry.get("title", "")).strip()[:48]
        std = str(entry.get("standard") or default_standard).strip().lower()
        try:
            copies = int(entry.get("copies", 1))
        except (TypeError, ValueError) as exc:
            raise ValidationError(f"Copies for item #{idx} must be a whole number.", field="items") from exc

        if copies < 1 or copies > 100:
            raise ValidationError(f"Copies for item #{idx} must be between 1 and 100.", field="items")

        if std == "qr":
            qr_req = validate_qr_request({"qr_type": "text", "fields": {"text": raw_val}})
            norm_val = qr_req.payload_text
        else:
            req_1d = validate_request_payload({"standard": std, "data": raw_val})
            norm_val = req_1d.normalized_data

        label_obj = LabelItem(standard=std, value=raw_val, normalized_value=norm_val, title=title)
        for _ in range(copies):
            expanded.append(label_obj)
            if len(expanded) > MAX_TOTAL_LABELS:
                raise ValidationError(
                    f"Label sheet exceeds the maximum of {MAX_TOTAL_LABELS} labels per PDF.",
                    field="items",
                )

    per_page = layout["cols"] * layout["rows"]
    if fill_sheet and len(expanded) < per_page:
        seed = list(expanded)
        cursor = 0
        while len(expanded) < per_page:
            expanded.append(seed[cursor % len(seed)])
            cursor += 1

    return layout, expanded


def generate_label_sheet_pdf(
    items: list[dict[str, Any]],
    default_standard: str,
    layout_id: str,
    show_title: bool = True,
    show_value: bool = True,
    show_cut_guides: bool = True,
    fill_sheet: bool = False,
) -> bytes:
    """Render an A4 printable PDF label sheet with preserved quiet zones."""
    layout, expanded = validate_label_sheet_items(
        items=items,
        default_standard=default_standard,
        layout_id=layout_id,
        fill_sheet=fill_sheet,
    )

    geom = compute_label_sheet_geometry(layout)
    cols = geom.cols
    rows = geom.rows
    per_page = cols * rows

    # Cache rendered barcode images for identical (standard, normalized_value)
    image_cache: dict[tuple[str, str], tuple[bytes, int, int]] = {}
    for item in expanded:
        key = (item.standard, item.normalized_value)
        if key not in image_cache:
            if item.standard == "qr":
                image_cache[key] = generate_qr_png(
                    validate_qr_request({"qr_type": "text", "fields": {"text": item.value}, "border": 4})
                )
            else:
                req_1d = validate_request_payload({
                    "standard": item.standard,
                    "data": item.value,
                    "show_text": False,
                    "quiet_zone": 6.5,
                    "dpi": 300,
                })
                raw_png = generate_raw_png(req_1d)
                processed = process_png(raw_png, req_1d)
                image_cache[key] = (processed.data, processed.width_px, processed.height_px)

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setTitle(f"BarCode Studio - Label Sheet ({layout['name']})")
    pdf.setAuthor("BarCode Studio")

    for idx, item in enumerate(expanded):
        slot = idx % per_page
        if idx > 0 and slot == 0:
            pdf.showPage()

        x, y, cell_w, cell_h = geom.cell_rect(slot)

        if show_cut_guides:
            pdf.setStrokeColor(colors.HexColor("#CBD5E1"))
            pdf.setLineWidth(0.5)
            pdf.setDash(2, 2)
            pdf.roundRect(x, y, cell_w, cell_h, 2 * mm, stroke=1, fill=0)
            pdf.setDash()

        pad_x = 3 * mm
        pad_y = 2.5 * mm
        top_cursor = y + cell_h - pad_y

        if show_title and item.title:
            pdf.setFillColor(colors.HexColor("#0F172A"))
            pdf.setFont("Helvetica-Bold", 7.5 if cols >= 4 else 8.5)
            pdf.drawCentredString(x + cell_w / 2, top_cursor - 3 * mm, item.title[:32])
            top_cursor -= 5 * mm

        bottom_cursor = y + pad_y
        if show_value:
            pdf.setFillColor(colors.HexColor("#334155"))
            pdf.setFont("Courier", 6.8 if cols >= 4 else 8)
            pdf.drawCentredString(x + cell_w / 2, bottom_cursor + 1 * mm, item.normalized_value[:34])
            bottom_cursor += 4.5 * mm

        avail_w = cell_w - 2 * pad_x
        avail_h = max(8 * mm, top_cursor - bottom_cursor - 1 * mm)

        png_bytes, px_w, px_h = image_cache[(item.standard, item.normalized_value)]
        aspect = px_w / max(px_h, 1)
        draw_w = avail_w
        draw_h = draw_w / aspect
        if draw_h > avail_h:
            draw_h = avail_h
            draw_w = draw_h * aspect

        img_x = x + (cell_w - draw_w) / 2
        img_y = bottom_cursor + (avail_h - draw_h) / 2
        pdf.drawImage(
            ImageReader(io.BytesIO(png_bytes)),
            img_x,
            img_y,
            width=draw_w,
            height=draw_h,
            preserveAspectRatio=True,
            mask="auto",
        )

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
