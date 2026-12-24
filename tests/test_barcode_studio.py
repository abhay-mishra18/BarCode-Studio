"""Unit and integration tests for BarCode Studio."""

from __future__ import annotations

import pytest

from barcode_studio import create_app
from barcode_studio.validators import ValidationError, compute_gs1_check_digit, validate_barcode_data


@pytest.fixture()
def client():
    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as test_client:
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
