【爱小蟹：changelog】
版本：0.0.5

更新内容：
1. 新增统一 API token 池工具，支持从根目录 `token.json` 读取 zhituapi / mairuiapi 多 token 数组。
2. token 池读取兼容旧格式 `KEY=value`，请求失败遇到额度、频控或权限类错误时按 token 序号轮换，不输出真实 token。
3. 复盘生成脚本接入统一 token 池工具，减少临时脚本只读取第一个 token 的风险。
4. README 更新 token 池配置、轮换和安全说明，强调真实 token 只保存在本地忽略文件。
5. 个股分析模型新增“业务与项目”“合同与订单”两项基本面检查，区分现实业务、项目预期和公告确认订单。
6. 个股历史风险检查升级，覆盖 ST/退市风险、立案调查、监管处罚、诉讼仲裁、财务造假、债务和高比例质押等。
7. 支撑位判断规则升级，默认回看更长历史区间，用近期低点、前期平台、均线或前高回踩共同验证支撑有效性。
8. 动作建议升级为“已持有建议”和“未持有建议”双口径，并加入整体市场判断、买入倾向系数和重仓倾向系数。

本次生成或更新文件：
- `tools/api_client.py`
- `tools/generate_2026_05_18_review.py`
- `README.md`
- `changelog/2026-05-20_aixiaoxie_changelog_v0.0.5.md`
- `.codex/memory/fast_review_playbook.md`
- `.codex/memory/holding_stock_review_rules.md`
- `.codex/memory/individual_stock_strategy.md`
- `.codex/memory/report_template.md`
- `.codex/memory/stock_review_profile.md`
- `.codex/memory/technical_indicators.md`

安全说明：
- 本次更新不提交 `token.json`。
- 更新日志与 README 只记录 token 池使用规则，不记录任何真实 token、请求头或敏感参数。
