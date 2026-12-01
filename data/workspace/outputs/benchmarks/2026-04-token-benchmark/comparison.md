# Skill优化版 vs Codex老版本 Token/速度测试

生成时间：2026-05-28T19:05:59.823429+08:00

说明：这里的 token 为上下文与输出文本的近似估算，不是 OpenAI API 返回的精确计费 token；API token 消耗用真实请求次数表示，未输出任何真实密钥。

| 指标 | Skill优化版 | Codex老版本 |
| --- | ---: | ---: |
| 测试日期 | 2026-04-21 | 2026-04-20 |
| 耗时 | 1.279s | 1.065s |
| 上下文字符 | 13714 | 74273 |
| 估算上下文token | 9143 | 49516 |
| 输出字符 | 3041 | 3004 |
| 估算输出token | 2028 | 2003 |
| 估算总token | 11171 | 51519 |
| API请求数 | 14 | 14 |
| 成功请求 | 13 | 13 |
| 失败请求 | 0 | 0 |
| 指数完整度 | 3 | 3 |
| 股票完整度 | 6 | 6 |

## 初步结论

- Skill优化版预计少加载上下文约 40373 token。
- Skill优化版预计总 token 差异约 40348 token。
- 运行速度差异：Skill 相对 Codex 慢 0.214s。
- 两组日期不同，行情强弱不能直接比较；本测试主要比较流程消耗和产物完整度。
- Skill版更适合做决策模型抽取；旧Codex版上下文更全，但会携带大量非本次任务必需规则。

## 产物

- Skill每日复盘：`outputs\benchmarks\2026-04-token-benchmark\skill_optimized_2026_04_21\2026-04-21_daily_review.md`
- Skill个股分析：`outputs\benchmarks\2026-04-token-benchmark\skill_optimized_2026_04_21\2026-04-21_zhongchao_analysis.md`
- Skill日内决策图：`outputs\benchmarks\2026-04-token-benchmark\skill_optimized_2026_04_21\2026-04-21_zhongchao_intraday.svg`
- Skill机器人选股：`outputs\benchmarks\2026-04-token-benchmark\skill_optimized_2026_04_21\2026-04-21_robot_selection.md`
- Codex每日复盘：`outputs\benchmarks\2026-04-token-benchmark\codex_legacy_2026_04_20\2026-04-20_daily_review.md`
- Codex个股分析：`outputs\benchmarks\2026-04-token-benchmark\codex_legacy_2026_04_20\2026-04-20_zhongchao_analysis.md`
- Codex日内决策图：`outputs\benchmarks\2026-04-token-benchmark\codex_legacy_2026_04_20\2026-04-20_zhongchao_intraday.svg`
- Codex机器人选股：`outputs\benchmarks\2026-04-token-benchmark\codex_legacy_2026_04_20\2026-04-20_robot_selection.md`
