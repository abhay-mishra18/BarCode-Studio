"""Unit and integration tests for BarCode Studio."""

from __future__ import annotations

import pytest

from barcode_studio import create_app
from barcode_studio.validators import ValidationError, compute_gs1_check_digit, validate_barcode_data


@pytest.fixture()
def client():
    import re
    from barcode_studio.security import rate_limiter
    from config import TestingConfig

    rate_limiter.reset()
    app = create_app(TestingConfig)
    with app.test_client() as test_client:
        home = test_client.get("/")
        match = re.search(rb'<meta name="csrf-token" content="([^"]+)"', home.data)
        assert match is not None
        csrf_token = match.group(1).decode("utf-8")

        orig_post = test_client.post

        def post_with_csrf(*args, **kwargs):
            headers = dict(kwargs.pop("headers", {}) or {})
            headers.setdefault("X-CSRF-Token", csrf_token)
            return orig_post(*args, headers=headers, **kwargs)

        test_client.post = post_with_csrf
        yield test_client


def test_gs1_check_digit_calculation():
    assert compute_gs1_check_digit("590123412345") == "7"
    assert compute_gs1_check_digit("03600029145") == "2"


def test_validate_ean13_12_and_13_digits():
    normalized, cd = validate_barcode_data("ean13", "590123412345")
    assert normalized == "5901234123457"
    assert cd == "7"

    normalized_full, cd_full = validate_barcode_data("ean13", "5901234123457")
    assert normalized_full == "5901234123457"
    assert cd_full == "7"

    with pytest.raises(ValidationError, match="Invalid EAN-13 check digit"):
        validate_barcode_data("ean13", "5901234123450")


def test_validate_upca_11_and_12_digits():
    normalized, cd = validate_barcode_data("upca", "03600029145")
    assert normalized == "036000291452"
    assert cd == "2"

    with pytest.raises(ValidationError, match="Invalid UPC-A check digit"):
        validate_barcode_data("upca", "036000291459")


def test_validate_itf_even_digits_only():
    normalized, cd = validate_barcode_data("itf", "12345678")
    assert normalized == "12345678"
    assert cd is None

    with pytest.raises(ValidationError, match="even number of digits"):
        validate_barcode_data("itf", "12345")


def test_validate_code39_and_code128():
    assert validate_barcode_data("code39", "ASSET-1049-B")[0] == "ASSET-1049-B"
    with pytest.raises(ValidationError):
        validate_barcode_data("code39", "lowercase-not-allowed")

    assert validate_barcode_data("code128", "BCS-2026-0042")[0] == "BCS-2026-0042"
    with pytest.raises(ValidationError):
        validate_barcode_data("code128", "hello\nworld")


def test_index_and_standards_routes(client):
    res = client.get("/")
    assert res.status_code == 200
    assert b"BarCode Studio" in res.data

    std_res = client.get("/api/standards")
    assert std_res.status_code == 200
    data = std_res.get_json()
    assert set(data["standards"].keys()) == {"code128", "code39", "ean13", "upca", "itf"}


@pytest.mark.parametrize(
    "standard,payload",
    [
        ("code128", "BCS-2026-0042"),
        ("code39", "ASSET-1049-B"),
        ("ean13", "590123412345"),
        ("upca", "03600029145"),
        ("itf", "1234567890"),
    ],
)
def test_generate_all_standards(client, standard, payload):
    res = client.post(
        "/api/generate",
        json={
            "standard": standard,
            "data": payload,
            "foreground": "#0F172A",
            "background": "#FFFFFF",
        },
    )
    assert res.status_code == 200
    body = res.get_json()
    assert "<svg" in body["svg"]
    assert body["low_contrast_warning"] is False


def test_generate_rejects_identical_colors_and_warns_low_contrast(client):
    bad = client.post(
        "/api/generate",
        json={
            "standard": "code128",
            "data": "TEST-123",
            "foreground": "#FFFFFF",
            "background": "#FFFFFF",
        },
    )
    assert bad.status_code == 400

    low = client.post(
        "/api/generate",
        json={
            "standard": "code128",
            "data": "TEST-123",
            "foreground": "#94A3B8",
            "background": "#FFFFFF",
        },
    )
    assert low.status_code == 200
    assert low.get_json()["low_contrast_warning"] is True


