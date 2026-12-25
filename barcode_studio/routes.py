"""Flask routes for BarCode Studio UI, 1D/2D preview APIs, Bulk CSV, Label Sheets, and exports."""

from __future__ import annotations

import io
import re

from flask import Blueprint, current_app, jsonify, render_template, request, send_file

from barcode_studio.bulk_service import (
    build_bulk_zip,
    parse_csv_columns_and_rows,
    validate_bulk_records,
)
from barcode_studio.generator import generate_raw_png, generate_svg
from barcode_studio.image_service import process_png
from barcode_studio.label_service import generate_label_sheet_pdf, validate_label_sheet_items
from barcode_studio.pdf_service import generate_pdf
from barcode_studio.qr_service import (
    generate_qr_pdf,
    generate_qr_png,
    generate_qr_svg,
    qr_contrast_ratio,
    validate_qr_request,
)
from barcode_studio.security import get_csrf_token, rate_limit
from barcode_studio.validators import (
    ValidationError,
    contrast_ratio,
    validate_request_payload,
)
from config import BARCODE_STANDARDS, DEFAULT_OPTIONS, LABEL_LAYOUTS, QR_DEFAULTS

bp = Blueprint("studio", __name__)

SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9_-]+")
ALLOWED_EXPORT_FORMATS = {"png", "svg", "pdf"}


def _safe_filename(prefix: str, value: str, ext: str) -> str:
    """Build a safe download filename with no path characters."""
    cleaned = SAFE_FILENAME_RE.sub("-", value).strip("-")[:36] or "barcode"
    return f"{prefix}-{cleaned}.{ext}"


@bp.get("/")
def index():
    """Render the main BarCode Studio application."""
    return render_template(
        "index.html",
        standards=BARCODE_STANDARDS,
        defaults=DEFAULT_OPTIONS,
        qr_defaults=QR_DEFAULTS,
        label_layouts=LABEL_LAYOUTS,
        csrf_token=get_csrf_token(),
    )


@bp.get("/api/standards")
def list_standards():
    """Return supported barcode standards and default customization options."""
    return jsonify({
        "standards": BARCODE_STANDARDS,
        "defaults": DEFAULT_OPTIONS,
        "qr_defaults": QR_DEFAULTS,
        "label_layouts": LABEL_LAYOUTS,
    })


@bp.post("/api/generate")
@rate_limit("RATE_LIMIT_GENERATE", "120/60")
def api_generate():
    """Validate 1D input, generate SVG preview, and return barcode metadata."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Invalid JSON request body.", "field": "payload"}), 400

    try:
        req = validate_request_payload(payload)
        svg_markup = generate_svg(req)
    except ValidationError as exc:
        return jsonify({"error": exc.message, "field": exc.field}), 400
    except Exception:
        return jsonify({"error": "Unable to generate barcode for the provided input."}), 500

    ratio = round(contrast_ratio(req.foreground, req.background), 2)
    meta = BARCODE_STANDARDS[req.standard]

    return jsonify({
        "standard": req.standard,
        "standard_name": meta["name"],
        "classification": meta["classification"],
        "classification_label": meta["classification_label"],
        "gs1_notice": meta["gs1_notice"],
        "raw_data": req.raw_data,
        "normalized_data": req.normalized_data,
        "encoded_data": req.encoded_data,
        "check_digit": req.check_digit,
        "checksum_enabled": req.checksum_enabled,
        "checksum_char": req.checksum_char,
        "svg": svg_markup,
        "contrast_ratio": ratio,
        "low_contrast_warning": ratio < 4.5,
    })


@bp.post("/api/download")
@rate_limit("RATE_LIMIT_GENERATE", "120/60")
def api_download():
    """Generate and stream a PNG, SVG, or PDF 1D barcode file."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Invalid JSON request body.", "field": "payload"}), 400

    export_format = str(payload.get("format", "png")).strip().lower()
    if export_format not in ALLOWED_EXPORT_FORMATS:
        return jsonify({
            "error": f"Unsupported export format '{export_format}'. Choose PNG, SVG, or PDF.",
            "field": "format",
        }), 400

    try:
        req = validate_request_payload(payload)
        filename = _safe_filename(f"barcode-{req.standard}", req.normalized_data, export_format)

        if export_format == "svg":
            svg_bytes = generate_svg(req).encode("utf-8")
            response = send_file(
                io.BytesIO(svg_bytes),
                mimetype="image/svg+xml",
                as_attachment=True,
                download_name=filename,
            )
        elif export_format == "png":
            raw_png = generate_raw_png(req)
            processed = process_png(raw_png, req)
            response = send_file(
                io.BytesIO(processed.data),
                mimetype="image/png",
                as_attachment=True,
                download_name=filename,
            )
        else:  # pdf
            raw_png = generate_raw_png(req)
            processed = process_png(raw_png, req)
            pdf_bytes = generate_pdf(processed.data, processed.width_px, processed.height_px, req)
            response = send_file(
                io.BytesIO(pdf_bytes),
                mimetype="application/pdf",
                as_attachment=True,
                download_name=filename,
            )

        response.headers["Cache-Control"] = "no-store"
        return response
    except ValidationError as exc:
        return jsonify({"error": exc.message, "field": exc.field}), 400
    except Exception:
        return jsonify({"error": "Failed to export barcode file."}), 500


