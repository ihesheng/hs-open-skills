# 关键联系人与公开联系方式查找方法

找到“对的人”往往比多查十条公司简介更有价值。本 SOP 采用**四层漏斗**，并要求在 `contact_check.sources` 中如实留痕；查不到的写 `no_hit` 或 `blocked`，不跳步、不猜邮箱。

---

## 第 1 层：官网与地图深挖（必查）

不要只看首页和 `Contact Us`，按以下路径顺手扫一遍：

1. **高管与团队页**：`About Us`、`Leadership`、`Management`、`Our Team`、`Who We Are`、`Board`。
2. **采购与供应商入口**：`Suppliers`、`Procurement`、`Become a Supplier`、`Vendor Portal`、`Quality`。
3. **新闻与文档页**：`News`、`Press Releases`、`Events`、`Downloads`、`Catalogs`（PDF 目录和新闻稿末尾常带具体联系人邮箱与电话）。
4. **区域法定信息页**：德国、奥地利、瑞士等欧洲公司官网底部的 `Impressum` / `Legal Notice`（依法披露法定代表人、邮箱、电话和登记号）。
5. **官网页脚社媒与 Google Maps**：记录官网指向的官方 LinkedIn / Facebook 主页，以及 Google Maps 商家页上的公开电话、总部地址与官网链接（交叉核对是不是同一家公司）。

---

## 第 2 层：Google X-Ray 社媒找人（必查，D5 复核位核心）

**硬性要求**：联系人和决策链**必须**由 AI 自行通过 Google X-Ray 在 LinkedIn 和 Facebook 上深挖目标公司的具体负责人页面（用“公司名及变体 + 采购/进口/供应链/管理层职位”**拆成短词分次多轮检索**，严禁把一堆 `OR` 塞进一条查询敷衍了事），不能只停留在官网高管名单。**除非目标公司确实没有任何人在 LinkedIn 和 Facebook 上有公开注册资料或账号，否则不要轻易收手**；如果当前默认搜索工具只返回摘要不给具体个人主页链接，**必须**拆词重搜并优先切换能返回原始搜索结果 URL 的搜索工具，直到拿到真实个人主页链接；若多轮深挖后确实无公开资料或遭遇限流，才如实记录为 `no_hit` 或 `blocked`，严禁编造人物或主页，也**严禁把搜索指令丢给用户代替自己搜索**。

> **脚本硬门禁（v2）**：凡将 `linkedin_xray` 或 `facebook_or_social` 记为 `hit`，必须在 `contacts[].social_url` 或 `decision_chain[].source_url` 中至少落盘一条对应的真实社媒主页链接，否则校验直接拦截（杜绝“口头写 `hit` 却没交出真实主页 URL”）。

### 2.1 先准备“公司名变体”

同一家公司在领英和 Facebook 上常有不同写法，至少准备 2–3 个变体：

- 法定全称（如 `Example Trading Co., Ltd.`）
- 去后缀简称（如 `Example Trading`）
- 品牌名 / 域名词（如 `ExampleCo`）

### 2.2 采购与决策人职位词库

按采购链角色分三组，按客户规模选查（小公司优先查老板/采购，大公司优先查采购/品类/供应链）：

| 角色组 | 常用英文职位词 | 适用场景 |
|---|---|---|
| 采购 / 进口（首选） | `buyer`, `purchasing`, `procurement`, `sourcing`, `"supply chain"`, `import`, `merchandising`, `"category manager"`, `"materials manager"` | 进口商、批发商、品牌商、制造商 |
| 老板 / 高管 | `CEO`, `founder`, `owner`, `president`, `"managing director"`, `"general manager"`, `"operations director"`, `"VP operations"` | 中小企业、家族企业、需要高层拍板时 |
| 产品 / 技术 | `"product manager"`, `"product development"`, `"R&D"`, `engineer`, `technical`, `"quality manager"` | 定制产品、需要打样或技术确认时 |

> 非英语市场可补充当地语言职位词（如西语 `compras / importaciones`、德语 `Einkauf / Geschäftsführer`、法语 `achats / approvisionnement`），德语区可补充 `site:xing.com`。

### 2.3 AI 必跑的拆词检索写法（自行执行并整理结果，禁止吐搜索指令）

**核心原则**：用户调用本 Skill 是让 AI **帮自己搜完并整理出有哪些邮箱和负责人**，不是让 AI 生成一堆 Google 搜索语法让用户自己去搜。因此以下四组检索全部由 AI 自行拆分执行，**默认严禁把搜索指令输出到报告正文或对话里**：