@pytest.mark.parametrize(
    "fmt,signature",
    [
        ("png", b"\x89PNG\r\n\x1a\n"),
        ("svg", b"<svg"),
        ("pdf", b"%PDF-"),
    ],
)
def test_download_exports(client, fmt, signature):
    res = client.post(
        "/api/download",
        json={
            "standard": "ean13",
            "data": "5901234123457",
            "format": fmt,
            "dpi": 300,
        },
    )
    assert res.status_code == 200
    assert signature in res.data[:256]
    assert "attachment" in res.headers.get("Content-Disposition", "")


def test_download_invalid_format(client):
    res = client.post(
        "/api/download",
        json={"standard": "code128", "data": "TEST", "format": "exe"},
    )
    assert res.status_code == 400


# =========================================================
# Upgraded Platform Tests: 2D QR, Bulk CSV, and Label Sheets
# =========================================================

def test_ui_contains_unified_capsule_and_jsqr(client):
    res = client.get("/")
    assert res.status_code == 200
    assert b'id="studioCapsule"' in res.data
    assert b"1D Studio" in res.data
    assert b"2D Studio" in res.data
    assert b"jsQR.min.js" in res.data


@pytest.mark.parametrize(
    "qr_type,fields,expected_prefix",
    [
        ("text", {"text": "Hello QR"}, "Hello QR"),
        ("url", {"url": "https://example.com/docs"}, "https://example.com/docs"),
        ("wifi", {"ssid": "OfficeNet", "password": "secret", "encryption": "WPA"}, "WIFI:T:WPA;S:OfficeNet"),
        ("vcard", {"name": "Abhay Mishra", "phone": "+1 555 0100", "email": "a@example.com"}, "BEGIN:VCARD"),
        ("email", {"email": "team@example.com", "subject": "Hi"}, "mailto:team@example.com"),
        ("phone", {"phone": "+1 555 0199"}, "tel:+15550199"),
    ],
)
def test_qr_generate_all_types(client, qr_type, fields, expected_prefix):
    res = client.post(
        "/api/qr/generate",
        json={"qr_type": qr_type, "fields": fields, "foreground": "#0F172A", "background": "#FFFFFF"},
    )
    assert res.status_code == 200
    body = res.get_json()
    assert body["payload_text"].startswith(expected_prefix)
    assert "<svg" in body["svg"]


def test_qr_validation_errors(client):
    bad_url = client.post("/api/qr/generate", json={"qr_type": "url", "fields": {"url": "ftp://bad.local"}})
    assert bad_url.status_code == 400

    bad_wifi = client.post("/api/qr/generate", json={"qr_type": "wifi", "fields": {"ssid": ""}})
    assert bad_wifi.status_code == 400


def test_qr_logo_upgrades_ecc_and_downloads(client):
    import base64
    import io
    from PIL import Image

    img_buf = io.BytesIO()
    Image.new("RGBA", (32, 32), (79, 70, 229, 255)).save(img_buf, format="PNG")
    data_url = "data:image/png;base64," + base64.b64encode(img_buf.getvalue()).decode("ascii")

    res = client.post(
        "/api/qr/generate",
        json={"qr_type": "text", "fields": {"text": "Logo QR"}, "error": "L", "logo_data_url": data_url},
    )
    assert res.status_code == 200
    body = res.get_json()
    assert body["error_level"] == "H"
    assert body["logo_upgraded_ecc"] is True

    for fmt, sig in [("png", b"\x89PNG\r\n\x1a\n"), ("svg", b"<svg"), ("pdf", b"%PDF-")]:
        dl = client.post(
            "/api/qr/download",
            json={"qr_type": "text", "fields": {"text": "Logo QR"}, "format": fmt, "logo_data_url": data_url},
        )
        assert dl.status_code == 200
        assert sig in dl.data[:256]


def test_bulk_csv_parse_validate_and_zip_download(client):
    csv_text = "sku,name\n5901234123457,Valid One\n5901234123457,Duplicate Valid\n123,Invalid Short\n"

    parsed = client.post("/api/bulk/parse", json={"csv_text": csv_text})
    assert parsed.status_code == 200
    assert parsed.get_json()["headers"] == ["sku", "name"]
    assert parsed.get_json()["row_count"] == 3

    validated = client.post(
        "/api/bulk/validate",
        json={"csv_text": csv_text, "column": "sku", "standard": "ean13"},
    )
    assert validated.status_code == 200
    vbody = validated.get_json()
    assert vbody["valid_count"] == 2
    assert vbody["error_count"] == 1

    zip_res = client.post(
        "/api/bulk/download",
        json={"csv_text": csv_text, "column": "sku", "standard": "ean13", "format": "png"},
    )
    assert zip_res.status_code == 200
    assert zip_res.data[:2] == b"PK"

    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(zip_res.data)) as zf:
        names = set(zf.namelist())
        assert "ean13-5901234123457.png" in names
        assert "ean13-5901234123457_2.png" in names
        assert "batch-summary.csv" in names


