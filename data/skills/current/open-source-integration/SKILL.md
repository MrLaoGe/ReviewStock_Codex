---
name: open-source-integration
description: 用于评估、比较、吸收或接入 `.github/` 下的 A 股、量化、实时行情、资金流、策略回测、交易框架、市场云图、AI 投研工作台开源项目到小蟹 3.0，覆盖 AKShare、AData、easyquotation、Ashare、hikyuu、RQAlpha、Qlib、vn.py、Qbot、QUANTAXIS、zvt、mootdx、pytdx、a-share-heatmap 和 daily_stock_analysis。
---

# 小蟹开源项目吸收

## 中文功能摘要

- 评估并吸收外部 A 股量化开源项目的可用能力，明确优先级、接入边界和禁止照搬内容。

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

- .github 下开源项目、项目清单、需求类型、3.0 架构目标和安全边界。

## 输出

- 项目比较、吸收建议、适配边界、禁止项和对应小蟹模块。

## 脚本

- 无固定脚本；按参考资料和用户任务执行。

## 参考资料

- `references/project-inventory.md`
- `references/data-source-index.md`

## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于研究开源行情、回测、云图、交易框架或 AI 投研工作台；不直接整包替代小蟹正式依赖。

## 资产治理字段

- id: open-source-integration
- name: open-source-integration
- title: 小蟹开源项目吸收
- summary: 评估并吸收外部 A 股量化开源项目的可用能力，明确优先级、接入边界和禁止照搬内容。
- purpose: 用于评估、比较、吸收或接入 `.github/` 下的 A 股、量化、实时行情、资金流、策略回测、交易框架、市场云图、AI 投研工作台开源项目到小蟹 3.0，覆盖 AKShare、AData、easyquotation、Ashare、hikyuu、RQAlpha、Qlib、vn.py、Qbot、QUANTAXIS、zvt、mootdx、pytdx、a-share-heatmap 和 daily_stock_analysis。
- category: 部署与工作流
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: none
- documents: open-source-integration/references/data-source-index.md; open-source-integration/references/project-inventory.md; open-source-integration/references/projects/a-share-heatmap.md; open-source-integration/references/projects/adata.md; open-source-integration/references/projects/akshare.md; open-source-integration/references/projects/Ashare.md; open-source-integration/references/projects/daily_stock_analysis.md; open-source-integration/references/projects/easyquotation.md; open-source-integration/references/projects/hikyuu.md; open-source-integration/references/projects/mootdx.md; open-source-integration/references/projects/pytdx.md; open-source-integration/references/projects/Qbot.md; open-source-integration/references/projects/qlib.md; open-source-integration/references/projects/QUANTAXIS.md; open-source-integration/references/projects/rqalpha.md; open-source-integration/references/projects/vnpy.md; open-source-integration/references/projects/zvt.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 部署与工作流, needs-review
- maintainerNotes: needs-review

