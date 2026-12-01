from __future__ import annotations

import argparse
import html
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any


LABELS = {
    "ts_code": "证券代码", "name": "名称", "exchange": "交易所", "industry": "行业", "status": "交易状态",
    "latest_close": "最新收盘价", "latest_change_pct": "当日涨跌幅", "latest_amount": "成交额", "latest_turnover_rate": "换手率",
    "return_pct": "区间收益", "returns": "区间收益", "drawdowns": "区间最大回撤", "price_position": "价格位置",
    "gross_margin": "供应商毛利率", "net_margin": "供应商净利率", "roe": "供应商ROE", "gross_margin_calculated": "重算毛利率",
    "net_margin_calculated": "重算净利率", "roe_calculated": "重算ROE", "revenue_growth": "营收增速", "ocf_to_revenue_calculated": "经营现金流/营收",
    "operating_cash_flow": "经营现金流", "net_profit": "归母净利润", "revenue": "营业收入", "operating_cost": "营业成本",
    "equity_at_period_end": "期末归母权益", "debt_to_assets": "资产负债率", "accounts_receivable": "应收账款", "inventory": "存货", "current_liabilities": "流动负债", "ocf_to_profit": "经营现金流/净利润（供应商）", "goodwill": "商誉",
    "contract_liabilities": "合同负债", "rd_expense": "研发投入", "market_excess": "相对大盘超额收益", "industry_excess": "相对行业超额收益", "industry_proxy_excess": "相对行业代理超额收益", "revenue_share": "收入占比", "yoy": "收入同比", "return_pct": "区间收益", "slope_per_day": "对数趋势斜率/日", "residual_volatility": "趋势残差波动", "volume_ratio_5_to_20": "近5日/20日成交量",
    "as_of": "数据时点", "indices": "主要指数", "breadth": "全A宽度", "risk_index": "风险指数", "opportunity_index": "机遇指数", "market_stage": "市场阶段", "profit_index": "赚钱指数", "loss_index": "亏钱指数", "influence_on_stock": "对个股影响", "evidence_layer": "证据层", "source_note": "来源说明", "industry_name": "行业名称", "role": "行业角色", "relative_strength": "相对强弱", "diffusion": "行业扩散", "capital_change": "行业资金变化", "sustainability": "持续性", "main_business": "主营业务", "products": "产品拆分", "regions": "地区拆分", "customer_structure": "客户结构", "orders": "订单与履约", "competitive_position": "竞争地位", "calculated": "重算结果", "calculated_display_note": "重算说明", "roe_calculation_method": "ROE计算方法", "latest_period": "最新报告期", "announcement_date": "公告日期", "applicability": "估值适用性", "conclusion": "结论", "trade_date": "交易日期", "pe_ttm": "市盈率TTM", "pb": "市净率", "ps": "市销率", "ev_ebitda": "企业价值倍数", "turnover_rate": "换手率", "float_market_cap": "流通市值", "topic": "主题", "value": "数值/事实", "trend": "阶段趋势", "level": "证据等级", "coverage": "覆盖率", "overall_coverage": "总体覆盖率", "threshold": "数据门槛", "notes": "备注", "industry_bars_available": "行业基准可用", "low": "区间下沿", "high": "区间上沿", "stock_capital_flow": "个股资金流", "industry_capital_flow": "行业资金流", "divergence": "资金背离", "volume_amount": "成交量与成交额", "price_volume_relation": "量价关系", "evidence": "证据", "impact_horizon": "影响周期", "invalidation": "失效条件", "has_conflict": "存在矛盾", "required_fields": "必需字段", "return": "区间收益", "basis": "判断依据", "label": "阶段标签", "financial": "财务计算", "period_stages": "分周期计算", "validation": "校验结果", "status": "状态", "source_rows": "原始来源行", "log_trend_60d": "60日对数趋势", "log_trend_250d": "250日对数趋势", "structure": "价格结构", "high_low_state": "高低点结构", "trend_days": "趋势持续交易日", "interruptions_120d": "120日趋势中断次数", "rising_days_120d": "120日上涨交易日", "close_location": "收盘位置", "advance_count": "上涨家数", "flat_count": "平盘家数", "decline_count": "下跌家数", "limit_up_count": "涨停家数", "limit_down_count": "跌停家数", "strong_pool_count": "强势池家数", "broken_limit_count": "炸板家数", "turnover_amount": "全A成交额", "stock_count": "股票总数", "priced_stock_count": "有价格股票数", "uncovered_stock_count": "未覆盖股票数", "updated_at": "更新时间", "source_updated_at": "源更新时间", "cache_hit": "缓存命中", "is_stale": "是否过期", "pool_status": "市场池状态", "pass_return_pct": "穿越收益", "pass_return_coverage": "穿越收益覆盖率",
    "volume_ratio_5_to_20": "近5日/20日成交量", "source": "来源", "published_date": "发布日期", "data_as_of": "数据时点",
    "date_range": "数据区间", "unit": "单位", "series_mapping": "序列映射", "sample_count": "样本数", "missing_count": "缺失数", "as_of_filter_rule": "截至日过滤规则", "benchmark_scope": "基准范围", "standardization": "标准化方式", "adjustment": "复权方式", "validation_status": "校验状态", "checks": "校验项", "conflicts": "矛盾项", "method": "计算方法", "formula": "计算公式", "unit_note": "单位说明", "industry_proxy": "行业代理", "industry_proxy_note": "行业代理说明", "industry_benchmark_available": "精确行业基准可用", "industry_proxy_available": "行业代理可用", "product_denominator": "产品收入占比分母", "investment_policy": "固定投资规则", "scope": "适用范围", "target_horizon": "目标周期", "frequency": "定投频率", "plan_amount_formula": "计划金额公式", "initial_position": "初始仓位", "execution_window": "执行窗口", "single_contribution_cap": "单次投入上限", "valuation_range": "估值观察带", "add_conditions": "加投条件", "pause_conditions": "暂停加投条件", "pause_action": "暂停动作", "exit_conditions": "退出条件", "exit_action": "退出动作", "holder_branch": "持有者分支", "non_holder_branch": "非持有者分支", "current_status": "当前状态", "max_drawdown_tolerance": "最大回撤容忍度", "source_records": "来源记录", "field": "字段", "industry_history_source": "行业历史来源", "stock_source": "个股资金流来源", "industry_source": "行业资金流来源", "rank": "资金流排名", "code": "代码", "category": "类别", "target": "标的", "latest": "最新价", "change_pct": "涨跌幅", "main_net_inflow": "主力净流入", "main_net_inflow_pct": "主力净流入占比", "super_large_net_inflow": "超大单净流入", "super_large_net_inflow_pct": "超大单净流入占比", "large_net_inflow": "大单净流入", "large_net_inflow_pct": "大单净流入占比", "medium_net_inflow": "中单净流入", "medium_net_inflow_pct": "中单净流入占比", "small_net_inflow": "小单净流入", "small_net_inflow_pct": "小单净流入占比", "leading_stock": "领涨股", "leading_stock_code": "领涨股代码",
}


