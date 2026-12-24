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
