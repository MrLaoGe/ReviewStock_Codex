---
name: joinquant-strategy-export
description: 将 Codex/小蟹 A 股交易模型，特别是尾盘隔夜超短模型和条件候选输出，转换为 JoinQuant 可运行的 Python 策略；用于移植逻辑、编写回测/模拟代码、映射 initialize/run_daily/order API，或解释 JoinQuant API 约束。
---

# JoinQuant 策略移植

## 中文功能摘要

- 把小蟹模型信号和规则转换为 JoinQuant 可运行策略，说明 API 映射、限制和回测/模拟边界。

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

- 小蟹模型输出、尾盘候选文件、市场评分 JSON、转换规格和 JoinQuant API 参考。

## 输出

- JoinQuant Python 策略、信号规格、转换说明和风险/限制备注。

## 脚本

- `scripts/generate_joinquant_strategy.py`

## 参考资料

- `references/codex-to-joinquant.md`
- `references/joinquant-api-summary.md`

## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于把小蟹策略移植到 JoinQuant 回测或模拟环境；不承诺收益，不调用本地知兔 token。

## 资产治理字段

- id: joinquant-strategy-export
- name: joinquant-strategy-export
- title: JoinQuant 策略移植
- summary: 把小蟹模型信号和规则转换为 JoinQuant 可运行策略，说明 API 映射、限制和回测/模拟边界。
- purpose: 将 Codex/小蟹 A 股交易模型，特别是尾盘隔夜超短模型和条件候选输出，转换为 JoinQuant 可运行的 Python 策略；用于移植逻辑、编写回测/模拟代码、映射 initialize/run_daily/order API，或解释 JoinQuant API 约束。
- category: 策略移植
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: joinquant-strategy-export/scripts/generate_joinquant_strategy.py
- documents: joinquant-strategy-export/references/codex-to-joinquant.md; joinquant-strategy-export/references/joinquant-api-summary.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 策略移植, needs-review
- maintainerNotes: needs-review

