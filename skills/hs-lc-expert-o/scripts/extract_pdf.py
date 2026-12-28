#!/usr/bin/env python3
"""Cross-platform page-level hybrid text/OCR extraction for PDF files.

Phase 1 (hardened after Codex review):
- Page-level detection: triggers OCR on blank pages, ANY page with large
  embedded scan image (>=25% area, even with long headers), or low-text pages
  with small endorsement/stamp images (>=5% area).
- Net-new OCR check: if a page had header text + large scan image, checks
  whether OCR actually extracted net-new body text beyond the header; if not,
  flags `needs_visual` and exports PNG evidence instead of false `ok`.
- Poppler-free rendering via pypdfium2 with process-wide serialization lock
  (_PDFIUM_LOCK) and Tesseract per-page timeout.
- Unified exit codes: 0 = all pages ok, 2 = partial/empty/needs_visual, 1 = fatal error.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import sys
import threading
from pathlib import Path
from typing import Any

try:
    import pdfplumber
except ImportError:
    pdfplumber = None

try:
    import pypdfium2 as pdfium
except ImportError:
    pdfium = None

try:
    import pytesseract
except ImportError:
    pytesseract = None

try:
    from pdf2image import convert_from_path
except ImportError:
    convert_from_path = None


# PDFium is not thread-safe within a single process; serialize all PDFium calls.
_PDFIUM_LOCK = threading.Lock()
_OCR_META_LOCK = threading.RLock()
_CACHED_TESSERACT: str | None = None
_CACHED_TESSERACT_CHECKED = False
_CACHED_OCR_LANG: str | None = None

DEFAULT_OCR_DPI = 200
RETRY_OCR_DPI = 300
OCR_TIMEOUT_SECONDS = 60
LOW_TEXT_CHAR_THRESHOLD = 80
LARGE_IMAGE_RATIO_THRESHOLD = 0.25
SMALL_IMAGE_RATIO_THRESHOLD = 0.05
LOW_OCR_CHAR_THRESHOLD = 40
MIN_NET_NEW_OCR_CHARS = 20


def _find_tesseract() -> str | None:
    global _CACHED_TESSERACT, _CACHED_TESSERACT_CHECKED
    with _OCR_META_LOCK:
        if _CACHED_TESSERACT_CHECKED:
            return _CACHED_TESSERACT
        found = shutil.which("tesseract")
        if not found:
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
            found = str(next((path for path in candidates if path.is_file()), "")) or None
        _CACHED_TESSERACT = found
        _CACHED_TESSERACT_CHECKED = True
        return found


def _ocr_language() -> str:
    global _CACHED_OCR_LANG
    if pytesseract is None:
        return "eng"
    with _OCR_META_LOCK:
        if _CACHED_OCR_LANG is not None:
            return _CACHED_OCR_LANG
        executable = _find_tesseract()
        if executable:
            pytesseract.pytesseract.tesseract_cmd = executable
        try:
            languages = set(pytesseract.get_languages(config=""))
        except Exception:
            _CACHED_OCR_LANG = "eng"
            return _CACHED_OCR_LANG
        if {"chi_sim", "eng"}.issubset(languages):
            _CACHED_OCR_LANG = "chi_sim+eng"
        elif "eng" in languages:
            _CACHED_OCR_LANG = "eng"
        else:
            _CACHED_OCR_LANG = next(iter(languages), "eng")
        return _CACHED_OCR_LANG


def _ocr_renderer_available() -> str | None:
    if pdfium is not None:
        return "pypdfium2"
    if convert_from_path is not None and shutil.which("pdftoppm"):
        return "pdf2image"
    return None


def _render_pages_to_pil(pdf_path: str, page_numbers: list[int], dpi: int) -> dict[int, Any]:
    """Render 1-based page_numbers to PIL Images. Thread-safe via _PDFIUM_LOCK."""
    if not page_numbers:
        return {}

    rendered: dict[int, Any] = {}
    if pdfium is not None:
        scale = dpi / 72.0
        with _PDFIUM_LOCK:
            doc = pdfium.PdfDocument(pdf_path)
            try:
                total = len(doc)
                for page_no in page_numbers:
                    if 1 <= page_no <= total:
                        page = doc[page_no - 1]
                        try:
                            bitmap = page.render(scale=scale)
                            try:
                                pil_img = bitmap.to_pil().copy()
                                rendered[page_no] = pil_img
                            finally:
                                if hasattr(bitmap, "close"):
                                    bitmap.close()
                        finally:
                            if hasattr(page, "close"):
                                page.close()
            finally:
                doc.close()
        return rendered

    if convert_from_path is not None and shutil.which("pdftoppm"):
        for page_no in page_numbers:
            images = convert_from_path(
                pdf_path, dpi=dpi, first_page=page_no, last_page=page_no
            )
            if images:
                rendered[page_no] = images[0]
        return rendered

    return {}


def _page_image_ratio(page: Any) -> float:
    try:
        page_area = float(page.width) * float(page.height)
        if page_area <= 0:
            return 0.0
        img_area = 0.0
        for img in getattr(page, "images", []) or []:
            w = max(0.0, float(img.get("width", 0.0)))
            h = max(0.0, float(img.get("height", 0.0)))
            img_area += w * h
        return min(1.0, round(img_area / page_area, 3))
    except Exception:
        return 0.0


def _non_ws_len(text: str | None) -> int:
    if not text:
        return 0
    return len("".join(text.split()))


def _net_new_ocr_chars(raw_text: str, ocr_text: str) -> int:
    """Count non-whitespace chars in OCR lines not already covered by raw_text."""
    if not ocr_text:
        return 0
    if not raw_text:
        return _non_ws_len(ocr_text)
    raw_norm = "".join(raw_text.lower().split())
    new_chars = 0
    for line in ocr_text.splitlines():
        line_norm = "".join(line.lower().split())
        if not line_norm:
            continue
        if line_norm not in raw_norm:
            new_chars += len(line_norm)
    return new_chars


def _ocr_single_image(image: Any, lang: str) -> str:
    text = pytesseract.image_to_string(image, lang=lang, timeout=OCR_TIMEOUT_SECONDS)
    return (text or "").strip()


def _merge_header_and_ocr(raw_text: str, ocr_text: str) -> str:
    if not raw_text:
        return ocr_text
    if not ocr_text:
        return raw_text
    raw_norm = "".join(raw_text.lower().split())
    ocr_norm = "".join(ocr_text.lower().split())
    if raw_norm in ocr_norm:
        return ocr_text
    return f"{raw_text.strip()}\n{ocr_text.strip()}"


def extract_pdf_structured(
    pdf_path: str,
    force_ocr: bool = False,
    language: str | None = None,
    dpi: int = DEFAULT_OCR_DPI,
    retry_dpi: int = RETRY_OCR_DPI,
    ocr_workers: int = 2,
    visual_dir: str | Path | None = None,
    visual_prefix: str = "page",
) -> dict[str, Any]:
    """Extract PDF with page-level hybrid text + OCR and full coverage reporting."""
    source = Path(pdf_path).expanduser().resolve()
    if not source.is_file():
        return {
            "text": None,
            "total_pages": 0,
            "ok_pages": 0,
            "text_pages": 0,
            "ocr_pages": 0,
            "empty_pages": 0,
            "failed_pages": 0,
            "visual_check_pages": [],
            "coverage_ratio": 0.0,
            "method": None,
            "status": "error",
            "chars": 0,
            "pages": [],
            "error": f"PDF not found: {source}",
        }

    if pdfplumber is None:
        return {
            "text": None,
            "total_pages": 0,
            "ok_pages": 0,
            "text_pages": 0,
            "ocr_pages": 0,
            "empty_pages": 0,
            "failed_pages": 0,
            "visual_check_pages": [],
            "coverage_ratio": 0.0,
            "method": None,
            "status": "error",
            "chars": 0,
            "pages": [],
            "error": "pdfplumber 未安装",
        }

    page_records: list[dict[str, Any]] = []
    raw_texts: dict[int, str] = {}
    pages_needing_ocr: list[int] = []

    try:
        with pdfplumber.open(str(source)) as pdf:
            total_pages = len(pdf.pages)
            for page_no, page in enumerate(pdf.pages, 1):
                raw_text = (page.extract_text() or "").strip()
                non_ws = _non_ws_len(raw_text)
                img_ratio = _page_image_ratio(page)
                # Trigger OCR if:
                # 1. force_ocr
                # 2. blank text layer
                # 3. large embedded image (>=25% page area), EVEN IF header text is long
                # 4. low text (<80 chars) + visible image (>=5% page area, e.g. endorsement/stamp)
                needs_ocr = (
                    force_ocr
                    or non_ws == 0
                    or img_ratio >= LARGE_IMAGE_RATIO_THRESHOLD
                    or (non_ws < LOW_TEXT_CHAR_THRESHOLD and img_ratio >= SMALL_IMAGE_RATIO_THRESHOLD)
                )
                raw_texts[page_no] = raw_text
                note = None
                if needs_ocr and not force_ocr and non_ws > 0:
                    note = (
                        "text_with_large_image"
                        if img_ratio >= LARGE_IMAGE_RATIO_THRESHOLD
                        else "low_text_with_image"
                    )
                page_records.append(
                    {
                        "page_no": page_no,
                        "method": "pdfplumber" if (not needs_ocr and non_ws > 0) else "pending_ocr",
                        "status": "ok" if (not needs_ocr and non_ws > 0) else "pending",
                        "chars": non_ws,
                        "image_ratio": img_ratio,
                        "dpi_used": None,
                        "visual_image": None,
                        "note": note,
                    }
                )
                if needs_ocr:
                    pages_needing_ocr.append(page_no)
    except Exception as exc:
        return {
            "text": None,
            "total_pages": 0,
            "ok_pages": 0,
            "text_pages": 0,
            "ocr_pages": 0,
            "empty_pages": 0,
            "failed_pages": 0,
            "visual_check_pages": [],
            "coverage_ratio": 0.0,
            "method": None,
            "status": "error",
            "chars": 0,
            "pages": [],
            "error": f"pdfplumber failed: {exc}",
        }

    ocr_texts: dict[int, str] = {}
    visual_out_dir = Path(visual_dir) if visual_dir else None
    if visual_out_dir:
        visual_out_dir.mkdir(parents=True, exist_ok=True)

    if pages_needing_ocr:
        renderer = _ocr_renderer_available()
        tesseract_cmd = _find_tesseract()
        ocr_ready = bool(pytesseract is not None and renderer and tesseract_cmd)

        if not ocr_ready:
            missing_parts = []
            if pytesseract is None:
                missing_parts.append("pytesseract")
            if not renderer:
                missing_parts.append("pypdfium2/pdftoppm")
            if not tesseract_cmd:
                missing_parts.append("tesseract")
            reason = f"OCR不可用(缺少: {', '.join(missing_parts)})"
            # Still export visual PNGs if renderer is available so human/multimodal can inspect
            fallback_imgs: dict[int, Any] = {}
            if renderer and visual_out_dir is not None:
                try:
                    fallback_imgs = _render_pages_to_pil(str(source), pages_needing_ocr, dpi)
                except Exception:
                    fallback_imgs = {}
            for rec in page_records:
                pno = rec["page_no"]
                if pno in pages_needing_ocr:
                    rec["method"] = "none"
                    rec["status"] = "error"
                    rec["note"] = reason
                    if pno in fallback_imgs and visual_out_dir is not None:
                        png_path = visual_out_dir / f"{visual_prefix}_p{pno:03d}.png"
                        try:
                            fallback_imgs[pno].save(str(png_path), format="PNG")
                            rec["visual_image"] = str(png_path)
                        except Exception:
                            pass
        else:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
            lang = language or _ocr_language()
            try:
                rendered_200 = _render_pages_to_pil(str(source), pages_needing_ocr, dpi)
            except Exception as exc:
                rendered_200 = {}
                for rec in page_records:
                    if rec["page_no"] in pages_needing_ocr:
                        rec["method"] = "none"
                        rec["status"] = "error"
                        rec["note"] = f"页面渲染失败: {exc}"

            if rendered_200:
                workers = max(1, min(ocr_workers, len(rendered_200), 4))
                with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                    future_map = {
                        pool.submit(_ocr_single_image, img, lang): page_no
                        for page_no, img in rendered_200.items()
                    }
                    for future in concurrent.futures.as_completed(future_map):
                        page_no = future_map[future]
                        try:
                            ocr_texts[page_no] = future.result()
                        except Exception as exc:
                            ocr_texts[page_no] = ""
                            page_records[page_no - 1]["note"] = f"OCR失败: {exc}"

                # Adaptive retry at higher DPI for pages with low total OR low net-new OCR yield
                retry_pages = []
                for p in pages_needing_ocr:
                    if p not in rendered_200 or retry_dpi <= dpi:
                        continue
                    ocr_t = ocr_texts.get(p, "")
                    raw_t = raw_texts.get(p, "")
                    if _non_ws_len(ocr_t) < LOW_OCR_CHAR_THRESHOLD or (
                        raw_t and _net_new_ocr_chars(raw_t, ocr_t) < MIN_NET_NEW_OCR_CHARS
                    ):
                        retry_pages.append(p)

                rendered_retry: dict[int, Any] = {}
                if retry_pages:
                    try:
                        rendered_retry = _render_pages_to_pil(str(source), retry_pages, retry_dpi)
                    except Exception:
                        rendered_retry = {}
                    if rendered_retry:
                        workers_r = max(1, min(ocr_workers, len(rendered_retry), 4))
                        with concurrent.futures.ThreadPoolExecutor(max_workers=workers_r) as pool:
                            future_map = {
                                pool.submit(_ocr_single_image, img, lang): page_no
                                for page_no, img in rendered_retry.items()
                            }
                            for future in concurrent.futures.as_completed(future_map):
                                page_no = future_map[future]
                                try:
                                    retry_text = future.result()
                                    if _non_ws_len(retry_text) > _non_ws_len(
                                        ocr_texts.get(page_no, "")
                                    ):
                                        ocr_texts[page_no] = retry_text
                                        page_records[page_no - 1]["dpi_used"] = retry_dpi
                                except Exception:
                                    pass

                for page_no in pages_needing_ocr:
                    rec = page_records[page_no - 1]
                    if rec["status"] == "error":
                        continue
                    raw_t = raw_texts.get(page_no, "")
                    ocr_t = ocr_texts.get(page_no, "")
                    merged = _merge_header_and_ocr(raw_t, ocr_t)
                    ocr_non_ws = _non_ws_len(ocr_t)
                    net_new = _net_new_ocr_chars(raw_t, ocr_t)
                    merged_non_ws = _non_ws_len(merged)
                    if rec["dpi_used"] is None:
                        rec["dpi_used"] = dpi

                    had_existing_text = _non_ws_len(raw_t) > 0
                    if ocr_non_ws > 0:
                        rec["method"] = "ocr"
                        rec["chars"] = merged_non_ws
                        raw_texts[page_no] = merged
                        if had_existing_text and net_new < MIN_NET_NEW_OCR_CHARS:
                            # OCR only re-read the header; scanned region yielded no real body text
                            rec["status"] = "needs_visual"
                            rec["note"] = "ocr_no_new_body_text"
                        elif ocr_non_ws < LOW_OCR_CHAR_THRESHOLD:
                            rec["status"] = "needs_visual"
                            rec["note"] = "low_ocr_yield"
                        else:
                            rec["status"] = "ok"
                    else:
                        rec["method"] = "ocr"
                        rec["chars"] = merged_non_ws
                        rec["status"] = "needs_visual" if merged_non_ws > 0 else "empty"
                        rec["note"] = "ocr_empty"

                    if rec["status"] in ("empty", "needs_visual") and visual_out_dir is not None:
                        img_to_save = rendered_retry.get(page_no) or rendered_200.get(page_no)
                        if img_to_save is not None:
                            png_path = visual_out_dir / f"{visual_prefix}_p{page_no:03d}.png"
                            try:
                                img_to_save.save(str(png_path), format="PNG")
                                rec["visual_image"] = str(png_path)
                            except Exception:
                                pass

    parts: list[str] = []
    total_real_chars = 0
    for rec in page_records:
        page_no = rec["page_no"]
        page_text = (raw_texts.get(page_no) or "").strip()
        if _non_ws_len(page_text) > 0:
            parts.append(f"=== Page {page_no} [{rec['method']}] ===\n{page_text}")
            total_real_chars += _non_ws_len(page_text)

    final_text = "\n\n".join(parts) if parts else None

    text_pages = sum(1 for r in page_records if r["method"] == "pdfplumber" and r["status"] == "ok")
    ocr_pages = sum(1 for r in page_records if r["method"] == "ocr" and r["status"] == "ok")
    ok_pages = text_pages + ocr_pages
    empty_pages = sum(1 for r in page_records if r["status"] == "empty")
    failed_pages = sum(1 for r in page_records if r["status"] in ("empty", "error"))
    visual_check_pages = [
        r["page_no"] for r in page_records if r["status"] in ("needs_visual", "empty", "error")
    ]
    coverage_ratio = round(ok_pages / total_pages, 4) if total_pages > 0 else 0.0

    if text_pages > 0 and ocr_pages > 0:
        overall_method = "hybrid"
    elif text_pages > 0:
        overall_method = "pdfplumber"
    elif ocr_pages > 0:
        overall_method = "ocr"
    else:
        overall_method = None

    if total_pages == 0:
        overall_status = "empty"
    elif failed_pages == 0 and not visual_check_pages and total_real_chars > 0:
        overall_status = "ok"
    elif total_real_chars == 0:
        overall_status = "error" if any(r["status"] == "error" for r in page_records) else "empty"
    else:
        overall_status = "partial"

    return {
        "text": final_text,
        "total_pages": total_pages,
        "ok_pages": ok_pages,
        "text_pages": text_pages,
        "ocr_pages": ocr_pages,
        "empty_pages": empty_pages,
        "failed_pages": failed_pages,
        "visual_check_pages": visual_check_pages,
        "coverage_ratio": coverage_ratio,
        "method": overall_method,
        "status": overall_status,
        "chars": total_real_chars,
        "pages": page_records,
        "error": None if overall_status in ("ok", "partial") else "未能提取有效正文或存在OCR失败页",
    }


def extract_with_pdfplumber(pdf_path: str) -> str | None:
    if pdfplumber is None:
        return None
    parts = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for number, page in enumerate(pdf.pages, 1):
                text = (page.extract_text() or "").strip()
                if _non_ws_len(text) > 0:
                    parts.append(f"=== Page {number} ===\n{text}")
    except Exception as exc:
        print(f"pdfplumber failed: {exc}", file=sys.stderr)
        return None
    return "\n\n".join(parts) if parts else None


def extract_with_ocr(pdf_path: str, language: str | None = None) -> str | None:
    result = extract_pdf_structured(pdf_path, force_ocr=True, language=language)
    return result["text"]


def extract_pdf_text(
    pdf_path: str, output_path: str | None = None, force_ocr: bool = False
) -> str | None:
    result = extract_pdf_structured(pdf_path, force_ocr=force_ocr)
    text = result["text"]
    if text and output_path:
        target = Path(output_path).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(f"text: {target}")
    return text


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract text from a PDF with page-level hybrid OCR fallback"
    )
    parser.add_argument("pdf")
    parser.add_argument("output", nargs="?")
    parser.add_argument("--ocr", action="store_true", help="force OCR on all pages")
    parser.add_argument("--json-meta", action="store_true", help="print structured metadata JSON to stderr")
    args = parser.parse_args()

    source = Path(args.pdf).expanduser().resolve()
    if not source.is_file() or pdfplumber is None:
        print(f"错误: PDF 不存在或缺少 pdfplumber: {source}", file=sys.stderr)
        return 1

    result = extract_pdf_structured(str(source), force_ocr=args.ocr)
    if args.json_meta:
        meta = {k: v for k, v in result.items() if k != "text"}
        print(json.dumps(meta, ensure_ascii=False, indent=2), file=sys.stderr)

    text = result["text"]
    if text:
        if args.output:
            target = Path(args.output).expanduser().resolve()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            print(f"text: {target}")
        else:
            print(text)

    # Unified exit code contract with batch_extract.py:
    # 0 = all pages ok, 2 = empty/partial/needs_visual, 1 = fatal error
    if result["status"] == "ok":
        return 0
    if result["status"] in ("partial", "empty") or result["visual_check_pages"]:
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
