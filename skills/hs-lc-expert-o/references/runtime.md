# Windows 与 macOS 运行环境

所有脚本使用 Python 标准路径接口，不写死盘符、用户目录或技能安装位置。命令应从技能目录运行，或使用脚本绝对路径。

## Python 依赖

建议使用 Python 3.10 或更高版本，并在独立虚拟环境中安装：

```shell
python -m pip install pdfplumber pdf2image pytesseract pillow markdown weasyprint
```

macOS / Linux 如果没有 `python` 命令，使用 `python3` 和 `python3 -m pip`。如果只需要 Markdown 报告且不需要 PDF 提取/渲染，可仅运行 `scripts/profile_store.py`（仅依赖 Python 标准库）。

## 系统依赖

### Windows

- 安装 Tesseract OCR，并把 `tesseract.exe` 加入 `PATH`。脚本也会检查常见的 `Program Files` 安装位置。
- 安装 Poppler 并把包含 `pdftoppm.exe` 的 `bin` 目录加入 `PATH`。
- WeasyPrint 所需组件以其当前 Windows 官方安装说明为准。

### macOS

Homebrew 环境通常可使用：

```shell
brew install tesseract tesseract-lang poppler pango
```

Apple Silicon 常见可执行文件目录为 `/opt/homebrew/bin`，Intel Mac 常见目录为 `/usr/local/bin`；脚本优先使用 `PATH`，不依赖固定目录。

## 环境诊断

运行：

```shell
python3 scripts/check_environment.py
```

诊断结果分为：

- `required`：生成 PDF 或普通文本提取所需；缺失时不能完整运行 PDF 提取与 PDF 报告生成。
- `ocr`：扫描件识别所需；纯文本 PDF 可不安装。

诊断脚本只检查，不自动安装软件或修改系统。

## 字体

PDF 样式优先使用免费可商用的开源字体（SIL OFL）：思源宋体（`Noto Serif SC` / `Source Han Serif SC`）、思源黑体（`Noto Sans SC` / `Source Han Sans SC`）及等宽字体 `JetBrains Mono`。如本机未安装对应开源字体，建议先从 Google Fonts 或 Adobe Fonts 开源仓库安装后再渲染 PDF。交付前必须打开 PDF 检查中文是否显示为方框或空白。

## 路径规则

- Windows 和 macOS 均使用带引号的路径参数，以兼容空格和中文。
- 临时目录由系统临时目录派生，每次审核独立创建。
- 写入最终报告前确认目标路径，不得删除或移动被审核原件。
- 清理时只允许删除带有本技能随机校验标记的临时目录。
