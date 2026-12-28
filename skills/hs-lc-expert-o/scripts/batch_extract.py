#!/usr/bin/env python3
"""Batch-extract LC PDFs into an isolated, disposable workspace.

Phase 1 upgrades:
- Page-level hybrid extraction (text + per-page OCR via pypdfium2 + Tesseract)
  with full page coverage stats in manifest.json.
- Automatic exclusion of previously generated audit reports (prevents re-run
  pollution when auditing the same folder twice), plus optional --files lock.
- Non-zero exit code (2) when any file fails or has incomplete page coverage
  while still writing manifest.json for inspection and safe cleanup.
- Hardened cleanup() verifying workspace isolation and manifest binding.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import secrets
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

try:
    import pdfplumber
except ImportError:
    pdfplumber = None

from extract_pdf import extract_pdf_structured
from precheck_lc import precheck_text


TOOL_NAME = "ai-lc-expert"
MARKER_NAME = ".ai-lc-expert-workspace"
REPORT_GENERATOR_MARKER = "AI-LC-Expert-Report"
DEFAULT_WORKERS = 4


def is_generated_audit_report(pdf_path: Path) -> tuple[bool, str | None]:
    """Detect if a PDF in source_dir is a previously generated audit report."""
    # 1. Check PDF metadata written by generate_pdf_report.py
    if pdfplumber is not None:
        try:
            with pdfplumber.open(str(pdf_path)) as pdf:
                meta = pdf.metadata or {}
                for key in ("Creator", "Producer", "Author", "Subject", "Title"):
                    val = str(meta.get(key) or "")
                    if REPORT_GENERATOR_MARKER in val or "hs-lc-expert-o" in val:
                        return True, f"metadata:{key}"
        except Exception:
            pass

    # 2. Fallback filename heuristic for legacy reports without metadata
    name_lower = pdf_path.name.lower()
    if any(
        token in name_lower
        for token in ("审核报告", "审单报告", "审证报告", "lc_audit_report", "lc-audit-report")
    ):
        return True, "filename_pattern"

    return False, None


def find_pdfs(
    source_dir: Path,
    recursive: bool,
    explicit_files: list[str] | None = None,
    include_reports: bool = False,
) -> tuple[list[Path], list[dict[str, str]]]:
    """Return (selected_pdfs, skipped_reports)."""
    if explicit_files:
        candidates: list[Path] = []
        for entry in explicit_files:
            p = Path(entry)
            if not p.is_absolute():
                p = (source_dir / p).resolve()
            else:
                p = p.resolve()
            if not p.is_file() or p.suffix.lower() != ".pdf":
                raise ValueError(f"指定的输入PDF不存在或非PDF文件: {entry}")
            candidates.append(p)
        return sorted(set(candidates), key=lambda path: str(path).lower()), []

    iterator = source_dir.rglob("*") if recursive else source_dir.iterdir()
    all_pdfs = sorted(
        (path for path in iterator if path.is_file() and path.suffix.lower() == ".pdf"),
        key=lambda path: str(path).lower(),
    )

    if include_reports:
        return all_pdfs, []

    selected: list[Path] = []
    skipped: list[dict[str, str]] = []
    for path in all_pdfs:
        is_report, reason = is_generated_audit_report(path)
        if is_report:
            skipped.append(
                {
                    "original_name": path.name,
                    "original_path": str(path),
                    "reason": reason or "existing_report",
                }
            )
        else:
            selected.append(path)
    return selected, skipped


def make_workspace(source_dir: Path, requested: str | None) -> tuple[Path, str]:
    if requested:
        workspace = Path(requested).expanduser().resolve()
        if (
            workspace == source_dir
            or source_dir in workspace.parents
            or workspace in source_dir.parents
        ):
            raise ValueError("临时目录不能与原文件夹存在包含关系")
        if workspace.exists() and any(workspace.iterdir()):
            raise ValueError("指定的临时目录必须为空")
        workspace.mkdir(parents=True, exist_ok=True)
    else:
        parent = Path(tempfile.gettempdir()) / TOOL_NAME
        parent.mkdir(parents=True, exist_ok=True)
        workspace = Path(tempfile.mkdtemp(prefix="audit-", dir=parent)).resolve()

    token = secrets.token_hex(16)
    (workspace / MARKER_NAME).write_text(token, encoding="utf-8")
    return workspace, token


def safe_name(index: int, original: Path) -> str:
    digest = hashlib.sha256(str(original).encode("utf-8")).hexdigest()[:10]
    return f"doc_{index:03d}_{digest}.pdf"


def extract_one(item: dict[str, Any], visual_dir: Path) -> dict[str, Any]:
    t0 = time.perf_counter()
    pdf_path = Path(item["tmp_pdf"])
    txt_path = pdf_path.with_suffix(".txt")
    prefix = pdf_path.stem

    try:
        res = extract_pdf_structured(
            str(pdf_path),
            ocr_workers=2,
            visual_dir=visual_dir,
            visual_prefix=prefix,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        text = res["text"]
        precheck_json_path = None
        precheck_summary = None
        if text:
            txt_path.write_text(text, encoding="utf-8")
            tmp_txt = str(txt_path)
            pre = precheck_text(text, source_name=item["original_name"])
            if pre["is_swift_lc"] or pre["context_hints"]:
                pre_path = pdf_path.with_suffix(".precheck.json")
                pre_path.write_text(
                    json.dumps(pre, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                precheck_json_path = str(pre_path)
                precheck_summary = {
                    "is_swift_lc": pre["is_swift_lc"],
                    "field_count": pre["field_count"],
                    "hint_count": len(pre["context_hints"]),
                    "arithmetic_aids": pre["arithmetic_aids"],
                }
        else:
            tmp_txt = None

        return {
            **item,
            "tmp_txt": tmp_txt,
            "precheck_json": precheck_json_path,
            "precheck_summary": precheck_summary,
            "status": res["status"],
            "method": res["method"],
            "chars": res["chars"],
            "total_pages": res["total_pages"],
            "ok_pages": res["ok_pages"],
            "text_pages": res["text_pages"],
            "ocr_pages": res["ocr_pages"],
            "empty_pages": res["empty_pages"],
            "failed_pages": res["failed_pages"],
            "visual_check_pages": res["visual_check_pages"],
            "coverage_ratio": res["coverage_ratio"],
            "elapsed_ms": elapsed_ms,
            "pages": res["pages"],
            **({"error": res["error"]} if res.get("error") else {}),
        }
    except Exception as exc:  # preserve per-file failures in the manifest
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {
            **item,
            "tmp_txt": None,
            "status": "error",
            "method": None,
            "chars": 0,
            "total_pages": 0,
            "ok_pages": 0,
            "text_pages": 0,
            "ocr_pages": 0,
            "empty_pages": 0,
            "failed_pages": 0,
            "visual_check_pages": [],
            "coverage_ratio": 0.0,
            "elapsed_ms": elapsed_ms,
            "pages": [],
            "error": str(exc)[:300],
        }


def batch_extract(
    source: str,
    work_dir: str | None,
    workers: int,
    recursive: bool,
    explicit_files: list[str] | None = None,
    include_reports: bool = False,
) -> tuple[Path, dict[str, Any]]:
    t_start = time.perf_counter()
    source_dir = Path(source).expanduser().resolve()
    if not source_dir.is_dir():
        raise ValueError(f"原文件夹不存在: {source_dir}")

    pdfs, skipped_reports = find_pdfs(
        source_dir,
        recursive=recursive,
        explicit_files=explicit_files,
        include_reports=include_reports,
    )
    if not pdfs:
        raise ValueError(f"原文件夹中没有找到待审核PDF: {source_dir}")

    workspace, cleanup_token = make_workspace(source_dir, work_dir)
    visual_dir = workspace / "visual_pages"
    items: list[dict[str, Any]] = []
    for index, original in enumerate(pdfs, 1):
        copied = workspace / safe_name(index, original)
        shutil.copy2(original, copied)
        try:
            rel_path = str(original.relative_to(source_dir))
        except ValueError:
            rel_path = original.name
        items.append(
            {
                "original_name": original.name,
                "original_path": str(original),
                "relative_path": rel_path,
                "tmp_pdf": str(copied),
                "bytes": original.stat().st_size,
            }
        )

    results: list[dict[str, Any]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        future_map = {
            executor.submit(extract_one, item, visual_dir): item for item in items
        }
        for future in concurrent.futures.as_completed(future_map):
            result = future.result()
            results.append(result)
            print(
                f"[{result['status']}] {result['original_name']} "
                f"({result['ok_pages']}/{result['total_pages']} pages, "
                f"{result['chars']} chars, {result['method']}, {result['elapsed_ms']}ms)"
            )

    order = {item["original_path"]: index for index, item in enumerate(items)}
    results.sort(key=lambda result: order[result["original_path"]])

    total_pages = sum(r["total_pages"] for r in results)
    ok_pages = sum(r["ok_pages"] for r in results)
    failed_pages = sum(r["failed_pages"] for r in results)
    ok_count = sum(r["status"] == "ok" for r in results)
    partial_count = sum(r["status"] == "partial" for r in results)
    error_count = sum(r["status"] in ("error", "empty") for r in results)
    total_elapsed_ms = round((time.perf_counter() - t_start) * 1000, 1)

    manifest = {
        "tool": TOOL_NAME,
        "manifest_version": 2,
        "source_dir": str(source_dir),
        "work_dir": str(workspace),
        "cleanup_token": cleanup_token,
        "total_files": len(results),
        "ok_count": ok_count,
        "partial_count": partial_count,
        "error_count": error_count,
        "total_pages": total_pages,
        "ok_pages": ok_pages,
        "failed_pages": failed_pages,
        "coverage_ratio": round(ok_pages / total_pages, 4) if total_pages > 0 else 0.0,
        "elapsed_ms": total_elapsed_ms,
        "skipped_reports": skipped_reports,
        "files": results,
    }
    manifest_path = workspace / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if skipped_reports:
        print(f"skipped_existing_reports: {len(skipped_reports)}")
    print(f"manifest: {manifest_path}")
    print(
        f"summary: files_ok={ok_count}/{len(results)} partial={partial_count} "
        f"error={error_count} pages={ok_pages}/{total_pages} elapsed={total_elapsed_ms}ms"
    )
    return manifest_path, manifest


def cleanup(
    manifest_file: str, expected_source_dir: str | None = None, quiet: bool = False
) -> None:
    manifest_path = Path(manifest_file).expanduser().resolve()
    if not manifest_path.is_file():
        raise ValueError(f"manifest文件不存在: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("tool") != TOOL_NAME:
        raise ValueError("不是hs-lc-expert-o生成的manifest")

    workspace = Path(manifest["work_dir"]).resolve()
    source_dir = Path(manifest["source_dir"]).resolve()
    if expected_source_dir is not None:
        exp = Path(expected_source_dir).expanduser().resolve()
        if exp != source_dir:
            raise ValueError(
                f"manifest与目标原件目录不匹配: expected={exp}, manifest={source_dir}"
            )

    marker = workspace / MARKER_NAME
    token = marker.read_text(encoding="utf-8").strip() if marker.is_file() else ""
    tool_temp_root = (Path(tempfile.gettempdir()).resolve() / TOOL_NAME).resolve()
    forbidden = {
        Path(workspace.anchor).resolve(),
        Path.home().resolve(),
        Path.cwd().resolve(),
        source_dir,
        tool_temp_root,
    }
    in_tool_root = tool_temp_root in workspace.parents
    if (
        workspace.is_symlink()
        or not in_tool_root
        or workspace in forbidden
        or source_dir in workspace.parents
        or workspace in source_dir.parents
        or not token
        or token != manifest.get("cleanup_token")
    ):
        raise ValueError("临时目录安全校验失败（必须位于工具专用临时根目录内且校验标记匹配），拒绝删除")
    if manifest_path.parent != workspace:
        raise ValueError("manifest不在声明的临时目录内")

    shutil.rmtree(workspace)
    if not quiet:
        print(f"已清理临时目录: {workspace}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="批量提取信用证及交单PDF（页级混合OCR）")
    parser.add_argument("source", nargs="?", help="包含PDF的原文件夹")
    parser.add_argument("--work-dir", help="空的临时目录；默认自动创建唯一目录")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    parser.add_argument("--recursive", action="store_true", help="递归扫描子目录")
    parser.add_argument(
        "--files",
        nargs="+",
        help="显式锁定待审核的PDF文件名或路径（仅处理指定列表）",
    )
    parser.add_argument(
        "--include-reports",
        action="store_true",
        help="不过滤目录内已有的审核报告PDF",
    )
    parser.add_argument(
        "--cleanup", metavar="MANIFEST", help="安全清理指定manifest对应的临时目录"
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.cleanup:
            if args.source:
                raise ValueError("--cleanup不能与原文件夹同时使用")
            cleanup(args.cleanup)
            return 0
        if not args.source:
            raise ValueError("请提供原文件夹，或使用--cleanup <manifest.json>")
        _, manifest = batch_extract(
            args.source,
            args.work_dir,
            args.workers,
            args.recursive,
            explicit_files=args.files,
            include_reports=args.include_reports,
        )
        # Non-zero exit code (2) when any file failed or has missing/needs-visual pages
        if manifest["error_count"] > 0 or manifest["partial_count"] > 0 or manifest["failed_pages"] > 0:
            return 2
        return 0
    except Exception as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
