---
name: deployment-recovery
description: 用于在新机器或仓库克隆上部署、迁移、恢复、审计或重装小蟹决策，覆盖路径布局、受 Git 跟踪的 .codex/skill/current 恢复、token 放置、workspace 接线和 ReviewStock 思考模式验证。
---

# 小蟹部署恢复

## 中文功能摘要

- 指导小蟹在新机器或新克隆中的部署恢复，确保 skill、workspace、token、本地配置和验证链路正确。

## 工作流

- 按任务读取最小必要参考资料。
- 恢复或迁移时必须检查 `data/workspace/docs/plan_backups/` 是否存在，用于找回阶段计划、升级计划、审计计划和参考进度。
- 保持用户可见输出为中文。
- 只在当前 3.0 边界内读写正式资源。
- 保留专有名词、脚本名、字段名、API 名和指标缩写。

## 规则

- 不输出无条件买卖命令。
- 不暴露 token 或本地密钥。
- 不把外部项目或历史版本直接变成正式运行依赖。
- 数据缺失时明确说明缺口口径和置信度。


## 输入

- 仓库根目录、部署路径、Git 跟踪文件、本地 token/config、workspace 和恢复清单。

## 输出

- 恢复步骤、路径校验、计划书备份状态、缺失项清单、验证命令和部署风险提示。

## 脚本

- `ops/scripts/check-encoding.ps1`：部署、迁移、恢复、中文文案修改或编码问题排查后运行。
- `ops/scripts/localize_skill_entries.py`：仅在恢复或重建 3.0 Skill 入口中文说明时运行；普通部署不需要运行。
- `ops/scripts/localize_skill_references.py`：仅在恢复或重建 3.0 Skill 参考文档、任务清单和注册表索引时运行；普通部署不需要运行。

## 参考资料

- `references/deployment-paths.md`
- `references/recovery-checklist.md`

## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于迁移电脑、重装环境、恢复仓库、审计路径和发布前部署检查；恢复后若发现中文乱码、问号替代、Skill 说明变回英文模板或注册表索引陈旧，先运行对应运维脚本，再执行健康检查。

## 资产治理字段

- id: deployment-recovery
- name: deployment-recovery
- title: 小蟹部署恢复
- summary: 指导小蟹在新机器或新克隆中的部署恢复，确保 skill、workspace、token、本地配置和验证链路正确。
- purpose: 用于在新机器或仓库克隆上部署、迁移、恢复、审计或重装小蟹决策，覆盖路径布局、受 Git 跟踪的 .codex/skill/current 恢复、token 放置、workspace 接线和 ReviewStock 思考模式验证。
- category: 部署与工作流
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: none
- documents: deployment-recovery/references/deployment-paths.md; deployment-recovery/references/recovery-checklist.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 部署与工作流, needs-review
- maintainerNotes: needs-review

