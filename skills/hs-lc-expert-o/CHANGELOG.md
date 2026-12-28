# Changelog

All notable changes to `hs-lc-expert-o` will be documented in this file.

## [2.1.1] - 2026-12-28

### Added
- **自包含 HTML 审核报告与质量门禁**（`scripts/generate_html_report.py`、`scripts/report_validation.py`）：默认输出 `<国家>-<申请人简称>-信用证审核报告.html`，单文件零外部依赖，内置风险徽章与 A4 打印样式（浏览器打开可查阅或另存为 PDF）；发布前自动执行正文隔离校验、真实表格解析、活动脚本与外部资源拦截、缺页阻断“相符”结论及原子替换发布。
- **SWIFT 候选定位与 Decimal 定点辅助核算**（`scripts/precheck_lc.py`）：支持多页 MT700/MT701/MT710 字段行号定位与续报保留，提供基于 `Decimal` 的金额公差、情景 110% 保额、日期间隔及商业发票分项/附加费/保额辅助核算，以及常见高危条款上下文提示，并自动集成进 `batch_extract.py` 输出 `*.precheck.json`。
- **页级混合提取与免 Poppler 安全 OCR**（`scripts/extract_pdf.py`、`scripts/batch_extract.py`、`scripts/check_environment.py`）：改用 `pypdfium2` + 并行 Tesseract OCR（摆脱 Windows Poppler 强制依赖），逐页检测空白页及大面积扫描图混合页，自动跳过目录内既有审核报告并统一退出码（`0` 正常 / `2` 存在缺页待核验 / `1` 致命错误）。
- **防误报守则与联网核验并行提速**：在 `references/review-framework.md`、`references/document-checklists.md` 和 `references/online-verification.md` 中补充银行拒付级不符点与容忍项边界、发票金额构成与港口口径核对、保单附页/战争险/罢工险检查及多实体并行核验规范。

### Changed
- 默认交付格式更新为自包含 HTML 报告（`assets/profile-template.json` 中 `delivery.preferred_report_format` 默认值由 `markdown` 调整为 `html`，同时保留 `markdown` 与可选 `pdf` 导出）。
- 更新 `references/report-templates.md` 首页执行摘要（Top 3 阻断项与分角色行动人）与跨单据交叉核对矩阵，更新 `references/runtime.md` 与 `agents/openai.yaml` 简述。

## [2.1.0] - 2026-12-24

### Added
- 新增信用证审单通用规则与参考库：UCP600 条款索引（`references/ucp600-index.md`）、ISBP821 实务摘要（`references/isbp821-practice.md`）、逐单据检查清单（`references/document-checklists.md`）、ICC 与制裁联网核验规则（`references/online-verification.md`）、草稿/交单/专项复核报告模板（`references/report-templates.md`）及跨平台运行环境说明（`references/runtime.md`）。
- 新增跨平台批量 PDF/OCR 提取、环境诊断与 PDF 报告生成脚本：`scripts/batch_extract.py`、`scripts/extract_pdf.py`、`scripts/check_environment.py`、`scripts/generate_pdf_report.py`。
- 新增 `VERSION` 与 `CHANGELOG.md` 版本管理文件。

### Changed
- Skill 由 `lc-expert-o` 重命名为 `hs-lc-expert-o`，并同步更新内部标识与本机企业配置路径键。
- 扩充 `SKILL.md` 与 `references/review-framework.md`，统一四层证据分层（信用证原文、ICC 规则、本机企业政策、动态外部事实）、主条款与 47A 交叉核对、以及交付与临时目录清理流程。
- 默认样式全部采用免费可商用开源字体（Noto Serif SC / Source Han Serif SC / Noto Sans SC / JetBrains Mono）。
- 更新 `agents/openai.yaml` 简述。
