# 调查数据字段

调查结果先整理成一个 UTF-8 JSON 文件，再由脚本校验并生成报告。空白模板见 [input-template.json](../assets/input-template.json)。带 * 的字段必填。

## 顶层

| 字段 | 说明 |
|---|---|
| `schema_version`* | 新调查固定写整数 `2`（启用 MECE 六维 + 6×2 覆盖校验）；历史文件写整数 `1` 或省略时按 v1.1.0 兼容校验与渲染；布尔值、字符串或其他数字一律报错 |
| `mode`* | `inquiry` 已收到询盘；`prospect` 主动开发目标公司；`recheck` 老客户复查 |
| `analysis_date`* | 调查日期，`YYYY-MM-DD` |
| `product_card` | 可选（v2 推荐填写；**未加载产品卡时请直接省略整个字段，不要留空对象**）。本次使用的产品卡快照：`card_id`（可选）、`product_name`*、`saved_at`（可选）。报告渲染直接读取快照，不重读本机 `active.json` |

## `subject` 调查对象

| 字段 | 说明 |
|---|---|
| `company_name`* | 公司名称 |
| `short_name` | 可选（推荐填写）。客户简称或品牌名（如 `TiMOTION`），用于生成报告文件名 `<客户简称>-客户背调报告.html`；未填时脚本自动从别名或去后缀公司名提取 |
| `aliases` | 其他名称、品牌名 |
| `country` | 国家或地区 |
| `website` | 官网，必须是 http/https 链接或留空 |
| `registration_id` | 注册号 |
| `entity_disambiguated` | 可选布尔值（v2 默认 `true`）。同名公司无法消歧时设为 `false`：此时不得评 `A` 级、不得列 `suppliers`，且 `china_origin` 必须为 `unknown` |
| `inquiry_contact` / `inquiry_email` | 询盘人和实际发件邮箱（收到询盘时填写） |

## `inquiry_facts` 询盘原文要点

文字数组。`mode` 为 `inquiry` 时至少一条。只写询盘原文里的事实，不写推测。

## `summary`* 行动摘要

| 字段 | 说明 |
|---|---|
| `grade`* | `A` 优先人工开发；`B` 先补证据再决定；`C` 暂不投入 |
| `grade_reason`* | 为什么是这一级，引用已找到的证据 |
| `key_evidence`* | 最有价值的一条证据 |
| `biggest_gap`* | 最大的证据缺口 |
| `next_actions`* | 1–3 个下一步动作，写清找谁、做什么 |

## `business`* 主体与业务

| 字段 | 说明 |
|---|---|
| `actual_business`* | 实际做什么 |
| `customer_role`* | 品牌商、进口商、批发商、制造商等，可多重身份 |
| `match_points` | 与产品卡的匹配点 |
| `gaps` | 不匹配或待确认的地方 |

## `import_check`* 进口与采购信号

| 字段 | 说明 |
|---|---|
| `sources`* | 查过的数据源，至少一个：`name`*、`url`、`result`*、`coverage` |
| `finding`* | 一句话结论 |
| `china_origin`* | `found` 发现中国出口商；`not_found` 可查范围内未发现；`unknown` 无法判断 |
| `suppliers` | 已有交易记录的供应商：`name`*、`country`、`evidence`*、`last_seen`（日期）、`source_name`*、`source_url` |

`result` 取值：`hit` 有记录；`no_hit` 未查到；`login_required` 需登录或付费；`unavailable` 无法访问；`not_covered` 不覆盖该国家或时段。`hit` 和 `no_hit` 必须写 `coverage`。

## `contact_check`* 联系人检索留痕

| 字段 | 说明 |
|---|---|
| `sources`* | 查过的找人渠道数组，至少包含 3 类：`website`（官网/地图）、社媒 X-Ray（`linkedin_xray` 或 `facebook_or_social`）、`domain_email_dork`（`"@域名"`/PDF 公开邮箱反查）。每条：`channel`*、`query`*、`result`*（`hit`/`no_hit`/`blocked`/`login_required`/`unavailable`）、`notes` |
| `observed_email_pattern` | 可选。仅在查到公开员工企业邮箱时备注命名规律（注明样本与来源），仅供人工用验邮工具验证，不写入 `contacts` |
| `manual_queries` | 已弃用（仅保留校验向后兼容，默认留空/省略，不再渲染到正式报告；检索须由 AI 自行执行并整理结果，不得向用户输出搜索指令） |

`channel` 取值：`website` 官网与地图；`linkedin_xray` 领英 X-Ray；`facebook_or_social` Facebook 或其他社媒；`domain_email_dork` 全网公开邮箱/PDF 反查；`directory_or_filing` 展会/协会/工商名录；`other` 其他公开渠道。

## `decision_chain` 决策链

每人：`name`、`title`、`purchase_role`*、`status`*、`source_title`、`source_url`。

## `coverage_matrix`*（v2 必填：6×2 覆盖校验矩阵）

必须包含全部 6 个 MECE 维度键（不允许缺维或新增未定义维度）：

- `d1_entity`：1. 主体与身份
- `d2_business`：2. 实际业务与商业角色
- `d3_product_fit`：3. 产品与目标客户匹配
- `d4_procurement`：4. 需求与采购实绩
- `d5_contacts`：5. 决策链与公开触达
- `d6_risk`：6. 风险与交易约束