1. **领英采购 / 供应链（短词分次查询）**：
   - `site:linkedin.com/in "公司简称" buyer`
   - `site:linkedin.com/in "公司简称" purchasing`
   - `site:linkedin.com/in "公司简称" procurement OR sourcing`
   - `site:linkedin.com/in "公司简称" "materials manager" OR "supply chain"`
2. **领英高管 / 老板（短词分次查询）**：
   - `site:linkedin.com/in "公司简称" CEO OR president OR owner`
   - `site:linkedin.com/in "公司简称" "managing director" OR "VP operations"`
3. **Facebook 找人 / 联系方式**：
   - `site:facebook.com "公司简称" purchasing OR buyer`
   - `site:facebook.com "公司简称" contact OR email`
4. **被限流或无结果时的降级补搜**：
   - 如果 `site:` 语法被搜索引擎限流或无结果，改用自然关键词补搜：`"公司简称" purchasing manager linkedin`、`"公司简称" buyer linkedin`、`"<官网高管姓名>" "<公司简称>" linkedin`。
   - 搜完后直接把命中的负责人姓名、职位、社媒主页和公开邮箱/电话整理写入 `decision_chain` 与 `contacts`；仅在 `contact_check.sources` 中记录检索留痕（不展示为给用户的搜索指令）。

### 2.4 个人主页与同人核验

- 查到个人主页后，注意公开片段里的 `Contact Info`、`About`、`Posts` 是否直接留有工作邮箱、分机或 WhatsApp。
- **同人核验**：姓名 + 当前公司 + 职位/所在地区至少两项与目标公司吻合，才记为有效线索；同名但公司或地区对不上的，标为 `unverified` 或不收录。
- **只有领英/Facebook 主页、没有邮箱的关键负责人，也应写入 `contacts`**（填 `social_url` 和 `source_url`），方便业务员直接去领英建立联系或做后续核查。

---

## 第 3 层：Google Dork 全网公开邮箱与电话反查（AI 必查并汇总全部公开邮箱）

由 AI 自行用公司官网域名（例如 `example.com`）全网反查公开发布的工作邮箱和电话；**如果品牌站与母公司/集团站域名不同，两个域名都要反查**（不少外贸买家对外展示品牌域名，内部真实企业邮箱用的是集团域名）：

1. **同域名邮箱反查（AI 自行执行）**：
   - `"@example.com"`
   - `"@example.com" email OR contact OR quote OR RFQ`
   - `site:example.com ("@" OR email OR mail OR contact OR phone OR tel)`
2. **PDF 文档与新闻稿反查**（产品手册、展会资料、会议嘉宾简介、招标/合规文件常留真实工作邮箱）：
   - `filetype:pdf "公司简称" ("@example.com" OR email OR tel)`
   - `"已查到的高管或采购姓名" "example.com" OR "@example.com"`
3. **第三方公开名录**：
   - 行业展会参展商/买家名录、行业协会会员页、新闻稿联系人、公开年报/监管披露、海关提单中的 Notify Party 信息。
4. **统一汇总整理邮箱（必须交付结果，不是给搜索词）**：
   - 将第 1–3 层查到的**全部公开邮箱**（含通用邮箱如 `sales@`、`info@`、`purchasing@` 以及公开披露的个人工作邮箱）去重后全部写入 `contacts`（同步导出到 `public-contacts.csv`），逐条标清对应姓名或部门/角色与来源链接；若某域名下公开邮箱为零，如实说明“已全网反查 `@域名` 及官网/PDF，未查到公开披露的邮箱”，不要用搜索指令敷衍。

---

## 第 4 层：邮箱规律备注与人工补查指引（严守不猜邮箱底线）

1. **严禁猜邮箱进正式表**：即使找到了采购经理姓名，也**绝不能**把推算出来的 `jane.doe@example.com` 写进 `contacts[].email`。
2. **允许备注公开观察到的邮箱规律**：如果第 1–3 层已经查到该公司至少 1 个公开的个人企业邮箱（如 `john.smith@example.com`），可以在 `contact_check.observed_email_pattern` 里注明：
   - 观察到的样本邮箱与来源；
   - 疑似规律（如 `{first}.{last}@example.com`）；
   - 明确标注“仅供人工用验邮工具验证，未经验证不要直接群发”。
3. **给业务员的人工补查与防退信指引**（当公开渠道仍缺直邮时，写进下一步或报告提示）：
   - 借助 **Hunter.io / Apollo.io / Snov.io / RocketReach / Lusha** 等工具在领英主页或按公司域名查询；
   - 发信前用 **NeverBounce / ZeroBounce / Mailtester** 或检查域名 MX 记录验证有效性，避免硬退信伤域名信誉；
   - 也可以直接通过已找到的 **LinkedIn 个人主页** 发送简短站内连接请求，或致电官网总机/区域分部礼貌转接采购部门。
