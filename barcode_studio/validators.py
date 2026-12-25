"""Input validation and GS1/GTIN check-digit verification for BarCode Studio."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from config import BARCODE_STANDARDS, DEFAULT_OPTIONS

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
CODE39_CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ-. $/+%"
CODE39_VALUE_MAP = {ch: idx for idx, ch in enumerate(CODE39_CHARSET)}
CODE39_ALLOWED_RE = re.compile(r"^[0-9A-Z\-. $/+%]+$")


class ValidationError(ValueError):
    """Raised when user-supplied barcode data or options fail validation."""

    def __init__(self, message: str, field: str = "data") -> None:
        super().__init__(message)
        self.message = message
        self.field = field


@dataclass(frozen=True)
class ValidatedBarcodeRequest:
    """Normalized and validated parameters for barcode generation."""

    standard: str
    raw_data: str
    normalized_data: str
    check_digit: str | None
    foreground: str
    background: str
    module_width: float
    module_height: float
    quiet_zone: float
    font_size: int
    text_distance: float
    show_text: bool
    add_checksum: bool
    dpi: int
    checksum_enabled: bool = False
    checksum_char: str | None = None
    encoded_data: str = ""


def compute_code39_checksum(data: str) -> str:
    """Compute the standard Code 39 Modulo-43 checksum character."""
    if not data:
        raise ValidationError("Please enter data to encode in Code 39.", field="data")
    total = 0
    for ch in data:
        if ch not in CODE39_VALUE_MAP:
            raise ValidationError(
                "Code 39 only allows uppercase A–Z, digits 0–9, space, and - . $ / + %.",
                field="data",
            )
        total += CODE39_VALUE_MAP[ch]
    return CODE39_CHARSET[total % 43]


def compute_gs1_check_digit(digits: str) -> str:
    """Compute the standard GS1 Modulo-10 check digit for EAN-13 (12 digits) or UPC-A (11 digits)."""
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        weight = 3 if idx % 2 == 0 else 1
        total += int(ch) * weight
    return str((10 - (total % 10)) % 10)


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    def channel(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """Return WCAG contrast ratio between foreground and background colors."""
    l1 = _relative_luminance(_hex_to_rgb(fg_hex))
    l2 = _relative_luminance(_hex_to_rgb(bg_hex))
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def validate_barcode_data(standard: str, data: str) -> tuple[str, str | None]:
    """Validate payload against the selected barcode standard.

    Returns (normalized_data, check_digit_if_applicable).
    """
    if not isinstance(data, str):
        raise ValidationError("Barcode data must be text.", field="data")

    raw = data
    if standard == "code128":
        if not raw:
            raise ValidationError("Please enter text to encode in Code 128.", field="data")
        if len(raw) > 80:
            raise ValidationError("Code 128 input must be 80 characters or fewer.", field="data")
        for ch in raw:
            code = ord(ch)
            if code < 32 or code > 126:
                raise ValidationError(
                    "Code 128 supports standard printable ASCII characters only (no line breaks or non-ASCII symbols).",
                    field="data",
                )
        return raw, None

    if standard == "code39":
        if not raw:
            raise ValidationError("Please enter data to encode in Code 39.", field="data")
        if len(raw) > 40:
            raise ValidationError("Code 39 input must be 40 characters or fewer.", field="data")
        if not CODE39_ALLOWED_RE.match(raw):
            raise ValidationError(
                "Code 39 only allows uppercase A–Z, digits 0–9, space, and - . $ / + %.",
                field="data",
            )
        return raw, None

    if standard == "ean13":
        cleaned = raw.strip()
        if not cleaned.isdigit():
            raise ValidationError("EAN-13 requires numeric digits (0–9) only.", field="data")
        if len(cleaned) == 12:
            cd = compute_gs1_check_digit(cleaned)
            return cleaned + cd, cd
        if len(cleaned) == 13:
            expected = compute_gs1_check_digit(cleaned[:12])
            if cleaned[12] != expected:
                raise ValidationError(
                    f"Invalid EAN-13 check digit: got '{cleaned[12]}', expected '{expected}' for prefix {cleaned[:12]}.",
                    field="data",
                )
            return cleaned, expected
        raise ValidationError(
            "EAN-13 requires exactly 12 digits (auto check digit) or 13 digits (full GTIN-13).",
            field="data",
        )

    if standard == "upca":
        cleaned = raw.strip()
        if not cleaned.isdigit():
            raise ValidationError("UPC-A requires numeric digits (0–9) only.", field="data")
        if len(cleaned) == 11:
            cd = compute_gs1_check_digit(cleaned)
            return cleaned + cd, cd
        if len(cleaned) == 12:
            expected = compute_gs1_check_digit(cleaned[:11])
            if cleaned[11] != expected:
                raise ValidationError(
                    f"Invalid UPC-A check digit: got '{cleaned[11]}', expected '{expected}' for prefix {cleaned[:11]}.",
                    field="data",
                )
            return cleaned, expected
        raise ValidationError(
            "UPC-A requires exactly 11 digits (auto check digit) or 12 digits (full GTIN-12).",
            field="data",
        )

    if standard == "itf":
        cleaned = raw.strip()
        if not cleaned:
            raise ValidationError("Please enter digits to encode in ITF.", field="data")
        if not cleaned.isdigit():
            raise ValidationError("ITF (Interleaved 2 of 5) supports numeric digits (0–9) only.", field="data")
        if len(cleaned) < 2 or len(cleaned) > 40:
            raise ValidationError("ITF requires between 2 and 40 digits.", field="data")
        if len(cleaned) % 2 != 0:
            raise ValidationError(
                "ITF encodes pairs of digits and requires an even number of digits (e.g., 8 or 10 digits).",
                field="data",
            )
        return cleaned, None

    raise ValidationError(f"Unsupported barcode standard: '{standard}'.", field="standard")


def _parse_float(value: Any, name: str, minimum: float, maximum: float, default: float) -> float:
    if value is None or value == "":
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{name} must be a valid number.", field=name) from exc
    if parsed < minimum or parsed > maximum:
        raise ValidationError(f"{name} must be between {minimum} and {maximum}.", field=name)
    return round(parsed, 2)


def _parse_int(value: Any, name: str, minimum: int, maximum: int, default: int) -> int:
    if value is None or value == "":
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{name} must be a whole number.", field=name) from exc
    if parsed < minimum or parsed > maximum:
        raise ValidationError(f"{name} must be between {minimum} and {maximum}.", field=name)
    return parsed


def _parse_bool(value: Any, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def validate_request_payload(payload: dict[str, Any]) -> ValidatedBarcodeRequest:
    """Validate and normalize a full barcode generation/export request."""
    if not isinstance(payload, dict):
        raise ValidationError("Request payload must be a JSON object.", field="payload")

    standard = str(payload.get("standard", "code128")).strip().lower()
    if standard not in BARCODE_STANDARDS:
        raise ValidationError(
            f"Unsupported barcode standard '{standard}'. Choose one of: {', '.join(BARCODE_STANDARDS)}.",
            field="standard",
        )

    raw_data = payload.get("data", "")
    normalized_data, check_digit = validate_barcode_data(standard, raw_data)

    foreground = str(payload.get("foreground") or DEFAULT_OPTIONS["foreground"]).strip()
    background = str(payload.get("background") or DEFAULT_OPTIONS["background"]).strip()

    if not HEX_COLOR_RE.match(foreground):
        raise ValidationError("Foreground color must be a valid 6-digit hex code (e.g. #0F172A).", field="foreground")
    if not HEX_COLOR_RE.match(background):
        raise ValidationError("Background color must be a valid 6-digit hex code (e.g. #FFFFFF).", field="background")
    if foreground.lower() == background.lower():
        raise ValidationError("Foreground and background colors cannot be identical.", field="foreground")

    module_width = _parse_float(payload.get("module_width"), "module_width", 0.20, 0.80, DEFAULT_OPTIONS["module_width"])
    module_height = _parse_float(payload.get("module_height"), "module_height", 5.0, 40.0, DEFAULT_OPTIONS["module_height"])
    quiet_zone = _parse_float(payload.get("quiet_zone"), "quiet_zone", 1.0, 15.0, DEFAULT_OPTIONS["quiet_zone"])
    font_size = _parse_int(payload.get("font_size"), "font_size", 6, 20, DEFAULT_OPTIONS["font_size"])
    text_distance = _parse_float(payload.get("text_distance"), "text_distance", 1.0, 12.0, DEFAULT_OPTIONS["text_distance"])
    show_text = _parse_bool(payload.get("show_text"), DEFAULT_OPTIONS["show_text"])
    add_checksum = _parse_bool(payload.get("add_checksum"), DEFAULT_OPTIONS["add_checksum"])
    dpi = _parse_int(payload.get("dpi"), "dpi", 150, 600, DEFAULT_OPTIONS["dpi"])

    if standard == "code39" and add_checksum:
        checksum_enabled = True
        checksum_char = compute_code39_checksum(normalized_data)
        encoded_data = normalized_data + checksum_char
    else:
        checksum_enabled = False
        checksum_char = None
        encoded_data = normalized_data

    return ValidatedBarcodeRequest(
        standard=standard,
        raw_data=raw_data,
        normalized_data=normalized_data,
        check_digit=check_digit,
        foreground=foreground.upper(),
        background=background.upper(),
        module_width=module_width,
        module_height=module_height,
        quiet_zone=quiet_zone,
        font_size=font_size,
        text_distance=text_distance,
        show_text=show_text,
        add_checksum=add_checksum,
        dpi=dpi,
        checksum_enabled=checksum_enabled,
        checksum_char=checksum_char,
        encoded_data=encoded_data,
    )
