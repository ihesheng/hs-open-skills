# Changelog

All notable changes to `hs-lc-expert-o` will be documented in this file.

## [2.1.0] - 2026-12-24

### Added
- 新增信用证审单通用规则与参考库：UCP600 条款索引（`references/ucp600-index.md`）、ISBP821 实务摘要（`references/isbp821-practice.md`）、逐单据检查清单（`references/document-checklists.md`）、ICC 与制裁联网核验规则（`references/online-verification.md`）、草稿/交单/专项复核报告模板（`references/report-templates.md`）及跨平台运行环境说明（`references/runtime.md`）。
- 新增跨平台批量 PDF/OCR 提取、环境诊断与 PDF 报告生成脚本：`scripts/batch_extract.py`、`scripts/extract_pdf.py`、`scripts/check_environment.py`、`scripts/generate_pdf_report.py`。
- 新增 `VERSION` 与 `CHANGELOG.md` 版本管理文件。

### Changed
- Skill 由 `lc-expert-o` 重命名为 `hs-lc-expert-o`，并同步更新内部标识与本机企业配置路径键。
- 扩充 `SKILL.md` 与 `references/review-framework.md`，统一四层证据分层（信用证原文、ICC 规则、本机企业政策、动态外部事实）、主条款与 47A 交叉核对、以及按配置输出 Markdown 或 PDF 的交付与临时目录清理流程。
- PDF 报告默认样式全部采用免费可商用开源字体（Noto Serif SC / Source Han Serif SC / Noto Sans SC / JetBrains Mono）。
- 更新 `agents/openai.yaml` 简述以反映 PDF/OCR 提取与多格式报告能力。
