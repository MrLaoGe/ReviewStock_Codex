# 今日及格收益线运行维护

## 正常检查

```powershell
python -m pytest apps/backend/tests/test_market_pass_line.py -q
python -m pytest apps/backend/tests/test_market_monitor_fast.py -q
python data/skills/current/_shared/scripts/govern_skill_assets.py
python data/skills/current/_shared/scripts/verify.py --repository
```

打开 Skill 蓝图后点击“刷新”，搜索 `market-pass-line`，应能看到：

```text
market-pass-line-refresh -> market-pass-line
market-pass-line -> methodology.md
market-pass-line -> data-contract.md
market-pass-line -> operations.md
market-pass-line -> market-data-source-router
market-pass-line -> eastmoney-market-data
market-pass-line -> market-heatmap
```

## 常见故障

### 显示数据不足

检查全A底座数量、实时行情覆盖率、`f3` 涨跌幅和 `f6` 成交额。覆盖率低于90%时这是预期保护行为。

### 数值显示过期

检查市场宽度缓存时间和数据源状态。过期值可以继续展示，但必须保留过期标记；不要直接删除缓存。

### 数值突然偏高或偏低

优先检查是否把涨停/跌停样本纳入、是否把无成交样本纳入、是否把百分比小数误当成比例，或是否混入了热力图截断节点。

### 页面不显示

检查后端市场监控响应是否存在 `pass_return_pct` 字段，再检查前端是否使用正确接口和状态字段。不要在前端直接请求东方财富。

## 回滚

回滚页面接入时，只移除页面显示入口或关闭市场监控字段消费；保留后端算法、缓存和历史数据，不影响上涨/下跌家数、成交额和其它市场模块。

## 修改边界

- 算法改动必须升级方法版本。
- 数据源优先级遵循 `Tushare > 知兔 > 东方财富`；东方财富盘中快照可作为公开实时快照来源，但必须保留来源状态。
- 模拟数据不得进入正式及格线。
- 不把及格线转化为个股买卖指令或自动仓位调整。
