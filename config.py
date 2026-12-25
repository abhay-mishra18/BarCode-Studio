"""Application configuration and barcode standard definitions."""

from collections import Counter
import os
import secrets

WEAK_SECRET_VALUES = {
    "",
    "dev",
    "secret",
    "changeme",
    "change-me",
    "password",
    "dev-barcode-studio-key",
}


class Config:
    """Base Flask configuration with secure defaults."""

    DEBUG = False
    TESTING = False
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB max request payload (CSV/logo uploads)
    MAX_CSV_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MB max CSV payload
    JSON_SORT_KEYS = False

    CSRF_ENABLED = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = True

    TRUST_PROXY_COUNT = int(os.environ.get("BARCODE_TRUST_PROXY_COUNT", "0") or "0")

    RATE_LIMIT_ENABLED = os.environ.get("BARCODE_RATE_LIMIT_ENABLED", "true").lower() in {
        "1",
        "true",
        "yes",
    }
    RATE_LIMIT_MAX_BUCKETS = int(os.environ.get("BARCODE_RATE_LIMIT_MAX_BUCKETS", "10000") or "10000")
    RATE_LIMIT_GENERATE = os.environ.get("BARCODE_RATE_LIMIT_GENERATE", "120/60")
    RATE_LIMIT_QR = os.environ.get("BARCODE_RATE_LIMIT_QR", "120/60")
    RATE_LIMIT_BULK = os.environ.get("BARCODE_RATE_LIMIT_BULK", "20/60")
    RATE_LIMIT_LABELS = os.environ.get("BARCODE_RATE_LIMIT_LABELS", "30/60")


class DevelopmentConfig(Config):
    """Isolated local development configuration."""

    SECRET_KEY = os.environ.get("BARCODE_STUDIO_SECRET") or secrets.token_urlsafe(32)
    SESSION_COOKIE_SECURE = False


class TestingConfig(DevelopmentConfig):
    """Isolated automated testing configuration."""

    TESTING = True


class ProductionConfig(Config):
    """Hardened production configuration requiring an explicit strong secret."""

    SECRET_KEY = os.environ.get("BARCODE_STUDIO_SECRET", "")
    SESSION_COOKIE_SECURE = True
    PREFERRED_URL_SCHEME = "https"

    @classmethod
    def validate(cls) -> None:
        """Validate that BARCODE_STUDIO_SECRET is set and has sufficient entropy.

        Generate a suitable secret with:
            python -c "import secrets; print(secrets.token_urlsafe(48))"
        """
        secret = os.environ.get("BARCODE_STUDIO_SECRET", "").strip()
        if not secret or secret.lower() in WEAK_SECRET_VALUES or len(secret) < 32:
            raise RuntimeError(
                "BARCODE_STUDIO_SECRET must be set to a strong random secret "
                "(at least 32 characters) in production."
            )
        counts = Counter(secret)
        is_periodic = secret in (secret + secret)[1:-1]
        if is_periodic or len(counts) < 10 or max(counts.values()) > len(secret) * 0.25:
            raise RuntimeError(
                "BARCODE_STUDIO_SECRET appears predictable or has insufficient entropy. "
                'Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )


def get_config(env_name: str | None = None) -> type[Config]:
    """Return the configuration class for an explicitly recognized environment."""
    raw_env = env_name if env_name is not None else os.environ.get("BARCODE_STUDIO_ENV")
    if raw_env is None or not raw_env.strip():
        raise RuntimeError(
            "BARCODE_STUDIO_ENV must be explicitly set to 'development', 'testing', or 'production'."
        )
    target = raw_env.strip().lower()
    if target == "production":
        return ProductionConfig
    if target == "development":
        return DevelopmentConfig
    if target == "testing":
        return TestingConfig
    raise RuntimeError(
        f"Unsupported BARCODE_STUDIO_ENV '{raw_env}'. Expected 'development', 'testing', or 'production'."
    )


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
        "label_width_mm": 90.0,
        "label_height_mm": 62.0,
        "gap_x_mm": 4.0,
        "gap_y_mm": 4.0,
        "description": "90 × 62 mm labels for cartons, boxes, and warehouse pallets.",
    },
    "3x7": {
        "id": "3x7",
        "name": "3 × 7 Standard Product (21 / sheet)",
        "cols": 3,
        "rows": 7,
        "label_width_mm": 63.5,
        "label_height_mm": 38.1,
        "gap_x_mm": 2.5,
        "gap_y_mm": 1.5,
        "description": "63.5 × 38.1 mm labels for retail SKUs and inventory shelves.",
    },
    "4x10": {
        "id": "4x10",
        "name": "4 × 10 Compact Asset Tags (40 / sheet)",
        "cols": 4,
        "rows": 10,
        "label_width_mm": 48.0,
        "label_height_mm": 25.0,
        "gap_x_mm": 2.0,
        "gap_y_mm": 2.0,
        "description": "48 × 25 mm compact tags for equipment, folders, and parts.",
    },
}
