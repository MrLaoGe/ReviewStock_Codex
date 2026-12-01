from __future__ import annotations

from typing import Any


MARKET_STAGE_LABELS = {
    "avoid": "回避阶段",
    "repair": "修复阶段",
    "early_uptrend": "主升前期",
    "main_uptrend": "主升阶段",
    "late_cycle": "主升后段",
    "distribution": "派发阶段",
    "data_insufficient": "数据不足",
}

TREND_CHANNEL_LABELS = {
    "right_side_squeeze": "右侧逼空通道",
    "right_side_uptrend": "右侧上升通道",
    "range_repair": "震荡修复通道",
    "topping": "顶部震荡通道",
    "left_side_downtrend": "左侧下行通道",
    "unknown": "待确认",
}

RISK_APPETITE_LABELS = {
    "low": "低",
    "medium": "中",
    "high": "高",
}

ACTION_BIAS_LABELS = {
    "wait_data": "等待数据",
    "observe": "观察等待",
    "light_trial": "轻仓试错",
    "mainline_attack": "主线进攻",
    "hold_only": "只处理持仓",
    "reduce": "减仓防守",
    "exit": "退出观望",
}

MAINLINE_PHASE_LABELS = {
    "launch": "启动期",
    "confirm": "确认期",
    "main-rise": "主升期",
    "divergence": "分歧期",
    "late": "后排补涨期",
    "fade": "退潮期",
}

MAINLINE_ROLE_LABELS = {
    "main_attack": "主攻主线",
    "secondary": "次主线",
    "rotation": "轮动方向",
    "defensive": "防守方向",
    "noise": "杂波题材",
}

STOCK_ROLE_LABELS = {
    "core_leader": "核心龙头",
    "trend_anchor": "趋势中军",
    "elastic_front": "前排弹性",
    "low_position_confirming": "低位确认",
    "satellite": "卫星跟随",
    "avoid_backline": "后排回避",
}

SETUP_LABELS = {
    "limit_break_risk": "炸板风险",
    "limit_up_core": "涨停核心",
    "right_side_trend_push": "右侧趋势推进",
    "trend_holding": "趋势持有",
    "watch_only": "仅观察",
}

TOP_RISK_LEVEL_LABELS = {
    "normal": "正常",
    "caution": "谨慎",
    "reduce": "减仓预警",
    "exit": "退出预警",
    "unknown": "待确认",
}

TOP_RISK_ACTION_LABELS = {
    "wait_data": "等待数据",
    "hold": "持有观察",
    "stop_adding": "停止加仓",
    "reduce_on_rebound": "反抽减仓",
    "exit_or_reset": "退出或重置",
}

POSITION_MODE_LABELS = {
    "no_trade": "不交易",
    "watch": "只观察",
    "light_trial": "轻仓试错",
    "standard": "标准执行",
    "reduce_only": "只减不加",
}

GRADE_LABELS = {
    "A": "强执行",
    "B": "观察确认",
    "C": "跟踪验证",
    "avoid": "回避",
}


def _label(value: Any, mapping: dict[str, str]) -> str:
    text = "" if value is None else str(value)
    return mapping.get(text, text)


def _coverage_text(value: Any) -> str:
    if not isinstance(value, dict):
        return str(value or "无")
    missing = value.get("missing_dates") or []
    parts = [
        f"可用 {value.get('available_days', 0)} 天",
        f"请求 {value.get('requested_days', 0)} 天",
    ]
    if missing:
        parts.append(f"缺失日期：{'、'.join(str(item) for item in missing)}")
    if value.get("is_reference") and value.get("reference_date"):
        parts.append(f"当前使用 {value.get('reference_date')} 作为参考基准")
    return "，".join(parts)


def _market_data_source_text(value: Any) -> str:
    text = str(value or "")
    if text.startswith("zhituapi:hs/pool/qsgc+ztgc+zbgc"):
        return "知兔市场池：强势股池、涨停股池、炸板股池"
    if text.startswith("workspace:data/main_uptrend_decision/active_pools"):
        return "本地市场池缓存：强势股池、涨停股池、炸板股池"
    if text == "zhituapi:empty":
        return "知兔市场池：今日暂未取到有效数据"
    return text or "无"


