# Windows与macOS运行环境

所有脚本使用Python标准路径接口，不写死盘符、用户目录或技能安装位置。命令应从技能目录运行，或使用脚本绝对路径。

## Python依赖

建议使用Python 3.10或更高版本，并在独立虚拟环境中安装：

```shell
python -m pip install pdfplumber pypdfium2 pytesseract pillow markdown
```

`pypdfium2` 通常会随 `pdfplumber` 自动安装，作为首选免 Poppler 页面渲染引擎（同进程串行渲染）；仅在缺少 `pypdfium2` 时才回退到 `pdf2image` + Poppler `pdftoppm`。默认交付自包含 HTML 报告，不再强制要求 `weasyprint`；仅在用户明确需要 PDF 导出时再安装 `weasyprint`。如果只需要维护本机企业配置或直接输出 Markdown 报告，可仅运行 `scripts/profile_store.py`（仅依赖 Python 标准库）。macOS如果没有 `python` 命令，使用 `python3` 和 `python3 -m pip`。

## 系统依赖

### Windows

- 安装Tesseract OCR，并把 `tesseract.exe` 加入 `PATH`。脚本也会检查常见的 `Program Files` 安装位置。
- Poppler (`pdftoppm.exe`) 仅作可选备用，已安装 `pypdfium2` 时无需安装 Poppler。
- WeasyPrint所需组件以其当前Windows官方安装说明为准。

### macOS

Homebrew环境通常可使用：

```shell
brew install tesseract tesseract-lang pango
```

如需 `pdf2image` 备用渲染，再额外安装 `poppler`。Apple Silicon常见可执行文件目录为 `/opt/homebrew/bin`，Intel Mac常见目录为 `/usr/local/bin`；脚本优先使用 `PATH`，不依赖固定目录。

## 环境诊断

运行：

```shell
python scripts/check_environment.py
```

诊断结果分为：

- `required`：生成 HTML 报告与普通 PDF 文本提取所需（`pdfplumber`、`markdown`）；缺失时不能完整运行。
- `ocr` / `ocr_renderer`：扫描件识别所需（`pypdfium2`、`pytesseract`、`PIL`、`tesseract`）；纯文本PDF可不安装。
- `optional_pdf` / `optional_ocr_fallback`：可选 PDF 导出（`weasyprint`）及备用 OCR 渲染（`pdf2image`、`pdftoppm`）。

诊断脚本只检查，不自动安装软件或修改系统。

## 字体

HTML 与 PDF 默认样式全部使用免费可商用开源字体（Noto Sans SC / Source Han Sans SC / Noto Serif SC / Source Han Serif SC / Noto CJK）。不同电脑的字形可能略有差异，但表格和分页规则应保持一致。交付前必须打开报告检查中文是否显示正常。

## 路径规则

- Windows和macOS均使用带引号的路径参数，以兼容空格和中文。
- 临时目录由系统临时目录派生，每次审核独立创建。
- 最终 HTML 报告默认写入被审核原文件所在文件夹（或按本机企业配置 `delivery.preferred_output_location`），命名遵循 `<国家>-<申请人简称>-信用证审核报告.html`。
- 清理时只允许删除带有本技能随机校验标记的临时目录。