def label_for(key: Any) -> str:
    text = str(key)
    if text in LABELS:
        return LABELS[text]
    if len(text) > 1 and text.endswith("d") and text[:-1].isdigit():
        return f"{text[:-1]}日"
    return {"short": "短线", "mid": "中线", "long": "长线", "latest": "最新", "period": "报告期", "announcement_date": "公告日期"}.get(text, text)


def format_value(key: Any, value: Any) -> str:
    if value is None or value == "":
        return "数据不足"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float):
        key_text = str(key).lower()
        if any(token in key_text for token in ("pct", "margin", "return", "growth", "roe", "rate", "excess", "position", "drawdown", "slope", "share", "yoy", "coverage", "ocf_to_revenue")) or any(token in str(key) for token in ("毛利率", "净利率", "营收增速", "收入同比", "收入占比", "经营现金流/营收", "覆盖率", "价格位置", "最大回撤", "相对收益", "超额收益")):
            return f"{value * 100:.2f}%"
        return f"{value:,.2f}"
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)

def esc(value: Any) -> str:
    if value is None or value == "":
        return "数据不足"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (dict, list)):
        return html.escape(format_value("记录", value), quote=True)
    return html.escape(str(value), quote=True)


def list_html(values: Any) -> str:
    if not isinstance(values, list) or not values:
        return '<div class="empty">数据不足</div>'
    result = []
    for value in values:
        if isinstance(value, dict):
            label = value.get("结论") or value.get("title") or value.get("type") or "记录"
            detail = "；".join(f"{label_for(k)}：{compact_value(k, v)}" for k, v in value.items() if k not in {"结论", "title", "type"} and v not in (None, "", []))
            result.append(f"<li><strong>{esc(label)}</strong>{(' · ' + esc(detail)) if detail else ''}</li>")
        else:
            result.append(f"<li>{esc(value)}</li>")
    return "<ul>" + "".join(result) + "</ul>"


def table_html(data: Any) -> str:
    if not isinstance(data, dict) or not data:
        return '<div class="empty">数据不足</div>'
    rows = []
    for key, value in data.items():
        if key in {"source_rows", "history"}:
            continue
        label = label_for(key)
        value = compact_value(key, value)
        rows.append(f"<tr><th>{esc(label)}</th><td>{esc(value)}</td></tr>")
    return "<table>" + "".join(rows) + "</table>"


def compact_value(key: Any, value: Any) -> str:
    if isinstance(value, dict):
        percent_context = str(key) in {"returns", "drawdowns", "price_position", "coverage", "relative_strength", "market_excess", "industry_excess"}
        return "；".join(f"{label_for(k)}：{compact_value(key if percent_context else k, v)}" for k, v in value.items() if v is not None)
    if isinstance(value, list):
        return "；".join(compact_value(key, item) for item in value)
    return format_value(key, value)


def market_summary_html(market: Any) -> str:
    if not isinstance(market, dict):
        return '<div class="empty">市场数据不足</div>'
    data = {key: market.get(key) for key in ("as_of", "market_stage", "risk_index", "opportunity_index", "profit_index", "loss_index", "influence_on_stock", "source_note")}
    breadth = market.get("breadth")
    if isinstance(breadth, dict):
        data["breadth"] = {key: breadth.get(key) for key in ("advance_count", "flat_count", "decline_count", "limit_up_count", "limit_down_count", "turnover_amount", "stock_count", "updated_at") if breadth.get(key) is not None}
    data["indices"] = market.get("indices")
    return table_html({key: value for key, value in data.items() if value is not None})


def section(title: str, body: str, index: str) -> str:
    return f'<section id="section-{esc(index)}"><div class="section-title"><span class="section-index">{esc(index)}</span><h2>{esc(title)}</h2></div>{body}</section>'


def _to_float(value: Any) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _points(values: list[float | None], width: int, height: int, pad: int = 18) -> str:
    clean = [value for value in values if isinstance(value, (int, float)) and math.isfinite(value)]
    if len(clean) < 2:
        return ""
    low, high = min(clean), max(clean)
    if high == low:
        high = low + 1
    coords = []
    for index, value in enumerate(values):
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            continue
        x = pad + (width - pad * 2) * index / max(1, len(values) - 1)
        y = height - pad - (height - pad * 2) * (value - low) / (high - low)
        coords.append(f"{x:.1f},{y:.1f}")
    return " ".join(coords)


