# HS Open Skills

当前公开发布两个面向外贸业务的 Agent Skill：

| Skill | 用途 | 首次使用 |
|---|---|---|
| [`hs-customer-background-check-o`](https://github.com/ihesheng/hs-open-skills/tree/main/skills/hs-customer-background-check-o) 客户背景调查 | 收到询盘、主动开发或复查老客户时，核实公司主体，判断与你的产品是否匹配，查进口记录和历史供应商，梳理决策链和风险，给出 A/B/C 开发优先级和第一次沟通要点 | 引导建立产品卡 |
| [`hs-lc-expert-o`](https://github.com/ihesheng/hs-open-skills/tree/main/skills/hs-lc-expert-o) 信用证审核 | 审核信用证草稿、SWIFT 报文及交单文件，依据 UCP600 和 ISBP821 识别软条款、不符点、期限、运输、保险、银行、单据和合规风险，支持页级混合 PDF/OCR 提取、SWIFT 预检核算，默认输出自包含 HTML 审核报告（可选 Markdown 或 PDF） | 引导建立企业审证画像 |

两个 Skill 都已移除特定企业、客户、银行、订单、本机路径和内部政策等私有信息。首次使用时，可在用户确认后把可复用的偏好（产品卡或审证画像）保存在用户自己的电脑上；不会把客户资料、调查结果、交易文件、账号、密码或密钥写入长期配置。

## 客户背景调查 Skill

一次调查回答五个问题：这家公司是不是真的、实际做什么、有没有可能买你的产品、买过什么从哪里买、下一步找谁问什么。

- 三种入口：已收到询盘、主动开发目标公司、老客户复查。
- 每条结论标注证据状态（已核实、公开自述、合理推断、待确认、存在矛盾）并附来源。
- 进口记录按“查过哪些数据源、覆盖什么范围”记录；查不到时只写“未查到能核验的进口记录”，不写成“没有进口”。
- 每次只交付一份离线网页报告 `<客户简称>-客户背调报告.html`：双击用浏览器打开，内置公开邮箱一键复制和打印 / 另存为 PDF；不再单独输出 `.md` 和 `.csv`。

## 方法一：使用 npx 安装

适用于支持 [`skills` CLI](https://github.com/vercel-labs/skills) 的本地 Agent，例如 Claude Code 和 Codex。需要先安装 Node.js。下面以客户背景调查为例；安装信用证审核时，把 Skill 名换成 `hs-lc-expert-o`。

交互式安装：

```bash
npx skills add ihesheng/hs-open-skills --skill hs-customer-background-check-o
```

安装到当前用户、供所有项目使用：

```bash
npx skills add ihesheng/hs-open-skills --skill hs-customer-background-check-o --global
```

指定安装到 Claude Code：

```bash
npx skills add ihesheng/hs-open-skills --skill hs-customer-background-check-o --agent claude-code --global --yes
```

指定安装到 Codex：

```bash
npx skills add ihesheng/hs-open-skills --skill hs-customer-background-check-o --agent codex --global --yes
```

`skills` CLI 默认会收集匿名安装遥测。如需关闭，可在命令前设置 `DISABLE_TELEMETRY=1`。安装前请先阅读 Skill 的 `SKILL.md` 和 `scripts/`。

## 方法二：使用 git clone 安装

```bash
git clone https://github.com/ihesheng/hs-open-skills.git
cd hs-open-skills
```

Claude Code 全局安装：

```bash
mkdir -p ~/.claude/skills
cp -R skills/hs-customer-background-check-o ~/.claude/skills/
cp -R skills/hs-lc-expert-o ~/.claude/skills/
```

Codex 全局安装：

```bash
mkdir -p ~/.codex/skills
cp -R skills/hs-customer-background-check-o ~/.codex/skills/
cp -R skills/hs-lc-expert-o ~/.codex/skills/
```

只需要其中一个 Skill 时，只复制对应的文件夹。详细步骤及豆包工作、WorkBuddy、ChatGPT 的使用方式见：[跨平台安装与使用指引](docs/INSTALL.md)。

## ZIP 安装包

豆包工作和 WorkBuddy 可下载 ZIP，再从客户端的技能页面上传：

- 客户背景调查：[`hs-customer-background-check-o.zip`](https://github.com/ihesheng/hs-open-skills/raw/refs/heads/main/packages/hs-customer-background-check-o.zip)
- 信用证审核：[`hs-lc-expert-o.zip`](https://github.com/ihesheng/hs-open-skills/raw/refs/heads/main/packages/hs-lc-expert-o.zip)

## 首次使用

### 客户背景调查

```text
请使用客户背景调查 Skill。先检查我有没有保存过产品卡；没有的话，一次问完建立产品卡需要的问题，整理好后先给我看，等我确认再保存。
```

产品卡建好后，直接给出要调查的公司或询盘：

```text
请调查这家公司值不值得开发：<公司名称或官网>。每条结论附来源，查不到的写“未查到”，最后给出分级和第一次沟通要点。
```

### 信用证审核

```text
请使用信用证审核 Skill。先读取 SKILL.md 和相关审核框架，检查这是一份信用证草稿、交单文件还是专项复核。
如果需要建立企业审证画像，先列出最少需要补充的资料和拟保存内容，等我确认后再保存。不得把客户资料、信用证号码、交易文件、密码或密钥写入长期配置。
```

随后上传信用证或交单文件，并说明审核目标。例如：

```text
请审核这份信用证草稿，先列出高风险条款和无法核实项，再给出可直接发送给客户的改证清单。
```

## 运行环境

- 客户背景调查的全部脚本及信用证审核的 `scripts/profile_store.py` 只依赖 Python 标准库（建议 Python 3.9+）；信用证审核的默认 HTML 报告、免 Poppler 混合 PDF/OCR 提取与 SWIFT 预检需 Python 3.10+ 及基础依赖，详见 `skills/hs-lc-expert-o/references/runtime.md`，运行前可用 `scripts/check_environment.py` 自检。
- `scripts/profile_store.py` 用于校验并保存本机的产品卡或审证画像；保存动作必须带 `--confirm`。
- 客户背景调查的 `scripts/validate_input.py` 和 `scripts/background_report.py` 用于校验调查数据并生成报告。
- 信用证审核的 `scripts/batch_extract.py`、`scripts/extract_pdf.py`、`scripts/precheck_lc.py`、`scripts/generate_html_report.py` 与 `scripts/report_validation.py` 用于页级混合提取、SWIFT 预检与自包含 HTML 报告生成（内置打印 / 另存为 PDF）；`scripts/generate_pdf_report.py` 仅在明确需要直接导出 PDF 时按需使用。
- ChatGPT 等不能直接运行本地脚本的平台仍可按 `SKILL.md` 执行，但需人工保存配置并核对输出，报告中注明“未执行脚本校验”。
- 带有 `VERSION` 和 `CHANGELOG.md` 的 Skill，版本和更新内容以其中的记录为准。

## 安全边界

- 安装第三方 Skill 前，请先阅读 `SKILL.md`、`references/` 和 `scripts/`。
- 不要把账号、密码、API Key、私钥、私人联系方式或完整交易文件保存为长期配置。
- 制裁、出口管制、银行政策和公司状态会变化，使用时应核查最新官方来源与日期。
- 客户背景调查只使用公开资料和你提供的材料，不猜测私人联系方式；分级是开发优先级，不是信用评级。
- 两个 Skill 都只提供业务风险辅助，不替代银行、律师、信用保险机构或监管部门的最终判断。

## 许可证

本仓库按 [MIT License](LICENSE) 开放。第三方规则、网站数据、商标及用户提交资料仍归各自权利人所有。

## 参考文档

- [`skills` CLI 官方仓库](https://github.com/vercel-labs/skills)
- [`skills` CLI 官方文档](https://www.skills.sh/docs/cli)
- [Claude Code Skills 官方文档](https://code.claude.com/docs/en/skills)
- [WorkBuddy 技能官方文档](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)
- [ChatGPT Projects 官方帮助](https://help.openai.com/en/articles/10169521-projects-in-chatgpt)
- [创建和编辑 GPTs 官方帮助](https://help.openai.com/en/articles/8554397-creating-and-editing-gpts)
