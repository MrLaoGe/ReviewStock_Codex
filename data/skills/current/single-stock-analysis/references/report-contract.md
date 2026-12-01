# 固定 HTML 报告契约（Legacy）

> 本文件保留给旧 JSON 的兼容渲染。正式 V2 报告章节、字段和图表以 `SKILL.md`、`analysis-v2-contract.md` 和 `render_stock_analysis.py` 为准。

## 文件

使用 `scripts/render_stock_analysis.py --input <json> --output <html>`。输出必须是单文件 UTF-8 HTML，CSS 内嵌，不依赖 CDN，适合本地直接打开和长期归档。推荐路径：`data/workspace/outputs/stock_analysis/YYYY-MM-DD_<ts_code>.html`。

## 固定章节顺序

1. 报告头：标的、代码、报告时间、数据状态、研究周期、结论标签。
2. 一页结论：当前判断、核心证据、主要风险、下一步观察。
3. 市场环境与行业角色。
4. 公司业务与事件催化。
5. 财务质量与估值。
6. 技术结构与量价指标。
7. 支撑/压力与模型验证。
8. 情景推演：强势、基准、弱势。
9. 持有者/非持有者动作。
10. 数据缺口、风险清单与来源。
11. 免责声明。

## 输入最小结构

```json
{
  "instrument": {"ts_code": "000852.SZ", "name": "石化机械", "exchange": "SZSE"},
  "meta": {"as_of": "2026-09-09", "data_status": "正式收盘", "sources": []},
  "conclusion": {"label": "中短线观察", "summary": "", "evidence": [], "risks": [], "next_watch": []},
  "market": {}, "business": {}, "financial": {}, "valuation": {},
  "technical": {}, "levels": {}, "model": {}, "scenarios": [], "holder_action": [],
  "non_holder_action": [], "data_gaps": [], "sources": []
}
```

列表字段允许为空；渲染器会显示“数据不足”，不会静默删除章节。

## 状态枚举

- `正式收盘`：交易日收盘后，日线和可用财务数据已冻结。
- `盘中估算`：仅用于短线观察，不能把未收盘值当成正式结论。
- `待核实`：只有 B/C 级来源或公告尚未确认。
- `数据不足`：关键行情、财务或行业数据缺失，报告必须保留缺口。