def _fetch_error_text(value: Any) -> str:
    if not isinstance(value, dict):
        return str(value or "未知数据缺口")
    pool_labels = {
        "qsgc": "强势股池",
        "ztgc": "涨停股池",
        "zbgc": "炸板股池",
    }
    source_labels = {
        "zhituapi": "知兔接口",
    }
    pool = pool_labels.get(str(value.get("pool") or ""), str(value.get("pool") or "未知市场池"))
    source = source_labels.get(str(value.get("source") or ""), str(value.get("source") or "未知接口"))
    error = str(value.get("error") or "无详细错误")
    if "404" in error:
        reason = "接口未返回该市场池数据"
    else:
        reason = error
    return f"{pool}：{source} {reason}"


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        f"# {payload['date']} 主升决策系统",
        "",
        "## 数据来源",
        "",
        f"- 市场池：{_market_data_source_text(payload.get('source', {}).get('market_data'))}",
        f"- 覆盖：{_coverage_text(payload.get('source', {}).get('market_data_coverage'))}",
        f"- 规则：{payload.get('data_quality', {}).get('rule')}",
        "",
        "## 行情判断",
        "",
        f"- 市场阶段：{_label(payload['market']['market_stage'], MARKET_STAGE_LABELS)}（分数={payload['market']['market_score']}）",
        f"- 趋势通道：{_label(payload['market'].get('trend_channel'), TREND_CHANNEL_LABELS)}；右侧状态：{'是' if payload['market'].get('right_side') else '否'}",
        f"- 风险偏好：{_label(payload['market']['risk_appetite'], RISK_APPETITE_LABELS)}；动作偏向：{_label(payload['market']['action_bias'], ACTION_BIAS_LABELS)}",
    ]
    breadth = payload["market"].get("breadth") or {}
    if breadth:
        prefix = f"{breadth.get('reference_date')} 参考市场池：" if breadth.get("is_reference") else "市场池："
        lines.append(
            f"- {prefix}活跃 {breadth.get('active_count')}，强势 {breadth.get('strong_pool_count')}，涨停 {breadth.get('limit_up_count')}，炸板 {breadth.get('bomb_count')}，炸板率 {breadth.get('bomb_ratio')}"
        )
    for item in payload["market"].get("evidence", []):
        lines.append(f"- 证据：{item}")
    for item in payload["market"].get("indexes", []):
        lines.append(f"- {item}")
    for item in payload["market"].get("risk_points", []):
        lines.append(f"- {item}")

    cycle = payload.get("cycle_discipline") or {}
    if cycle:
        lines.extend(["", "## 周期纪律", ""])
        lines.append(f"- 当前假设：{cycle.get('current_assumption')}")
        lines.append(f"- 周期锚点：{cycle.get('base_node')}")
        lines.append(f"- 情绪警戒：{cycle.get('emotion_watch')}")
        lines.append(f"- 变盘窗口：{cycle.get('variation_window')}")
        validation = cycle.get("validation") or []
        failure = cycle.get("failure") or []
        if validation:
            lines.append(f"- 继续进攻需要验证：{'；'.join(validation)}")
        if failure:
            lines.append(f"- 提前降风险信号：{'；'.join(failure)}")

    lines.extend(["", "## 主线识别", "", "| 主线 | 强度 | 阶段 | 角色 | 活跃/强势/涨停/炸板 | 证据 |", "| --- | ---: | --- | --- | --- | --- |"])
    for item in payload["mainlines"]:
        evidence = "；".join(item.get("core_evidence", [])[:2])
        pool_view = f"{item.get('current_active_count', 0)}/{item.get('strong_count', 0)}/{item.get('limit_up_count', 0)}/{item.get('bomb_count', 0)}"
        lines.append(
            f"| {item['name']} | {item['strength']} | {_label(item['phase'], MAINLINE_PHASE_LABELS)} | "
            f"{_label(item['role'], MAINLINE_ROLE_LABELS)} | {pool_view} | {evidence} |"
        )

    lines.extend(
        [
            "",
            "## 选股候选",
            "",
            "| 等级 | 股票 | 代码 | 主线 | 角色 | 模型 | 分数 | 涨幅 | 成交额(亿) | 换手率 |",
            "| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: |",
        ]
    )
    if not payload["stocks"]:
        lines.append("| - | 无 | - | - | - | - | - | - | - | - |")
    for item in payload["stocks"][:10]:
        market_data = item.get("market_data") or {}
        pct = market_data.get("pct")
        amount_yi = market_data.get("amount_yi")
        turnover = market_data.get("turnover")
        lines.append(
            f"| {_label(item['grade'], GRADE_LABELS)} | {item['stock']} | {item['code']} | {item['mainline']} | {_label(item['role'], STOCK_ROLE_LABELS)} | "
            f"{_label(item['setup'], SETUP_LABELS)} | {item['selection_score']} | "
            f"{'-' if pct is None else f'{pct:.2f}%'} | {'-' if amount_yi is None else f'{amount_yi:.3f}'} | "
            f"{'-' if turnover is None else f'{turnover:.2f}%'} |"
        )

    lines.extend(["", "## 定制策略", ""])
    if payload["top_risk"]["top_risk_level"] in ("reduce", "exit"):
        lines.append("- 顶部风险已压过新开仓计划，今日只输出持仓风控和反抽减压计划。")
    for plan in payload.get("plans", [])[:5]:
        mode_label = POSITION_MODE_LABELS.get(plan["position_mode"], plan["position_mode"])
        lines.extend(
            [
                f"### {plan['stock']} {plan['code']}",
                "",
                f"- 模型：{_label(plan['setup'], SETUP_LABELS)}",
                f"- 观察位：{plan['observation_zone']}。",
                f"- 入场触发：{'；'.join(plan['entry_trigger'])}",
                f"- 确认条件：{'；'.join(plan['confirmation'])}。",
                f"- 风险线：{'；'.join(plan['risk_line'])}",
                f"- 第一目标区：{plan['target_zone_1']}。",
                f"- 第二目标区：{plan['target_zone_2']}。",
                f"- 仓位模式：{mode_label}",
                f"- 失效处理：{plan['failure_action']}。",
                "",
            ]
        )

    lines.extend(["## 逃顶预警", ""])
    lines.append(
        f"- 风险等级：{_label(payload['top_risk']['top_risk_level'], TOP_RISK_LEVEL_LABELS)}；"
        f"动作：{_label(payload['top_risk']['required_action'], TOP_RISK_ACTION_LABELS)}"
    )
    for reason in payload["top_risk"].get("reason", []):
        lines.append(f"- 信号：{reason}")
    for item in payload["top_risk"].get("avoid_sectors", []):
        lines.append(f"- 规避板块：{item.get('name')}，原因：{item.get('reason')}")
    if payload.get("data_quality", {}).get("fetch_errors"):
        lines.extend(["", "## 数据缺口", ""])
        for item in payload["data_quality"]["fetch_errors"][:5]:
            lines.append(f"- {_fetch_error_text(item)}")
    lines.extend(["", "*本报告用于复盘、模型验证和纪律训练，不构成投资建议或收益承诺。*"])
    return "\n".join(lines)
