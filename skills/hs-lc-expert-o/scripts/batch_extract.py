#!/usr/bin/env python3
"""Batch-extract LC PDFs into an isolated, disposable workspace."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import secrets
import shutil
import sys
import tempfile
from pathlib import Path

from extract_pdf import extract_with_ocr, extract_with_pdfplumber


TOOL_NAME = "hs-lc-expert-o"
MARKER_NAME = ".hs-lc-expert-o-workspace"
DEFAULT_WORKERS = 4


def find_pdfs(source_dir: Path, recursive: bool) -> list[Path]:
    iterator = source_dir.rglob("*") if recursive else source_dir.iterdir()
    return sorted(
        (path for path in iterator if path.is_file() and path.suffix.lower() == ".pdf"),
        key=lambda path: str(path).lower(),
    )


def make_workspace(source_dir: Path, requested: str | None) -> tuple[Path, str]:
    if requested:
        workspace = Path(requested).expanduser().resolve()
        if workspace == source_dir or source_dir in workspace.parents:
            raise ValueError("临时目录不能是原文件夹或其子目录")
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


def extract_one(item: dict) -> dict:
    pdf_path = Path(item["tmp_pdf"])
    txt_path = pdf_path.with_suffix(".txt")
    try:
        text = extract_with_pdfplumber(str(pdf_path))
        method = "pdfplumber"
        if not text or not text.strip():
            text = extract_with_ocr(str(pdf_path))
            method = "ocr"
        if not text or not text.strip():
            return {**item, "tmp_txt": None, "status": "empty", "method": None, "chars": 0}
        txt_path.write_text(text, encoding="utf-8")
        return {
            **item,
            "tmp_txt": str(txt_path),
            "status": "ok",
            "method": method,
            "chars": len(text),
        }
    except Exception as exc:  # preserve per-file failures in the manifest
        return {
            **item,
            "tmp_txt": None,
            "status": "error",
            "method": None,
            "chars": 0,
            "error": str(exc)[:300],
        }


def batch_extract(source: str, work_dir: str | None, workers: int, recursive: bool) -> Path:
    source_dir = Path(source).expanduser().resolve()
    if not source_dir.is_dir():
        raise ValueError(f"原文件夹不存在: {source_dir}")

    pdfs = find_pdfs(source_dir, recursive)
    if not pdfs:
        raise ValueError(f"原文件夹中没有找到PDF: {source_dir}")

    workspace, cleanup_token = make_workspace(source_dir, work_dir)
    items = []
    for index, original in enumerate(pdfs, 1):
        copied = workspace / safe_name(index, original)
        shutil.copy2(original, copied)
        items.append(
            {
                "original_name": original.name,
                "original_path": str(original),
                "relative_path": str(original.relative_to(source_dir)),
                "tmp_pdf": str(copied),
                "bytes": original.stat().st_size,
            }
        )

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        future_map = {executor.submit(extract_one, item): item for item in items}
        for future in concurrent.futures.as_completed(future_map):
            result = future.result()
            results.append(result)
            print(f"[{result['status']}] {result['original_name']} ({result['chars']} chars)")

    order = {item["original_path"]: index for index, item in enumerate(items)}
    results.sort(key=lambda result: order[result["original_path"]])
    manifest = {
        "tool": TOOL_NAME,
        "manifest_version": 1,
        "source_dir": str(source_dir),
        "work_dir": str(workspace),
        "cleanup_token": cleanup_token,
        "total_files": len(results),
        "ok_count": sum(result["status"] == "ok" for result in results),
        "files": results,
    }
    manifest_path = workspace / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"manifest: {manifest_path}")
    print(f"success: {manifest['ok_count']}/{manifest['total_files']}")
    return manifest_path


def cleanup(manifest_file: str) -> None:
    manifest_path = Path(manifest_file).expanduser().resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("tool") != TOOL_NAME:
        raise ValueError("不是 hs-lc-expert-o 生成的 manifest")

    workspace = Path(manifest["work_dir"]).resolve()
    source_dir = Path(manifest["source_dir"]).resolve()
    marker = workspace / MARKER_NAME
    token = marker.read_text(encoding="utf-8") if marker.is_file() else ""
    forbidden = {Path(workspace.anchor).resolve(), Path.home().resolve(), Path.cwd().resolve(), source_dir}
    if workspace in forbidden or token != manifest.get("cleanup_token"):
        raise ValueError("临时目录安全校验失败，拒绝删除")
    if manifest_path.parent != workspace:
        raise ValueError("manifest 不在声明的临时目录内")

    shutil.rmtree(workspace)
    print(f"已清理临时目录: {workspace}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="批量提取信用证及交单PDF")
    parser.add_argument("source", nargs="?", help="包含PDF的原文件夹")
    parser.add_argument("--work-dir", help="空的临时目录；默认自动创建唯一目录")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    parser.add_argument("--recursive", action="store_true", help="递归扫描子目录")
    parser.add_argument("--cleanup", metavar="MANIFEST", help="安全清理指定manifest对应的临时目录")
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
        batch_extract(args.source, args.work_dir, args.workers, args.recursive)
        return 0
    except Exception as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
