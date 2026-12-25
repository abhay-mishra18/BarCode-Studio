"""2D QR Code validation, generation (SVG/PNG/PDF), and optional logo embedding."""

from __future__ import annotations

import base64
import io
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote, urlparse

import segno
from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from barcode_studio.validators import HEX_COLOR_RE, ValidationError, contrast_ratio
from config import QR_DEFAULTS

QR_ALLOWED_TYPES = {"text", "url", "wifi", "vcard", "email", "phone"}
QR_ERROR_LEVELS = {"L", "M", "Q", "H"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?[0-9\s\-().]{5,24}$")
MAX_LOGO_BYTES = 1 * 1024 * 1024  # 1 MB


@dataclass(frozen=True)
class ValidatedQRRequest:
    """Normalized and validated QR code generation request."""

    qr_type: str
    payload_text: str
    summary_label: str
    foreground: str
    background: str
    size: int
    error: str
    border: int
    logo_bytes: bytes | None
    logo_upgraded_ecc: bool


def _escape_wifi_field(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace(":", "\\:")
    )


def build_qr_payload(qr_type: str, fields: dict[str, Any]) -> tuple[str, str]:
    """Validate type-specific fields and construct the standard QR payload string."""
    if qr_type == "text":
        text = str(fields.get("text", "")).strip()
        if not text:
            raise ValidationError("Please enter text to encode in the QR code.", field="text")
        if len(text) > 1500:
            raise ValidationError("QR text must be 1,500 characters or fewer for reliable scanning.", field="text")
        return text, text[:60]

    if qr_type == "url":
        url = str(fields.get("url", "")).strip()
        if not url:
            raise ValidationError("Please enter a website URL.", field="url")
        parsed = urlparse(url)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
            raise ValidationError("URL must start with http:// or https:// and include a valid domain.", field="url")
        if len(url) > 1500:
            raise ValidationError("URL is too long for reliable QR scanning.", field="url")
        return url, url

    if qr_type == "wifi":
        ssid = str(fields.get("ssid", "")).strip()
        password = str(fields.get("password", ""))
        encryption = str(fields.get("encryption", "WPA")).strip()
        hidden = bool(fields.get("hidden", False))

        if not ssid:
            raise ValidationError("Wi-Fi network name (SSID) is required.", field="ssid")
        if encryption not in {"WPA", "WEP", "nopass"}:
            raise ValidationError("Invalid Wi-Fi security type.", field="encryption")
        if encryption != "nopass" and not password:
            raise ValidationError("Password is required for WPA/WEP secured Wi-Fi networks.", field="password")

        escaped_ssid = _escape_wifi_field(ssid)
        escaped_pass = _escape_wifi_field(password) if encryption != "nopass" else ""
        hidden_flag = "true" if hidden else "false"
        payload = f"WIFI:T:{encryption};S:{escaped_ssid};P:{escaped_pass};H:{hidden_flag};;"
        return payload, f"Wi-Fi: {ssid}"

    if qr_type == "vcard":
        name = str(fields.get("name", "")).strip()
        phone = str(fields.get("phone", "")).strip()
        email = str(fields.get("email", "")).strip()
        org = str(fields.get("org", "")).strip()

        if not name:
            raise ValidationError("Contact full name is required.", field="name")
        if email and not EMAIL_RE.match(email):
            raise ValidationError("Please enter a valid contact email address.", field="email")
        if phone and not PHONE_RE.match(phone):
            raise ValidationError("Please enter a valid contact phone number.", field="phone")

        lines = ["BEGIN:VCARD", "VERSION:3.0", f"FN:{name}"]
        if org:
            lines.append(f"ORG:{org}")
        if phone:
            lines.append(f"TEL;TYPE=CELL:{phone}")
        if email:
            lines.append(f"EMAIL:{email}")
        lines.append("END:VCARD")
        return "\n".join(lines), f"Contact: {name}"

    if qr_type == "email":
        to_addr = str(fields.get("email", "")).strip()
        subject = str(fields.get("subject", "")).strip()
        body = str(fields.get("body", "")).strip()

        if not to_addr or not EMAIL_RE.match(to_addr):
            raise ValidationError("Please enter a valid recipient email address.", field="email")

        params: list[str] = []
        if subject:
            params.append(f"subject={quote(subject)}")
        if body:
            params.append(f"body={quote(body)}")
        query = f"?{'&'.join(params)}" if params else ""
        return f"mailto:{to_addr}{query}", f"Email: {to_addr}"

    if qr_type == "phone":
        phone = str(fields.get("phone", "")).strip()
        if not phone or not PHONE_RE.match(phone):
            raise ValidationError("Please enter a valid phone number (digits, +, spaces, or hyphens).", field="phone")
        normalized = re.sub(r"[\s().-]+", "", phone)
        return f"tel:{normalized}", f"Tel: {phone}"

    raise ValidationError(f"Unsupported QR type '{qr_type}'.", field="qr_type")


def _decode_logo_data_url(data_url: str | None) -> bytes | None:
    """Safely decode and validate an optional base64 logo image."""
    if not data_url:
        return None
    if not isinstance(data_url, str) or "," not in data_url:
        raise ValidationError("Invalid logo image format.", field="logo")

    header, encoded = data_url.split(",", 1)
    if not header.startswith("data:image/"):
        raise ValidationError("Logo must be an image file (PNG, JPG, or WebP).", field="logo")

    try:
        raw_bytes = base64.b64decode(encoded, validate=True)
    except Exception as exc:
        raise ValidationError("Could not decode uploaded logo image.", field="logo") from exc

    if len(raw_bytes) > MAX_LOGO_BYTES:
        raise ValidationError("Logo image must be 1 MB or smaller.", field="logo")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.format not in {"PNG", "JPEG", "WEBP"}:
                raise ValidationError("Logo image must be PNG, JPEG, or WebP.", field="logo")
            width, height = img.size
            if width > 4096 or height > 4096 or width <= 0 or height <= 0:
                raise ValidationError("Logo image dimensions must be between 1×1 and 4096×4096 px.", field="logo")
            img.verify()
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError("Uploaded logo is not a valid image.", field="logo") from exc

    return raw_bytes


def validate_qr_request(payload: dict[str, Any]) -> ValidatedQRRequest:
    """Validate and normalize a full QR generation request."""
    if not isinstance(payload, dict):
        raise ValidationError("Request payload must be a JSON object.", field="payload")

    qr_type = str(payload.get("qr_type", QR_DEFAULTS["qr_type"])).strip().lower()
    if qr_type not in QR_ALLOWED_TYPES:
        raise ValidationError(f"Unsupported QR type '{qr_type}'.", field="qr_type")

    fields = payload.get("fields") if isinstance(payload.get("fields"), dict) else payload
    payload_text, summary_label = build_qr_payload(qr_type, fields)

    foreground = str(payload.get("foreground") or QR_DEFAULTS["foreground"]).strip()
    background = str(payload.get("background") or QR_DEFAULTS["background"]).strip()
    if not HEX_COLOR_RE.match(foreground):
        raise ValidationError("Foreground color must be a valid 6-digit hex code.", field="foreground")
    if not HEX_COLOR_RE.match(background):
        raise ValidationError("Background color must be a valid 6-digit hex code.", field="background")
    if foreground.lower() == background.lower():
        raise ValidationError("Foreground and background colors cannot be identical.", field="foreground")

    try:
        size = int(payload.get("size", QR_DEFAULTS["size"]))
    except (TypeError, ValueError) as exc:
        raise ValidationError("QR size must be a whole number.", field="size") from exc
    if size < 4 or size > 16:
        raise ValidationError("QR size scale must be between 4 and 16.", field="size")

    try:
        border = int(payload.get("border", QR_DEFAULTS["border"]))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Quiet zone border must be a whole number.", field="border") from exc
    if border < 1 or border > 10:
        raise ValidationError("Quiet zone border must be between 1 and 10 modules.", field="border")

    error = str(payload.get("error") or QR_DEFAULTS["error"]).strip().upper()
    if error not in QR_ERROR_LEVELS:
        raise ValidationError("Error correction level must be L, M, Q, or H.", field="error")

    logo_bytes = _decode_logo_data_url(payload.get("logo_data_url"))
    upgraded = False
    if logo_bytes is not None and error != "H":
        error = "H"
        upgraded = True

    return ValidatedQRRequest(
        qr_type=qr_type,
        payload_text=payload_text,
        summary_label=summary_label,
        foreground=foreground.upper(),
        background=background.upper(),
        size=size,
        error=error,
        border=border,
        logo_bytes=logo_bytes,
        logo_upgraded_ecc=upgraded,
    )


def generate_qr_png(req: ValidatedQRRequest) -> tuple[bytes, int, int]:
    """Generate a high-clarity QR PNG, optionally compositing a safe center logo."""
    qr = segno.make(req.payload_text, error=req.error, boost_error=False, micro=False)
    raw_buf = io.BytesIO()
    qr.save(
        raw_buf,
        kind="png",
        scale=req.size * 2,
        border=req.border,
        dark=req.foreground,
        light=req.background,
    )
    raw_buf.seek(0)

    with Image.open(raw_buf) as qr_img:
        canvas_img = qr_img.convert("RGBA")
        if req.logo_bytes is not None:
            with Image.open(io.BytesIO(req.logo_bytes)) as logo_raw:
                logo = logo_raw.convert("RGBA")
                qr_w, qr_h = canvas_img.size
                max_logo_dim = max(24, int(min(qr_w, qr_h) * 0.19))
                logo.thumbnail((max_logo_dim, max_logo_dim), Image.Resampling.LANCZOS)

                pad = max(6, int(max_logo_dim * 0.16))
                plate_w = logo.width + pad * 2
                plate_h = logo.height + pad * 2
                plate_x = (qr_w - plate_w) // 2
                plate_y = (qr_h - plate_h) // 2

                plate = Image.new("RGBA", (plate_w, plate_h), req.background)
                canvas_img.paste(plate, (plate_x, plate_y))
                canvas_img.paste(logo, (plate_x + pad, plate_y + pad), logo)

        out = io.BytesIO()
        final_img = canvas_img.convert("RGB")
        final_img.save(out, format="PNG", optimize=True, dpi=(300, 300))
        return out.getvalue(), final_img.width, final_img.height


def generate_qr_svg(req: ValidatedQRRequest) -> str:
    """Generate a clean UTF-8 SVG string for the QR code."""
    qr = segno.make(req.payload_text, error=req.error, boost_error=False, micro=False)
    svg_buf = io.BytesIO()
    qr.save(
        svg_buf,
        kind="svg",
        scale=req.size,
        border=req.border,
        dark=req.foreground,
        light=req.background,
        xmldecl=False,
    )
    svg_text = svg_buf.getvalue().decode("utf-8")

    if req.logo_bytes is not None:
        # Embed centered logo with background plate inside the SVG viewBox
        with Image.open(io.BytesIO(req.logo_bytes)) as logo_raw:
            logo_rgba = logo_raw.convert("RGBA")
            logo_rgba.thumbnail((160, 160), Image.Resampling.LANCZOS)
            png_buf = io.BytesIO()
            logo_rgba.save(png_buf, format="PNG")
            b64_logo = base64.b64encode(png_buf.getvalue()).decode("ascii")

        w_match = re.search(r'width="(\d+(?:\.\d+)?)"', svg_text)
        h_match = re.search(r'height="(\d+(?:\.\d+)?)"', svg_text)
        if w_match and h_match:
            svg_w = float(w_match.group(1))
            svg_h = float(h_match.group(1))
            box_size = min(svg_w, svg_h) * 0.22
            pad = box_size * 0.14
            plate_x = (svg_w - box_size) / 2
            plate_y = (svg_h - box_size) / 2
            img_size = box_size - pad * 2
            overlay = (
                f'<rect x="{plate_x:.2f}" y="{plate_y:.2f}" width="{box_size:.2f}" height="{box_size:.2f}" '
                f'rx="4" fill="{req.background}"/>'
                f'<image x="{plate_x + pad:.2f}" y="{plate_y + pad:.2f}" width="{img_size:.2f}" '
                f'height="{img_size:.2f}" href="data:image/png;base64,{b64_logo}"/>'
            )
            svg_text = svg_text.replace("</svg>", f"{overlay}</svg>")

    return svg_text


def generate_qr_pdf(req: ValidatedQRRequest) -> bytes:
    """Generate a print-ready A4 PDF for the QR code."""
    png_bytes, width_px, height_px = generate_qr_png(req)
    buffer = io.BytesIO()
    page_w, page_h = A4
    pdf = canvas.Canvas(buffer, pagesize=A4)

    pdf.setTitle(f"BarCode Studio - QR Code - {req.summary_label}")
    pdf.setAuthor("BarCode Studio")

    margin = 20 * mm
    content_w = page_w - 2 * margin

    pdf.setFillColor(colors.HexColor("#0F172A"))
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(margin, page_h - 24 * mm, "BarCode Studio — 2D QR Export")

    pdf.setFillColor(colors.HexColor("#64748B"))
    pdf.setFont("Helvetica", 9.5)
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    pdf.drawRightString(page_w - margin, page_h - 24 * mm, f"Generated {timestamp}")

    pdf.setStrokeColor(colors.HexColor("#E2E8F0"))
    pdf.setLineWidth(0.75)
    pdf.line(margin, page_h - 29 * mm, page_w - margin, page_h - 29 * mm)

    y = page_h - 40 * mm
    pdf.setFillColor(colors.HexColor("#0F172A"))
    pdf.setFont("Helvetica-Bold", 11.5)
    pdf.drawString(margin, y, f"QR Type: {req.qr_type.upper()}   |   Error Correction: Level {req.error}")

    y -= 6.5 * mm
    pdf.setFillColor(colors.HexColor("#334155"))
    pdf.setFont("Helvetica", 10)
    pdf.drawString(margin, y, f"Summary: {req.summary_label[:90]}")

    card_top = y - 12 * mm
    card_h = 115 * mm
    card_bottom = card_top - card_h

    pdf.setFillColor(colors.HexColor("#F8FAFC"))
    pdf.setStrokeColor(colors.HexColor("#E2E8F0"))
    pdf.roundRect(margin, card_bottom, content_w, card_h, 4 * mm, stroke=1, fill=1)

    qr_draw_size = 85 * mm
    img_x = margin + (content_w - qr_draw_size) / 2
    img_y = card_bottom + (card_h - qr_draw_size) / 2
    pdf.drawImage(
        ImageReader(io.BytesIO(png_bytes)),
        img_x,
        img_y,
        width=qr_draw_size,
        height=qr_draw_size,
        preserveAspectRatio=True,
        mask="auto",
    )

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def qr_contrast_ratio(req: ValidatedQRRequest) -> float:
    """Return WCAG contrast ratio for the QR colors."""
    return round(contrast_ratio(req.foreground, req.background), 2)
