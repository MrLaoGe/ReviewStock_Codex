# Skill 优化手册

## 目标

创建或重构 ReviewStock Skill 时，以减少上下文消耗、缩短决策时间、提高复用性为目标。

## 标准结构

```text
skill-name/
  SKILL.md
  agents/openai.yaml
  scripts/
  references/
  assets/
```

只保留真正有用的目录；不要为 Skill 增加 README、安装指南、更新日志或速查表。

## SKILL.md 规则

- frontmatter 只包含 `name` 和 `description`。
- `name` 必须保持小写英文、数字和连字符，供 Codex 识别。
- `description` 说明 Skill 做什么、何时使用；后续小蟹 3.0 Skill 的说明默认中文。
- 正文保持短、程序化、可执行。
- 详细规则、例子、契约和策略逻辑放入 `references/`。
- 可重复或易错操作放入 `scripts/`。
- 模板、图片、字体或输出材料放入 `assets/`。

## 决策链

稳定工作流优先走：

```text
用户意图 -> skill 触发 -> task_manifest 任务 -> 确定性脚本 -> 标准校验 -> 输出产物
```

重复超过两次的任务应进入 `_shared/references/task_manifest.json`。

## Manifest 规则

标准任务应定义 `skill`、`script`、`outputs`、`description`。
标准校验应定义 `files_exist`、`contains`、`not_contains`、`not_exists`。

## 校验规则

- 优先使用 `verify.py` 的 PASS/FAIL 结果。
- 新增标准产物时同步补校验。
- 校验结构、必要章节、版本隔离和任务分离，不对普通文风过度校验。

## 新 Skill 清单

1. 定义 3-5 个触发例子。
2. 写精简 `SKILL.md`。
3. 详细规则拆到一层 `references/`。
4. 重复操作写入 `scripts/`。
5. 可重复任务写入 `task_manifest.json`。
6. 标准产物加入校验。
7. 跑任务或脚本。
8. 跑对应 `verify.py` 校验。
9. 需要性能对比时，把结果写入 `workspace/outputs/benchmarks/`。
10. 根据真实使用继续收敛，删除重复规则。
