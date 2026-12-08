# 产品卡：首次使用时建立

产品卡让 AI 知道“我们卖什么、想找什么样的客户、哪些话不能说”。没有产品卡，AI 只能判断对方是不是一家真实的公司，判断不了它值不值得开发。

产品卡只保存可以跨客户反复使用的产品事实和筛选标准。**不保存**任何客户名称、询盘内容、联系人、调查结果、报价、账号密码或密钥。

## 一、引导用户填写（一次问完，用户可以跳过任何一项）

| 字段 | 问用户 | 示例 |
|---|---|---|
| `product.name` | 你要卖的具体产品是什么？越具体越好，不要只写大类 | 8厘米手绘吹制玻璃圣诞老人挂件 |
| `product.specs` | 关键规格、尺寸、材质或型号 | 高约8厘米 |
| `product.process` | 工艺或技术特点（客户能在官网上对照的那种） | 模具吹制、内壁镀银、手工上色 |
| `product.customization` | 能定制什么 | 造型、颜色、吊牌、礼盒 |
| `product.moq` | 起订量 | 每个设计600件 |
| `product.lead_time` | 交期 | 样品确认后75天 |
| `product.certifications` | 已经拿到、能出示的认证或测试报告 | 没有就留空 |
| `not_provided` | 哪些资料现在没有或不能对外说 | 测试报告、主要客户、历史出口数据 |
| `ideal_customers.markets` | 目标国家或地区 | 美国 |
| `ideal_customers.customer_types` | 想找的客户类型 | 品牌商、进口商、批发商 |
| `ideal_customers.exclude` | 明确不要的客户类型 | 普通零售店、只卖塑料装饰品的公司 |
| `risk_policy.acceptable_payment_terms` | 能接受的付款方式 | 30%预付+70%见提单副本 |
| `risk_policy.unacceptable_payment_terms` | 不接受的付款方式 | 全额赊账 |
| `risk_policy.must_verify` | 每个客户报价前必须核实的事项 | 是否向外部工厂采购、供应商准入要求 |
| `risk_policy.restricted_countries` | 公司不做的国家或地区 | 按公司政策填写 |

## 二、填写规则

1. 只记录用户确认的内容。用户不知道或不想填的项留空，不替用户编。
2. “暂未提供”很重要：认证、客户名单、产能、合作案例，用户没给就写进 `not_provided`，调查和开发信里都不能出现。
3. 产品写具体。“圣诞工艺品”“灯具”“机械配件”这种大类，AI 无法判断匹配度，要追问到具体品类和工艺。
4. **严格字段白名单**：脚本只接受模板规定的顶层和嵌套字段，拒绝 `product.customer_name`、`product.phone` 等越界字段、邮箱地址以及任何密钥字段名。
5. **多产品线支持**：每条产品线可保存为一张独立的命名产品卡（ID 规则：小写字母/数字开头，仅含 `a-z`、`0-9`、`-`、`_`，最长 48 字符，不能用 `legacy` 或 Windows 保留设备名）。

完整示例见 [example-product-card.json](../assets/example-product-card.json)，空白模板见 [product-card-template.json](../assets/product-card-template.json)。

## 三、保存与多卡管理（写入类操作均需用户确认）

1. 先校验整理好的产品卡 JSON（只读）：

```bash
python3 scripts/profile_store.py validate --input <产品卡.json>
```

2. 查看当前卡库与保存路径：

```bash
python3 scripts/profile_store.py list
python3 scripts/profile_store.py path --id <card_id>
```

3. 向用户展示产品卡完整内容、目标卡 ID 和保存路径，获得用户同意后再保存：

```bash
# 保存为命名产品卡（如 led-high-bay；保存不会自动切换默认卡）
python3 scripts/profile_store.py save --input <产品卡.json> --id <card_id> --confirm

# 覆盖已有命名产品卡时须显式加 --overwrite
python3 scripts/profile_store.py save --input <产品卡.json> --id <card_id> --overwrite --confirm

# 切换默认产品卡（单次调查可直接用 show --id，无需持久切换）
python3 scripts/profile_store.py use --id <card_id> --confirm

# 删除不再需要的命名产品卡（不允许删除旧单卡 legacy）
python3 scripts/profile_store.py delete --id <card_id> --confirm
```

- **旧版单卡只读兼容**：v1.0/v1.1 保存的 `product-card.json` 自动保留为虚拟 ID `legacy`，无需强制迁移；若旧卡包含 v2 白名单外字段或数字型标量，`show` 会保留原内容并附带 `warnings` 提示用户修正。
- 命名卡保存在用户本机应用数据目录的 `cards/<id>.json`（当前默认卡记录在 `active.json`），不随 Skill 文件分享，也不上传。用户不想保存，就只在本次对话中使用。

## 四、不能运行脚本时

在网页版对话或不能执行命令的工具里，请用户直接把产品卡内容贴进对话，或按示例格式整理成一段文字，下次使用时再贴一次。

## 五、更新与报告绑定

产品、起订量、交期或认证变化时，重新校验并覆盖保存。每次调查开始时，明确告诉用户本次使用的是哪张产品卡（产品名称、卡 ID 和保存时间），并将该快照写入调查 JSON 的 `product_card` 字段；报告渲染直接读取快照，事后切换默认卡不会影响已有报告。
