#!/usr/bin/env python3
"""Shared delivery-gate validation, HTML table inspection, and manifest binding checks."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any


REPORT_GENERATOR_MARKER = "AI-LC-Expert-Report"
PLACEHOLDER_PATTERNS = (
    re.compile(r"\{\{[^}]+\}\}"),
    re.compile(r"\[待填写\]|\[待补充\]|\[占位符\]"),
    re.compile(r"\b(?:TODO|FIXME|TBD)\s*[:：]", re.IGNORECASE),
)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

FORBIDDEN_TAGS = {"script", "iframe", "object", "embed", "applet", "meta", "base"}
EXTERNAL_RESOURCE_TAGS = {"img", "link", "source", "video", "audio", "iframe", "script"}


class _ReportBodyInspector(HTMLParser):
    """Parse rendered report-body HTML to extract visible text, real tables, and unsafe constructs."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text_chunks: list[str] = []
        self.tables: list[list[list[str]]] = []
        self.security_issues: list[str] = []

        self._in_pre = 0
        self._in_style = 0
        self._in_table = 0
        self._current_table: list[list[str]] = []
        self._current_row: list[str] | None = None
        self._in_cell = False
        self._cell_chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if t in FORBIDDEN_TAGS:
            self.security_issues.append(f"报告正文禁止嵌入活动或元标签: <{t}>")
        for attr_name, attr_val in attr_map.items():
            if attr_name.startswith("on"):
                self.security_issues.append(f"报告正文禁止内联事件属性: {attr_name}")
            if attr_name in ("href", "src") and attr_val.strip().lower().startswith("javascript:"):
                self.security_issues.append(f"报告正文禁止 javascript: 协议: {attr_name}")
        if t in EXTERNAL_RESOURCE_TAGS:
            for key in ("src", "href"):
                val = attr_map.get(key, "").strip().lower()
                if val.startswith(("http://", "https://", "//")):
                    self.security_issues.append(f"自包含报告禁止引用外部资源 <{t} {key}=...>")

        if t == "pre":
            self._in_pre += 1
        elif t == "style":
            self._in_style += 1
        elif t == "table" and self._in_pre == 0:
            self._in_table += 1
            if self._in_table == 1:
                self._current_table = []
        elif t == "tr" and self._in_table == 1:
            self._current_row = []
        elif t in ("th", "td") and self._in_table == 1 and self._current_row is not None:
            self._in_cell = True
            self._cell_chunks = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "pre" and self._in_pre > 0:
            self._in_pre -= 1
        elif t == "style" and self._in_style > 0:
            self._in_style -= 1
        elif t in ("th", "td") and self._in_table == 1 and self._in_cell:
            raw_cell = "".join(self._cell_chunks)
            # Normalize &nbsp; (\u00a0) and whitespace
            cleaned = re.sub(r"[\s\u00a0]+", " ", raw_cell).strip()
            if self._current_row is not None:
                self._current_row.append(cleaned)
            self._in_cell = False
            self._cell_chunks = []
        elif t == "tr" and self._in_table == 1:
            if self._current_row is not None and any(True for _ in self._current_row):
                self._current_table.append(self._current_row)
            self._current_row = None
        elif t == "table" and self._in_table > 0:
            if self._in_table == 1 and self._current_table:
                self.tables.append(self._current_table)
                self._current_table = []
            self._in_table -= 1

    def handle_data(self, data: str) -> None:
        if self._in_style == 0:
            self.text_chunks.append(data)
        if self._in_cell:
            self._cell_chunks.append(data)


def inspect_rendered_body(body_html: str) -> dict[str, Any]:
    """Validate rendered HTML report body (isolated from toolbar/footer)."""
    inspector = _ReportBodyInspector()
    inspector.feed(body_html)
    inspector.close()

    issues: list[str] = list(inspector.security_issues)
    visible_text = "".join(inspector.text_chunks)
    non_ws_chars = len(re.sub(r"[\s\u00a0]+", "", visible_text))
    cjk_chars = len(CJK_RE.findall(visible_text))

    for pat in PLACEHOLDER_PATTERNS:
        m = pat.search(visible_text)
        if m:
            issues.append(f"报告正文包含未替换占位符: {m.group(0)}")

    # Check real rendered tables (outside <pre>) for all-blank columns in key cross-check matrices
    for table in inspector.tables:
        if len(table) < 2:
            continue
        headers = table[0]
        data_rows = [r for r in table[1:] if len(r) == len(headers)]
        header_blob = " ".join(headers)
        if data_rows and any(
            kw in header_blob for kw in ("商业发票", "发票", "提单", "信用证", "交叉核对")
        ):
            for col_i, col_name in enumerate(headers):
                if col_name and all(not r[col_i] for r in data_rows):
                    issues.append(f"关键核对表存在整列空白: 列「{col_name}」")

    if non_ws_chars < 60:
        issues.append(f"报告正文内容过短({non_ws_chars} chars)")
    if cjk_chars < 15:
        issues.append(f"报告正文中文字符过少({cjk_chars})")
    if not any(anchor in visible_text for anchor in ("审核结论", "信用证", "风险", "不符点")):
        issues.append("报告正文缺少基本审核锚点关键词（审核结论/信用证/风险/不符点）")

    return {
        "ok": len(issues) == 0,
        "issues": issues,
        "chars": non_ws_chars,
        "cjk_chars": cjk_chars,
        "visible_text": visible_text,
    }


