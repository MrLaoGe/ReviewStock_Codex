# 小蟹决策 Agent Notes

开始复盘、选股、网站、图片或版本化任务前，优先读取：

- `README.md`
- `workspace/WORKSPACE.md`
- `.codex/skill/current/<relevant-skill>/SKILL.md`

正式系统边界：

- Skill 能力只从 `.codex/skill/current/` 读取，并随主仓库统一维护。
- 老版本 Skill 归档已清理，不参与正式运行。
- 使用 `config/token.json`，不输出真实 token；仓库根目录不得保留 token 副本。
- 不兼容旧根层目录和旧快捷入口。
