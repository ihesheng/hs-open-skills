#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
hs-lc-expert-o - 开源信用证审核 PDF 报告生成器
基于 WeasyPrint 将 Markdown 审核报告转换为 PDF
- 字体：免费可商用开源字体（Noto Serif SC / Source Han Serif SC / Noto Sans SC）
- 表头背景色：#D9E1F2
- Phase 1 升级：修复无效 CSS、嵌入报告元数据防重跑污染、
  原子发布（先写临时 PDF -> 内置质量门禁校验 -> 通过后再落盘）、
  支持校验通过后联动清理临时提取目录（--cleanup-manifest）
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

try:
    import markdown

    HAS_MARKDOWN = True
except ImportError:
    HAS_MARKDOWN = False

try:
    from weasyprint import CSS, HTML
    from weasyprint.text.fonts import FontConfiguration

    HAS_WEASYPRINT = True
except ImportError:
    HAS_WEASYPRINT = False

try:
    import pdfplumber

    HAS_PDFPLUMBER = True
except ImportError:
    HAS_PDFPLUMBER = False


from report_validation import (
    CJK_RE,
    REPORT_GENERATOR_MARKER,
    atomic_publish_file,
    evaluate_manifest_gate,
    inspect_rendered_body,
)


# ============ CSS 样式定义 ============
# 表格表头颜色 #D9E1F2（浅蓝灰），字体宋体
PDF_CSS = """
@page {
    size: A4;
    margin: 2cm 1.8cm;
    @bottom-center {
        content: "第 " counter(page) " 页 / 共 " counter(pages) " 页";
        font-family: "Noto Serif SC", "Source Han Serif SC", "Noto Serif CJK SC", serif;
        font-size: 9pt;
        color: #666;
    }
}

* {
    font-family: "Noto Serif SC", "Source Han Serif SC", "Noto Serif CJK SC", serif;
    box-sizing: border-box;
}

body {
    font-family: "Noto Serif SC", "Source Han Serif SC", "Noto Serif CJK SC", serif;
    font-size: 10.5pt;
    line-height: 1.6;
    color: #222;
    margin: 0;
    padding: 0;
}

h1 {
    font-size: 20pt;
    font-weight: bold;
    color: #1F3864;
    text-align: center;
    margin: 0 0 16pt 0;
    padding-bottom: 10pt;
    border-bottom: 3px solid #D9E1F2;
}

h2 {
    font-size: 14.5pt;
    font-weight: bold;
    color: #2E5395;
    margin: 16pt 0 10pt 0;
    padding: 6pt 10pt;
    background-color: #DCE6F2;
    border-left: 5px solid #2E5395;
    page-break-after: avoid;
}

h3 {
    font-size: 12pt;
    font-weight: bold;
    color: #2E5395;
    margin: 12pt 0 6pt 0;
    padding-left: 6pt;
    border-left: 4px solid #D9E1F2;
    page-break-after: avoid;
}

h4 {
    font-size: 11pt;
    font-weight: bold;
    color: #1F3864;
    margin: 10pt 0 6pt 0;
    page-break-after: avoid;
}

p {
    margin: 6pt 0;
    text-align: justify;
}

strong, b {
    font-weight: bold;
    color: #1F3864;
}

ul, ol {
    margin: 6pt 0;
    padding-left: 22pt;
}

li {
    margin: 3pt 0;
}

/* ====== 执行摘要卡 ====== */
.exec-summary {
    border: 1.5px solid #2E5395;
    background-color: #F4F7FC;
    padding: 10pt 12pt;
    margin: 10pt 0 14pt 0;
    page-break-inside: avoid;
}

/* ====== 表格样式 ====== */
table {
    width: 100%;
    border-collapse: collapse;
    margin: 10pt 0;
    font-size: 9.5pt;
    page-break-inside: auto;
    table-layout: auto;
    word-wrap: break-word;
}

table thead {
    display: table-header-group;
}

table tr {
    page-break-inside: avoid;
}

/* 表头：使用 #D9E1F2 颜色 */
table th {
    background-color: #D9E1F2;
    color: #1F3864;
    font-weight: bold;
    text-align: left;
    padding: 6pt 7pt;
    border: 1px solid #A6B5D0;
}

table td {
    padding: 5.5pt 7pt;
    border: 1px solid #B4C7E7;
    vertical-align: top;
}

table tr:nth-child(even) td {
    background-color: #F2F6FC;
}

table tr:nth-child(odd) td {
    background-color: #FFFFFF;
}

/* ====== 代码块/引用 ====== */
code {
    font-family: "Consolas", "Courier New", monospace;
    background-color: #F2F2F2;
    padding: 1pt 4pt;
    border-radius: 2pt;
    font-size: 9pt;
    color: #C7254E;
}

pre {
    background-color: #F8F8F8;
    border: 1px solid #DDD;
    border-left: 4px solid #D9E1F2;
    padding: 10pt;
    overflow-x: auto;
    font-family: "Consolas", "Courier New", monospace;
    font-size: 9pt;
    line-height: 1.4;
    page-break-inside: avoid;
    white-space: pre-wrap;
}

pre code {
    background: none;
    padding: 0;
    color: #333;
}

blockquote {
    margin: 10pt 0;
    padding: 8pt 12pt;
    background-color: #F2F6FC;
    border-left: 4px solid #2E5395;
    color: #333;
}

hr {
    border: none;
    border-top: 1.5px solid #D9E1F2;
    margin: 14pt 0;
}

/* ====== 风险等级标识颜色（标准 CSS，无非标 :contains） ====== */
.risk-high {
    color: #C00000;
    font-weight: bold;
}

.risk-medium {
    color: #BF8F00;
    font-weight: bold;
}

.risk-low {
    color: #548235;
    font-weight: bold;
}

.badge-high {
    display: inline-block;
    padding: 1pt 5pt;
    background-color: #FDE8E8;
    color: #C00000;
    border: 1px solid #F5B5B5;
    font-weight: bold;
    font-size: 9pt;
}

.badge-medium {
    display: inline-block;
    padding: 1pt 5pt;
    background-color: #FFF8E1;
    color: #9A6E00;
    border: 1px solid #F0D483;
    font-weight: bold;
    font-size: 9pt;
}

.badge-low {
    display: inline-block;
    padding: 1pt 5pt;
    background-color: #EAF5E4;
    color: #3C6E21;
    border: 1px solid #B6D8A5;
    font-weight: bold;
    font-size: 9pt;
}

/* ====== 页脚信息区 ====== */
.report-footer {
    margin-top: 24pt;
    padding-top: 10pt;
    border-top: 2px solid #D9E1F2;
    font-size: 9pt;
    color: #666;
    text-align: center;
}
"""


