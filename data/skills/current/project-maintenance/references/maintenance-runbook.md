# 项目维护运行手册

## 什么时候用

- 用户说前端打不开、后端打不开、页面拒绝连接、端口异常。
- 用户说中文乱码、问号替代、编码混乱、文档显示异常。
- 用户要求同步 Skill、中文化 Skill、重建注册表、检查 Skill 资产。
- 用户要求部署、迁移、恢复、新机器启动或依赖修复。
- 用户要求“统一巡检”“一键检查”“维护项目”“检查项目是否健康”。

## 优先命令

### 编码巡检

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\check-encoding.ps1
```

用于检查活动 3.0 文本是否严格 UTF-8，是否含常见乱码标记。中文文案或 Skill 文件修改后必须运行。

### 后端健康检查

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\healthcheck.ps1
```

用于确认后端可启动、数据库路径、股票池、token 状态、Skill 数量和任务数量。

### 环境初始化

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\bootstrap.ps1
```

用于新机器、依赖缺失、前端依赖异常或后端依赖异常。

### 启动工作台

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\start-xiaoxie.ps1
```

用于启动或重启 3.0 前端和后端。

### Skill 入口中文化

```powershell
python -X utf8 ops\scripts\localize_skill_entries.py
```

只在维护 `SKILL.md` 和 `agents/openai.yaml` 的中文入口说明时运行。

### Skill 参考文档和索引中文化

```powershell
python -X utf8 ops\scripts\localize_skill_references.py
```

只在维护 references、task_manifest 和注册表索引时运行。

### Skill 资产治理

```powershell
python -X utf8 data\skills\current\_shared\scripts\govern_skill_assets.py
```

新增、合并、拆分或审计 Skill 后运行。运行后再执行本手册的编码巡检。

### 计划书本地备份

```powershell
python -X utf8 ops\scripts\backup_plan_docs.py
```

修改或收口 `docs/`、`data/workspace/docs/` 中的升级计划、审计计划、子计划、开发流、路线图或交接说明后必须运行。备份写入 `data/workspace/docs/plan_backups/`，用于保留当前计划进度和参考材料。

## 收尾验证

维护完成后至少执行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\check-encoding.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\ops\scripts\healthcheck.ps1
```

涉及 Python 脚本时执行：

```powershell
python -m compileall apps\backend\xiaoxie3 data\skills\current\_shared\scripts ops\scripts
```

涉及前端依赖或界面时，按当前 Node/Pnpm 环境运行前端 build 或启动验证。

## 边界

- 不把项目维护脚本用于业务结论。
- 不提交 token、node_modules、dist 或本地依赖目录；当前私人项目默认提交 3.0 运行数据、数据库、日志、调试缓存和计划书备份，方便多机器恢复进度。
- 不为了修 3.0 去改 1.0/2.0 业务文件。
- 路径、脚本名、API 名、字段名和专有名词保留原样。
