#!/usr/bin/env python3
"""Cross-platform text/OCR extraction for PDF files."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

try:
    import pdfplumber
except ImportError:
    pdfplumber = None

try:
    import pytesseract
    from pdf2image import convert_from_path
except ImportError:
    pytesseract = None
    convert_from_path = None


def _find_tesseract() -> str | None:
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
        candidates.extend((Path("/opt/homebrew/bin/tesseract"), Path("/usr/local/bin/tesseract")))
    return str(next((path for path in candidates if path.is_file()), "")) or None


def _ocr_language() -> str:
    if pytesseract is None:
        return "eng"
    try:
        languages = set(pytesseract.get_languages(config=""))
    except Exception:
        return "eng"
    if {"chi_sim", "eng"}.issubset(languages):
        return "chi_sim+eng"
    if "eng" in languages:
        return "eng"
    return next(iter(languages), "eng")


def extract_with_pdfplumber(pdf_path: str) -> str | None:
    if pdfplumber is None:
        return None
    parts = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for number, page in enumerate(pdf.pages, 1):
                text = page.extract_text()
                if text and text.strip():
                    parts.append(f"=== Page {number} ===\n{text}")
    except Exception as exc:
        print(f"pdfplumber failed: {exc}", file=sys.stderr)
        return None
    result = "\n\n".join(parts)
    return result if result.strip() else None


def extract_with_ocr(pdf_path: str, language: str | None = None) -> str | None:
    if pytesseract is None or convert_from_path is None:
        print("OCR Python dependencies missing: pdf2image, pytesseract, pillow", file=sys.stderr)
        return None
    executable = _find_tesseract()
    if not executable:
        print("Tesseract not found on PATH or a common installation path", file=sys.stderr)
        return None
    if not shutil.which("pdftoppm"):
        print("Poppler pdftoppm not found on PATH", file=sys.stderr)
        return None

    pytesseract.pytesseract.tesseract_cmd = executable
    try:
        images = convert_from_path(pdf_path, dpi=300)
        lang = language or _ocr_language()
        parts = []
        for number, image in enumerate(images, 1):
            text = pytesseract.image_to_string(image, lang=lang)
            parts.append(f"=== Page {number} ===\n{text}")
        result = "\n\n".join(parts)
        return result if result.strip() else None
    except Exception as exc:
        print(f"OCR failed: {exc}", file=sys.stderr)
        return None


def extract_pdf_text(pdf_path: str, output_path: str | None = None, force_ocr: bool = False) -> str | None:
    source = Path(pdf_path).expanduser().resolve()
    if not source.is_file():
        print(f"PDF not found: {source}", file=sys.stderr)
        return None
    text = None if force_ocr else extract_with_pdfplumber(str(source))
    if not text:
        text = extract_with_ocr(str(source))
    if text and output_path:
        target = Path(output_path).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(f"text: {target}")
    return text


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract text from a PDF, with OCR fallback")
    parser.add_argument("pdf")
    parser.add_argument("output", nargs="?")
    parser.add_argument("--ocr", action="store_true", help="force OCR")
    args = parser.parse_args()
    text = extract_pdf_text(args.pdf, args.output, args.ocr)
    if not text:
        return 1
    if not args.output:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
