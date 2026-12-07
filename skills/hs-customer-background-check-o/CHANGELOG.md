# 更新记录

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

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
