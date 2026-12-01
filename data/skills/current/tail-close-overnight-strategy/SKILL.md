---
name: tail-close-overnight-strategy
description: 用于尾盘隔夜超短、更新市场、尾盘选股、尾盘买入次日早盘卖出、全市场 A 股排名、14:30 后买点筛选、次日早盘卖点纪律、主线强度和生命周期判断、Fibonacci 交易日警戒，以及在硬过滤科创/创业/ST/百亿以下小市值后生成 0-10 个动态条件候选。
---

# 尾盘隔夜超短

## 中文功能摘要

- 维护尾盘隔夜超短模型，先更新全市场评分，再按市场门槛和尾盘确认生成 0-10 个条件候选，并支持无未来函数回测。

## 工作流

- 按任务读取最小必要参考资料。
- 保持用户可见输出为中文。
- 只在当前 3.0 边界内读写正式资源。
- 保留专有名词、脚本名、字段名、API 名和指标缩写。

## 规则

- 不输出无条件买卖命令。
- 不暴露 token 或本地密钥。
- 不把外部项目或历史版本直接变成正式运行依赖。
- 数据缺失时明确说明缺口口径和置信度。


## 输入

- 目标日期、知兔活跃池、每日复盘、市场评分文件、尾盘行情、手续费/滑点参数和模型规则。

## 输出

- 市场评分 JSON、尾盘候选 Markdown/JSON、资本曲线回测和参数诊断。

## 脚本

- `scripts/backtest_tail_close_capital.py`
- `scripts/backtest_tail_close_capital_nofuture_v1.py`
- `scripts/backtest_tail_close_from_may.py`
- `scripts/backtest_tail_close_holding_returns.py`
- `scripts/backtest_tail_close_month.py`
- `scripts/optimize_tail_close_grid.py`
- `scripts/select_tail_close_candidates.py`
- `scripts/select_tail_close_candidates_nofuture_v1.py`
- `scripts/update_tail_close_market.py`
- `scripts/update_tail_close_market_nofuture_v1.py`

## 参考资料

- `references/operations-runbook.md`
- `references/signal-contract.md`

## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于尾盘前更新市场、选择隔夜超短候选和验证模型；弱市或条件不足时输出零候选。

## 资产治理字段

- id: tail-close-overnight-strategy
- name: tail-close-overnight-strategy
- title: 尾盘隔夜超短
- summary: 维护尾盘隔夜超短模型，先更新全市场评分，再按市场门槛和尾盘确认生成 0-10 个条件候选，并支持无未来函数回测。
- purpose: 用于尾盘隔夜超短、更新市场、尾盘选股、尾盘买入次日早盘卖出、全市场 A 股排名、14:30 后买点筛选、次日早盘卖点纪律、主线强度和生命周期判断、Fibonacci 交易日警戒，以及在硬过滤科创/创业/ST/百亿以下小市值后生成 0-10 个动态条件候选。
- category: 主升/交易模型
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: tail-close-overnight-strategy/scripts/backtest_tail_close_capital.py; tail-close-overnight-strategy/scripts/backtest_tail_close_capital_nofuture_v1.py; tail-close-overnight-strategy/scripts/backtest_tail_close_from_may.py; tail-close-overnight-strategy/scripts/backtest_tail_close_holding_returns.py; tail-close-overnight-strategy/scripts/backtest_tail_close_month.py; tail-close-overnight-strategy/scripts/optimize_tail_close_grid.py; tail-close-overnight-strategy/scripts/select_tail_close_candidates.py; tail-close-overnight-strategy/scripts/select_tail_close_candidates_nofuture_v1.py; tail-close-overnight-strategy/scripts/update_tail_close_market.py; tail-close-overnight-strategy/scripts/update_tail_close_market_nofuture_v1.py
- documents: tail-close-overnight-strategy/references/operations-runbook.md; tail-close-overnight-strategy/references/signal-contract.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 主升/交易模型, needs-review
- maintainerNotes: needs-review

