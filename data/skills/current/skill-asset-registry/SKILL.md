---
name: skill-asset-registry
description: 用于小蟹 Skill 资产治理、注册表维护、依赖审计、模板规范化、重复引用检查、孤儿 Skill 分类、脚本/文档索引和 Skill 蓝图结构管理。
---

# Skill 总管

## 中文功能摘要

统一登记小蟹 3.0 所有 Skill、脚本、文档、依赖、复用关系和治理异常，是维护 Skill 体系前必须先读取的总管入口。

## 输入

- `data/skills/current/*/SKILL.md`
- `data/skills/current/*/scripts/`
- `data/skills/current/*/references/`
- `data/skills/current/_shared/references/task_manifest.json`
- 3.0 蓝图扫描结果和依赖校验结果。

## 输出

- `references/skill-asset-registry.json`
- `references/skill-asset-registry.md`
- `references/scripts-index.md`
- `references/docs-index.md`
- `references/asset-audit-report.md`

## 依赖

- `_shared/scripts/govern_skill_assets.py`
- `_shared/references/task_manifest.json`
- `backend/xiaoxie3/skill_graph.py`

## 适用场景

- 新增、修改、合并或废弃 Skill 前，先读取总管 Skill。
- 排查重复引用、孤儿 Skill、缺少模板字段、无效路径和断链。
- 维护脚本、文档、共享资产和蓝图展示结构。
- 为 3.0 Skill 蓝图提供总管入口和资产分组信息。

## 资产治理字段

- id: skill-asset-registry
- name: skill-asset-registry
- title: Skill 总管
- summary: 统一维护 Skill 资产、脚本、文档、依赖、共享和异常关系。
- purpose: 让 AI 和开发者先从一个入口理解 Skill 体系。
- category: registry
- status: active
- tags: skill-governance, registry, blueprint, dependency-audit
- maintainerNotes: 所有不确定项必须标记 needs-review，不允许直接删除原资产。

## 使用规则

1. 不直接删除 Skill、脚本、文档。
2. 不随意改路径；确需迁移时必须记录 oldPath、newPath、reason、affectedSkills。
3. 正常共享资产登记为 shared，不作为错误处理。
4. 孤儿 Skill 先分类为 standalone、utility、deprecated-candidate、merge-candidate 或 needs-review。
5. 缺少字段可以先补“待确认”“未知”“需复核”，不能编造确定结论。
6. 重跑治理脚本后必须执行 3.0 verify 和 3.0 Skill 图谱校验。