def evaluate_manifest_gate(
    manifest_file: str,
    target_parent_dir: Path,
    visible_body_text: str,
) -> dict[str, Any]:
    """Pre-publish manifest binding & incomplete-page conclusion gate.

    Rules:
    - Verifies manifest exists and belongs to target_parent_dir.
    - If any file failed or has unverified/missing pages (`failed_pages > 0`,
      `error_count > 0`, `partial_count > 0`, or any `visual_check_pages`):
        * BLOCK if report conclusion declares "相符" without acknowledging
          "资料不足" / "待人工核验" / "存在不符点".
        * ALLOW if report properly concludes "资料不足" / "待人工核验" / "存在不符点",
          AND set `preserve_workspace = True` so visual evidence is kept for review!
    """
    mpath = Path(manifest_file).expanduser().resolve()
    if not mpath.is_file():
        return {"ok": False, "error": f"manifest文件不存在: {mpath}"}

    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "error": f"manifest解析失败: {exc}"}

    if manifest.get("tool") != "ai-lc-expert":
        return {"ok": False, "error": "manifest不是hs-lc-expert-o生成的"}

    source_dir = Path(manifest.get("source_dir", "")).resolve()
    if source_dir != target_parent_dir.resolve():
        return {
            "ok": False,
            "error": f"manifest原件目录与报告输出目录不匹配: manifest={source_dir}, output={target_parent_dir.resolve()}",
        }

    has_incomplete_pages = (
        manifest.get("failed_pages", 0) > 0
        or manifest.get("error_count", 0) > 0
        or manifest.get("partial_count", 0) > 0
        or any(bool(f.get("visual_check_pages")) for f in manifest.get("files", []))
    )

    if not has_incomplete_pages:
        return {"ok": True, "preserve_workspace": False, "has_incomplete_pages": False}

    # Inspect executive conclusion area (first 800 chars or line containing 审核结论)
    head = visible_body_text[:800]
    conclusion_match = re.search(r"审核结论[：:\s]*([^\n。；;]{1,80})", head)
    conclusion_snippet = conclusion_match.group(1) if conclusion_match else head[:200]

    acknowledges_gap = any(
        kw in conclusion_snippet
        for kw in ("资料不足", "待人工核验", "待核验", "存在不符点", "不符", "暂不接受")
    )
    claims_complying = "相符" in conclusion_snippet and not acknowledges_gap

    if claims_complying:
        return {
            "ok": False,
            "error": (
                "提取manifest存在未覆盖或待核验关键页（failed_pages/visual_check_pages非空），"
                "禁止发布“相符”结论；请先核验缺失页或将结论改为“资料不足/待人工核验”"
            ),
            "has_incomplete_pages": True,
        }

    return {
        "ok": True,
        "preserve_workspace": True,
        "has_incomplete_pages": True,
        "note": "存在未完全提取/待视觉核验页，已保留临时提取目录与visual_image供人工复核",
    }


def atomic_publish_file(tmp_source: Path, destination: Path) -> Path:
    """Safely publish tmp_source to destination using an exclusive staging file.

    Refuses to overwrite an existing symlink to prevent out-of-directory writes.
    """
    raw_dest = Path(os.path.expanduser(str(destination)))
    if raw_dest.is_symlink():
        raise ValueError(f"目标路径是符号链接，拒绝写入: {raw_dest}")
    parent = raw_dest.parent.resolve()
    parent.mkdir(parents=True, exist_ok=True)
    final_path = parent / raw_dest.name
    if final_path.is_symlink():
        raise ValueError(f"目标路径是符号链接，拒绝写入: {final_path}")

    stage_fd, stage_name = tempfile.mkstemp(
        prefix=f".{final_path.name}.", suffix=".tmp", dir=str(parent)
    )
    os.close(stage_fd)
    stage_path = Path(stage_name)
    try:
        shutil.copy2(tmp_source, stage_path)
        os.replace(stage_path, final_path)
    finally:
        if stage_path.exists():
            stage_path.unlink(missing_ok=True)
    return final_path
