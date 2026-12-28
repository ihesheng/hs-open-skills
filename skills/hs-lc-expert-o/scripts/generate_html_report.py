#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
hs-lc-expert-o - 开源信用证审核 HTML 报告生成器（默认唯一交付物）
- 默认命名规范：<国家>-<申请人简称>-信用证审核报告.html（例：孟加拉-ABC-信用证审核报告.html）
- 单文件自包含 HTML（零外部资源/活动脚本），支持浏览器查阅与 A4 打印导出 PDF
- 内置质量门禁校验（仅校验正文，排除工具栏/页脚；解析渲染后真实表格；拦截不安全标签/外部资源）
- 发布前核对 --cleanup-manifest（缺页时拦截“相符”，允许“资料不足”并保留临时证据）
- 独占暂存文件 + 拒绝符号链接原子发布
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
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

from report_validation import (
    REPORT_GENERATOR_MARKER,
    atomic_publish_file,
    evaluate_manifest_gate,
    inspect_rendered_body,
)


INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


HTML_CSS = """
:root {
    --navy: #1F3864;
    --blue: #2E5395;
    --ice: #D9E1F2;
    --ice-soft: #F2F6FC;
    --border: #B4C7E7;
    --text: #1F2937;
    --muted: #64748B;
    --red: #C00000;
    --red-bg: #FDE8E8;
    --amber: #9A6E00;
    --amber-bg: #FFF8E1;
    --green: #2F6B1E;
    --green-bg: #EAF5E4;
}

* { box-sizing: border-box; }

body {
    margin: 0;
    padding: 24px 16px 48px;
    background: #F5F7FB;
    color: var(--text);
    font-family: "Noto Sans SC", "Source Han Sans SC", "Noto Sans CJK SC", sans-serif;
    font-size: 14px;
    line-height: 1.65;
}

.report-shell {
    max-width: 1080px;
    margin: 0 auto;
    background: #FFFFFF;
    border: 1px solid #DCE4F0;
    border-radius: 10px;
    box-shadow: 0 6px 24px rgba(31, 56, 100, 0.06);
    padding: 32px 38px 40px;
}

.report-toolbar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    padding-bottom: 12px;
    margin-bottom: 18px;
    border-bottom: 1px solid #E5ECF6;
    font-size: 12px;
    color: var(--muted);
}

.btn {
    appearance: none;
    border: 1px solid var(--border);
    background: #FFFFFF;
    color: var(--navy);
    font-size: 12px;
    font-weight: 600;
    padding: 5px 12px;
    border-radius: 6px;
    cursor: pointer;
}

.btn:hover { background: var(--ice-soft); }

h1 {
    font-size: 24px;
    font-weight: 700;
    color: var(--navy);
    text-align: center;
    margin: 4px 0 20px;
    padding-bottom: 12px;
    border-bottom: 3px solid var(--ice);
}

h2 {
    font-size: 17px;
    font-weight: 700;
    color: var(--blue);
    margin: 26px 0 12px;
    padding: 8px 12px;
    background: #E8EFFA;
    border-left: 5px solid var(--blue);
    border-radius: 0 4px 4px 0;
}

h3 {
    font-size: 15px;
    font-weight: 700;
    color: var(--navy);
    margin: 18px 0 8px;
    padding-left: 8px;
    border-left: 4px solid var(--ice);
}

h4 { font-size: 14px; font-weight: 700; color: var(--navy); margin: 14px 0 6px; }
p { margin: 8px 0; }
strong, b { color: var(--navy); }
ul, ol { margin: 8px 0; padding-left: 22px; }
li { margin: 4px 0; }

blockquote {
    margin: 12px 0;
    padding: 10px 14px;
    background: var(--ice-soft);
    border-left: 4px solid var(--blue);
    border-radius: 0 6px 6px 0;
    color: #334155;
}

.exec-summary {
    border: 1.5px solid var(--blue);
    background: #F4F7FC;
    border-radius: 8px;
    padding: 14px 18px;
    margin: 14px 0 20px;
}

.table-wrap { width: 100%; overflow-x: auto; margin: 12px 0; }

table { width: 100%; border-collapse: collapse; font-size: 13px; }

table th {
    background: var(--ice);
    color: var(--navy);
    font-weight: 700;
    text-align: left;
    padding: 8px 10px;
    border: 1px solid #A6B5D0;
    white-space: nowrap;
}

table td {
    padding: 7px 10px;
    border: 1px solid var(--border);
    vertical-align: top;
    word-break: break-word;
}

table tbody tr:nth-child(even) td { background: var(--ice-soft); }

code {
    font-family: "Consolas", "SFMono-Regular", Menlo, monospace;
    background: #F1F5F9;
    padding: 1px 5px;
    border-radius: 4px;
    font-size: 12.5px;
    color: #B91C1C;
}

pre {
    background: #F8FAFC;
    border: 1px solid #DCE4F0;
    border-left: 4px solid var(--blue);
    border-radius: 6px;
    padding: 12px 14px;
    overflow-x: auto;
    font-family: "Consolas", "SFMono-Regular", Menlo, monospace;
    font-size: 12.5px;
    line-height: 1.55;
    white-space: pre-wrap;
}

pre code { background: none; padding: 0; color: #1E293B; }
hr { border: none; border-top: 1.5px solid var(--ice); margin: 18px 0; }

.risk-high { color: var(--red); font-weight: 700; }
.risk-medium { color: var(--amber); font-weight: 700; }
.risk-low { color: var(--green); font-weight: 700; }

.badge-high, .badge-medium, .badge-low {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-weight: 700;
    font-size: 12px;
    white-space: nowrap;
}

.badge-high { background: var(--red-bg); color: var(--red); border: 1px solid #F5B5B5; }
.badge-medium { background: var(--amber-bg); color: var(--amber); border: 1px solid #F0D483; }
.badge-low { background: var(--green-bg); color: var(--green); border: 1px solid #B6D8A5; }

.report-footer {
    margin-top: 28px;
    padding-top: 12px;
    border-top: 2px solid var(--ice);
    font-size: 12px;
    color: var(--muted);
    text-align: center;
}

@media print {
    body { background: #FFFFFF; padding: 0; font-size: 10.5pt; }
    .report-shell { max-width: none; border: none; border-radius: 0; box-shadow: none; padding: 0; }
    .report-toolbar { display: none; }
    h2, h3, h4 { page-break-after: avoid; }
    table tr, pre, blockquote, .exec-summary { page-break-inside: avoid; }
    table thead { display: table-header-group; }
}
"""