def test_label_sheet_preview_and_pdf_download(client):
    payload = {
        "layout": "3x7",
        "standard": "code128",
        "show_title": True,
        "show_value": True,
        "fill_sheet": False,
        "items": [
            {"value": "BCS-100", "title": "Item A", "copies": 2},
            {"value": "BCS-200", "title": "Item B", "copies": 1},
        ],
    }
    prev = client.post("/api/labels/preview", json=payload)
    assert prev.status_code == 200
    pbody = prev.get_json()
    assert pbody["total_labels"] == 3
    assert len(pbody["slots"]) == 3

    pdf_res = client.post("/api/labels/download", json=payload)
    assert pdf_res.status_code == 200
    assert pdf_res.data[:5] == b"%PDF-"


# =========================================================
# Phase 1: A4 Label Sheet Physical Dimension Verification
# =========================================================

@pytest.mark.parametrize(
    "layout_id,expected_cols,expected_rows,expected_w_mm,expected_h_mm",
    [
        ("2x4", 2, 4, 90.0, 62.0),
        ("3x7", 3, 7, 63.5, 38.1),
        ("4x10", 4, 10, 48.0, 25.0),
    ],
)
def test_label_sheet_geometry_exact_dimensions_and_bounds(
    layout_id, expected_cols, expected_rows, expected_w_mm, expected_h_mm
):
    from reportlab.lib.units import mm
    from barcode_studio.label_service import compute_label_sheet_geometry
    from config import LABEL_LAYOUTS

    geom = compute_label_sheet_geometry(LABEL_LAYOUTS[layout_id])
    assert geom.cols == expected_cols
    assert geom.rows == expected_rows
    assert geom.page_w / mm == pytest.approx(210.0, abs=1e-4)
    assert geom.page_h / mm == pytest.approx(297.0, abs=1e-4)
    assert geom.cell_w / mm == pytest.approx(expected_w_mm, abs=1e-6)
    assert geom.cell_h / mm == pytest.approx(expected_h_mm, abs=1e-6)

    rects = [geom.cell_rect(slot) for slot in range(geom.cols * geom.rows)]
    for x, y, w, h in rects:
        assert x >= 0
        assert y >= 0
        assert x + w <= geom.page_w + 1e-6
        assert y + h <= geom.page_h + 1e-6

    # Verify no two cells overlap
    for i in range(len(rects)):
        x1, y1, w1, h1 = rects[i]
        for j in range(i + 1, len(rects)):
            x2, y2, w2, h2 = rects[j]
            overlap_x = (x1 < x2 + w2 - 1e-6) and (x1 + w1 - 1e-6 > x2)
            overlap_y = (y1 < y2 + h2 - 1e-6) and (y1 + h1 - 1e-6 > y2)
            assert not (overlap_x and overlap_y)


def test_label_sheet_rejects_oversized_layout():
    from barcode_studio.label_service import compute_label_sheet_geometry

    oversized = {
        "id": "too-wide",
        "cols": 3,
        "rows": 4,
        "label_width_mm": 80.0,
        "label_height_mm": 50.0,
        "gap_x_mm": 4.0,
        "gap_y_mm": 4.0,
    }
    with pytest.raises(ValidationError, match="exceeds A4 printable width"):
        compute_label_sheet_geometry(oversized)


