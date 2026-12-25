# BarCode Studio

**A modern, full-featured Barcode & QR Code Studio** built with Python, Flask, JavaScript, and industry-standard barcode libraries.

🌐 **Live Demo:** https://barcode-studio-web.vercel.app/

## Features

### 1. 1D Barcode Generation
Supports five industry-standard barcode formats:

- **Code 128** — High-density alphanumeric encoding.
- **Code 39** — Industrial barcode format with optional Modulo-43 checksum.
- **EAN-13** — GS1/GTIN-13 retail format with automatic or verified Modulo-10 check digit.
- **UPC-A** — GS1/GTIN-12 retail format with automatic or verified Modulo-10 check digit.
- **ITF (Interleaved 2 of 5)** — Compact even-length numeric symbology.

### 2. 2D QR Code Generation
- Generate standard QR codes.
- Support for different types of text and data.
- Download generated QR codes.

### 3. Barcode & QR Scanning
- Dedicated 1D barcode scanner.
- Dedicated 2D QR code scanner.
- Scan using your device camera.
- Upload images to detect and decode barcodes or QR codes.
- Separate scanning interfaces for 1D and 2D formats.

### 4. Customization & Preview
- Live barcode vector preview.
- Custom foreground and background colors.
- WCAG contrast checking.
- Adjustable bar width, height, quiet zone, label font size, and spacing.
- DPI selection for print-quality output.

### 5. Export & Printing
- PNG export.
- SVG vector export.
- Print-ready A4 PDF generation.
- A4 label sheet designer with multiple grid layouts and physical dimensions.

### 6. Bulk Generation
- Generate multiple barcodes using CSV input.
- Validate input data before generation.
- Export generated barcode files.

### 7. Additional Features
- Persistent browser session history.
- One-click restoration of previous work.
- Clear distinction between ordinary encoded data and GS1/GTIN identifiers.

## Tech Stack

| Technology | Purpose |
|---|---|
| Python | Backend development |
| Flask | Web application framework |
| python-barcode | 1D barcode generation |
| Segno | QR code generation |
| Pillow | Image processing |
| ReportLab | PDF generation |
| JavaScript | Frontend interactions and scanning |
| jsQR | QR code image decoding |
| ZXing | 1D barcode decoding |
| HTML & CSS | User interface and styling |
| Pytest | Automated testing |

## Local Setup

### 1. Clone the repository

```bash
git clone https://github.com/abhay-mishra18/BarCode-Studio.git
cd BarCode-Studio
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

### 3. Activate the environment

**Windows (CMD):**
```cmd
.venv\Scripts\activate
```

**Windows (PowerShell):**
```powershell
.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
source .venv/bin/activate
```

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

### 5. Configure the environment

**Windows (CMD):**
```cmd
set BARCODE_STUDIO_ENV=development
```

**PowerShell:**
```powershell
$env:BARCODE_STUDIO_ENV="development"
```

**macOS / Linux:**
```bash
export BARCODE_STUDIO_ENV=development
```

### 6. Run the application

```bash
python app.py
```

Open your browser at:

http://127.0.0.1:5000

## Running Tests

Run the complete automated test suite:

```bash
pytest -v
```

## Production Configuration

For production deployments, configure these environment variables securely:

| Variable | Purpose |
|---|---|
| `BARCODE_STUDIO_ENV` | Set to `production` |
| `BARCODE_STUDIO_SECRET` | Strong random secret of at least 32 characters |

Never commit secrets, API keys, or production credentials to the repository.

## Deployment

The application is deployed on Vercel:

**Live Application:** https://barcode-studio-web.vercel.app/

## Repository

GitHub: https://github.com/abhay-mishra18/BarCode-Studio

---

Built with Python and a focus on usability, reliability, security, and practical barcode workflows.
