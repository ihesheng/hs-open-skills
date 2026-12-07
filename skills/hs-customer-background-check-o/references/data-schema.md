# 调查数据字段

调查结果先整理成一个 UTF-8 JSON 文件，再由脚本校验并生成报告。空白模板见 [input-template.json](../assets/input-template.json)。带 * 的字段必填。

## 顶层

| 字段 | 说明 |
|---|---|
| `schema_version` | 固定写 `1` |
| `mode`* | `inquiry` 已收到询盘；`prospect` 主动开发目标公司；`recheck` 老客户复查 |
| `analysis_date`* | 调查日期，`YYYY-MM-DD` |

## `subject` 调查对象

| 字段 | 说明 |
|---|---|
| `company_name`* | 公司名称 |
| `aliases` | 其他名称、品牌名 |
| `country` | 国家或地区 |
| `website` | 官网，必须是 http/https 链接或留空 |
| `registration_id` | 注册号 |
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
| `manual_queries` | 可选文字数组。可直接复制到 Google 浏览器的完整 X-Ray / Dork 搜索词 |

`channel` 取值：`website` 官网与地图；`linkedin_xray` 领英 X-Ray；`facebook_or_social` Facebook 或其他社媒；`domain_email_dork` 全网公开邮箱/PDF 反查；`directory_or_filing` 展会/协会/工商名录；`other` 其他公开渠道。

## `decision_chain` 决策链

每人：`name`、`title`、`purchase_role`*、`status`*、`source_title`、`source_url`。

## `claims`* 事实与证据

至少一条。每条：`topic`*、`statement`*、`status`*、`source_title`、`source_url`、`checked_at`*（日期）。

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

- 必填字段为空、日期格式不对、链接不是 http/https；
- `verified` 没有公开链接，`self_reported`、`conflicting` 没有写来源；
- 没有任何数据源查到记录，却写了“无进口”“没有进口”等结论，或列出了供应商、把 `china_origin` 写成 `found`；
- 供应商的 `source_name` 不是查到记录（`hit`）的数据源；
- 联系人检索未覆盖官网（`website`）、社媒 X-Ray（`linkedin_xray` 或 `facebook_or_social`）和公开邮箱反查（`domain_email_dork`）三类必查渠道，或未记录查询词；
- 联系方式没有出处、`email`/`phone`/`social_url` 全为空、`status` 为 `verified` 但未写 `verified_how`，或邮箱/日期/链接格式不对；
- 收到询盘却没有记录询盘原文要点；
- 下一步动作少于 1 个或多于 3 个。
