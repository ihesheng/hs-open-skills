# Skill 安装与使用指引

本公开仓库发布两个 Skill。下文命令中的 `<skill-name>` 换成你要安装的 Skill 名：

| Skill | `<skill-name>` | 说明文件 |
|---|---|---|
| 客户背景调查 | `hs-customer-background-check-o` | [`SKILL.md`](https://github.com/ihesheng/hs-open-skills/blob/main/skills/hs-customer-background-check-o/SKILL.md) |
| 信用证审核 | `hs-lc-expert-o` | [`SKILL.md`](https://github.com/ihesheng/hs-open-skills/blob/main/skills/hs-lc-expert-o/SKILL.md) |

安装前建议先查看对应的 `SKILL.md` 和 `scripts/`。

## 1. npx 安装

适用于支持 [`skills` CLI](https://github.com/vercel-labs/skills) 的本地 Agent。电脑需先安装 Node.js。

### 交互式安装

在希望使用 Skill 的项目目录中运行：

```bash
npx skills add ihesheng/hs-open-skills --skill <skill-name>
```

安装器会列出支持的 Agent 和安装位置，按提示选择即可。项目级安装是默认方式。

### 全局安装

让 Skill 在当前用户的所有项目中可用：

```bash
npx skills add ihesheng/hs-open-skills --skill <skill-name> --global
```

### 指定 Agent 并跳过交互

Claude Code：

```bash
npx skills add ihesheng/hs-open-skills --skill <skill-name> --agent claude-code --global --yes
```

Codex：

```bash
npx skills add ihesheng/hs-open-skills --skill <skill-name> --agent codex --global --yes
```

### 检查与更新

```bash
npx skills list
npx skills update <skill-name>
```

`skills` CLI 默认收集匿名安装遥测。若不希望参与，可运行：

```bash
DISABLE_TELEMETRY=1 npx skills add ihesheng/hs-open-skills --skill <skill-name>
```

## 2. git clone 手动安装

先克隆仓库：

```bash
git clone https://github.com/ihesheng/hs-open-skills.git
cd hs-open-skills
```

### Claude Code

全局安装：

```bash
mkdir -p ~/.claude/skills
cp -R skills/<skill-name> ~/.claude/skills/
```

只安装到当前项目：

```bash
mkdir -p .claude/skills
cp -R skills/<skill-name> .claude/skills/
```

重新打开 Claude Code 后，可以直接描述任务让它自动匹配，或输入 `/<skill-name>`，例如：

```text
/hs-customer-background-check-o
```

### Codex

全局安装：

```bash
mkdir -p ~/.codex/skills
cp -R skills/<skill-name> ~/.codex/skills/
```

只安装到当前项目：

```bash
mkdir -p .codex/skills
cp -R skills/<skill-name> .codex/skills/
```

## 3. 豆包工作

1. 下载对应的 ZIP：[客户背景调查](https://github.com/ihesheng/hs-open-skills/raw/refs/heads/main/packages/hs-customer-background-check-o.zip)、[信用证审核](https://github.com/ihesheng/hs-open-skills/raw/refs/heads/main/packages/hs-lc-expert-o.zip)。
2. 在豆包工作左侧进入“插件 · 技能 · 伙伴”。
3. 切换到“技能”，点击“添加” → “上传技能”。
4. 选择 ZIP，按页面提示完成导入。
5. 新建工作任务，直接说明要做什么，例如“调查这家公司值不值得开发”或“审核这份信用证草稿”。

如果当前客户端没有“上传技能”，选择“与豆包对话新建技能”，提供本仓库中对应 Skill 的 GitHub 文件夹链接，并要求保留 `SKILL.md`、`references/`、`assets/` 和 `scripts/` 的相对结构。

## 4. WorkBuddy

1. 下载对应的 ZIP（链接同上）。
2. 打开 WorkBuddy 的“技能”页面，点击“添加技能”。
3. 选择“上传技能”，导入 ZIP。
4. 在“已安装”中确认 Skill 已启用。
5. 新建任务并描述目标；WorkBuddy 会按描述自动匹配，也可手动选择 Skill。

官方说明：[WorkBuddy 技能](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market)

## 5. ChatGPT

ChatGPT 网页版目前不按 Claude Code 或 WorkBuddy 的本地 Skills 目录原生安装。可使用以下兼容方式。

### ChatGPT 项目

1. 新建一个 ChatGPT 项目，例如“客户背景调查”或“信用证审核”。
2. 上传对应 Skill 的 `SKILL.md`、`references/` 下的全部文件和 `assets/` 下的模板。
3. 在项目指令中加入：

```text
处理相关任务时，先读取已上传的 SKILL.md，并严格按其中的步骤、证据边界和输出要求执行。
references 是方法和字段说明，assets 是模板。首次建立产品卡或企业画像前，先展示拟保存内容并等待确认；不得把客户资料、交易文件、密码或密钥写入长期配置。
如果当前环境不能运行 scripts，请按 references 中的格式人工整理结果，并明确标注“未执行脚本校验”。
```

4. 在项目内新建对话，说明本次任务并提供资料。

客户背景调查需要联网查询公开资料，请确认项目中可以使用网页搜索。

官方说明：[Projects in ChatGPT](https://help.openai.com/en/articles/10169521-projects-in-chatgpt)

### 自定义 GPT

如果账号支持创建 GPT：

1. 把 `SKILL.md` 的行为规则放入 GPT 的 Instructions。
2. 把 `references/` 和 `assets/` 上传为 Knowledge。
3. 按需启用网页搜索和数据分析能力。
4. 先用不含真实客户隐私的示例测试，再用于正式业务。

官方说明：[Creating and editing GPTs](https://help.openai.com/en/articles/8554397-creating-and-editing-gpts)

## 6. 首次使用的本机配置

支持本地脚本的平台可在 Skill 目录中运行：

```bash
python3 scripts/profile_store.py show
```

没有配置时，按 Skill 的引导填写。填写后先校验，再确认是否保存：

```bash
python3 scripts/profile_store.py validate --input /path/to/your-file.json
python3 scripts/profile_store.py save --input /path/to/your-file.json --confirm
```

- 客户背景调查保存的是**产品卡**：产品事实、定制范围、起订量、交期、暂未提供的资料、目标客户和付款底线。模板见 `assets/product-card-template.json`，示例见 `assets/example-product-card.json`。
- 信用证审核保存的是**企业审证画像**：可跨项目复用的审证偏好。模板见 `assets/profile-template.json`。

可以跳过保存，直接完成当前任务。配置只存在你自己的电脑上，不保存客户名称、询盘、调查结果、信用证号码、金额、完整单据、账号、密码或密钥。

## 7. 开始使用

客户背景调查：

```text
请使用客户背景调查 Skill 调查这家公司：<公司名称或官网>。每条结论附来源，查不到的写“未查到”，最后给出 A/B/C 分级和第一次沟通要点。
```

信用证审核：

```text
请使用信用证审核 Skill 审核我上传的文件。先确认审核模式和文件范围，高风险与无法核实项排在前面；每个问题写明位置、原文或事实、判断依据、可能后果和建议动作。
```

两个 Skill 都只提供业务辅助，不替代银行最终审单、律师意见、信用保险机构或监管部门的判断。