@pytest.mark.parametrize(
    "layout_id,expected_w_mm,expected_h_mm",
    [
        ("2x4", 90.0, 62.0),
        ("3x7", 63.5, 38.1),
        ("4x10", 48.0, 25.0),
    ],
)
def test_generated_pdf_a4_and_cell_dimensions(monkeypatch, layout_id, expected_w_mm, expected_h_mm):
    import re
    from reportlab.lib.units import mm
    from reportlab.pdfgen.canvas import Canvas
    from barcode_studio.label_service import generate_label_sheet_pdf

    drawn_rects = []
    orig_round_rect = Canvas.roundRect

    def spy_round_rect(self, x, y, width, height, radius, stroke=1, fill=0):
        drawn_rects.append((x, y, width, height))
        return orig_round_rect(self, x, y, width, height, radius, stroke=stroke, fill=fill)

    monkeypatch.setattr(Canvas, "roundRect", spy_round_rect)

    pdf_bytes = generate_label_sheet_pdf(
        items=[{"value": "BCS-100", "title": "Item A", "copies": 1}],
        default_standard="code128",
        layout_id=layout_id,
        show_cut_guides=True,
        fill_sheet=True,
    )

    # Verify A4 MediaBox (595.28 x 841.89 pt)
    mediabox = re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([0-9.]+)\s+([0-9.]+)\s*\]", pdf_bytes)
    assert mediabox is not None
    assert float(mediabox.group(1)) / mm == pytest.approx(210.0, abs=0.05)
    assert float(mediabox.group(2)) / mm == pytest.approx(297.0, abs=0.05)

    assert len(drawn_rects) > 0
    for x, y, w, h in drawn_rects:
        assert w / mm == pytest.approx(expected_w_mm, abs=1e-4)
        assert h / mm == pytest.approx(expected_h_mm, abs=1e-4)
        assert x >= 0
        assert y >= 0
        assert (x + w) / mm <= 210.0 + 1e-4
        assert (y + h) / mm <= 297.0 + 1e-4


# =========================================================
# Phase 2: Code 39 Modulo-43 Checksum Reporting Tests
# =========================================================

def test_code39_modulo43_checksum_calculation_and_validation():
    from barcode_studio.validators import compute_code39_checksum

    assert compute_code39_checksum("ABC") == "X"
    with pytest.raises(ValidationError, match="Code 39 only allows"):
        compute_code39_checksum("abc")


def test_code39_api_metadata_enabled_and_disabled(client):
    enabled = client.post(
        "/api/generate",
        json={"standard": "code39", "data": "ABC", "add_checksum": True},
    )
    assert enabled.status_code == 200
    ebody = enabled.get_json()
    assert ebody["normalized_data"] == "ABC"
    assert ebody["encoded_data"] == "ABCX"
    assert ebody["checksum_enabled"] is True
    assert ebody["checksum_char"] == "X"
    # Ensure python-barcode did not append the checksum twice
    assert "ABCX" in ebody["svg"]
    assert "ABCXX" not in ebody["svg"]

    disabled = client.post(
        "/api/generate",
        json={"standard": "code39", "data": "ABC", "add_checksum": False},
    )
    assert disabled.status_code == 200
    dbody = disabled.get_json()
    assert dbody["normalized_data"] == "ABC"
    assert dbody["encoded_data"] == "ABC"
    assert dbody["checksum_enabled"] is False
    assert dbody["checksum_char"] is None
    assert "ABCX" not in dbody["svg"]


def test_code39_pdf_reporting_with_checksum(client, monkeypatch):
    from reportlab.pdfgen.canvas import Canvas

    drawn_strings = []
    orig_draw_string = Canvas.drawString

    def spy_draw_string(self, x, y, text, mode=None, charSpace=0, direction=None, wordSpace=None):
        drawn_strings.append(text)
        return orig_draw_string(self, x, y, text, mode=mode, charSpace=charSpace, direction=direction, wordSpace=wordSpace)

    monkeypatch.setattr(Canvas, "drawString", spy_draw_string)

    res = client.post(
        "/api/download",
        json={"standard": "code39", "data": "ABC", "add_checksum": True, "format": "pdf"},
    )
    assert res.status_code == 200
    assert res.data[:5] == b"%PDF-"
    assert "Original Input: ABC" in drawn_strings
    assert "Encoded Value: ABCX" in drawn_strings
    assert "Modulo-43 Checksum: X" in drawn_strings


# =========================================================
# Phase 3: Production Security Hardening Tests
# =========================================================

