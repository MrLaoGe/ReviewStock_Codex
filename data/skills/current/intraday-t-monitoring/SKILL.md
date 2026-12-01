---
name: intraday-t-monitoring
description: 用于已有持仓的 A 股日内 T+0 风格监控和持仓纪律复核，优先使用 3.0 统一数据源适配层获取实时与 5 分钟数据；当前 3.0 信息驾驶舱阶段暂缓作为主导航功能展示，本 Skill 不自动下单、不输出买卖执行命令。
---

# 日内分时 T 监控

## 中文功能摘要

- 监控已有持仓或指定股票的日内正 T/反 T 条件，输出纪律复核信号，不执行真实交易；当前 3.0 主产品先定位为信息驾驶舱，本模块暂不进入主导航。

## 工作流

- 读取基础标签，并保持用户可见输出为中文。
- 写脚本或运行工具前，先确认日内 T 策略边界。
- 只监控已有持仓或用户明确给出的股票，不生成新选股建议。
- 实时行情和 5 分钟指标优先走 3.0 统一数据源适配层；适配层内部按 `zhituapi-plus`、`zhituapi`、公开分时兜底的顺序处理。
- Web 前端当前隐藏 `做T` 独立入口，后端 `/api/realtime/intraday-t` 保留为后续备用和持仓纪律参考。
- BAT 流程读取 `tools/日内分时T监控.json`，先取最新 34 根日线并区分右侧/左侧。
- 核心指标固定为 VWAP、量比、RSI(6)、KDJ(9,3,3)；EMA、VP、DT、LHM 只作可选背景证据。
- 缓存缺失、为空或是失败响应时，先通过统一适配层刷新并把有效数据写入 3.0 运行数据目录。
- 持续监控到窗口关闭或 Ctrl+C，不使用固定轮数。
- 内部信号可细分正 T/反 T/撤销/风控；用户表格只显示观察、买入、卖出。

## 规则

- 模型仅用于持仓管理、复盘和纪律训练。
- 不得输出无条件买入或卖出命令。
- 不得自动化真实交易下单。
- 正 T 必须有既有仓位和计划现金，反 T 必须先减仓，回补需等待下方支撑确认。
- 跌破日线风险线时，停止把波动当成 T 机会，转入风控。
- 单边下跌、重大利空、流动性差或盘口异常时不做 T。
- 操作者无法连续盯盘时，日内 T 失效。


## 输入

- 已有持仓或显式股票、token.json、日内监控 JSON、实时行情、5 分钟分时和历史日线。

## 输出

- 运行快照、监控日志、中文纪律复核表和风险提示；不作为信息驾驶舱首页主结论。

## 脚本

- `../../../tools/intraday_t/monitor.py`：命令行监控器。
- `scripts/intraday_t_monitor.py`：转发到正式监控器的兼容入口。

## 参考资料

- `references/intraday-t-strategy.md`
- `../_shared/references/technical-indicator-playbook.md`
- `../zhitu-market-data/references/zhitu-api-map.md`
- `../trading-model-library/references/position-risk-models.md`

## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于盘中盯持仓、训练做 T 纪律和复核分时条件；当前 3.0 主导航暂缓展示，不用于新股推荐、自动下单或买卖执行命令。

## 资产治理字段

- id: intraday-t-monitoring
- name: intraday-t-monitoring
- title: 日内分时 T 监控
- summary: 监控已有持仓或指定股票的日内正 T/反 T 条件，输出纪律复核信号，不执行真实交易；当前 3.0 主产品先定位为信息驾驶舱，本模块暂不进入主导航。
- purpose: 用于已有持仓的 A 股日内 T+0 风格监控和持仓纪律复核，优先使用 3.0 统一数据源适配层获取实时与 5 分钟数据；当前 3.0 信息驾驶舱阶段暂缓作为主导航功能展示，本 Skill 不自动下单、不输出买卖执行命令。
- category: 盘中监控
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: intraday-t-monitoring/scripts/intraday_t_monitor.py
- documents: intraday-t-monitoring/references/intraday-t-strategy.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 盘中监控, needs-review
- maintainerNotes: needs-review