def _highlight_risk_markers(md_html: str) -> str:
    """Enhance plain-text risk labels in HTML table cells/spans with valid CSS classes."""
    replacements = [
        ("<td>高风险</td>", '<td><span class="badge-high">高风险</span></td>'),
        ("<td>中风险</td>", '<td><span class="badge-medium">中风险</span></td>'),
        ("<td>低风险</td>", '<td><span class="badge-low">低风险</span></td>'),
        ("<td>高</td>", '<td><span class="badge-high">高</span></td>'),
        ("<td>中</td>", '<td><span class="badge-medium">中</span></td>'),
        ("<td>低</td>", '<td><span class="badge-low">低</span></td>'),
        ("<td>不符</td>", '<td><span class="badge-high">不符</span></td>'),
        ("<td>相符</td>", '<td><span class="badge-low">相符</span></td>'),
        ("<td>待核实</td>", '<td><span class="badge-medium">待核实</span></td>'),
    ]
    for old, new in replacements:
        md_html = md_html.replace(old, new)
    return md_html


def md_to_html_with_meta(md_text: str, title: str = "信用证审核报告") -> tuple[str, str]:
    """将 Markdown 转为完整的 HTML 文档并写入可识别的报告元数据，返回 (full_html, body_html)"""
    if not HAS_MARKDOWN:
        raise RuntimeError("markdown 依赖未安装，拒绝降级输出纯文本；请安装 markdown")

    safe_title = html.escape(title, quote=True)
    md_html = markdown.markdown(
        md_text,
        extensions=[
            "markdown.extensions.tables",
            "markdown.extensions.fenced_code",
            "markdown.extensions.nl2br",
            "markdown.extensions.sane_lists",
        ],
    )
    md_html = _highlight_risk_markers(md_html)

    full_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="author" content="hs-lc-expert-o">
    <meta name="generator" content="{REPORT_GENERATOR_MARKER}">
    <meta name="description" content="{REPORT_GENERATOR_MARKER} 审核报告">
    <title>{safe_title}</title>
