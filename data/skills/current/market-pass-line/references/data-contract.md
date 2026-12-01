# 今日及格收益线数据契约

## 输入：market_breadth 行

后端优先读取以下字段，兼容旧字段名：

| 业务字段 | 首选字段 | 兼容字段 | 说明 |
|---|---|---|---|
| 涨跌幅 | `f3` | `change_pct` | 百分比数值，例如 `2.35` |
| 成交额 | `f6` | `amount` / `turnover_amount` | 金额数值；小于等于0视为无成交 |

行情来源、来源时间、覆盖率和缓存状态由 `DataSourceRouter` 管理，不由前端重新计算。

## 输出字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `pass_return_pct` | `number \| null` | 两位小数的中位收益率 |
| `pass_return_sample_count` | `integer` | 过滤后有效样本数量 |
| `pass_return_priced_count` | `integer` | 有有效涨跌幅的报价数量 |
| `pass_return_coverage` | `number` | 报价数量/全A底座数量，0到1 |
| `pass_return_status` | `string` | `有效`、`数据不足`或`过期` |
| `pass_return_is_stale` | `boolean` | 是否为过期或上一有效值 |
| `pass_return_method_version` | `string` | 当前方法版本 |
| `pass_return_refresh_seconds` | `integer` | 默认30秒 |
| `pass_return_updated_at` | `datetime \| null` | 参考行情时间 |
| `pass_return_extreme_excluded_count` | `integer` | 被正负10%规则过滤的数量 |
| `pass_return_no_trade_excluded_count` | `integer` | 被无成交规则过滤的数量 |

## 状态规则

1. 先计算当前快照。
2. 当前快照有效时，直接发布并覆盖缓存。
3. 当前快照覆盖不足但缓存存在时，返回缓存值并标记 `过期`。
4. 当前快照和缓存都不可用时，返回 `数据不足` 与 `null`。

## 页面契约

- 页面只消费市场监控接口返回的结构化字段。
- 页面显示“今日韭菜及格线”，不显示内部字段名。
- 过期值必须保留状态样式或提示，不能与实时有效值混淆。
- 该字段属于市场宽度摘要，不改变其它市场指标。