def test_production_config_requires_strong_secret(monkeypatch):
    from config import ProductionConfig

    monkeypatch.delenv("BARCODE_STUDIO_SECRET", raising=False)
    with pytest.raises(RuntimeError, match="BARCODE_STUDIO_SECRET"):
        create_app(ProductionConfig)

    # Short secret (< 32 chars) must be rejected
    monkeypatch.setenv("BARCODE_STUDIO_SECRET", "Ab1!Xy9@Qw2#")
    with pytest.raises(RuntimeError, match="BARCODE_STUDIO_SECRET"):
        create_app(ProductionConfig)

    # Known weak secret must be rejected
    monkeypatch.setenv("BARCODE_STUDIO_SECRET", "dev-barcode-studio-key")
    with pytest.raises(RuntimeError, match="BARCODE_STUDIO_SECRET"):
        create_app(ProductionConfig)

    # Repeated-character and repeated-substring secrets must be rejected even if >= 32 chars
    for bad_pattern in ("a" * 40, "abcdefghij" * 4, "SecretKey123" * 3):
        monkeypatch.setenv("BARCODE_STUDIO_SECRET", bad_pattern)
        with pytest.raises(RuntimeError, match="predictable or has insufficient entropy"):
            create_app(ProductionConfig)

    import secrets
    monkeypatch.setenv("BARCODE_STUDIO_SECRET", secrets.token_urlsafe(48))
    prod_app = create_app(ProductionConfig)
    assert prod_app.debug is False
    assert prod_app.config["SESSION_COOKIE_SECURE"] is True
    assert prod_app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert prod_app.config["SESSION_COOKIE_SAMESITE"] == "Lax"


def test_secret_not_exposed_in_html(client):
    res = client.get("/")
    assert res.status_code == 200
    assert b"BARCODE_STUDIO_SECRET" not in res.data
    assert b"dev-barcode-studio-key" not in res.data


def test_csrf_protection_enforced_on_post_only():
    from config import TestingConfig

    app = create_app(TestingConfig)
    with app.test_client() as raw_client:
        # GET endpoints remain accessible without CSRF
        assert raw_client.get("/").status_code == 200
        assert raw_client.get("/api/standards").status_code == 200

        # POST without CSRF token is rejected with 403
        for path in ("/api/generate", "/api/qr/generate", "/api/bulk/parse", "/api/labels/preview"):
            res = raw_client.post(path, json={"standard": "code128", "data": "TEST"})
            assert res.status_code == 403

        # POST with wrong CSRF token is rejected with 403
        bad = raw_client.post(
            "/api/generate",
            json={"standard": "code128", "data": "TEST"},
            headers={"X-CSRF-Token": "invalid-token"},
        )
        assert bad.status_code == 403


def test_rate_limiting_enforced(client):
    from barcode_studio.security import rate_limiter

    rate_limiter.reset()
    client.application.config["RATE_LIMIT_GENERATE"] = "2/60"

    r1 = client.post("/api/generate", json={"standard": "code128", "data": "TEST-1"})
    r2 = client.post("/api/generate", json={"standard": "code128", "data": "TEST-2"})
    r3 = client.post("/api/generate", json={"standard": "code128", "data": "TEST-3"})

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 429
    assert "Retry-After" in r3.headers


def test_security_headers_and_conditional_hsts(client):
    http_res = client.get("/")
    assert "Content-Security-Policy" in http_res.headers
    assert "script-src 'self'" in http_res.headers["Content-Security-Policy"]
    assert http_res.headers.get("X-Content-Type-Options") == "nosniff"
    assert http_res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert http_res.headers.get("X-Frame-Options") == "DENY"
    assert "Strict-Transport-Security" not in http_res.headers

    https_res = client.get("/", base_url="https://localhost")
    assert "Strict-Transport-Security" in https_res.headers


def test_upload_validation_rejects_bad_csv_and_logo(client):
    import io

    bad_ext = client.post(
        "/api/bulk/parse",
        data={"file": (io.BytesIO(b"sku\n123\n"), "malware.exe")},
        content_type="multipart/form-data",
    )
    assert bad_ext.status_code == 400

    binary_csv = client.post(
        "/api/bulk/parse",
        data={"file": (io.BytesIO(b"sku\x00\n123\n"), "data.csv")},
        content_type="multipart/form-data",
    )
    assert binary_csv.status_code == 400

    oversized_csv = client.post(
        "/api/bulk/parse",
        data={"file": (io.BytesIO(b"a" * (2 * 1024 * 1024 + 10)), "big.csv")},
        content_type="multipart/form-data",
    )
    assert oversized_csv.status_code == 413

    bad_logo = client.post(
        "/api/qr/generate",
        json={"qr_type": "text", "fields": {"text": "Hi"}, "logo_data_url": "data:text/html;base64,PGgxPkZha2U8L2gxPg=="},
    )
    assert bad_logo.status_code == 400


# =========================================================
# Phase 3.1: Security Audit Remediation Tests
# =========================================================

