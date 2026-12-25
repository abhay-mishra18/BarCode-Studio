"""CSV-based bulk barcode validation and ZIP archive generation."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass
from typing import Any

from barcode_studio.generator import generate_raw_png, generate_svg
from barcode_studio.image_service import process_png
from barcode_studio.qr_service import generate_qr_png, generate_qr_svg, validate_qr_request
from barcode_studio.validators import ValidationError, validate_request_payload
from config import BARCODE_STANDARDS

MAX_BULK_ROWS = 500
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_-]+")
ALLOWED_BULK_STANDARDS = set(BARCODE_STANDARDS.keys()) | {"qr"}


@dataclass(frozen=True)
class BulkRowResult:
    """Validation result for a single CSV row."""

    row_number: int
    raw_value: str
    normalized_value: str
    valid: bool
    error: str | None


def parse_csv_columns_and_rows(csv_text: str) -> tuple[list[str], list[dict[str, str]]]:
    """Parse UTF-8 CSV text into headers and row dictionaries."""
    cleaned = csv_text.lstrip("\ufeff")
    if not cleaned.strip():
        raise ValidationError("The uploaded CSV file is empty.", field="csv")

    rows: list[dict[str, str]] = []
    try:
        reader = csv.DictReader(io.StringIO(cleaned), strict=True)
        if not reader.fieldnames:
            raise ValidationError("CSV file must include a header row with column names.", field="csv")

        headers = [h.strip() for h in reader.fieldnames if h and h.strip()]
        if not headers:
            raise ValidationError("No valid column headers found in CSV.", field="csv")

        for idx, row in enumerate(reader):
            if idx >= MAX_BULK_ROWS:
                raise ValidationError(
                    f"CSV exceeds the maximum limit of {MAX_BULK_ROWS} rows per batch.",
                    field="csv",
                )
            normalized_row = {
                (k.strip() if k else ""): (v if v is not None else "")
                for k, v in row.items()
            }
            rows.append(normalized_row)
    except csv.Error as exc:
        raise ValidationError("Malformed CSV format.", field="csv") from exc

    if not rows:
        raise ValidationError("CSV contains headers but no data rows.", field="csv")

    return headers, rows


def validate_bulk_records(
    rows: list[dict[str, str]],
    column: str,
    standard: str,
) -> list[BulkRowResult]:
    """Independently validate every record in the selected CSV column."""
    if standard not in ALLOWED_BULK_STANDARDS:
        raise ValidationError(f"Unsupported bulk format '{standard}'.", field="standard")

    results: list[BulkRowResult] = []
    for idx, row in enumerate(rows, start=1):
        raw_val = str(row.get(column, "")).strip()
        try:
            if standard == "qr":
                req = validate_qr_request({"qr_type": "text", "fields": {"text": raw_val}})
                results.append(
                    BulkRowResult(
                        row_number=idx,
                        raw_value=raw_val,
                        normalized_value=req.payload_text,
                        valid=True,
                        error=None,
                    )
                )
            else:
                req_1d = validate_request_payload({"standard": standard, "data": raw_val})
                results.append(
                    BulkRowResult(
                        row_number=idx,
                        raw_value=raw_val,
                        normalized_value=req_1d.normalized_data,
                        valid=True,
                        error=None,
                    )
                )
        except ValidationError as exc:
            results.append(
                BulkRowResult(
                    row_number=idx,
                    raw_value=raw_val,
                    normalized_value="",
                    valid=False,
                    error=exc.message,
                )
            )
    return results


def _unique_safe_filename(base_value: str, standard: str, ext: str, seen: dict[str, int]) -> str:
    """Create a collision-free safe filename inside the ZIP archive."""
    stem = SAFE_NAME_RE.sub("-", base_value).strip("-")[:40] or "barcode"
    candidate_base = f"{standard}-{stem}"
    count = seen.get(candidate_base, 0) + 1
    seen[candidate_base] = count
    if count == 1:
        return f"{candidate_base}.{ext}"
    return f"{candidate_base}_{count}.{ext}"


def build_bulk_zip(
    rows: list[dict[str, str]],
    column: str,
    standard: str,
    export_format: str = "png",
) -> tuple[bytes, int, int]:
    """Validate all rows, generate valid barcodes, and package them in a ZIP archive."""
    fmt = export_format.strip().lower()
    if fmt not in {"png", "svg"}:
        raise ValidationError("Bulk export format must be PNG or SVG.", field="format")

    validated = validate_bulk_records(rows, column, standard)
    valid_rows = [r for r in validated if r.valid]
    if not valid_rows:
        raise ValidationError("No valid rows found to export. Fix CSV errors and try again.", field="csv")

    zip_buf = io.BytesIO()
    seen_names: dict[str, int] = {}

    summary_buf = io.StringIO()
    summary_writer = csv.writer(summary_buf)
    summary_writer.writerow(["row", "input_value", "normalized_value", "status", "filename_or_error"])

    with zipfile.ZipFile(zip_buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in validated:
            if not item.valid:
                summary_writer.writerow([item.row_number, item.raw_value, "", "ERROR", item.error or "Invalid"])
                continue

            filename = _unique_safe_filename(item.normalized_value, standard, fmt, seen_names)
            if standard == "qr":
                qr_req = validate_qr_request({"qr_type": "text", "fields": {"text": item.raw_value}})
                if fmt == "svg":
                    file_bytes = generate_qr_svg(qr_req).encode("utf-8")
                else:
                    file_bytes, _, _ = generate_qr_png(qr_req)
            else:
                req_1d = validate_request_payload({"standard": standard, "data": item.raw_value})
                if fmt == "svg":
                    file_bytes = generate_svg(req_1d).encode("utf-8")
                else:
                    raw_png = generate_raw_png(req_1d)
                    file_bytes = process_png(raw_png, req_1d).data

            zf.writestr(filename, file_bytes)
            summary_writer.writerow([item.row_number, item.raw_value, item.normalized_value, "OK", filename])

        zf.writestr("batch-summary.csv", summary_buf.getvalue().encode("utf-8"))

    return zip_buf.getvalue(), len(valid_rows), len(validated) - len(valid_rows)