每个维度的值必须是**恰好 2 个对象**的数组，分别对应固定检查位 `slot`：`primary`（主查）与 `secondary`（复核/补查），不得重复或缺失：

| 字段 | 说明 |
|---|---|
| `slot`* | `primary` 或 `secondary` |
| `channel`* | 查过的渠道名称（非空文字） |
| `query`* | 查询词、检索路径或核对材料定位（`result` 不为 `not_applicable` 时必填） |
| `result`* | `hit`（有线索/记录）、`no_hit`（可查范围内未查到）、`login_required`（需登录或付费）、`blocked`（被限流或拦截）、`unavailable`（无法访问）、`not_covered`（不覆盖该国家或时段）、`not_applicable`（前置条件缺失，合法豁免） |
| `coverage` | 搜索范围或覆盖说明（`result` 为 `hit` 或 `no_hit` 时必填） |
| `checked_at`* | 核查日期，`YYYY-MM-DD` |
| `notes` | 补充说明；`result` 为 `not_applicable` 时**必填**（写清缺失的前置条件，例如“无官网域名，免域名反查”“未加载产品卡，跳过匹配复核”“主动开发无询盘邮件”） |

## `claims`* 事实与证据

至少一条。每条：`dimension_id`*（v2 必填，必须是上述 6 个维度 ID 之一）、`topic`*、`statement`*、`status`*、`source_title`、`source_url`、`checked_at`*（日期）。

| `status` | 中文 | 来源要求 |
|---|---|---|
| `verified` | 已核实 | 必须有可打开的公开链接 |
| `self_reported` | 公开自述 | 需要来源名称或链接；来自询盘邮件时写明“询盘邮件（用户提供）” |
| `inferred` | 合理推断 | 在 `statement` 里写清依据 |
| `unverified` | 待确认 | 可以没有来源 |
| `conflicting` | 存在矛盾 | 需要来源名称或链接，写清哪些来源不一致 |

## `contacts` 公开联系方式

每条：`name`、`role`、`email`、`phone`、`social_url`（领英/Facebook 等主页链接；`email`、`phone`、`social_url` 至少填一项）、`status`（`verified`/`self_reported`/`unverified`，省略时默认为 `self_reported`）、`verified_how`（同人核验方式，如“官网团队页与领英公司/职位一致”；`status` 为 `verified` 时必填）、`checked_at`（可选，核查日期 `YYYY-MM-DD`）、`source_url`*。只收录公开的工作联系方式或公开职业主页，没有出处的不收录，不写入猜测邮箱。

## `risk_flags` 风险事项

每条：`severity`*（`low`/`medium`/`high`/`critical`）、`issue`*、`evidence`*、`source_url`。

## `unknowns` 待确认事项

文字数组。

## `first_contact` 第一次沟通（可选，A、B 级建议填写）

`goal`*（本次只推进的一个目标）、`usable_facts`（可以写进邮件的事实）、`avoid`（不能写进邮件的内容）。

## 脚本会拦下的错误

- `schema_version` 类型非法（如布尔值、字符串）或不在支持列表（`1`、`2`）内；
- 必填字段为空、日期格式不对、链接不是 http/https；
- v2 中 `coverage_matrix` 缺维、多维、缺少 `primary`/`secondary` 检查位、`not_applicable` 未写 `notes`，或同维度主查与复核同时为 `hit`/`no_hit` 时 `(channel, query)` 完全重复；
- v2 中 `d1_entity` 或 `d5_contacts` 两个检查位同时为 `not_applicable`、已提供 `product_card` 时 `d3_product_fit` 同时为 `not_applicable`，或 `inquiry` 模式下 `d6_risk` 同时为 `not_applicable`；
- v2 中 `claims` 缺少合法 `dimension_id`；
- `verified` 没有公开链接，`self_reported`、`conflicting` 没有写来源；
- 没有任何数据源查到记录，却写了“无进口”“没有进口”等结论，或列出了供应商、把 `china_origin` 写成 `found`；v2 中进口数据源全部为付费墙/不可用/不覆盖（无任何 `hit` 或 `no_hit`）时，却把 `china_origin` 写成 `not_found`；
- v2 中主体未消歧（`entity_disambiguated: false`）却评 `A` 级、列供应商或 `china_origin` 不为 `unknown`；
- v2 中 `d1_entity` 两个检查位均无 `hit` 或 `d3_product_fit` 两个检查位均为 `not_applicable`（无产品卡），却评了 `A` 级；
- 供应商的 `source_name` 不是查到记录（`hit`）的数据源；
- 联系人检索未覆盖官网（`website`）、社媒 X-Ray（`linkedin_xray` 或 `facebook_or_social`）或企邮反查（`domain_email_dork`，v2 仅在无官网且无企业域名时允许豁免），或用 `not_applicable` 绕过官网/社媒必查；
- v2 中将 `linkedin_xray` 或 `facebook_or_social` 标为 `hit`，但 `contacts[].social_url` 与 `decision_chain[].source_url` 中未落盘任何对应的真实社媒链接（防“假命中”）；
- 联系方式没有出处、`email`/`phone`/`social_url` 全为空、`status` 为 `verified` 但未写 `verified_how`，或邮箱/日期/链接格式不对；
- 收到询盘却没有记录询盘原文要点；
- 下一步动作少于 1 个或多于 3 个。