def sanitize_filename_segment(value: str) -> str:
    cleaned = INVALID_FILENAME_CHARS.sub("", (value or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .-")
    return cleaned


def build_report_filename(
    country: str, applicant: str, report_suffix: str = "信用证审核报告"
) -> str:
    c = sanitize_filename_segment(country)
    a = sanitize_filename_segment(applicant)
    if not c or not a:
        raise ValueError(
            "使用命名模板时必须同时提供有效的 --country（国家）与 --applicant（申请人简称）"
        )
    return f"{c}-{a}-{report_suffix}.html"


def _highlight_risk_markers(md_html: str) -> str:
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
        ("<td>待核验</td>", '<td><span class="badge-medium">待核验</span></td>'),
    ]
    for old, new in replacements:
        md_html = md_html.replace(old, new)
    md_html = md_html.replace("<table>", '<div class="table-wrap"><table>')
    md_html = md_html.replace("</table>", "</table></div>")
    return md_html


def render_markdown_body(md_text: str) -> str:
    if not HAS_MARKDOWN:
        raise RuntimeError("markdown 依赖未安装，拒绝降级输出纯文本；请安装 markdown")
    body_html = markdown.markdown(
        md_text,
        extensions=[
            "markdown.extensions.tables",
            "markdown.extensions.fenced_code",
            "markdown.extensions.nl2br",
            "markdown.extensions.sane_lists",
        ],
    )
    return _highlight_risk_markers(body_html)


def wrap_standalone_html(body_html: str, title: str = "信用证审核报告") -> str:
    safe_title = html.escape(title, quote=True)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <meta name="author" content="hs-lc-expert-o">
    <meta name="generator" content="{REPORT_GENERATOR_MARKER}">
    <title>{safe_title}</title>
    <style>{HTML_CSS}</style>
</head>
<body>
    <main class="report-shell">
        <div class="report-toolbar">
            <span>hs-lc-expert-o · 信用证审核报告（浏览器打开即可查阅，可随时打印/另存为 PDF）</span>
            <button class="btn" type="button" onclick="window.print()">打印 / 另存为 PDF</button>
        </div>
        <article class="report-body">
{body_html}
        </article>
        <footer class="report-footer">
            由 hs-lc-expert-o 生成 · 结论已按信用证原文、UCP600/ISBP821、本机企业政策与动态外部事实分层标注
        </footer>
    </main>
</body>
</html>"""


def verify_html_report(html_path: Path, body_html: str) -> dict[str, Any]:
    """Validate rendered HTML wrapper AND isolated report body."""
    issues: list[str] = []
    if not html_path.is_file():
        return {"ok": False, "issues": ["HTML文件未生成"], "chars": 0, "cjk_chars": 0, "bytes": 0}

    content = html_path.read_text(encoding="utf-8")
    size_bytes = html_path.stat().st_size
    if size_bytes < 1024:
        issues.append(f"HTML体积异常过小: {size_bytes} bytes")
    if "<!DOCTYPE html>" not in content or "</html>" not in content:
        issues.append("HTML文档结构不完整")
    if REPORT_GENERATOR_MARKER not in content:
        issues.append("缺少报告生成器元数据标记")

    body_check = inspect_rendered_body(body_html)
    issues.extend(body_check["issues"])

    return {
        "ok": len(issues) == 0,
        "issues": issues,
        "chars": body_check["chars"],
        "cjk_chars": body_check["cjk_chars"],
        "bytes": size_bytes,
        "visible_text": body_check["visible_text"],
    }


def generate_html(
    md_input: str,
    output_html: str,
    title: str = "信用证审核报告",
    verify: bool = True,
    cleanup_manifest: str | None = None,
) -> dict[str, Any]:
    """Render Markdown -> verify body & manifest gate -> atomically publish -> cleanup if safe."""
    t0 = time.perf_counter()
    if os.path.exists(md_input) and os.path.isfile(md_input):
        with open(md_input, "r", encoding="utf-8") as f:
            md_text = f.read()
    else:
        md_text = md_input

    if not md_text or not md_text.strip():
        return {"ok": False, "error": "Markdown 内容为空"}

    raw_output = Path(os.path.expanduser(output_html))
    if raw_output.suffix.lower() != ".html":
        raw_output = raw_output.with_suffix(".html")

    tmp_fd, tmp_name = tempfile.mkstemp(prefix="lc-report-", suffix=".html")
    os.close(tmp_fd)
    tmp_path = Path(tmp_name)

    try:
        body_html = render_markdown_body(md_text)
        html_content = wrap_standalone_html(body_html, title=title)
        tmp_path.write_text(html_content, encoding="utf-8")

        verification: dict[str, Any] = {"ok": True, "skipped": True}
        visible_text = ""
        if verify:
            verification = verify_html_report(tmp_path, body_html)
            visible_text = verification.pop("visible_text", "")
            if not verification["ok"]:
                return {
                    "ok": False,
                    "error": "HTML质量门禁校验未通过，已阻止发布到目标目录",
                    "verification": verification,
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
                }
        else:
            visible_text = inspect_rendered_body(body_html)["visible_text"]

        # Pre-publish manifest binding & incomplete-page conclusion gate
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
            "error": f"生成 HTML 失败: {exc}",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
        }
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="信用证审核报告 HTML 生成器（默认命名：<国家>-<申请人简称>-信用证审核报告.html）"
    )
    parser.add_argument("input", help="输入 Markdown 文件路径，或直接传入 Markdown 文本")
    parser.add_argument("-o", "--output", help="显式输出 HTML 文件路径")
    parser.add_argument(
        "--output-dir",
        help="输出目录（配合 --country 与 --applicant 自动按 <国家>-<申请人简称>-信用证审核报告.html 命名）",
    )
    parser.add_argument("--country", help="申请人/买方国家简称，例如：孟加拉、阿联酋、印度")
    parser.add_argument("--applicant", help="申请人简称，例如：ABC、XYZ")
    parser.add_argument("-t", "--title", help="HTML 标题（默认使用输出文件名）")
    parser.add_argument(
        "--no-verify",
        action="store_true",
        help="跳过内置HTML交付门禁校验（默认开启校验）",
    )
    parser.add_argument(
        "--cleanup-manifest",
        metavar="MANIFEST",
        help="发布前核对提取覆盖率；全部页面正常且发布成功后自动安全清理临时目录（有缺页时保留证据）",
    )
    parser.add_argument("--json", action="store_true", help="以JSON格式输出结果")

    args = parser.parse_args()

    try:
        if args.output:
            output_path = Path(args.output)
        elif args.output_dir:
            filename = build_report_filename(args.country or "", args.applicant or "")
            output_path = Path(args.output_dir) / filename
        else:
            raise ValueError("请提供 -o/--output，或同时提供 --output-dir、--country 与 --applicant")
    except Exception as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 1

    title = args.title or output_path.stem
    res = generate_html(
        args.input,
        str(output_path),
        title=title,
        verify=not args.no_verify,
        cleanup_manifest=args.cleanup_manifest,
    )

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif res["ok"]:
        v = res.get("verification", {})
        print(f"HTML 报告已发布: {res['published_path']}")
        if not v.get("skipped"):
            print(
                f"校验通过: chars={v.get('chars')} cjk_chars={v.get('cjk_chars')} "
                f"bytes={v.get('bytes')} elapsed={res.get('elapsed_ms')}ms"
            )
        if res.get("cleaned_manifest"):
            print("已联动清理临时提取目录")
        elif res.get("preserved_for_review"):
            print(f"提示: {res.get('manifest_note', '已保留临时目录供人工复核')}")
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
