#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
信用证审核 PDF 报告生成器
基于 WeasyPrint 将 Markdown 审核报告转换为 PDF
- 字体：免费商用开源字体（Noto Serif SC / Source Han Serif SC / Noto Sans SC / JetBrains Mono）
- 表头背景色：#D9E1F2
"""

import sys
import os
import argparse

try:
    import markdown
    HAS_MARKDOWN = True
except ImportError:
    HAS_MARKDOWN = False

try:
    from weasyprint import HTML, CSS
    from weasyprint.text.fonts import FontConfiguration
    HAS_WEASYPRINT = True
except ImportError:
    HAS_WEASYPRINT = False


# ============ CSS 样式定义 ============
# 表格表头颜色 #D9E1F2（浅蓝灰），使用免费商用开源字体
PDF_CSS = """
@page {
    size: A4;
    margin: 2cm 1.8cm;
    @bottom-center {
        content: "第 " counter(page) " 页 / 共 " counter(pages) " 页";
        font-family: "Noto Serif SC", "Source Han Serif SC", "Noto Sans SC", "Source Han Sans SC", serif;
        font-size: 9pt;
        color: #666;
    }
}

* {
    font-family: "Noto Serif SC", "Source Han Serif SC", "Noto Sans SC", "Source Han Sans SC", serif;
    box-sizing: border-box;
}

body {
    font-family: "Noto Serif SC", "Source Han Serif SC", "Noto Sans SC", "Source Han Sans SC", serif;
    font-size: 10.5pt;
    line-height: 1.6;
    color: #222;
    margin: 0;
    padding: 0;
}

h1 {
    font-family: "Noto Serif SC", "Source Han Serif SC", "Noto Sans SC", "Source Han Sans SC", serif;
    font-size: 20pt;
    font-weight: bold;
    color: #1F3864;
    text-align: center;
    margin: 0 0 16pt 0;
    padding-bottom: 10pt;
    border-bottom: 3px solid #D9E1F2;
}

h2 {
    font-family: "Noto Serif SC", "Source Han Serif SC", "Noto Sans SC", "Source Han Sans SC", serif;
    font-size: 15pt;
    font-weight: bold;
    color: #2E5395;
    margin: 18pt 0 10pt 0;
    padding: 6pt 10pt;
    background-color: #DCE6F2;
    border-left: 5px solid #D9E1F2;
}

h3 {
    font-family: "Noto Serif SC", "Source Han Serif SC", "Noto Sans SC", "Source Han Sans SC", serif;
    font-size: 12.5pt;
    font-weight: bold;
    color: #2E5395;
    margin: 14pt 0 8pt 0;
    padding-left: 6pt;
    border-left: 4px solid #D9E1F2;
}

h4 {
    font-family: "Noto Serif SC", "Source Han Serif SC", "Noto Sans SC", "Source Han Sans SC", serif;
    font-size: 11pt;
    font-weight: bold;
    color: #1F3864;
    margin: 12pt 0 6pt 0;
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
    padding-left: 24pt;
}

li {
    margin: 3pt 0;
}

/* ====== 表格样式 ====== */
table {
    width: 100%;
    border-collapse: collapse;
    margin: 10pt 0;
    font-size: 10pt;
    page-break-inside: auto;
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
    padding: 7pt 8pt;
    border: 1px solid #A6B5D0;
    font-family: "Noto Serif SC", "Source Han Serif SC", "Noto Sans SC", "Source Han Sans SC", serif;
}

table td {
    padding: 6pt 8pt;
    border: 1px solid #B4C7E7;
    vertical-align: top;
    font-family: "Noto Serif SC", "Source Han Serif SC", "Noto Sans SC", "Source Han Sans SC", serif;
}

table tr:nth-child(even) td {
    background-color: #F2F6FC;
}

table tr:nth-child(odd) td {
    background-color: #FFFFFF;
}

/* ====== 代码块/引用 ====== */
code {
    font-family: "JetBrains Mono", monospace;
    background-color: #F2F2F2;
    padding: 1pt 4pt;
    border-radius: 2pt;
    font-size: 9.5pt;
    color: #C7254E;
}

pre {
    background-color: #F8F8F8;
    border: 1px solid #DDD;
    border-left: 4px solid #D9E1F2;
    padding: 10pt;
    overflow-x: auto;
    font-family: "JetBrains Mono", monospace;
    font-size: 9.5pt;
    line-height: 1.4;
    page-break-inside: avoid;
}

pre code {
    background: none;
    padding: 0;
    color: #333;
}

blockquote {
    margin: 10pt 0;
    padding: 8pt 14pt;
    background-color: #F2F6FC;
    border-left: 4px solid #D9E1F2;
    color: #444;
    font-style: italic;
}

hr {
    border: none;
    border-top: 1.5px solid #D9E1F2;
    margin: 14pt 0;
}

/* ====== 风险等级标识颜色 ====== */
.risk-high, p:has(> strong:first-child:contains("🔴")) {
    color: #C00000;
}

.risk-medium {
    color: #BF8F00;
}

.risk-low {
    color: #548235;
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


def md_to_html_with_meta(md_text: str, title: str = "信用证审核报告") -> str:
    """将 Markdown 转为完整的 HTML 文档"""
    if not HAS_MARKDOWN:
        return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{title}</title></head>
<body><pre>{md_text}</pre></body></html>"""

    md_html = markdown.markdown(
        md_text,
        extensions=[
            'markdown.extensions.tables',
            'markdown.extensions.fenced_code',
            'markdown.extensions.nl2br',
            'markdown.extensions.sane_lists',
        ]
    )

    full_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <title>{title}</title>
</head>
<body>
{md_html}
</body>
</html>"""
    return full_html


def generate_pdf(md_input: str, output_pdf: str, title: str = "信用证审核报告") -> bool:
    """
    生成 PDF 报告

    参数:
        md_input: Markdown 文本（字符串）或 Markdown 文件路径
        output_pdf: 输出 PDF 文件路径
        title: 报告标题（用于 HTML <title>）
    返回:
        True 表示成功，False 表示失败
    """
    if not HAS_WEASYPRINT:
        print("错误: weasyprint 未安装。请运行: pip install weasyprint")
        return False

    if os.path.exists(md_input) and os.path.isfile(md_input):
        with open(md_input, 'r', encoding='utf-8') as f:
            md_text = f.read()
    else:
        md_text = md_input

    if not md_text or not md_text.strip():
        print("错误: Markdown 内容为空")
        return False

    try:
        output_path = os.path.abspath(os.path.expanduser(output_pdf))
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        html_content = md_to_html_with_meta(md_text, title)

        font_config = FontConfiguration()
        css = CSS(string=PDF_CSS, font_config=font_config)

        HTML(string=html_content).write_pdf(
            output_path,
            stylesheets=[css],
            font_config=font_config
        )

        print(f"PDF 报告已生成: {output_path}")
        return True
    except Exception as e:
        print(f"生成 PDF 失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    parser = argparse.ArgumentParser(
        description='信用证审核报告 PDF 生成器（WeasyPrint，思源开源字体，#D9E1F2 表头）'
    )
    parser.add_argument(
        'input',
        help='输入 Markdown 文件路径，或直接传入 Markdown 文本'
    )
    parser.add_argument(
        '-o', '--output',
        required=True,
        help='输出 PDF 文件路径'
    )
    parser.add_argument(
        '-t', '--title',
        default='信用证审核报告',
        help='报告标题，默认: 信用证审核报告'
    )

    args = parser.parse_args()

    success = generate_pdf(args.input, args.output, args.title)
    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
