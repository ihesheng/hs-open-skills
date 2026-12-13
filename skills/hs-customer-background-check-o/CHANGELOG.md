# 更新记录

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [2.2.0] - 2026-12-13

### 新增

- **客户简称命名规范**：新增可选字段 `subject.short_name`（及命令行可选参数 `--short-name`），报告输出文件名统一为 `<客户简称>-客户背调报告.html`（例如 `TiMOTION-客户背调报告.html`）；未填 `short_name` 时自动从别名或去法律后缀的公司名提取，并自动清洗跨平台非法文件名字符。

### 移除

- **单一交付物精简**：由于 HTML 报告 D5 板块已内置公开邮箱高亮一键复制区和完整公开联系方式明细表，移除单独导出的 `public-contacts.csv`，每次调查仅交付一份 `<客户简称>-客户背调报告.html`。

## [2.1.0] - 2026-12-13

### 新增

- **离线单文件 HTML 商务报告（`customer-background.html`）**：零第三方依赖，纯 Python 标准库生成精致商业尽调报告；双击浏览器即可阅读，内置顶部章节导航、A/B/C 分级徽章、6×2 覆盖状态色标、**公开邮箱高亮汇总与一键复制按钮**，以及右上角「打印 / 另存为 PDF」按钮（含 `@media print` A4 打印分页样式）。

### 变更

- **交付物升级**：`scripts/background_report.py` 改为直接生成 `customer-background.html` + `public-contacts.csv`，不再输出 `customer-background.md`。
- **禁止输出 Google 搜索指令代替实际检索**：明确要求 D5 中的 LinkedIn（采购/供应链 + 高管/老板）、Facebook 及 `"@域名"` / PDF 公开邮箱反查全部由 AI 自行拆词执行，并将查到的全部公开邮箱、电话和社媒主页去重整理进 `contacts` 与 `public-contacts.csv`；报告不再渲染 `contact_check.manual_queries`（校验层保留向后兼容），并从 `assets/input-template.json` 移除 `manual_queries` 模板字段。

## [2.0.0] - 2026-12-09

### 新增

- **MECE 六维调查架构**（`schema_version: 2`）：将单客户调查重构为相互独立、完全穷尽的六个维度——D1 主体与身份（`d1_entity`）、D2 实际业务与商业角色（`d2_business`）、D3 产品与目标客户匹配（`d3_product_fit`）、D4 需求与采购实绩（`d4_procurement`）、D5 决策链与公开触达（`d5_contacts`）、D6 风险与交易约束（`d6_risk`）；每条 `claims` 必填 `dimension_id`，报告按六维结构组织。
- **6×2 覆盖校验（`coverage_matrix`）**：每个维度固定「主查（`primary`）+ 复核/补查（`secondary`）」2 个具名检查位（共 12 格），强制记录渠道、查询词、结果、覆盖范围与日期；允许零命中与合法豁免（`not_applicable` 须说明缺失前置条件），同时拦截同源凑数、全阻塞误写 `not_found`、主体未消歧或无产品卡评 A 级等越界结论。
- **防“假命中”脚本硬门禁**：v2 模式下，若 `contact_check.sources` 将 `linkedin_xray` 或 `facebook_or_social` 标为 `hit`，必须在 `contacts[].social_url` 或 `decision_chain[].source_url` 中至少落盘一条对应的真实社媒链接，否则校验直接报错。
- **多产品卡管理（`profile_store.py`）**：支持 `list`、`show [--id]`、`save [--id] [--overwrite] --confirm`、`use --id --confirm`、`delete --id --confirm`，将命名产品卡存入本机 `cards/<id>.json` 并以 `active.json` 记录默认卡；旧版单卡 `product-card.json` 以只读虚拟 ID `legacy` 无损兼容。
- **报告产品卡快照与主体消歧标记**：v2 调查 JSON 新增可选 `product_card` 快照与 `subject.entity_disambiguated`，报告渲染直接读取快照，避免事后切卡导致报告错位。

### 变更

- **严格版本分派**：`validate_input.py` 与 `background_report.py` 共享入口强制校验 `schema_version`（`1`/缺省走 v1.1.0 兼容逻辑，`2` 严格走 v2 逻辑，非法类型或未知版本直接报错）；`public-contacts.csv` 9 列顺序与 UTF-8-SIG BOM 保持不变。
- **产品卡安全加固**：新增嵌套字段白名单（拦截 `product.customer_name` 等越界字段）、命名卡 ID 白名单、拒绝符号链接、进程间文件锁与独占随机临时文件（`0o600`）原子写入。
- **强化 D4/D5 硬性 X-Ray 要求**：D4 复核位须先跑 Volza / ImportGenius / ImportInfo / Panjiva 等海关公开收录页免登录 X-Ray；D5 保持 LinkedIn + Facebook 双平台拆短词多轮深挖个人主页硬性要求，无官网/企业域名时允许合法豁免 `domain_email_dork`，禁止用 `not_applicable` 绕过官网与社媒必查。

## [1.1.0] - 2026-12-07

### 新增

- 新增 [关键联系人查找方法](references/contact-discovery.md) 四层漏斗 SOP：官网与地图深挖、LinkedIn/Facebook Google X-Ray（硬性要求深挖具体联系人主页，含 AI 短词拆分写法、浏览器完整布尔模板、公司名变体、多角色职位词库）、全网 `"@域名"` 与 PDF 公开邮箱反查、邮箱规律备注与人工补查/验邮指引。
- 强化第 4 步「进口与采购信号」：新增免登录 Google X-Ray 检索谷歌收录的各大海关数据公开页（不限于 ImportYeti/Panjiva，覆盖 ImportInfo/Volza/ImportGenius/Trademo/Port Examiner 等），只要公开收录页命中目标公司记录即可证明有进口或有中国来源。
- 数据结构与校验脚本新增必填 `contact_check`（强制记录官网、社媒 X-Ray、公开邮箱反查三类必查渠道的查询词与结果，防止找人环节偷懒）。
- `contacts` 与 `public-contacts.csv` 新增 `social_url`（领英/Facebook 主页）、`status`、`verified_how`（同人核验方式，`verified` 时必填）与 `checked_at`（核查日期）列，仅查到社媒主页的关键负责人也可规范入表。
- 报告「联系人与决策链」节按平台准确标注「领英主页」「Facebook 主页」等链接名，新增企业邮箱规律备注（如有，仅供人工验证）与可直接复制的 Google X-Ray 搜索词；检索过程留痕仅用于脚本校验，不输出到报告正文。

### 变更

- 保持正式联系方式表绝不收录猜测邮箱的底线，仅在观察到公开员工企业邮箱样本时允许在备注区提示规律供人工验证。

## [1.0.0] - 2026-12-06

### 新增

- 三种调查入口：已收到询盘、主动开发目标公司、老客户复查。
- 首次使用引导建立产品卡，保存在用户自己的电脑上，不保存客户资料。
- 进口与采购信号检查：记录每个查过的数据源和覆盖范围，标记中国来源和已有交易记录的供应商。
- 五级证据状态：已核实、公开自述、合理推断、待确认、存在矛盾。
- A/B/C 开发优先级和第一次沟通要点。
- 校验脚本拦截常见错误：没有查到记录却写“无进口”、供应商没有来源、已核实没有链接、联系方式没有出处等。
- 报告输出 `customer-background.md` 和 `public-contacts.csv`。
