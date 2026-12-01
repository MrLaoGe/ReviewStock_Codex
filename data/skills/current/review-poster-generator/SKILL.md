---
name: review-poster-generator
description: 用于把正式复盘生成可读的长图或海报，并复用小蟹既有品牌角色和版式契约。
---

# 复盘海报生成

## 工作流

1. 确认目标复盘 Markdown 已存在。
2. 只提取适合海报展示的结论、主线、持仓动作和风险。
3. 应用固定版式与品牌角色规则。
4. 输出到 `data/workspace/outputs/review_posters/`。
5. 检查桌面和移动端阅读效果，不允许文字溢出或遮挡。

## 规则

- 遵循 `../_shared/references/base-tags.md`。
- 使用既有的小蟹金融品牌角色设定，不临时更换视觉身份。
- 数据可读性优先于装饰。
- 不补造行情、评分、收益或仓位数据。
- 不存在正式复盘时，先生成或明确补齐复盘，不从零编造海报正文。

## 参考资料

- `../_shared/references/base-tags.md`
- `references/poster-contract.md`
- `references/mascot-contract.md`

## 中文功能摘要

TODO: 根据现有 Skill 内容补充一句中文功能摘要。当前描述参考：用于把正式复盘生成可读的长图或海报，并复用小蟹既有品牌角色和版式契约。


## 输入

- TODO: 补充该 Skill 需要读取的数据、文件、用户输入或前置任务。


## 输出

- TODO: 补充该 Skill 会生成的结论、文件、页面、数据或动作建议。


## 依赖

- needs-review: 由 skill-asset-registry 统一登记脚本、文档和上游 Skill 关系。


## 适用场景

- TODO: 补充何时应该调用该 Skill，以及不应该调用的边界。

## 资产治理字段

- id: review-poster-generator
- name: review-poster-generator
- title: 复盘海报生成
- summary: TODO: 根据现有 Skill 内容补充一句中文功能摘要。当前描述参考：用于把正式复盘生成可读的长图或海报，并复用小蟹既有品牌角色和版式契约。
- purpose: 用于把正式复盘生成可读的长图或海报，并复用小蟹既有品牌角色和版式契约。
- category: 复盘生成
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: none
- documents: review-poster-generator/references/mascot-contract.md; review-poster-generator/references/poster-contract.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 复盘生成, needs-review
- maintainerNotes: needs-review

