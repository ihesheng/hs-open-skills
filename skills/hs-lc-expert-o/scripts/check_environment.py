#!/usr/bin/env python3
"""Read-only environment check for hs-lc-expert-o on Windows and macOS."""

from __future__ import annotations

import importlib.util
import os
import platform
import shutil
import sys
from pathlib import Path


PACKAGES = {
    "pdfplumber": "required",
    "markdown": "required",
    "weasyprint": "optional_pdf",
    "pypdfium2": "ocr_renderer",
    "pytesseract": "ocr",
    "PIL": "ocr",
    "pdf2image": "optional_ocr_fallback",
}


def find_tesseract() -> str | None:
    found = shutil.which("tesseract")
    if found:
        return found
    candidates = []
    if os.name == "nt":
        for key in ("ProgramFiles", "ProgramFiles(x86)"):
            base = os.environ.get(key)
            if base:
                candidates.append(Path(base) / "Tesseract-OCR" / "tesseract.exe")
    else:
        candidates.extend(
            (Path("/opt/homebrew/bin/tesseract"), Path("/usr/local/bin/tesseract"))
        )
    return str(next((path for path in candidates if path.is_file()), "")) or None


def main() -> int:
    print(f"platform: {platform.system()} {platform.release()}")
    print(f"python: {sys.version.split()[0]} ({sys.executable})")
    missing_required = []
    missing_ocr = []

    has_pypdfium2 = importlib.util.find_spec("pypdfium2") is not None
    has_pdf2image = importlib.util.find_spec("pdf2image") is not None
    has_pdftoppm = shutil.which("pdftoppm") is not None

    for name, group in PACKAGES.items():
        found = importlib.util.find_spec(name) is not None
        print(f"package {name}: {'OK' if found else 'MISSING'} [{group}]")
        if not found:
            if group == "required":
                missing_required.append(name)
            elif group == "ocr":
                missing_ocr.append(name)

    tesseract_path = find_tesseract()
    print(f"binary tesseract: {tesseract_path or 'MISSING'} [ocr]")
    if not tesseract_path:
        missing_ocr.append("tesseract")

    pdftoppm_path = shutil.which("pdftoppm")
    print(f"binary pdftoppm: {pdftoppm_path or 'MISSING'} [optional_ocr_fallback]")

    if has_pypdfium2:
        print("ocr_renderer: pypdfium2 (ready, no Poppler required)")
    elif has_pdf2image and has_pdftoppm:
        print("ocr_renderer: pdf2image+pdftoppm (fallback ready)")
    else:
        missing_ocr.append("pypdfium2 (or pdf2image+pdftoppm)")
        print("ocr_renderer: MISSING")

    if missing_ocr:
        print("OCR unavailable or incomplete: " + ", ".join(missing_ocr))
    else:
        print("OCR environment ready")

    if missing_required:
        print("Required components missing: " + ", ".join(missing_required))
        return 1
    print("Core environment ready")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
