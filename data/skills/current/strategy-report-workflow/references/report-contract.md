# 三段式策略报告契约

## 阶段

- `premarket`：盘前决策报告，快照固定为 `premarket`。
- `intraday`：盘中验证报告，快照固定为 `1000`、`1130`、`1400`。
- `postmarket`：盘后复盘报告，快照固定为 `draft`、`final`。

## 统一字段

- `schema_version`
- `report_id`
- `trading_date`
- `stage`
- `snapshot`
- `status`
- `generated_at`
- `hypotheses`
- `sections`
- `data_quality`
- `source_refs`
- `generation`

## 命题状态

- 盘前：`待验证`。
- 盘中：`未触发`、`初步确认`、`部分确认`、`已确认`、`已失效`、`数据不足`。
- 盘后：`命中`、`部分命中`、`未命中`、`未触发`、`无法验证`。

盘后准确率只统计有数值得分的命题；未触发和无法验证不进入分母。所有评分必须保留证据和失败原因。
