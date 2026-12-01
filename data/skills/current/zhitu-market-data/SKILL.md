---
name: zhitu-market-data
description: 用于小蟹决策的市场数据获取、A 股股票/指数/北交所数据、zhituapi token 路由、价格历史、实时行情、涨停池、板块列表、指标、财务表、对子数回测，以及任何需要行情数据的任务；优先使用 zhituapi-plus/zhituapi，只有知兔不可用或缺少接口时才退回公开源。
---

# 小蟹知兔数据

## 中文功能摘要

- 统一小蟹行情数据入口，管理知兔 token、接口选择、缓存、限速、对子数测试和公开源兜底。

## 工作流

- 按任务读取最小必要参考资料。
- 遇到数据可得性审计、数据源字段确认、限频策略或兜底来源确认时，先读取 `../../../../docs/data-availability-audit-plan.md`，再查看 3.0 后端的 `/api/data-audit`、`/api/data-audit/probe` 和 `/api/data-sources/{data_id}` 口径。
- 3.0 正式后端取数必须优先走 `apps/backend/xiaoxie3/data_sources/` 的 `DataSourceRouter`，新增 Web、任务中心、市场监控、新闻时报、热力大图、情绪大盘或策略报告功能不得再各自拼外部行情接口。
- 信息驾驶舱页面优先使用 `/api/realtime/market-monitor`、`/api/data-sources/{data_id}` 和 `/api/reports/strategy`；前端不得直连外部行情、新闻或公告源。
- 保持用户可见输出为中文。
- 只在当前 3.0 边界内读写正式资源。
- 保留专有名词、脚本名、字段名、API 名和指标缩写。

## 规则

- 不输出无条件买卖命令。
- 不暴露 token 或本地密钥。
- 不把外部项目或历史版本直接变成正式运行依赖。
- 数据缺失时明确说明缺口口径和置信度。
- 行业与概念板块缓存必须分别校验交易日期；不得把前一交易日概念缓存与当日行业行情并排标记为实时，过期板块应清空当日涨跌幅并展示实际缓存状态。
- 知兔自身的接口优先级为 `zhituapi-plus/zhituapi -> 同花顺 -> 东方财富及其他公开源`；全系统字段路由的总优先级由 `market-data-source-router` 统一规定为 `Tushare > 知兔 > 东方财富`，不得在本 Skill 内覆盖总路由。
- 智兔板块接口当前只提供板块目录和成分，不提供可直接展示的板块指数行情字段；板块指数因此使用同花顺作为首个可用报价源，东方财富只作末级兜底，不能把智兔目录冒充智兔行情。
- 资金流页面当前只提供 `一级板块` 与 `二级板块` 两个细分入口，不再把概念板块作为默认排行；日期列表保持交易日倒序，选中项只改颜色；排行悬停可临时过滤主图，午休区间保持时间坐标连续，底部缩放条隐藏。
- 板块资金存量固定读取本地日级历史库，并与当日实时快照合并计算 `120日 / 60日 / 20日 / 10日 / 5日` 累计净流入；窗口交易日不足时保持空值。页面和日常调度不得依赖一次性历史回填接口。
- 资金存量目录固定采用 `SW2021` 的31个一级与134个二级行业；无资金记录的正式分类仍保留在完整目录中，不得用0补值。收盘任务负责把当日一级、二级正式快照幂等固化到本地历史库。
- 日常资金存量以现有全A个股资金流和本地SW成分映射计算，只接受当日来源时间；临时Tushare兼容接口仅用于一次性历史补缺，不能进入页面请求或调度链路。


## 输入

- token.json、知兔接口、行情查询参数、日期范围、缓存目录和数据需求。

## 输出

- 标准 `DataResult`、市场监控聚合数据、行情缓存、调试输出、对子数统计、接口来源记录、数据质量说明、数据可得性审计状态和字段/限频/兜底缺口说明。

## 脚本

- `scripts/query_pair_price_pattern.py`

## 参考资料

- `references/zhitu-api-map.md`
- `references/zhitu-official-api-docs.md`
- `references/data-source-map.md`
- `references/capital-flow-industry-classification.md`
- `../../../../docs/data-availability-audit-plan.md`

## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于任何需要 A 股行情、指数、板块、实时、财务或回测数据的任务；也适用于 3.0 数据可得性审计、数据源适配层维护和来源确认；不输出真实 token。

## 资产治理字段

- id: zhitu-market-data
- name: zhitu-market-data
- title: 小蟹知兔数据
- summary: 统一小蟹行情数据入口，管理知兔 token、接口选择、缓存、限速、对子数测试和公开源兜底。
- purpose: 用于小蟹决策的市场数据获取、A 股股票/指数/北交所数据、zhituapi token 路由、价格历史、实时行情、涨停池、板块列表、指标、财务表、对子数回测，以及任何需要行情数据的任务；优先使用 zhituapi-plus/zhituapi，只有知兔不可用或缺少接口时才退回公开源。
- category: 数据与行情
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: zhitu-market-data/scripts/query_pair_price_pattern.py
- documents: zhitu-market-data/references/capital-flow-industry-classification.md; zhitu-market-data/references/data-source-map.md; zhitu-market-data/references/zhitu-api-map.md; zhitu-market-data/references/zhitu-official-api-docs.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 数据与行情, needs-review
- maintainerNotes: needs-review

