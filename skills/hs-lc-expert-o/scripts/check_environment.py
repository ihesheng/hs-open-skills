#!/usr/bin/env python3
"""Read-only environment check for hs-lc-expert-o on Windows and macOS."""

from __future__ import annotations

import importlib.util
import platform
import shutil
import sys


PACKAGES = {
    "pdfplumber": "required",
    "markdown": "required",
    "weasyprint": "required",
    "pdf2image": "ocr",
    "pytesseract": "ocr",
    "PIL": "ocr",
}

BINARIES = {
    "tesseract": "ocr",
    "pdftoppm": "ocr",
}


def main() -> int:
    print(f"platform: {platform.system()} {platform.release()}")
    print(f"python: {sys.version.split()[0]} ({sys.executable})")
    missing_required = []
    missing_ocr = []

    for name, group in PACKAGES.items():
        found = importlib.util.find_spec(name) is not None
        print(f"package {name}: {'OK' if found else 'MISSING'} [{group}]")
        if not found:
            (missing_required if group == "required" else missing_ocr).append(name)

    for name, group in BINARIES.items():
        path = shutil.which(name)
        print(f"binary {name}: {path or 'MISSING'} [{group}]")
        if not path:
            missing_ocr.append(name)

    if missing_ocr:
        print("OCR unavailable or incomplete: " + ", ".join(missing_ocr))
    if missing_required:
        print("Required components missing: " + ", ".join(missing_required))
        return 1
    print("Core environment ready")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
