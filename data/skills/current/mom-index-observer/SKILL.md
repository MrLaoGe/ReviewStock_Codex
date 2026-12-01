---
name: mom-index-observer
description: 维护小蟹宝妈指数的东方财富题材采集、规则与LLM分析、指标快照、周榜、数据质量和运行任务。用于配置题材、排查来源、升级方法版本或执行回滚。
---

# 宝妈指数观察器

## 中文功能摘要

维护宝妈指数的东方财富题材搜索、成员更新、帖子评论采集、LLM 分析、快照、周榜、来源健康状态和自动恢复探针任务。

## 输入

- `apps/backend/xiaoxie3/mom_index/*`
- `data/skills/current/mom-index-observer/references/*`
- `data/skills/current/mom-index-observer/scripts/run_mom_index.py`
- `data/skills/current/_shared/references/task_manifest.json`

## 输出

- `data/runtime/mom_index/mom_index.duckdb`
- `apps/backend/xiaoxie3/mom_index` 的运行结果与快照
- `apps/backend/tests/test_mom_index.py`

## 依赖

- 东方财富股吧公开接口
- `apps/backend/xiaoxie3/data_sources`
- `apps/backend/xiaoxie3/task_center.py`
- `apps/backend/xiaoxie3/scheduler.py`

## 适用场景

- 配置和维护观察题材
- 排查来源失败、验证页和数据留存
- 核查夜间静默窗口、自动恢复探针和来源健康字段
- 升级方法版本或执行回滚
- 手动或定时运行成员、采集、LLM、周榜和清理任务

## 工作边界

1. 只运行 `apps/backend/xiaoxie3/mom_index` 正式模块。
2. 正式模块只启用东方财富股吧，不导入 `.github/mom-index` 的代理、指纹伪装、反检测绕过或模拟回退。
3. 不把宝妈指数输出接入仓位、风险指数、AR/BR 或交易评分。
4. 不允许模拟数据进入正式快照；正式实体必须标记 `source_state=production`。
5. 东方财富验证页出现即停止该来源，保留最后有效数据，只通过低频轻量列表探针尝试自动恢复。

## 标准流程

1. 阅读 [方法口径](references/methodology.md) 确认当前方法版本。
2. 阅读 [数据契约](references/data-contract.md) 检查来源、留存和隐私边界。
3. 使用 `scripts/run_mom_index.py` 执行成员、采集、LLM、周榜或清理任务。
4. 根据 [运维手册](references/operations.md) 检查失败来源、队列覆盖率和回滚条件。

## 任务入口

```powershell
python data/skills/current/mom-index-observer/scripts/run_mom_index.py membership
python data/skills/current/mom-index-observer/scripts/run_mom_index.py collect
python data/skills/current/mom-index-observer/scripts/run_mom_index.py llm
python data/skills/current/mom-index-observer/scripts/run_mom_index.py weekly
python data/skills/current/mom-index-observer/scripts/run_mom_index.py cleanup
```

## 资产治理字段

- id: mom-index-observer
- name: mom-index-observer
- title: 宝妈指数观察器
- summary: 维护宝妈指数的东方财富题材搜索、成员更新、帖子评论采集、LLM 分析、快照、周榜、来源健康状态和自动恢复探针任务。
- purpose: 维护小蟹宝妈指数的东方财富题材采集、规则与LLM分析、指标快照、周榜、数据质量和运行任务。用于配置题材、排查来源、升级方法版本或执行回滚。
- category: registry
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: mom-index-observer/scripts/run_mom_index.py
- documents: mom-index-observer/references/data-contract.md; mom-index-observer/references/methodology.md; mom-index-observer/references/operations.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: registry, needs-review
- maintainerNotes: needs-review