# --- 2D Studio: QR Code Endpoints ---


@bp.post("/api/qr/generate")
@rate_limit("RATE_LIMIT_QR", "120/60")
def api_qr_generate():
    """Validate QR payload and return SVG preview and metadata."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Invalid JSON request body.", "field": "payload"}), 400

    try:
        req = validate_qr_request(payload)
        svg_markup = generate_qr_svg(req)
    except ValidationError as exc:
        return jsonify({"error": exc.message, "field": exc.field}), 400
    except Exception:
        return jsonify({"error": "Unable to generate QR code for the provided input."}), 500

    ratio = qr_contrast_ratio(req)
    return jsonify({
        "qr_type": req.qr_type,
        "payload_text": req.payload_text,
        "summary_label": req.summary_label,
        "error_level": req.error,
        "logo_upgraded_ecc": req.logo_upgraded_ecc,
        "svg": svg_markup,
        "contrast_ratio": ratio,
        "low_contrast_warning": ratio < 4.5,
    })


@bp.post("/api/qr/download")
@rate_limit("RATE_LIMIT_QR", "120/60")
def api_qr_download():
    """Generate and stream a PNG, SVG, or PDF QR code file."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Invalid JSON request body.", "field": "payload"}), 400

    export_format = str(payload.get("format", "png")).strip().lower()
    if export_format not in ALLOWED_EXPORT_FORMATS:
        return jsonify({
            "error": f"Unsupported export format '{export_format}'. Choose PNG, SVG, or PDF.",
            "field": "format",
        }), 400

    try:
        req = validate_qr_request(payload)
        filename = _safe_filename(f"qr-{req.qr_type}", req.summary_label, export_format)

        if export_format == "svg":
            svg_bytes = generate_qr_svg(req).encode("utf-8")
            response = send_file(
                io.BytesIO(svg_bytes),
                mimetype="image/svg+xml",
                as_attachment=True,
                download_name=filename,
            )
        elif export_format == "png":
            png_bytes, _, _ = generate_qr_png(req)
            response = send_file(
                io.BytesIO(png_bytes),
                mimetype="image/png",
                as_attachment=True,
                download_name=filename,
            )
        else:
            pdf_bytes = generate_qr_pdf(req)
            response = send_file(
                io.BytesIO(pdf_bytes),
                mimetype="application/pdf",
                as_attachment=True,
                download_name=filename,
            )

        response.headers["Cache-Control"] = "no-store"
        return response
    except ValidationError as exc:
        return jsonify({"error": exc.message, "field": exc.field}), 400
    except Exception:
        return jsonify({"error": "Failed to export QR code file."}), 500


