"""Flask routes for BarCode Studio UI, preview API, and file exports."""

from __future__ import annotations

import io
import re

from flask import Blueprint, jsonify, render_template, request, send_file

from barcode_studio.generator import generate_raw_png, generate_svg
from barcode_studio.image_service import process_png
from barcode_studio.pdf_service import generate_pdf
from barcode_studio.validators import (
    ValidationError,
    contrast_ratio,
    validate_request_payload,
)
from config import BARCODE_STANDARDS, DEFAULT_OPTIONS

bp = Blueprint("studio", __name__)

SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9_-]+")
ALLOWED_EXPORT_FORMATS = {"png", "svg", "pdf"}


def _safe_filename(standard: str, value: str, ext: str) -> str:
    """Build a safe download filename with no path characters."""
    cleaned = SAFE_FILENAME_RE.sub("-", value).strip("-")[:36] or "barcode"
    return f"barcode-{standard}-{cleaned}.{ext}"


@bp.get("/")
def index():
    """Render the main BarCode Studio application."""
    return render_template(
        "index.html",
        standards=BARCODE_STANDARDS,
        defaults=DEFAULT_OPTIONS,
    )


@bp.get("/api/standards")
def list_standards():
    """Return supported barcode standards and default customization options."""
    return jsonify({
        "standards": BARCODE_STANDARDS,
        "defaults": DEFAULT_OPTIONS,
    })


@bp.post("/api/generate")
def api_generate():
    """Validate input, generate SVG preview, and return barcode metadata."""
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
        "check_digit": req.check_digit,
        "svg": svg_markup,
        "contrast_ratio": ratio,
        "low_contrast_warning": ratio < 4.5,
    })


@bp.post("/api/download")
def api_download():
    """Generate and stream a PNG, SVG, or PDF barcode file."""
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
        filename = _safe_filename(req.standard, req.normalized_data, export_format)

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
