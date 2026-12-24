"""Application configuration and barcode standard definitions."""

import os


class Config:
    """Base Flask configuration."""

    SECRET_KEY = os.environ.get("BARCODE_STUDIO_SECRET", "dev-barcode-studio-key")
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB max request payload (CSV/logo uploads)
    JSON_SORT_KEYS = False


BARCODE_STANDARDS = {
    "code128": {
        "id": "code128",
        "name": "Code 128",
        "classification": "ordinary",
        "classification_label": "Ordinary Encoded Data",
        "summary": "High-density alphanumeric symbology for logistics, internal SKUs, and general labeling.",
        "gs1_notice": (
            "Encodes arbitrary ASCII text for internal or general-purpose use. "
            "Not an officially assigned GS1/GTIN retail product identifier."
        ),
        "input_hint": "Printable ASCII characters (1–80 chars), e.g. STUDIO-2026-A1",
        "example": "BCS-2026-0042",
        "supports_checksum_toggle": False,
    },
    "code39": {
        "id": "code39",
        "name": "Code 39",
        "classification": "ordinary",
        "classification_label": "Ordinary Encoded Data",
        "summary": "Classic industrial symbology for asset tags, badges, and warehouse bins.",
        "gs1_notice": (
            "Encodes ordinary industrial/internal identifiers. "
            "Not a GS1/GTIN retail product identifier."
        ),
        "input_hint": "Uppercase A–Z, 0–9, space, and - . $ / + % (1–40 chars)",
        "example": "ASSET-1049-B",
        "supports_checksum_toggle": True,
    },
    "ean13": {
        "id": "ean13",
        "name": "EAN-13",
        "classification": "gs1",
        "classification_label": "GS1 / GTIN-13 Format",
        "summary": "International retail product barcode (GTIN-13) with Modulo-10 check digit.",
        "gs1_notice": (
            "Follows GS1 GTIN-13 structure and check-digit validation. "
            "A valid check digit confirms format integrity only — commercial retail use "
            "requires an officially assigned GS1 Company Prefix."
        ),
        "input_hint": "12 digits (auto check digit) or 13 digits (verified check digit)",
        "example": "5901234123457",
        "supports_checksum_toggle": False,
    },
    "upca": {
        "id": "upca",
        "name": "UPC-A",
        "classification": "gs1",
        "classification_label": "GS1 / GTIN-12 Format",
        "summary": "North American retail point-of-sale barcode (GTIN-12) with Modulo-10 check digit.",
        "gs1_notice": (
            "Follows GS1 GTIN-12 (UPC-A) structure and check-digit validation. "
            "A valid check digit confirms format integrity only — commercial retail use "
            "requires an officially assigned GS1 Company Prefix."
        ),
        "input_hint": "11 digits (auto check digit) or 12 digits (verified check digit)",
        "example": "036000291452",
        "supports_checksum_toggle": False,
    },
    "itf": {
        "id": "itf",
        "name": "ITF (Interleaved 2 of 5)",
        "classification": "ordinary",
        "classification_label": "Ordinary Encoded Data",
        "summary": "Compact numeric-only symbology encoding pairs of digits for cartons and shipping.",
        "gs1_notice": (
            "Encodes ordinary even-length numeric data. "
            "Distinct from officially allocated GS1 ITF-14 logistics GTINs."
        ),
        "input_hint": "Even number of digits 0–9 (2–40 digits), e.g. 12345678",
        "example": "1234567890",
        "supports_checksum_toggle": False,
    },
}

DEFAULT_OPTIONS = {
    "foreground": "#0F172A",
    "background": "#FFFFFF",
    "module_width": 0.33,   # mm (0.20 - 0.80)
    "module_height": 15.0,  # mm (5.0 - 40.0)
    "quiet_zone": 6.5,      # mm (1.0 - 15.0)
    "font_size": 10,        # pt (6 - 20)
    "text_distance": 5.0,   # mm (1.0 - 12.0)
    "show_text": True,
    "add_checksum": False,
    "dpi": 300,             # 150, 300, 600
}

QR_DEFAULTS = {
    "qr_type": "text",
    "foreground": "#0F172A",
    "background": "#FFFFFF",
    "size": 8,              # module pixel scale (4 - 16)
    "error": "M",           # L, M, Q, H
    "border": 4,            # quiet zone in modules (1 - 10)
}

LABEL_LAYOUTS = {
    "2x4": {
        "id": "2x4",
        "name": "2 × 4 Large Shipping (8 / sheet)",
        "cols": 2,
        "rows": 4,
        "description": "90 × 62 mm labels for cartons, boxes, and warehouse pallets.",
    },
    "3x7": {
        "id": "3x7",
        "name": "3 × 7 Standard Product (21 / sheet)",
        "cols": 3,
        "rows": 7,
        "description": "63.5 × 38.1 mm labels for retail SKUs and inventory shelves.",
    },
    "4x10": {
        "id": "4x10",
        "name": "4 × 10 Compact Asset Tags (40 / sheet)",
        "cols": 4,
        "rows": 10,
        "description": "48 × 25 mm compact tags for equipment, folders, and parts.",
    },
}