# --- Bulk CSV Generator Endpoints ---


def _validate_csv_text_limits(csv_text: str):
    """Enforce consistent UTF-8 byte-size and null-byte limits before CSV parsing."""
    max_csv_bytes = int(current_app.config.get("MAX_CSV_UPLOAD_BYTES", 2 * 1024 * 1024))
    if len(csv_text.encode("utf-8")) > max_csv_bytes:
        return jsonify({"error": "CSV payload exceeds the 2 MB limit.", "field": "csv"}), 413
    if "\x00" in csv_text:
        return jsonify({"error": "CSV payload contains invalid characters.", "field": "csv"}), 400
    return None


@bp.post("/api/bulk/parse")
@rate_limit("RATE_LIMIT_BULK", "20/60")
def api_bulk_parse():
    """Parse uploaded CSV file or CSV text and return detected columns and row count."""
    max_csv_bytes = int(current_app.config.get("MAX_CSV_UPLOAD_BYTES", 2 * 1024 * 1024))
    csv_text = ""
    if "file" in request.files:
        uploaded = request.files["file"]
        filename = (uploaded.filename or "").lower()
        if filename and not filename.endswith(".csv"):
            return jsonify({"error": "Only .csv files are supported for bulk upload.", "field": "csv"}), 400
        raw_bytes = uploaded.read(max_csv_bytes + 1)
        if len(raw_bytes) > max_csv_bytes:
            return jsonify({"error": "CSV file exceeds the 2 MB upload limit.", "field": "csv"}), 413
        if b"\x00" in raw_bytes:
            return jsonify({"error": "CSV file contains invalid binary data.", "field": "csv"}), 400
        try:
            csv_text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            return jsonify({"error": "CSV file must be UTF-8 encoded.", "field": "csv"}), 400
    else:
        payload = request.get_json(silent=True) or {}
        csv_text = str(payload.get("csv_text", ""))
        limit_err = _validate_csv_text_limits(csv_text)
        if limit_err is not None:
            return limit_err

    try:
        headers, rows = parse_csv_columns_and_rows(csv_text)
    except ValidationError as exc:
        return jsonify({"error": exc.message, "field": exc.field}), 400

    return jsonify({
        "headers": headers,
        "row_count": len(rows),
        "csv_text": csv_text,
    })