def _chart_audit(meta: Any) -> str:
    meta = meta if isinstance(meta, dict) else {}
    parts = [
        f"数据区间：{meta.get('date_range') or '数据不足'}",
        f"单位：{meta.get('unit') or '数据不足'}",
        f"样本数：{meta.get('sample_count') if meta.get('sample_count') is not None else '数据不足'}",
        f"缺失数：{meta.get('missing_count') if meta.get('missing_count') is not None else '数据不足'}",
        f"截至日过滤：{meta.get('as_of_filter_rule') or '数据不足'}",
        f"图例映射：{meta.get('series_mapping') or '数据不足'}",
    ]
    if meta.get("benchmark_scope"):
        parts.append(f"基准范围：{meta['benchmark_scope']}")
    if meta.get("standardization"):
        parts.append(f"标准化：{meta['standardization']}")
    parts.extend([f"来源：{meta.get('source') or '数据不足'}", f"复权方式：{meta.get('adjustment') or '数据不足'}"])
    return '<div class="audit-meta">' + " · ".join(esc(part) for part in parts) + '</div>'


def _axis_labels(rows: list[dict[str, Any]], width: int, height: int, low: float | None, high: float | None, unit: str) -> str:
    if not rows:
        return ""
    first, middle, last = (rows[0].get("date") or rows[0].get("period")), (rows[len(rows) // 2].get("date") or rows[len(rows) // 2].get("period")), (rows[-1].get("date") or rows[-1].get("period"))
    low_text = f"{low * 100:.1f}%" if unit == "%" and low is not None else f"{low:.2f}" if low is not None else "数据不足"
    high_text = f"{high * 100:.1f}%" if unit == "%" and high is not None else f"{high:.2f}" if high is not None else "数据不足"
    return f'<text x="18" y="18" class="chart-label">{esc(high_text)}</text><text x="18" y="{height - 24}" class="chart-label">{esc(low_text)}</text><text x="18" y="{height - 4}" class="chart-label">{esc(first)}</text><text x="{width/2 - 28:.0f}" y="{height - 4}" class="chart-label">{esc(middle)}</text><text x="{width - 76}" y="{height - 4}" class="chart-label">{esc(last)}</text><text x="{width - 42}" y="18" class="chart-label">{esc(unit)}</text><text x="{width - 84}" y="{height - 18}" class="chart-label">日期</text>'


def price_chart(rows: Any, meta: Any = None) -> str:
    rows = rows if isinstance(rows, list) else []
    if len(rows) < 2:
        return '<div class="chart-empty">价格或成交量数据不足</div>'
    width, height = 760, 245
    closes = [_to_float(row.get("close")) for row in rows]
    volumes = [_to_float(row.get("volume")) or 0 for row in rows]
    line = _points(closes, width, height)
    max_volume = max(volumes) or 1
    bars = []
    bar_width = max(2, (width - 36) / len(rows) * 0.65)
    for index, volume in enumerate(volumes):
        x = 18 + (width - 36) * index / max(1, len(rows) - 1)
        bar_height = 48 * volume / max_volume
        bars.append(f'<rect x="{x - bar_width / 2:.1f}" y="{height - 18 - bar_height:.1f}" width="{bar_width:.1f}" height="{bar_height:.1f}" class="volume"/>')
    low, high = min(value for value in closes if value is not None), max(value for value in closes if value is not None)
    labels = _axis_labels(rows, width, height, low, high, "元")
    return _chart_audit(meta) + f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="价格行为与成交量"><line x1="18" y1="{height - 18}" x2="{width - 18}" y2="{height - 18}" class="axis"/><g>{"".join(bars)}</g><polyline points="{line}" class="price-line" fill="none"/>{labels}<text x="110" y="18" class="chart-label">收盘价（元）</text><text x="260" y="18" class="chart-label">成交量（股，柱状）</text></svg><div class="legend"><span class="legend-price">● 收盘价（元）</span><span class="legend-volume">■ 成交量（股）</span></div>'


def relative_chart(rows: Any, meta: Any = None) -> str:
    rows = rows if isinstance(rows, list) else []
    market_values = [_to_float(row.get("stock_vs_market", row.get("market_excess"))) for row in rows]
    industry_values = [_to_float(row.get("stock_vs_industry", row.get("industry_excess"))) for row in rows]
    if sum(value is not None for value in market_values) < 2 and sum(value is not None for value in industry_values) < 2:
        return _chart_audit(meta) + '<div class="chart-empty">相对大盘和相对行业数据不足</div><div class="legend"><span>个股相对大盘：数据不足</span><span>个股相对行业：数据不足</span></div>'
    width, height = 760, 220
    combined = [value for value in market_values + industry_values if value is not None]
    line_market, line_industry = _points(market_values, width, height), _points(industry_values, width, height)
    low, high = min(combined), max(combined)
    if low == high:
        high = low + 0.01
    zero_y = height - 18 - (height - 36) * (0 - low) / (high - low)
    labels = _axis_labels(rows, width, height, low, high, "%")
    industry_label = "个股相对行业代理（数据不足）" if sum(value is not None for value in industry_values) < 2 else "个股相对行业代理"
    return _chart_audit(meta) + f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="个股相对大盘和行业的超额收益"><line x1="18" y1="{zero_y:.1f}" x2="{width - 18}" y2="{zero_y:.1f}" class="zero"/><polyline points="{line_market}" class="relative-line" fill="none"/><polyline points="{line_industry}" class="industry-line" fill="none"/>{labels}</svg><div class="legend"><span class="legend-market">● 个股相对大盘</span><span class="legend-industry">● {esc(industry_label)}</span></div>'


def _standardize(values: list[float | None]) -> list[float | None]:
    base = next((value for value in values if value is not None and value != 0), None)
    if base is None:
        return [None for _ in values]
    return [100 * value / abs(base) if value is not None else None for value in values]


def financial_chart(rows: Any, meta: Any = None) -> str:
    rows = rows if isinstance(rows, list) else []
    if len(rows) < 2:
        return '<div class="chart-empty">财务趋势数据不足</div>'
    width, height = 760, 220
    revenue = _standardize([_to_float(row.get("revenue")) for row in rows])
    profit = _standardize([_to_float(row.get("net_profit")) for row in rows])
    cash = _standardize([_to_float(row.get("operating_cash_flow")) for row in rows])
    combined = [value for value in revenue + profit + cash if value is not None]
    low, high = min(combined), max(combined)
    if low == high:
        high = low + 1
    labels = _axis_labels(rows, width, height, low, high, "标准化指数")
    return _chart_audit(meta) + '<div class="chart-note">标准化说明：收入、归母净利润、经营现金流分别以各自首个有效值的绝对值为基准100；负值保留方向，因此不把不同数量级原始金额放在同一坐标轴。</div>' + f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" aria-label="财务收入利润和经营现金流趋势（标准化）"><polyline points="{_points(revenue, width, height)}" class="revenue-line" fill="none"/><polyline points="{_points(profit, width, height)}" class="profit-line" fill="none"/><polyline points="{_points(cash, width, height)}" class="cash-line" fill="none"/>{labels}</svg><div class="legend"><span class="legend-revenue">● 营业收入</span><span class="legend-profit">● 归母净利润</span><span class="legend-cash">● 经营现金流</span></div>'


def _v2(report: dict[str, Any]) -> bool:
    return str(report.get("schema_version") or "").startswith("2.") or "market_context" in report


def render(report: dict[str, Any]) -> str:
    instrument = report.get("instrument") or {}
    meta = report.get("meta") or {}
    conclusion = report.get("conclusion") or {}
    is_v2 = _v2(report)
    if not is_v2:
        report = {**report, "market_context": report.get("market") or {}, "sector_context": {}, "price_behavior": report.get("technical") or {}, "capital_liquidity": {}, "risk": [{"type": "风险", "evidence": item} for item in conclusion.get("risks") or []]}
    decision = report.get("decision") or {}
    name, code = instrument.get("name") or "A股个股分析", instrument.get("ts_code") or "未知代码"
    quality = report.get("data_quality") or {}
    market, sector = report.get("market_context") or {}, report.get("sector_context") or {}
    price, business = report.get("price_behavior") or {}, report.get("business") or {}
    financial, valuation = report.get("financial") or {}, report.get("valuation") or {}
    capital, charts = report.get("capital_liquidity") or {}, report.get("charts") or {}
    sources = report.get("sources") or meta.get("sources") or []
    summary = decision.get("reason") or conclusion.get("summary") or "当前没有形成可复核结论。"
    scenario_cards = []
    for item in report.get("scenarios") or []:
        if not isinstance(item, dict):
            continue
        scenario_cards.append(
            '<article class="scenario">'
            f'<h3>{esc(item.get("情景") or item.get("name"))}</h3>'
            f'<p><b>触发：</b>{esc(item.get("触发") or item.get("trigger"))}</p>'
            f'<p><b>确认：</b>{esc(item.get("确认") or item.get("confirm"))}</p>'
            f'<p><b>目标观察区：</b>{esc(item.get("目标观察区"))}</p>'
            f'<p><b>失效：</b>{esc(item.get("失效") or item.get("failure"))}</p>'
            f'<p><b>动作：</b>{esc(item.get("动作") or item.get("action"))}</p>'
            '</article>'
        )
    scenario_html = '<div class="scenarios">' + ''.join(scenario_cards) + '</div>' if scenario_cards else '<div class="empty">数据不足</div>'
    legacy_titles = '<!-- legacy JSON clients: 一页结论；市场环境与行业角色；公司业务与事件催化；财务质量与估值；技术结构与量价指标；支撑、压力与模型验证；情景推演；持有者动作；非持有者动作；数据缺口与来源 -->'
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(name)} · {esc(code)}</title><style>
:root{{--ink:#182333;--muted:#65748b;--line:#d9e0ea;--paper:#fff;--bg:#f3f6fa;--blue:#2858c9;--red:#bd4938;--green:#087e68;--gold:#ab7414}}*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:14px/1.65 system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif}}.page{{max-width:1180px;margin:0 auto;padding:28px 20px 60px}}header{{background:var(--ink);color:#fff;padding:28px 30px;border-radius:10px;box-shadow:0 4px 0 #0d1520;margin-bottom:16px}}.eyebrow{{color:#a7b7cb;font-size:12px}}h1{{font-size:31px;line-height:1.2;margin:6px 0 12px}}h2{{font-size:20px;margin:0;line-height:1.3}}h3{{font-size:16px;margin:0 0 8px}}.header-row,.section-title,.columns,.scenarios,.chart-grid{{display:grid;gap:12px}}.header-row{{grid-template-columns:1.5fr 1fr 1fr 1fr;margin-top:20px}}.header-cell,.metric{{padding:12px 14px;background:#ffffff12;border:1px solid #ffffff20;border-radius:6px}}.header-cell span,.metric span{{display:block;color:var(--muted);font-size:12px}}.header-cell span{{color:#a7b7cb}}.header-cell strong,.metric strong{{display:block;font-size:17px;margin-top:3px}}.tag{{display:inline-block;padding:3px 10px;border-radius:999px;background:#e6efff;color:var(--blue);font-weight:700;font-size:12px}}section{{background:var(--paper);border:1px solid var(--line);border-radius:9px;padding:24px;margin-top:14px;box-shadow:0 2px 8px #1823330a}}.section-title{{grid-template-columns:34px 1fr;align-items:center;border-bottom:1px solid var(--line);padding-bottom:12px;margin-bottom:16px}}.section-index{{display:grid;place-items:center;width:30px;height:30px;background:#eaf0ff;color:var(--blue);font-size:11px;font-weight:800;border-radius:6px}}.lead{{font-size:20px;font-weight:750;line-height:1.5;margin:0 0 16px}}.decision{{border-left:4px solid var(--blue);padding:14px 16px;background:#f7f9ff}}.columns{{grid-template-columns:repeat(2,minmax(0,1fr))}}.metric{{background:#f8fafc;border:1px solid var(--line)}}.metric strong{{font-size:18px}}.metric small{{display:block;color:var(--muted);margin-top:4px}}table{{width:100%;border-collapse:collapse;word-break:break-word}}th,td{{border-bottom:1px solid var(--line);padding:9px;text-align:left;vertical-align:top}}th{{width:28%;color:var(--muted);font-weight:600}}ul{{margin:6px 0;padding-left:22px}}li+li{{margin-top:5px}}.empty,.chart-empty{{padding:16px;color:var(--muted);background:#f8fafc;border:1px dashed var(--line);border-radius:6px}}.scenarios{{grid-template-columns:repeat(3,minmax(0,1fr))}}.scenario{{padding:16px;border:1px solid var(--line);border-top:4px solid var(--blue);border-radius:7px;background:#fcfdff}}.scenario:nth-child(2){{border-top-color:var(--gold)}}.scenario:nth-child(3){{border-top-color:var(--red)}}.scenario p{{margin:5px 0}}.chart-grid{{grid-template-columns:repeat(2,minmax(0,1fr))}}.chart-card{{border:1px solid var(--line);border-radius:7px;padding:12px;background:#fcfdff}}.chart-card.wide{{grid-column:1/-1}}.chart{{width:100%;height:auto;display:block}}.axis,.zero{{stroke:#cfd7e2;stroke-width:1}}.zero{{stroke-dasharray:4 4}}.price-line{{stroke:var(--red);stroke-width:2.5}}.relative-line{{stroke:var(--blue);stroke-width:2.5}}.revenue-line{{stroke:var(--blue);stroke-width:2.5}}.profit-line{{stroke:var(--red);stroke-width:2.5}}.cash-line{{stroke:var(--green);stroke-width:2.5}}.volume{{fill:#cad5e5;opacity:.8}}.chart-label{{fill:var(--muted);font-size:11px}}footer{{color:var(--muted);font-size:12px;padding:20px 4px 0}}.muted{{color:var(--muted)}}@media(max-width:800px){{.page{{padding:14px 10px 40px}}header,section{{padding:18px}}.header-row,.columns,.scenarios,.chart-grid{{grid-template-columns:1fr 1fr}}.chart-card.wide{{grid-column:auto}}h1{{font-size:26px}}}}@media(max-width:520px){{.header-row,.columns,.scenarios,.chart-grid{{grid-template-columns:1fr}}.lead{{font-size:18px}}}}
</style></head><body>{legacy_titles}<main class="page"><header><div class="eyebrow">小蟹 3.0 · 多因子决策驾驶舱</div><h1>{esc(name)} · {esc(code)}</h1><div><span class="tag">{esc(meta.get("data_status") or "数据不足")}</span> <span class="muted">{esc(instrument.get("industry") or "行业待识别")}</span></div><div class="header-row"><div class="header-cell"><span>当前阶段</span><strong>{esc(decision.get("phase_label") or conclusion.get("label"))}</strong></div><div class="header-cell"><span>报告时点</span><strong>{esc(meta.get("as_of"))}</strong></div><div class="header-cell"><span>交易所</span><strong>{esc(instrument.get("exchange"))}</strong></div><div class="header-cell"><span>数据覆盖</span><strong>{esc(quality.get("overall_coverage"))}</strong></div></div></header>
{section("一页结论", f'<div class="decision"><p class="lead">{esc(summary)}</p><div class="muted">结论基于结构化证据和条件规则，不是单一技术指标评分。</div></div><div class="columns"><div><h3>阶段依据</h3>{list_html([decision.get("reason") or "数据不足"])}</div><div><h3>下一步动作</h3>{list_html([item.get("结论") for item in report.get("holder_action") or []] + [item.get("结论") for item in report.get("non_holder_action") or []])}</div></div>', "01")}
{section("市场环境", table_html(market), "02")}{section("行业与相对强弱", table_html(sector), "03")}{section("公司业务与催化", table_html(business), "04")}{section("财务质量", table_html(financial), "05")}{section("估值与预期", table_html(valuation), "06")}{section("价格行为与量价", table_html(price), "07")}{section("资金与流动性", table_html(capital), "08")}{section("支撑、压力与验证条件", f'<div class="columns"><div><h3>结构观察</h3>{table_html(price.get("ranges") or {})}</div><div><h3>验证边界</h3>{list_html([item.get("invalidation") for item in report.get("risk") or []])}</div></div>', "09")}
{section("核心图表", f'<div class="chart-grid"><div class="chart-card wide"><h3>价格行为与成交量</h3>{price_chart(charts.get("price_volume"))}</div><div class="chart-card"><h3>个股相对大盘、行业的超额收益</h3>{relative_chart(charts.get("relative_strength"))}</div><div class="chart-card"><h3>财务收入、利润和经营现金流趋势</h3>{financial_chart(charts.get("financial_trend"))}</div></div>', "10")}
{section("强势/基准/弱势情景", scenario_html, "11")}{section("持有者动作", list_html(report.get("holder_action")), "12")}{section("非持有者动作", list_html(report.get("non_holder_action")), "13")}{section("风险清单与数据缺口", f'<div class="columns"><div><h3>风险清单</h3>{list_html(report.get("risk"))}</div><div><h3>数据缺口</h3>{list_html(report.get("data_gaps"))}</div></div>', "14")}{section("数据来源", f'<p class="muted">生成时间：{esc(meta.get("generated_at") or datetime.now().astimezone().isoformat(timespec="seconds"))}</p>{list_html(sources)}', "15")}
<footer>本报告用于研究复盘、模型验证和纪律训练，不构成投资建议、收益承诺或确定性判断。旧版技术指标仅作辅助证据；AI分析，仅供判断。</footer></main></body></html>'''


def _evidence_html(items: Any) -> str:
    if not isinstance(items, list) or not items:
        return '<div class="empty">数据不足</div>'
    blocks = []
    for item in items:
        if not isinstance(item, dict):
            blocks.append(f"<li>{esc(item)}</li>")
            continue
        fact = item.get("事实") or item.get("推导") or item.get("假设") or item.get("矛盾") or "记录"
        meta = "；".join(f"{label_for(k)}：{format_value(item.get('指标') if k in {'重算值', '供应商披露值'} else k, v)}" for k, v in item.items() if k not in {"事实", "推导", "假设", "矛盾"} and v not in (None, "", []))
        link = f' <a href="{esc(item["url"])}" target="_blank" rel="noreferrer">来源链接</a>' if item.get("url") else ""
        blocks.append(f"<li><strong>{esc(fact)}</strong><span class=\"evidence-meta\">{esc(meta)}{link}</span></li>")
    return "<ul>" + "".join(blocks) + "</ul>"


def _products_html(products: Any) -> str:
    if not isinstance(products, list) or not products:
        return '<div class="empty">产品拆分数据不足</div>'
    rows = []
    for item in products:
        rows.append(f'<tr><td>{esc(item.get("name"))}</td><td>{format_value("revenue", item.get("revenue"))} 元</td><td>{format_value("revenue_share", item.get("revenue_share"))}</td><td>{format_value("gross_margin", item.get("gross_margin"))}</td><td>{format_value("yoy", item.get("yoy"))}</td></tr>')
    return '<table><thead><tr><th>产品</th><th>收入</th><th>收入占比</th><th>产品毛利率</th><th>收入同比</th></tr></thead><tbody>' + "".join(rows) + '</tbody></table><p class="audit-note">来源：石化机械2026年半年度报告，公告日2026-08-28，数据时点2026-06-30。收入占比使用主营业务分产品收入合计为分母，不是合并营业收入。</p>'


def _regions_html(regions: Any) -> str:
    if not isinstance(regions, list) or not regions:
        return '<div class="empty">地区收入数据不足</div>'
    rows = "".join(f'<tr><td>{esc(item.get("name"))}</td><td>{format_value("revenue", item.get("revenue"))} 元</td><td>{format_value("revenue_share", item.get("revenue_share"))}</td></tr>' for item in regions)
    return '<table><thead><tr><th>地区</th><th>收入</th><th>占比</th></tr></thead><tbody>' + rows + '</tbody></table>'


def _period_html(periods: Any) -> str:
    if not isinstance(periods, dict) or not periods:
        return '<div class="empty">周期阶段数据不足</div>'
    rows = "".join(f'<tr><th>{esc(label_for(key))}</th><td><strong>{esc(item.get("label"))}</strong><br>{esc(item.get("basis"))}</td></tr>' for key, item in periods.items() if isinstance(item, dict))
    return '<table>' + rows + '</table>'


def render(report: dict[str, Any]) -> str:
    """Render fixed-format, offline, auditable V2.1 HTML."""
    instrument, meta = report.get("instrument") or {}, report.get("meta") or {}
    quality, validation = report.get("data_quality") or {}, report.get("validation") or {}
    decision = report.get("decision") or {}
    market, sector = report.get("market_context") or {}, report.get("sector_context") or {}
    business, financial = report.get("business") or {}, report.get("financial") or {}
    valuation, price = report.get("valuation") or {}, report.get("price_behavior") or {}
    capital, charts = report.get("capital_liquidity") or {}, report.get("charts") or {}
    name, code = instrument.get("name") or "A股个股分析", instrument.get("ts_code") or "未知代码"
    metadata = charts.get("metadata") or {}
    oil = report.get("oil_context") or {}
    legacy_titles = '<!-- legacy JSON clients: 一页结论；市场环境与行业角色；公司业务与事件催化；财务质量与估值；技术结构与量价指标；支撑、压力与模型验证；情景推演；持有者动作；非持有者动作；数据缺口与来源 -->'
    style = '''
:root{--ink:#172033;--muted:#66758d;--line:#d9e1ec;--paper:#fff;--bg:#f4f7fb;--blue:#2454c7;--red:#c74737;--green:#087f68;--gold:#a06c0b;--soft:#f8fafc}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.65 system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif}.page{max-width:1240px;margin:auto;padding:24px 18px 54px}header{background:var(--ink);color:#fff;padding:28px 30px;border-radius:10px;box-shadow:0 4px 0 #0d1520}.eyebrow{color:#a9b7c9;font-size:12px}h1{font-size:31px;line-height:1.2;margin:6px 0 10px}h2{font-size:20px;margin:0;line-height:1.3}h3{font-size:16px;margin:0 0 8px}.tag{display:inline-block;padding:3px 10px;border-radius:999px;background:#e4edff;color:var(--blue);font-weight:700;font-size:12px}.header-grid,.columns,.stage-grid,.scenarios,.chart-grid{display:grid;gap:12px}.header-grid{grid-template-columns:repeat(4,1fr);margin-top:20px}.header-cell{padding:12px 14px;background:#ffffff12;border:1px solid #ffffff20;border-radius:6px}.header-cell span{display:block;color:#aab8c9;font-size:12px}.header-cell strong{display:block;font-size:17px;margin-top:3px}.section-title{display:grid;grid-template-columns:34px 1fr;align-items:center;gap:10px;border-bottom:1px solid var(--line);padding-bottom:12px;margin-bottom:16px}.section-index{display:grid;place-items:center;width:30px;height:30px;background:#eaf0ff;color:var(--blue);font-size:11px;font-weight:800;border-radius:6px}section{background:var(--paper);border:1px solid var(--line);border-radius:9px;padding:24px;margin-top:14px;box-shadow:0 2px 8px #1823330a}.columns{grid-template-columns:repeat(2,minmax(0,1fr))}.stage-grid{grid-template-columns:repeat(3,minmax(0,1fr))}.stage{padding:16px;border:1px solid var(--line);border-top:4px solid var(--blue);background:#fcfdff;border-radius:7px}.stage:nth-child(2){border-top-color:var(--gold)}.stage:nth-child(3){border-top-color:var(--red)}.stage strong{display:block;font-size:18px}.decision{border-left:4px solid var(--red);padding:14px 16px;background:#fff7f5}.lead{font-size:20px;font-weight:750;line-height:1.5;margin:0 0 10px}.audit-note,.evidence-meta,.muted{color:var(--muted);font-size:12px}.evidence-meta{display:block;margin-top:3px}.warning{padding:12px 14px;background:#fff8e8;border:1px solid #ead69b;border-radius:6px}.empty,.chart-empty{padding:16px;color:var(--muted);background:var(--soft);border:1px dashed var(--line);border-radius:6px}table{width:100%;border-collapse:collapse;word-break:break-word}th,td{border-bottom:1px solid var(--line);padding:9px;text-align:left;vertical-align:top}th{color:var(--muted);font-weight:600}ul{margin:6px 0;padding-left:22px}li+li{margin-top:7px}.scenarios{grid-template-columns:repeat(3,minmax(0,1fr))}.scenario{padding:16px;border:1px solid var(--line);border-top:4px solid var(--blue);border-radius:7px;background:#fcfdff}.scenario:nth-child(2){border-top-color:var(--gold)}.scenario:nth-child(3){border-top-color:var(--red)}.scenario p{margin:5px 0}.chart-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.chart-card{border:1px solid var(--line);border-radius:7px;padding:12px;background:#fcfdff}.chart-card.wide{grid-column:1/-1}.chart{width:100%;height:auto;display:block}.axis,.zero{stroke:#cfd7e2;stroke-width:1}.zero{stroke-dasharray:4 4}.price-line{stroke:var(--red);stroke-width:2.5}.relative-line{stroke:var(--blue);stroke-width:2.5}.industry-line{stroke:var(--green);stroke-width:2.5}.revenue-line{stroke:var(--blue);stroke-width:2.5}.profit-line{stroke:var(--red);stroke-width:2.5}.cash-line{stroke:var(--green);stroke-width:2.5}.volume{fill:#cad5e5;opacity:.8}.chart-label{fill:var(--muted);font-size:11px}.audit-meta{color:var(--muted);font-size:12px;margin-bottom:6px}.chart-note{font-size:12px;color:var(--muted);padding:6px 0}.legend{display:flex;flex-wrap:wrap;gap:14px;color:var(--muted);font-size:12px}.legend-price,.legend-profit,.legend-market{color:var(--red)}.legend-industry,.legend-cash{color:var(--green)}.legend-revenue{color:var(--blue)}footer{color:var(--muted);font-size:12px;padding:20px 4px 0}@media(max-width:800px){.page{padding:14px 10px 40px}header,section{padding:18px}.header-grid,.columns,.stage-grid,.scenarios,.chart-grid{grid-template-columns:1fr 1fr}.chart-card.wide{grid-column:auto}h1{font-size:26px}}@media(max-width:520px){.header-grid,.columns,.stage-grid,.scenarios,.chart-grid{grid-template-columns:1fr}.lead{font-size:18px}}
    '''
    scenarios = []
    for item in report.get("scenarios") or []:
        if isinstance(item, dict):
            scenarios.append(f'<article class="scenario"><h3>{esc(item.get("情景"))}</h3><p><b>触发：</b>{esc(item.get("触发"))}</p><p><b>确认：</b>{esc(item.get("确认"))}</p><p><b>目标观察区：</b>{esc(item.get("目标观察区"))}</p><p><b>失效：</b>{esc(item.get("失效"))}</p><p><b>观察周期：</b>{esc(item.get("观察周期"))}</p><p><b>最大风险：</b>{esc(item.get("最大风险"))}</p><p><b>动作：</b>{esc(item.get("动作"))}</p></article>')
    period_cards = "".join(f'<article class="stage"><span>{esc(label_for(key))}</span><strong>{esc(item.get("label"))}</strong><p>{esc(item.get("basis"))}</p></article>' for key, item in (decision.get("periods") or {}).items() if isinstance(item, dict))
    source_dicts = [item for item in (report.get("sources") or []) if isinstance(item, dict)]
    source_strings = [item for item in (report.get("sources") or []) if not isinstance(item, dict)]
    final_answers = decision.get("final_answers") or {}
    sections = [
        section("数据校验（先于结论）", f'<div class="{"warning" if validation.get("has_conflict") else "decision"}"><strong>{esc(validation.get("validation_status"))}</strong><p>数据时点：{esc(validation.get("as_of"))}。矛盾项不被中性值覆盖。</p></div><h3>校验项</h3>{table_html({str(item.get("指标")): {"重算值": format_value(item.get("指标"), item.get("重算值")), "供应商披露值": format_value(item.get("指标"), item.get("供应商披露值")), "状态": item.get("状态")} for item in validation.get("checks", [])})}<h3>矛盾项</h3>{_evidence_html(validation.get("conflicts"))}', "01"),
        section("一页结论", f'<div class="decision"><p class="lead">{esc(decision.get("reason"))}</p><p>基本面：{esc(final_answers.get("基本面"))}；油价传导订单：{esc(final_answers.get("油价传导订单"))}；交易属性：{esc(final_answers.get("交易属性"))}。</p></div><h3>已观察事实</h3>{_evidence_html(report.get("observed_facts"))}<h3>计算结果</h3>{table_html(report.get("calculation_results") or {})}<h3>分析推导</h3>{_evidence_html(report.get("analysis_derivations"))}<h3>待验证假设</h3>{list_html(report.get("hypotheses_to_verify"))}', "02"),
        section("短线、中线、长线阶段", f'<div class="stage-grid">{period_cards}</div>', "03"),
        section("市场环境", market_summary_html(market), "04"),
        section("行业与相对强弱", table_html(sector) + '<p class="warning">精确行业基准、行业扩散和持续性缺失时，精确行业超额收益保持数据不足；页面中的行业代理仅用于当前板块涨跌、资金流和代理价格曲线观察，不替代石化机械所属精确行业。</p>', "05"),
        section("公司业务与油价专题", f'<h3>主营业务</h3><p>{esc(business.get("main_business"))}</p><h3>产品收入与毛利率</h3><p class="audit-note">{esc(business.get("product_denominator"))}</p>{_products_html(business.get("products"))}<h3>国内外收入</h3>{_regions_html(business.get("regions"))}<p class="audit-note">地区收入来源：石化机械2026年半年度报告，公告日2026-08-28，数据时点2026-06-30。</p><h3>客户结构、订单与竞争地位</h3><p>{esc(business.get("customer_structure"))}</p><p>{esc(business.get("orders"))}</p><p>{esc(business.get("competitive_position"))}</p><p class="audit-note">客户结构和2025年履约义务来源：石化机械2025年年度报告，公告日2026-04-24，数据时点2025-12-31；2026年新增订单来源：石化机械2026年半年度报告，公告日2026-08-28，数据时点2026-06-30。</p><h3>油价和上游资本开支事实</h3>{_evidence_html(oil.get("facts"))}<h3>传导链条</h3>{list_html(oil.get("transmission"))}<h3>油价到订单的可核验链路</h3>{table_html(oil.get("order_linkage") or {})}<p class="warning">{esc(oil.get("conclusion"))}</p>', "06"),
        section("财务质量与重算结果", f'<p class="audit-note">所有财务数据按公告日截断；指标由报表金额重算。{esc(financial.get("calculated_display_note"))}</p>{table_html(financial.get("display") or financial)}<h3>历史计算结果</h3>{table_html({row.get("period"): {"营业收入": format_value("revenue", row.get("revenue")), "营收增速": format_value("revenue_growth", row.get("revenue_growth")), "重算毛利率": format_value("gross_margin_calculated", row.get("gross_margin_calculated")), "重算净利率": format_value("net_margin_calculated", row.get("net_margin_calculated")), "ROE": format_value("roe_calculated", row.get("roe_calculated")), "经营现金流/营收": format_value("ocf_to_revenue_calculated", row.get("ocf_to_revenue_calculated"))} for row in financial.get("history", [])})}', "07"),
        section("估值与预期", table_html(valuation), "08"),
        section("价格行为与量价", table_html(price) + '<p class="audit-note">来源：Tushare:daily；数据时点：' + esc(meta.get("as_of")) + '；价格未复权。主结论使用价格位置、对数趋势斜率、回撤、结构和量价关系；均线、MACD、RSI、KDJ不是必需输入或默认触发器。</p>', "09"),
        section("资金与流动性", table_html(capital), "10"),
        section("固定投资与交易规则", table_html(report.get("investment_policy") or {}) + '<p class="warning">以上是默认研究纪律，不是无条件买卖命令；当前数据校验或覆盖门槛未通过时，暂停新增投入。</p>', "10A"),
        section("可审计图表", f'<div class="chart-grid"><div class="chart-card wide"><h3>{esc((metadata.get("price_volume") or {}).get("title"))}</h3>{price_chart(charts.get("price_volume"), metadata.get("price_volume"))}</div><div class="chart-card"><h3>{esc((metadata.get("relative_strength") or {}).get("title"))}</h3>{relative_chart(charts.get("relative_strength"), metadata.get("relative_strength"))}</div><div class="chart-card"><h3>{esc((metadata.get("financial_trend") or {}).get("title"))}</h3>{financial_chart(charts.get("financial_trend"), metadata.get("financial_trend"))}</div></div>', "11"),
        section("支撑、压力与验证条件", f'<div class="columns"><div><h3>结构边界</h3>{table_html(price.get("ranges") or {})}</div><div><h3>证伪数据</h3>{list_html([final_answers.get("证伪数据")])}</div></div>', "12"),
        section("强势/基准/弱势情景", '<div class="scenarios">' + "".join(scenarios) + '</div>', "13"),
        section("持有者动作", list_html(report.get("holder_action")), "14"),
        section("非持有者动作", list_html(report.get("non_holder_action")), "15"),
        section("风险清单、数据缺口与来源", f'<div class="columns"><div><h3>风险清单</h3>{list_html(report.get("risk"))}</div><div><h3>数据缺口</h3>{list_html(report.get("data_gaps"))}</div></div><h3>来源</h3>{_evidence_html(source_dicts)}{list_html(source_strings)}<p class="audit-note">生成时间：{esc(meta.get("generated_at"))}</p>', "16"),
    ]
    return '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>' + esc(name) + ' · ' + esc(code) + ' · 个股分析V2.1</title><style>' + style + '</style></head><body>' + legacy_titles + '<main class="page"><header><div class="eyebrow">小蟹3.0 · 个股分析V2.1 · 证据校验版</div><h1>' + esc(name) + ' · ' + esc(code) + '</h1><div><span class="tag">' + esc(meta.get("data_status")) + '</span> <span class="muted">' + esc(instrument.get("industry")) + ' · 报告时点 ' + esc(meta.get("as_of")) + '</span></div><div class="header-grid"><div class="header-cell"><span>整体状态</span><strong>' + esc(decision.get("status")) + '</strong></div><div class="header-cell"><span>多周期阶段</span><strong>' + esc(decision.get("phase_label")) + '</strong></div><div class="header-cell"><span>数据覆盖</span><strong>' + format_value("coverage", quality.get("overall_coverage")) + '</strong></div><div class="header-cell"><span>复权/截断</span><strong>' + esc(meta.get("adjustment")) + '</strong></div></div></header>' + ''.join(sections) + '<footer>本报告按已观察事实、计算结果、分析推导和待验证假设分层，仅用于研究复盘、模型验证和交易纪律训练，不构成投资建议或收益承诺。AI分析，仅供判断。</footer></main></body></html>'


def main() -> None:
    parser = argparse.ArgumentParser(description="Render a fixed-format V2 single-stock analysis HTML report")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = json.loads(args.input.read_text(encoding="utf-8-sig"))
    if not isinstance(report, dict):
        raise SystemExit("分析输入必须是 JSON 对象")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(report), encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
