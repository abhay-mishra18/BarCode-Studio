# BarCode Studio

A modern, production-quality Barcode Generator web application built with **Python**, **Flask**, **python-barcode**, **Pillow**, and **ReportLab**.

## Features

- **5 Industry Barcode Standards**:
  - **Code 128** — High-density alphanumeric symbology for general-purpose labeling
  - **Code 39** — Industrial symbology with optional Modulo-43 checksum
  - **EAN-13** — GS1/GTIN-13 retail format with automatic or verified Modulo-10 check digit
  - **UPC-A** — GS1/GTIN-12 retail format with automatic or verified Modulo-10 check digit
  - **ITF (Interleaved 2 of 5)** — Compact even-length numeric symbology
- **Clear GS1/GTIN Distinction**: Explicitly distinguishes ordinary encoded data from GS1/GTIN product identifier formats.
- **Live Vector Preview & Customization**: Foreground/background colors with WCAG contrast check, bar width, bar height, quiet zone, label font size, spacing, and DPI selection.
- **Multi-Format Exports**: Download crisp **PNG**, **SVG**, and print-ready **A4 PDF** files.
- **Session History**: Persistent browser history with one-click restoration.

## Local Setup

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000` in your browser.

## Running Tests

```bash
pytest -v
```
