---
name: repository-git-workflow
description: 用于 ReviewStock 的 Git 推送、分支合并、发布准备、主仓提交（包括 .codex/skill/current），以及任何需要在保留密钥、缓存、运行输出和历史归档边界下推送 Git 的任务。
---

# ReviewStock Git 工作流

## 中文功能摘要

- 规范 ReviewStock 主仓 Git 提交和推送，保护 token、缓存、运行产物、历史归档和嵌套仓库。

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

- git status、待提交变更、版本号、更新说明、安全忽略规则和 git-contract。

## 输出

- 安全暂存、提交、推送结果、提交信息和被忽略敏感路径说明。

## 脚本

- 无固定脚本；按参考资料和用户任务执行。

## 参考资料

- `references/git-contract.md`

## 依赖

- 见上方 `## 脚本`、`## 参考资料` 与 skill-asset-registry 生成的资产治理字段。

## 适用场景

- 适用于版本提交、推送、发布准备和合并前检查；不提交 token、缓存、运行时输出或无关临时文件。

## 资产治理字段

- id: repository-git-workflow
- name: repository-git-workflow
- title: ReviewStock Git 工作流
- summary: 规范 ReviewStock 主仓 Git 提交和推送，保护 token、缓存、运行产物、历史归档和嵌套仓库。
- purpose: 用于 ReviewStock 的 Git 推送、分支合并、发布准备、主仓提交（包括 .codex/skill/current），以及任何需要在保留密钥、缓存、运行输出和历史归档边界下推送 Git 的任务。
- category: 部署与工作流
- inputs: 见 `## 输入`
- outputs: 见 `## 输出`
- dependencies: 见 `## 依赖`
- scripts: none
- documents: repository-git-workflow/references/git-contract.md
- usageScenarios: 见 `## 适用场景`
- status: active
- tags: 部署与工作流, needs-review
- maintainerNotes: needs-review

