---
name: project-maintenance
description: 当 skill-asset-registry 将任务路由为项目维护类时使用：处理小蟹 3.0 统一巡检、编码检查、前后端启动/健康检查、依赖恢复、运行环境诊断和维护脚本调用；不作为任务总入口。
---

# 小蟹项目维护

## 中文功能摘要

- 承接由 skill-asset-registry 路由过来的项目维护任务，集中管理编码巡检、健康检查、启动修复和依赖恢复。

## 工作流

- 确认本任务是由 `skill-asset-registry` 路由到项目维护类；如果尚未经过 `skill-asset-registry`，先回到 `skill-asset-registry` 做任务分类。
- 读取本 Skill，再按需要读取 `references/maintenance-runbook.md`。
- 优先运行只读或低风险巡检命令；确认问题后再修改脚本、配置或 Skill 文案。
- 涉及 Skill 文案、参考文档或注册表时，确认主任务是否应回到 `skill-asset-registry` 的资产治理流程；本 Skill 只负责维护巡检和项目级脚本调用。
- 修改、补充或阶段性收口任何计划书、升级计划、审计计划、子计划、开发流或阶段交接文档后，必须运行计划书备份脚本。
- 维护完成后至少运行编码巡检和后端健康检查；涉及前端时再运行前端构建或启动验证。

## 规则

- 不输出无条件买卖命令。
- 不暴露 token 或本地密钥。
- 3.0 用户长期配置统一写入 `config/config.local.json`；不要把用户配置写死进后端代码、前端代码、Skill 文档、任务脚本或 `config.example.json`。
- 环境变量只用于临时测试、CI 或排障覆盖；用户要求“改配置”时，默认改 `config.local.json` 并避免输出真实密钥。
- 不把外部项目或历史版本直接变成正式运行依赖。
- 数据缺失时明确说明缺口口径和置信度。
- 本 Skill 不取代 `skill-asset-registry` 的总入口职责；所有任务仍先由 `skill-asset-registry` 路由。
- 项目维护和业务分析分开；本 Skill 不生成复盘、选股、盘前策略或交易建议。
- 计划书备份目录为 `data/workspace/docs/plan_backups/`，默认随当前私人项目 Git 同步；备份只排除 token 和本地依赖目录，不排除运行进度资料。


## 输入

- 3.0 项目目录、ops/scripts 运维脚本、前后端代码、Skill 目录、任务清单、健康检查结果、编码巡检结果、用户截图或报错。

## 输出

- 维护诊断结论、修复后的脚本/配置/Skill 文档、计划书备份快照、巡检结果、健康检查结果、必要的后续验证命令。

## 脚本

- `ops/scripts/check-encoding.ps1`：编码巡检。修改中文文案、Skill、参考文档、启动脚本或发现乱码/问号替代后运行。
- `ops/scripts/healthcheck.ps1`：后端健康检查。后端打不开、接口异常、部署恢复或维护收尾时运行。
- `ops/scripts/bootstrap.ps1`：环境初始化和依赖恢复。新机器、依赖缺失或启动链路异常时运行。
- `ops/scripts/start-xiaoxie.ps1`：启动 3.0 后端和前端。用户打不开前端/后端时用于重启验证。
- `ops/scripts/install-task-scheduler.ps1`：安装或更新 Windows 自动任务，支持 `-IntervalMinutes` 和 `-WhatIf`。
- `ops/scripts/start-task-scheduler.ps1`、`stop-task-scheduler.ps1`：手动启动或关闭自动任务中心。
- `ops/scripts/get-task-scheduler-status.ps1`：读取调度器、Windows 任务和当日任务状态。
- `ops/scripts/localize_skill_entries.py`：Skill 入口中文化治理。仅在维护 `SKILL.md` 和 `agents/openai.yaml` 时运行。
- `ops/scripts/localize_skill_references.py`：Skill 参考文档、任务清单和注册表索引中文化治理。仅在维护 references、task_manifest 和 registry 索引时运行。
- `data/skills/current/_shared/scripts/govern_skill_assets.py`：Skill 资产治理和注册表生成。新增、合并、拆分或审计 Skill 后运行。
- `ops/scripts/backup_plan_docs.py`：计划书本地备份。修改计划书、升级计划、审计计划、子计划、开发流或阶段交接文档后运行。

## 参考资料

- `references/maintenance-runbook.md`
- `../vocechat-bot-maintenance/references/vocechat-bot-maintenance.md`
- `../skill-asset-registry/SKILL.md`
- `../deployment-recovery/SKILL.md`
- `../../../../README.md`
- `../../../workspace/WORKSPACE.md`

## 子分支

- VoceChat bot 相关接入、开发、排障和回滚，交给 `vocechat-bot-maintenance`。

## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于由 skill-asset-registry 路由过来的前端/后端打不开、端口拒绝连接、健康检查异常、依赖缺失、编码乱码、中文显示异常、启动脚本失效、计划书备份和部署迁移后验证。

## 资产治理字段

- id: project-maintenance
- name: project-maintenance
- title: 小蟹项目维护
- summary: 承接由 skill-asset-registry 路由过来的项目维护任务，集中管理编码巡检、健康检查、启动修复和依赖恢复。
- purpose: 当 skill-asset-registry 将任务路由为项目维护类时使用：处理小蟹 3.0 统一巡检、编码检查、前后端启动/健康检查、依赖恢复、运行环境诊断和维护脚本调用；不作为任务总入口。
- category: 项目维护
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: none
- documents: project-maintenance/references/maintenance-runbook.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 项目维护, needs-review
- maintainerNotes: needs-review

