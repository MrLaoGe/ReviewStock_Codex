---
name: intraday-note-archive
description: 用于保存并关联盘前必读、早盘规划、盘中案例教学、心理笔记或个股跟踪笔记。
---

# 盘中笔记沉淀

## 中文功能摘要

- 将用户输入的盘前、盘中、心理、政策或个股案例笔记沉淀为可复盘材料。

## 工作流

- 把输入分类为盘前、盘中案例、心理、政策或混合笔记。
- 保存到 `premarket_plans/` 或 `intraday_notes/`。
- 过滤模板化免责声明。
- 提取股票、标签、决策词、关联关系和验证点。
- 未知股票默认连到持续关注，除非文本中有明确相反决策。

## 规则

- 遵守 `../_shared/references/base-tags.md`。
- 保留用户核心判断，不把笔记改写成投资建议。
- 不要把已经在高优先级池中的股票重复放入低优先级列。
- 政策或心理笔记应沉淀为市场框架观察。
- 每条个股案例都应包含晚间验证点。


## 输入

- 用户文本、目标日期、股票池状态和笔记目录。

## 输出

- 结构化笔记、股票关联、标签、验证点和复盘可读取的案例材料。
- 盘中笔记作为 `strategy-report-workflow` 的补充证据，不独立改写盘前命题；正式盘中报告只更新命题状态和证据。

## 脚本

- 无固定脚本；按参考资料和用户任务执行。

## 参考资料

- `../_shared/references/base-tags.md`
- `references/input-contract.md`
- `references/case-schema.md`

## 依赖

- `../strategy-report-workflow/SKILL.md`
- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于记录盘前必读、早盘规划、盘中教学案例、心理框架和个股观察。

## 资产治理字段

- id: intraday-note-archive
- name: intraday-note-archive
- title: 盘中笔记沉淀
- summary: 将用户输入的盘前、盘中、心理、政策或个股案例笔记沉淀为可复盘材料。
- purpose: 用于保存并关联盘前必读、早盘规划、盘中案例教学、心理笔记或个股跟踪笔记。
- category: 盘中监控
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: none
- documents: intraday-note-archive/references/case-schema.md; intraday-note-archive/references/input-contract.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 盘中监控, needs-review
- maintainerNotes: needs-review