</head>
<body>
{md_html}
</body>
</html>"""
    return full_html, md_html


def verify_pdf_report(pdf_path: Path, body_html: str) -> dict[str, Any]:
    """Run delivery gate checks on a rendered PDF before publishing."""
    issues: list[str] = []
    if not pdf_path.is_file():
        return {"ok": False, "issues": ["PDF文件未生成"], "pages": 0, "chars": 0, "cjk_chars": 0}

    size_bytes = pdf_path.stat().st_size
    if size_bytes < 1024:
        issues.append(f"PDF体积异常过小: {size_bytes} bytes")

    body_check = inspect_rendered_body(body_html)
    issues.extend(body_check["issues"])

    pages = 0
    extracted_parts: list[str] = []
    if not HAS_PDFPLUMBER:
        issues.append("缺少 pdfplumber，无法验证渲染后的PDF正文")
    else:
        try:
            with pdfplumber.open(str(pdf_path)) as pdf:
                pages = len(pdf.pages)
                for page in pdf.pages:
                    extracted_parts.append(page.extract_text() or "")
        except Exception as exc:
            issues.append(f"PDF无法正常打开解析: {exc}")

    full_text = "\n".join(extracted_parts)
    non_ws_chars = len("".join(full_text.split()))
    cjk_chars = len(CJK_RE.findall(full_text))

    if pages < 1:
        issues.append("PDF页数为0")
    if non_ws_chars < 50:
        issues.append(f"PDF提取正文过短({non_ws_chars} chars)，疑似渲染异常")
    if cjk_chars < 10:
        issues.append(f"PDF中文字符过少({cjk_chars})，疑似中文字体缺失或乱码")

    return {
        "ok": len(issues) == 0,
        "issues": issues,
        "pages": pages,
        "chars": non_ws_chars,
        "cjk_chars": cjk_chars,
        "bytes": size_bytes,
        "visible_text": body_check["visible_text"],
    }


def generate_pdf(
    md_input: str,
    output_pdf: str,
    title: str = "信用证审核报告",
    verify: bool = True,
    cleanup_manifest: str | None = None,
) -> dict[str, Any]:
    """Render Markdown to temp PDF, verify quality & manifest gate, atomically publish."""
    t0 = time.perf_counter()
    if not HAS_WEASYPRINT:
        return {"ok": False, "error": "weasyprint 未安装。请运行: pip install weasyprint"}

    if os.path.exists(md_input) and os.path.isfile(md_input):
        with open(md_input, "r", encoding="utf-8") as f:
            md_text = f.read()
    else:
        md_text = md_input

    if not md_text or not md_text.strip():
        return {"ok": False, "error": "Markdown 内容为空"}

    raw_output = Path(os.path.expanduser(output_pdf))

    tmp_fd, tmp_name = tempfile.mkstemp(prefix="lc-report-", suffix=".pdf")
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)

    try:
        html_content, body_html = md_to_html_with_meta(md_text, title)
        font_config = FontConfiguration()
        css = CSS(string=PDF_CSS, font_config=font_config)

        HTML(string=html_content).write_pdf(
            str(tmp_path),
            stylesheets=[css],
            font_config=font_config,
        )

        verification: dict[str, Any] = {"ok": True, "skipped": True}
        visible_text = ""
        if verify:
            verification = verify_pdf_report(tmp_path, body_html)
            visible_text = verification.pop("visible_text", "")
            if not verification["ok"]:
                return {
                    "ok": False,
                    "error": "PDF质量门禁校验未通过，已阻止发布到目标目录",
                    "verification": verification,
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
                }
        else:
            visible_text = inspect_rendered_body(body_html)["visible_text"]

        preserve_workspace = False
        manifest_note = None
        if cleanup_manifest:
            gate = evaluate_manifest_gate(cleanup_manifest, raw_output.parent, visible_text)
            if not gate["ok"]:
                return {
                    "ok": False,
                    "error": gate["error"],
                    "verification": verification,
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
                }
            preserve_workspace = bool(gate.get("preserve_workspace"))
            manifest_note = gate.get("note")

        published_path = atomic_publish_file(tmp_path, raw_output)

        cleaned = False
        cleanup_error = None
        if cleanup_manifest and not preserve_workspace:
            try:
                from batch_extract import cleanup as cleanup_workspace

                cleanup_workspace(
                    cleanup_manifest,
                    expected_source_dir=str(published_path.parent),
                    quiet=True,
                )
                cleaned = True
            except Exception as exc:
                cleanup_error = str(exc)

        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        result: dict[str, Any] = {
            "ok": True,
            "published_path": str(published_path),
            "verification": verification,
            "cleaned_manifest": cleaned,
            "preserved_for_review": preserve_workspace,
            "elapsed_ms": elapsed_ms,
        }
        if manifest_note:
            result["manifest_note"] = manifest_note
        if cleanup_error:
            result["cleanup_warning"] = cleanup_error
        return result
    except Exception as exc:
        return {
            "ok": False,
            "error": f"生成 PDF 失败: {exc}",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="信用证审核报告 PDF 生成器（WeasyPrint，宋体，#D9E1F2 表头，内置原子发布与校验）"
    )
    parser.add_argument("input", help="输入 Markdown 文件路径，或直接传入 Markdown 文本")
    parser.add_argument("-o", "--output", required=True, help="输出 PDF 文件路径")
    parser.add_argument(
        "-t", "--title", default="信用证审核报告", help="报告标题，默认: 信用证审核报告"
    )
    parser.add_argument(
        "--no-verify",
        action="store_true",
        help="跳过内置PDF交付门禁校验（默认开启校验）",
    )
    parser.add_argument(
        "--cleanup-manifest",
        metavar="MANIFEST",
        help="PDF校验并发布成功后，自动安全清理对应的batch_extract临时目录",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="以JSON格式输出生成与校验结果",
    )

    args = parser.parse_args()
    res = generate_pdf(
        args.input,
        args.output,
        args.title,
        verify=not args.no_verify,
        cleanup_manifest=args.cleanup_manifest,
    )

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif res["ok"]:
        v = res.get("verification", {})
        print(f"PDF 报告已发布: {res['published_path']}")
        if not v.get("skipped"):
            print(
                f"校验通过: pages={v.get('pages')} chars={v.get('chars')} "
                f"cjk_chars={v.get('cjk_chars')} elapsed={res.get('elapsed_ms')}ms"
            )
        if res.get("cleaned_manifest"):
            print("已联动清理临时提取目录")
        elif res.get("cleanup_warning"):
            print(f"警告: 临时目录清理未完成: {res['cleanup_warning']}", file=sys.stderr)
    else:
        print(f"错误: {res.get('error')}", file=sys.stderr)
        v = res.get("verification")
        if v and v.get("issues"):
            for issue in v["issues"]:
                print(f"  - {issue}", file=sys.stderr)

    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