def test_fail_closed_environment_selection(monkeypatch):
    from config import DevelopmentConfig, ProductionConfig, TestingConfig, get_config

    monkeypatch.delenv("BARCODE_STUDIO_ENV", raising=False)
    with pytest.raises(RuntimeError, match="must be explicitly set"):
        get_config()

    for bad_env in ("", "   ", "staging", "prod", "devv"):
        monkeypatch.setenv("BARCODE_STUDIO_ENV", bad_env)
        with pytest.raises(RuntimeError):
            get_config()

    monkeypatch.setenv("BARCODE_STUDIO_ENV", "development")
    assert get_config() is DevelopmentConfig

    monkeypatch.setenv("BARCODE_STUDIO_ENV", "testing")
    assert get_config() is TestingConfig

    monkeypatch.setenv("BARCODE_STUDIO_ENV", "production")
    assert get_config() is ProductionConfig


def test_rate_limiter_expiry_cleanup_bounded_and_concurrent():
    import concurrent.futures
    import time
    from barcode_studio.security import SlidingWindowRateLimiter

    limiter = SlidingWindowRateLimiter(max_buckets=5)

    # Expired buckets are cleaned up without resetting active clients
    assert limiter.is_allowed("old-1", limit=1, window_seconds=0.05)[0] is True
    assert limiter.is_allowed("old-2", limit=1, window_seconds=0.05)[0] is True
    time.sleep(0.08)

    # Active client uses a longer window; adding new clients triggers cleanup
    assert limiter.is_allowed("active-1", limit=2, window_seconds=10)[0] is True
    for i in range(5):
        limiter.is_allowed(f"burst-{i}", limit=2, window_seconds=10)

    assert limiter.bucket_count() <= 5

    # Concurrent access remains thread-safe and enforces exact limit
    conc_limiter = SlidingWindowRateLimiter(max_buckets=100)

    def hit(_idx):
        return conc_limiter.is_allowed("shared-ip", limit=10, window_seconds=10)[0]

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(hit, range(25)))

    assert sum(1 for ok in results if ok) == 10


def test_bulk_endpoints_enforce_size_null_and_csv_error(client):
    oversized_text = "sku\n" + ("A" * (2 * 1024 * 1024 + 50))
    null_text = "sku\nABC\x00123\n"
    malformed_csv = 'sku,other\n1,"unclosed'

    for endpoint in ("/api/bulk/parse", "/api/bulk/validate", "/api/bulk/download"):
        res_big = client.post(
            endpoint,
            json={"csv_text": oversized_text, "column": "sku", "standard": "code128", "format": "png"},
        )
        assert res_big.status_code == 413

        res_null = client.post(
            endpoint,
            json={"csv_text": null_text, "column": "sku", "standard": "code128", "format": "png"},
        )
        assert res_null.status_code == 400

        res_malformed = client.post(
            endpoint,
            json={"csv_text": malformed_csv, "column": "sku", "standard": "code128", "format": "png"},
        )
        assert res_malformed.status_code == 400
        assert res_malformed.get_json()["error"] == "Malformed CSV format."


def test_permissions_policy_header_allows_camera_and_restricts_others(client):
    res = client.get("/")
    policy = res.headers.get("Permissions-Policy", "")
    assert "camera=(self)" in policy
    assert "microphone=()" in policy
    assert "geolocation=()" in policy


# =========================================================
# Scanner Separation & Standard QR Generation Tests
# =========================================================

def test_separated_1d_and_2d_scanner_ui(client):
    res = client.get("/")
    assert res.status_code == 200
    html = res.data.decode("utf-8")

    # Both local decoder bundles must be present
    assert "jsQR.min.js" in html
    assert "zxing.min.js" in html

    # Redundant mixed-mode capsule must be removed
    assert 'id="scannerModeCapsule"' not in html

    # 1D scanner must live inside studio1DPanel, 2D scanner inside studio2DPanel
    idx_1d_panel = html.index('id="studio1DPanel"')
    idx_2d_panel = html.index('id="studio2DPanel"')
    idx_1d_scanner = html.index('id="view-1d-scanner"')
    idx_2d_scanner = html.index('id="view-2d-scanner"')
    assert idx_1d_panel < idx_1d_scanner < idx_2d_panel < idx_2d_scanner


def test_short_qr_payload_generates_standard_qr_not_micro():
    import segno
    from barcode_studio.qr_service import generate_qr_svg, validate_qr_request

    req = validate_qr_request({"qr_type": "text", "fields": {"text": "Hi"}})
    qr = segno.make(req.payload_text, error=req.error, boost_error=False, micro=False)
    assert qr.is_micro is False
    svg = generate_qr_svg(req)
    assert "<svg" in svg
