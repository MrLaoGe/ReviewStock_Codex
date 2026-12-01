---
name: review-site-builder
description: 用于生成网站或补全网站：把 daily_reviews 和 premarket_plans 渲染为 index.html、review_site 页面、premarket_site 页面、后端数据和前端资源。
---

# 复盘网站生成

## 中文功能摘要

- 把复盘与盘前计划渲染到小蟹静态网站，生成首页、详情页、后端数据、情绪日历和必要前端资源。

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

- 正式复盘 Markdown、盘前计划 Markdown、站点模板、情绪快照和市场云图数据。

## 输出

- index.html、workspace/site 后端数据、前端资源、复盘详情页和盘前详情页。

## 脚本

- `scripts/generate_review_site.py`
- `scripts/refresh_market_emotion.py`
- `scripts/serve_live_emotion.py`

## 参考资料

- `references/site-contract.md`

## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于生成或修复小蟹复盘网站、补齐归档、刷新情绪日历和接入市场云图。

## 资产治理字段

- id: review-site-builder
- name: review-site-builder
- title: 复盘网站生成
- summary: 把复盘与盘前计划渲染到小蟹静态网站，生成首页、详情页、后端数据、情绪日历和必要前端资源。
- purpose: 用于生成网站或补全网站：把 daily_reviews 和 premarket_plans 渲染为 index.html、review_site 页面、premarket_site 页面、后端数据和前端资源。
- category: 复盘生成
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: review-site-builder/scripts/generate_review_site.py; review-site-builder/scripts/refresh_market_emotion.py; review-site-builder/scripts/serve_live_emotion.py
- documents: review-site-builder/references/site-contract.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 复盘生成, needs-review
- maintainerNotes: needs-review