@bp.post("/api/bulk/validate")
@rate_limit("RATE_LIMIT_BULK", "20/60")
def api_bulk_validate():
    """Validate every record in the selected CSV column against the chosen standard."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Invalid JSON request body.", "field": "payload"}), 400

    csv_text = str(payload.get("csv_text", ""))
    limit_err = _validate_csv_text_limits(csv_text)
    if limit_err is not None:
        return limit_err
    column = str(payload.get("column", "")).strip()
    standard = str(payload.get("standard", "code128")).strip().lower()

    try:
        headers, rows = parse_csv_columns_and_rows(csv_text)
        if not column or column not in headers:
            raise ValidationError("Please select a valid CSV column.", field="column")
        results = validate_bulk_records(rows, column, standard)
    except ValidationError as exc:
        return jsonify({"error": exc.message, "field": exc.field}), 400

    valid_count = sum(1 for r in results if r.valid)
    error_count = len(results) - valid_count

    return jsonify({
        "total": len(results),
        "valid_count": valid_count,
        "error_count": error_count,
        "rows": [
            {
                "row": r.row_number,
                "raw_value": r.raw_value,
                "normalized_value": r.normalized_value,
                "valid": r.valid,
                "error": r.error,
            }
            for r in results
        ],
    })


@bp.post("/api/bulk/download")
@rate_limit("RATE_LIMIT_BULK", "20/60")
def api_bulk_download():
    """Generate all valid barcodes from CSV and return a ZIP archive."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Invalid JSON request body.", "field": "payload"}), 400

    csv_text = str(payload.get("csv_text", ""))
    limit_err = _validate_csv_text_limits(csv_text)
    if limit_err is not None:
        return limit_err
    column = str(payload.get("column", "")).strip()
    standard = str(payload.get("standard", "code128")).strip().lower()
    export_format = str(payload.get("format", "png")).strip().lower()

    try:
        headers, rows = parse_csv_columns_and_rows(csv_text)
        if not column or column not in headers:
            raise ValidationError("Please select a valid CSV column.", field="column")
        zip_bytes, valid_count, _err_count = build_bulk_zip(rows, column, standard, export_format)
    except ValidationError as exc:
        return jsonify({"error": exc.message, "field": exc.field}), 400
    except Exception:
        return jsonify({"error": "Failed to build bulk ZIP archive."}), 500

    response = send_file(
        io.BytesIO(zip_bytes),
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"barcode-studio-{standard}-bulk-{valid_count}.zip",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


# --- Printable A4 Label Sheet Endpoints ---


@bp.post("/api/labels/preview")
@rate_limit("RATE_LIMIT_LABELS", "30/60")
def api_labels_preview():
    """Validate label sheet items and return grid + SVG previews for the A4 sheet."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Invalid JSON request body.", "field": "payload"}), 400

    try:
        layout, expanded = validate_label_sheet_items(
            items=payload.get("items", []),
            default_standard=str(payload.get("standard", "code128")).strip().lower(),
            layout_id=str(payload.get("layout", "3x7")).strip(),
            fill_sheet=bool(payload.get("fill_sheet", False)),
        )
    except ValidationError as exc:
        return jsonify({"error": exc.message, "field": exc.field}), 400

    svg_cache: dict[tuple[str, str], str] = {}
    slots: list[dict[str, str]] = []
    for item in expanded:
        key = (item.standard, item.normalized_value)
        if key not in svg_cache:
            if item.standard == "qr":
                svg_cache[key] = generate_qr_svg(
                    validate_qr_request({"qr_type": "text", "fields": {"text": item.value}, "border": 2, "size": 5})
                )
            else:
                svg_cache[key] = generate_svg(
                    validate_request_payload({
                        "standard": item.standard,
                        "data": item.value,
                        "show_text": False,
                        "quiet_zone": 3.0,
                        "module_height": 10.0,
                    })
                )
        slots.append({
            "standard": item.standard,
            "title": item.title,
            "normalized_value": item.normalized_value,
            "svg": svg_cache[key],
        })

    per_page = layout["cols"] * layout["rows"]
    pages = (len(slots) + per_page - 1) // per_page

    return jsonify({
        "layout": layout,
        "total_labels": len(slots),
        "pages": pages,
        "slots": slots,
    })


@bp.post("/api/labels/download")
@rate_limit("RATE_LIMIT_LABELS", "30/60")
def api_labels_download():
    """Generate and stream an A4 printable PDF label sheet."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Invalid JSON request body.", "field": "payload"}), 400

    try:
        layout_id = str(payload.get("layout", "3x7")).strip()
        pdf_bytes = generate_label_sheet_pdf(
            items=payload.get("items", []),
            default_standard=str(payload.get("standard", "code128")).strip().lower(),
            layout_id=layout_id,
            show_title=bool(payload.get("show_title", True)),
            show_value=bool(payload.get("show_value", True)),
            show_cut_guides=bool(payload.get("show_cut_guides", True)),
            fill_sheet=bool(payload.get("fill_sheet", False)),
        )
    except ValidationError as exc:
        return jsonify({"error": exc.message, "field": exc.field}), 400
    except Exception:
        return jsonify({"error": "Failed to generate A4 label sheet PDF."}), 500

    response = send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"barcode-studio-labels-{layout_id}.pdf",
    )
    response.headers["Cache-Control"] = "no-store"
    return response
