# 自选股拥挤度按需回补

## 核心边界

- 个股拥挤度采用“自选股按需维护”，不补全全市场个股拥挤度，也不每日计算全市场个股拥挤度。
- 默认历史窗口为最近 `120` 个完成交易日；前端最近60日曲线读取最近 `60` 条正式分数。
- 个股拥挤度只使用正式日K；大盘与板块可以使用15分钟盘中估算，二者不得混用。
- 删除自选股只移出展示列表，不删除 `crowding_scores` 中该股票历史结果。

## 添加股票

1. `PATCH /api/crowding/watchlist` 写入股票代码后必须立即返回。
2. 页面立即显示该股票，占位状态为 `pending` 或 `running`，分数不可用时显示 `--`。
3. 后端异步执行 `backfill_watchlist_stock_history(code, days=120)`。
4. 回补优先使用本地 `daily_bars`、行业成分、市场成交背景；只有目标股票的原始日K或每日指标缺失时，才按该股票向 Tushare 补缺。
5. 同一股票同一时间只允许一个回补任务；重复添加或刷新复用已有 `stock_backfill_status`。

## 重新添加股票

- 如果该股票历史已经存在，只比较最近120个完成交易日缺口。
- 只补缺失交易日，不重复写已有正式分数。
- 历史分数可用但五日变化不足6条时，展示为“数据不足”只针对五日变化，不应把整只股票误判为不可用。

## 每日更新

- `POST /api/crowding/watchlist/refresh` 只刷新当前 `crowding_watchlist` 内股票。
- 正式日常任务也只更新当前自选股，不触发全市场股票分数计算。
- 大盘、申万一级行业和概念板块仍按全市场数据计算；这个规则只限制“个股拥挤度结果”的生成范围。

## 状态字段

`stock_backfill_status` 至少包含：

- `code`
- `status`: `pending`、`running`、`partial`、`done`、`failed`
- `requested_days`
- `completed_dates`
- `missing_dates`
- `updated_at`
- `error`

页面 overview 中每只自选股带出：

- `backfill_status`
- `history_points`
- `missing_history_dates`

## 展示规则

- `pending` / `running`: 显示“历史补齐中”，分数为空时显示 `--`。
- `partial`: 显示“部分可用”，已有分数照常展示。
- `done`: 显示正常等级与五日趋势。
- `failed`: 显示“回补失败”，保留错误信息供诊断。

