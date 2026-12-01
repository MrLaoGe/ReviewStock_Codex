from __future__ import annotations

import argparse
import json
import contextlib
import io
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .config import get_settings
from .market_crowding import get_crowding_overview
from .market_emotion import list_emotion_boards
from .market_monitor import get_current_composite_emotion_timeline, get_emotion_trend_stage, get_market_monitor_overview
from .paths import RUNTIME_DIR
from .theme_leadership import get_theme_calendar


STRATEGY_BLOCK_WORDS = (
    "策略",
    "建议",
    "买入",
    "卖出",
    "加仓",
    "减仓",
    "仓位",
    "预测",
    "机会",
    "风险评分",
    "推荐",
)


@dataclass(frozen=True)
class BotFactDigest:
    title: str
    markdown: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class DailyMarkdownDigest:
    title: str
    markdown: str
    payload: dict[str, Any]


def build_market_fact_digest(target_date: date | None = None) -> BotFactDigest:
    day = target_date or date.today()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        overview = get_market_monitor_overview()
    payload = {
        "date": day.isoformat(),
        "updated_at": overview.updated_at.isoformat(),
        "indexes": [_index_payload(item) for item in overview.indexes[:6]],
        "custom_boards": [_board_payload(item) for item in overview.custom_board_indexes[:8]],
        "heatmap": _heatmap_payload(overview.heatmap_summary),
        "breadth": _safe_mapping(overview.breadth),
        "capital_flow": _capital_payload(overview.capital_flow),
        "industry_rankings": {
            key: [_rank_payload(item) for item in value[:5]]
            for key, value in overview.industry_rankings.items()
            if key in {"strong", "weak", "amount"}
        },
        "stock_rankings": {
            key: [_rank_payload(item) for item in value[:5]]
            for key, value in overview.stock_rankings.items()
            if key in {"gainers", "losers", "amount"}
        },
        "data_status": [_status_payload(item) for item in overview.data_status],
    }
    title = f"小蟹市场事实摘要 {day.isoformat()}"
    return BotFactDigest(title=title, markdown=render_market_fact_markdown(title, payload), payload=payload)


def build_daily_market_markdown(target_date: date | None = None) -> DailyMarkdownDigest:
    day = target_date or date.today()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        overview = get_market_monitor_overview()
        crowding = _safe_get_crowding_overview()
        theme_calendar = _safe_get_theme_calendar(days=60, end_date=day.isoformat())
        emotion_trend = _safe_get_emotion_trend_stage(end_date=day.isoformat())
    risk = overview.risk_opportunity
    emotion = overview.emotion_summary or {}
    payload = {
        "date": day.isoformat(),
        "updated_at": overview.updated_at.isoformat(),
        "indexes": [_index_payload(item) for item in _selected_daily_indexes(overview.indexes)],
        "emotion": _emotion_payload(emotion),
        "index_emotions": _index_emotion_payload(emotion, emotion_trend=emotion_trend, end_date=day.isoformat()),
        "risk": _risk_payload(risk),
        "breadth": _breadth_payload(overview.breadth),
        "crowding": _crowding_payload(crowding),
        "theme_calendar": _theme_calendar_payload(theme_calendar, target_date=day.isoformat()),
    }
    title = f"摘要 {day.isoformat()}"
    return DailyMarkdownDigest(title=title, markdown=render_daily_market_markdown(payload), payload=payload)


def render_market_fact_markdown(title: str, payload: dict[str, Any]) -> str:
    lines = [
        f"### {title}",
        "",
        f"- 更新时间：{payload.get('updated_at', '')}",
        "- 内容范围：行情、宽度、热力图",
        "- 内容边界：仅事实摘要，无操作内容",
        "",
        "#### 指数",
    ]
    indexes = payload.get("indexes") or []
    lines.extend(_bullet_rows(indexes, "{name} {latest} ({change_pct})，成交额 {amount}"))
    heatmap = payload.get("heatmap") or {}
    if heatmap:
        lines.extend(
            [
                "",
                "#### 全市场热力图",
                f"- 股票数：{heatmap.get('stock_count', '-')}",
                f"- 涨/平/跌：{heatmap.get('advance_count', '-')}/{heatmap.get('flat_count', '-')}/{heatmap.get('decline_count', '-')}",
                f"- 涨停/跌停：{heatmap.get('limit_up_count', '-')}/{heatmap.get('limit_down_count', '-')}",
                f"- 成交额：{heatmap.get('turnover_amount', '-')}",
                f"- 数据类型：{heatmap.get('snapshot_type', '-')}",
            ]
        )
    breadth = payload.get("breadth") or {}
    if breadth:
        lines.extend(
            [
                "",
                "#### 市场宽度",
                f"- 覆盖股票：{breadth.get('priced_stock_count', breadth.get('stock_count', '-'))}/{breadth.get('stock_count', '-')}",
                f"- 涨/平/跌：{breadth.get('advance_count', '-')}/{breadth.get('flat_count', '-')}/{breadth.get('decline_count', '-')}",
                f"- 涨停/跌停：{breadth.get('limit_up_count', '-')}/{breadth.get('limit_down_count', '-')}",
                f"- 成交额：{breadth.get('turnover_amount', '-')}亿",
                f"- 较前值变化：{breadth.get('previous_turnover_delta', '-')}亿",
            ]
        )
    return _strip_strategy_text("\n".join(lines).strip())


def render_daily_market_markdown(payload: dict[str, Any]) -> str:
    index_emotions = payload.get("index_emotions") or []
    risk = payload.get("risk") or {}
    breadth = payload.get("breadth") or {}
    crowding = payload.get("crowding") or {}
    theme_calendar = payload.get("theme_calendar") or {}
    crowding_rows = crowding.get("top12") or []
    latest_calendar = theme_calendar.get("latest") or {}
    leaders = latest_calendar.get("leaders") or []
    laggards = latest_calendar.get("laggards") or []

    lines = [
        "## 一、宏观数据",
        "",
        f"数据时间：{_format_digest_time(payload.get('updated_at'))}",
        f"- 及格收益率：{_safe_display_signed_pct_value(breadth.get('pass_return_pct'))}",
        f"- 涨/平/跌：{breadth.get('advance_count', '-')}/{breadth.get('flat_count', '-')}/{breadth.get('decline_count', '-')}",
        "",
        "### 风险机遇与仓位",
        f"- 风险系数：{_safe_display_number(risk.get('risk_score'))}（{risk.get('risk_level', '-') }）",
        f"- 机遇指数：{_safe_display_number(risk.get('opportunity_score'))}（{risk.get('opportunity_level', '-') }）",
        f"- 模型建议仓位：{_safe_display_int(risk.get('recommended_position'))}%",
        "",
        "### 大盘拥挤度",
        f"- 全市场：{_safe_display_number(crowding.get('market_score'))}（{crowding.get('market_level', '-') }，{crowding.get('market_side', '-') }，{crowding.get('market_trend', '-') }）",
        f"- 覆盖率：{_safe_display_number(crowding.get('market_coverage'))} / 因子覆盖：{_safe_display_number(crowding.get('market_factor_coverage'))}",
        "",
        "## 二、指数情绪",
    ]
    lines.extend(_index_emotion_compact_table(index_emotions))
    lines.extend(
        [
            "",
            "## 三、拥挤度前5",
        ]
    )
    lines.extend(_crowding_top12_table(crowding_rows, limit=5))
    lines.extend(
        [
            "",
            "## 四、领跌领涨",
            "",
        ]
    )
    lines.extend(_theme_calendar_table(leaders, laggards))
    return "\n".join(lines).strip()


def _index_payload(item: Any) -> dict[str, Any]:
    return {
        "code": item.code,
        "name": item.name,
        "latest": _fmt_number(item.latest),
        "change_pct": _fmt_pct(item.change_pct),
        "amount": _fmt_yi(item.amount),
        "updated_at": str(item.updated_at or ""),
        "source": item.source,
        "status": item.status,
    }


def _selected_daily_indexes(rows: list[Any]) -> list[Any]:
    wanted = ("000001.SH", "399006.SZ", "000680.SH")
    by_code = {str(getattr(item, "code", "")): item for item in rows}
    return [by_code[code] for code in wanted if code in by_code]


def _emotion_payload(raw: dict[str, Any]) -> dict[str, Any]:
    latest = raw.get("composite_latest") if isinstance(raw, dict) else None
    previous = raw.get("composite_previous") if isinstance(raw, dict) else None
    latest_score = _safe_int(latest.get("score")) if isinstance(latest, dict) else None
    previous_score = _safe_int(previous.get("score")) if isinstance(previous, dict) else None
    delta = None
    if latest_score is not None and previous_score is not None:
        delta = latest_score - previous_score
    return {
        "score": latest_score,
        "level": str(latest.get("level") or "-") if isinstance(latest, dict) else "-",
        "delta": delta,
    }


def _index_emotion_payload(
    raw: dict[str, Any],
    emotion_trend: Any | None = None,
    end_date: str | None = None,
) -> list[dict[str, Any]]:
    latest = raw.get("composite_latest") if isinstance(raw, dict) else None
    component_scores = latest.get("component_scores") if isinstance(latest, dict) else {}
    component_scores = component_scores if isinstance(component_scores, dict) else {}
    composite_timeline = _safe_emotion_points(lambda: get_current_composite_emotion_timeline(end=end_date))
    board_map = {
        board.index_id: board
        for board in _safe_emotion_boards(end_date=end_date)
        if getattr(board, "index_id", None)
    }
    trend_components = {
        getattr(component, "index_id", ""): component
        for component in list(getattr(emotion_trend, "components", []) or [])
        if getattr(component, "index_id", None)
    }
    composite_thresholds = _emotion_thresholds(composite_timeline)
    rows = [
        {
            "label": "综合",
            "emotion_score": _coalesce_number(_latest_emotion_score(composite_timeline), latest.get("score") if isinstance(latest, dict) else None),
            "emotion_judgment": _emotion_judgment(
                _coalesce_number(_latest_emotion_score(composite_timeline), latest.get("score") if isinstance(latest, dict) else None),
                getattr(emotion_trend, "stage", "数据不足"),
            ),
            "emotion_delta": _coalesce_number(_emotion_delta(composite_timeline), _emotion_payload(raw).get("delta")),
            "opportunity_score": composite_thresholds.get("opportunity"),
            "risk_score": composite_thresholds.get("risk"),
        }
    ]
    for label, component_key in (
        ("上证", "shanghai"),
        ("创业", "chinext"),
        ("科创", "star50"),
    ):
        board = board_map.get(component_key)
        timeline = list(getattr(board, "timeline", []) or []) if board else []
        thresholds = _emotion_thresholds(timeline)
        component_trend = trend_components.get(component_key)
        rows.append(
            {
                "label": label,
                "emotion_score": _coalesce_number(_latest_emotion_score(timeline), component_scores.get(component_key)),
                "emotion_judgment": _emotion_judgment(
                    _coalesce_number(_latest_emotion_score(timeline), component_scores.get(component_key)),
                    _emotion_direction_stage(getattr(component_trend, "direction", None)),
                ),
                "emotion_delta": _emotion_delta(timeline),
                "opportunity_score": thresholds.get("opportunity"),
                "risk_score": thresholds.get("risk"),
            }
        )
    return rows


def _safe_emotion_boards(end_date: str | None = None) -> list[Any]:
    try:
        return list_emotion_boards(end=end_date, limit=365)
    except Exception:
        return []


def _safe_emotion_points(loader: Any) -> list[Any]:
    try:
        return list(loader())
    except Exception:
        return []


def _latest_emotion_score(points: list[Any]) -> int | None:
    if not points:
        return None
    return _safe_int(getattr(points[-1], "score", None))


def _emotion_delta(points: list[Any]) -> int | None:
    if len(points) < 2:
        return None
    latest_score = _safe_int(getattr(points[-1], "score", None))
    previous_score = _safe_int(getattr(points[-2], "score", None))
    if latest_score is None or previous_score is None:
        return None
    return latest_score - previous_score


def _emotion_thresholds(points: list[Any]) -> dict[str, int | None]:
    recent_scores = [
        max(0, min(100, score))
        for point in points[-365:]
        if (score := _safe_int(getattr(point, "score", None))) is not None
    ]
    if not recent_scores:
        return {"opportunity": None, "risk": None}
    highest = max(recent_scores)
    lowest = min(recent_scores)
    cold_tail = _emotion_percentile(recent_scores, 0.1)
    opportunity = _round_half_up(lowest * 0.45 + cold_tail * 0.55)
    return {
        "opportunity": min(max(opportunity, 20), 38),
        "risk": _average_scores(_collect_extreme_window_scores(recent_scores, highest)),
    }


def _emotion_percentile(values: list[int], percentile: float) -> int:
    if not values:
        return 0
    ordered = sorted(max(0, min(100, value)) for value in values)
    index = min(len(ordered) - 1, max(0, int(len(ordered) * percentile + 0.999999) - 1))
    return _round_half_up(ordered[index])


def _collect_extreme_window_scores(scores: list[int], target_score: int) -> list[int]:
    selected: dict[str, int] = {}
    for index, score in enumerate(scores):
        if score != target_score:
            continue
        start = max(index - 5, 0)
        end = min(index + 5, len(scores) - 1)
        for cursor in range(start, end + 1):
            selected[f"{cursor}"] = scores[cursor]
    return list(selected.values())


def _average_scores(scores: list[int]) -> int:
    if not scores:
        return 0
    return _round_half_up(sum(max(0, min(100, score)) for score in scores) / len(scores))


def _round_half_up(value: float | int) -> int:
    return int(float(value) + 0.5)


def _coalesce_number(*values: Any) -> int | float | None:
    for value in values:
        number = _safe_number(value)
        if number is not None:
            return number
    return None


def _emotion_judgment(score_value: Any, trend_stage: Any) -> str:
    score = _safe_int(score_value)
    if score is None:
        return "-"
    stage = str(trend_stage or "数据不足")
    return f"{_emotion_mood_text(score)}·{stage}"


def _emotion_mood_text(score: int) -> str:
    if score >= 75:
        return "过热"
    if score >= 60:
        return "强势"
    if score >= 50:
        return "修复"
    if score >= 30:
        return "分歧"
    return "冰点"


def _emotion_direction_stage(direction: Any) -> str:
    if direction == "上涨":
        return "升温"
    if direction == "下降":
        return "降温"
    if direction == "不动":
        return "震荡"
    return "数据不足"


def _safe_get_emotion_trend_stage(end_date: str | None = None) -> Any | None:
    try:
        return get_emotion_trend_stage(end=end_date)
    except Exception:
        return None


def _risk_payload(risk: Any) -> dict[str, Any]:
    if risk is None:
        return {}
    return {
        "risk_score": _safe_number(getattr(risk, "risk_score", None)),
        "risk_level": getattr(risk, "risk_level", "-"),
        "opportunity_score": _safe_number(getattr(risk, "opportunity_score", None)),
        "opportunity_level": getattr(risk, "opportunity_level", "-"),
        "market_stage": getattr(risk, "market_stage", "-"),
        "recommended_position": getattr(risk, "recommended_position", None),
        "own_capital_position": getattr(risk, "own_capital_position", None),
        "financing_position": getattr(risk, "financing_position", None),
        "current_own_capital_position": getattr(risk, "current_own_capital_position", None),
        "current_financing_position": getattr(risk, "current_financing_position", None),
        "current_total_position": getattr(risk, "current_total_position", None),
        "current_position_note": getattr(risk, "current_position_note", None),
        "position_gap": getattr(risk, "position_gap", None),
    }


def _crowding_payload(raw: dict[str, Any]) -> dict[str, Any]:
    market = raw.get("market") or {}
    rows = []
    for section, label in (("industry_rankings", "行业"), ("concept_rankings", "概念")):
        for item in raw.get(section) or []:
            rows.append(
                {
                    "kind": label,
                    "name": item.get("scope_name", "-"),
                    "score": item.get("score"),
                    "level": item.get("level", "-"),
                    "side": item.get("side", "-"),
                    "trend": item.get("trend", "-"),
                }
            )
    rows.sort(key=lambda item: float(item["score"]) if item["score"] is not None else -1, reverse=True)
    return {
        "market_score": market.get("score"),
        "market_level": market.get("level", "-"),
        "market_side": market.get("side", "-"),
        "market_trend": market.get("trend", "-"),
        "market_coverage": market.get("coverage"),
        "market_factor_coverage": market.get("factor_coverage"),
        "top12": rows[:12],
    }


def _breadth_payload(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    return {
        "advance_count": raw.get("advance_count"),
        "flat_count": raw.get("flat_count"),
        "decline_count": raw.get("decline_count"),
        "stock_count": raw.get("stock_count"),
        "priced_stock_count": raw.get("priced_stock_count", raw.get("stock_count")),
        "pass_return_pct": raw.get("pass_return_pct"),
        "pass_return_status": raw.get("pass_return_status") or "数据不足",
        "pass_return_coverage": raw.get("pass_return_coverage"),
        "pass_return_is_stale": bool(raw.get("pass_return_is_stale")),
        "pass_return_updated_at": raw.get("pass_return_updated_at") or raw.get("updated_at"),
    }


def _theme_calendar_payload(raw: dict[str, Any], target_date: str | None = None) -> dict[str, Any]:
    days = raw.get("days") or []
    latest = {}
    if target_date:
        latest = next((item for item in days if str(item.get("trade_date") or "") == target_date), {})
    elif days:
        latest = days[-1]
    return {
        "latest": {
            "trade_date": latest.get("trade_date", "-"),
            "leaders": [_theme_rank_payload(item) for item in (latest.get("leaders") or [])[:5]],
            "laggards": [_theme_rank_payload(item) for item in (latest.get("laggards") or [])[:5]],
        }
    }


def _theme_rank_payload(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": item.get("theme_name", "-"),
        "rank": item.get("rank", "-"),
        "score": item.get("score", "-"),
        "change_pct": item.get("change_pct", "-"),
    }


def _crowding_top12_table(rows: list[dict[str, Any]], limit: int = 12) -> list[str]:
    if not rows:
        return ["- 暂无可用数据"]
    lines: list[str] = [
        "| 排名 | 类型 | 名称 | 分数 | 拥挤状态 | 方向 | 趋势 |",
        "|---:|---|---|---:|---|---|---|",
    ]
    for idx, row in enumerate(rows[:limit], start=1):
        lines.append(
            f"| {idx} | {_md_cell(row.get('kind', '-'))} | {_md_cell(row.get('name', '-'))} | "
            f"{_safe_display_number(row.get('score'))} | "
            f"{_md_cell(row.get('level', '-'))} | {_md_cell(row.get('side', '-'))} | {_md_cell(row.get('trend', '-'))} |"
        )
    return lines


def _index_emotion_compact_table(rows: list[dict[str, Any]]) -> list[str]:
    if not rows:
        return ["- 暂无可用数据"]
    lines: list[str] = [
        "| 指标 | 情绪值 | 变化 | 机遇值 | 风险值 |",
        "|---|:---:|:---:|:---:|:---:|",
    ]
    for item in rows:
        delta = item.get("emotion_delta")
        lines.append(
            f"| {_md_cell(item.get('label') or '-')} | {_safe_display_number(item.get('emotion_score'))} | "
            f"{_safe_signed_int(delta) if delta is not None else '-'} | "
            f"{_safe_display_number(item.get('opportunity_score'))} | {_safe_display_number(item.get('risk_score'))} |"
        )
    return lines


def _index_emotion_table(rows: list[dict[str, Any]]) -> list[str]:
    if not rows:
        return ["- 暂无可用数据"]
    lines: list[str] = [
        "| 指标 | 情绪值 | 判断 | 变化 | 机遇值 | 风险值 |",
        "|---|---:|---|---:|---:|---:|",
    ]
    for item in rows:
        label = item.get("label") or "-"
        delta = item.get("emotion_delta")
        lines.append(
            f"| {_md_cell(label)} | {_safe_display_number(item.get('emotion_score'))} | "
            f"{_md_cell(item.get('emotion_judgment', '-'))} | "
            f"{_safe_signed_int(delta) if delta is not None else '-'} | "
            f"{_safe_display_number(item.get('opportunity_score'))} | {_safe_display_number(item.get('risk_score'))} |"
        )
    return lines


def _theme_calendar_table(leaders: list[dict[str, Any]], laggards: list[dict[str, Any]]) -> list[str]:
    leader_rows = leaders[:5]
    laggard_rows = laggards[:5]
    row_count = max(len(leader_rows), len(laggard_rows))
    if row_count == 0:
        return ["- 暂无可用数据"]
    lines = [
        "| 领涨排名 | 领涨主题 | 领涨分数 | 领涨涨跌幅 | 领跌排名 | 领跌主题 | 领跌分数 | 领跌涨跌幅 |",
        "|---:|---|---:|---:|---:|---|---:|---:|",
    ]
    for index in range(row_count):
        leader = leader_rows[index] if index < len(leader_rows) else {}
        laggard = laggard_rows[index] if index < len(laggard_rows) else {}
        lines.append(
            f"| {leader.get('rank', '-')} | {_md_cell(leader.get('name', '-'))} | "
            f"{_safe_display_number(leader.get('score'))} | {_safe_display_pct_value(leader.get('change_pct'))} | "
            f"{laggard.get('rank', '-')} | {_md_cell(laggard.get('name', '-'))} | "
            f"{_safe_display_number(laggard.get('score'))} | {_safe_display_pct_value(laggard.get('change_pct'))} |"
        )
    return lines


def _md_cell(value: Any) -> str:
    return str(value if value not in (None, "") else "-").replace("|", "\\|")


def _safe_display_pct_value(value: Any) -> str:
    if value in (None, ""):
        return "-"
    return f"{_safe_display_number(value)}%"


def _safe_display_signed_pct_value(value: Any) -> str:
    try:
        return f"{float(value):+.2f}%"
    except (TypeError, ValueError):
        return "-"


def _format_digest_time(value: Any) -> str:
    if value in (None, ""):
        return "-"
    text = str(value).strip()
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return text[:16].replace("T", " ")


def _safe_get_crowding_overview() -> dict[str, Any]:
    try:
        return get_crowding_overview()
    except Exception:
        payload = _fetch_backend_json("/api/crowding/overview")
        if payload:
            return payload
        snapshot = _read_json(RUNTIME_DIR / "market_crowding" / "snapshots" / "estimate-latest.json")
        if snapshot:
            return snapshot
        return _read_json(RUNTIME_DIR / "market_crowding" / "snapshots" / "official-latest.json") or {}


def _safe_get_theme_calendar(days: int, end_date: str | None = None) -> dict[str, Any]:
    try:
        return get_theme_calendar(days=days, end_date=end_date)
    except Exception:
        suffix = f"&end_date={end_date}" if end_date else ""
        return _fetch_backend_json(f"/api/theme-calendar?days={days}{suffix}") or {}


def _fetch_backend_json(path: str) -> dict[str, Any]:
    try:
        server = get_settings().server
        url = f"http://{server.host}:{server.port}{path}"
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=5) as response:
            body = response.read().decode("utf-8-sig", errors="replace")
        payload = json.loads(body)
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError, urllib.error.URLError, urllib.error.HTTPError):
        return {}


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError):
        return {}


def _safe_number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _safe_display_number(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "-"
    if abs(number) >= 10:
        return f"{number:.0f}"
    return f"{number:.2f}"


def _safe_display_int(value: Any) -> str:
    try:
        return f"{float(value):.0f}"
    except (TypeError, ValueError):
        return "-"


def _safe_signed_int(value: Any) -> str:
    try:
        return f"{float(value):+.0f}"
    except (TypeError, ValueError):
        return "-"


def _board_payload(item: Any) -> dict[str, Any]:
    return {
        "code": item.code,
        "name": item.name,
        "change_pct": _fmt_pct(item.change_pct),
        "amount": _fmt_yi(item.amount),
        "advance_count": item.advance_count,
        "decline_count": item.decline_count,
        "breadth_ratio": _fmt_pct(item.breadth_ratio),
        "heat_score": _fmt_number(item.heat_score),
        "status": item.status,
    }


def _rank_payload(item: Any) -> dict[str, Any]:
    return {
        "code": item.code,
        "name": item.name,
        "value": _fmt_number(item.value),
        "change_pct": _fmt_pct(getattr(item, "change_pct", None)),
        "amount": _fmt_yi(getattr(item, "amount", None)),
    }


def _heatmap_payload(raw: dict[str, Any]) -> dict[str, Any]:
    payload = dict(raw or {})
    if "turnover_amount" in payload:
        payload["turnover_amount"] = _fmt_yi(payload.get("turnover_amount"))
    return payload


def _status_payload(item: Any) -> dict[str, Any]:
    return {
        "name": item.name,
        "status": item.status,
        "source": item.source,
        "confidence": item.confidence,
    }


def _capital_payload(raw: Any) -> Any:
    if isinstance(raw, list):
        rows = []
        for item in raw[:5]:
            if not isinstance(item, dict):
                continue
            row = dict(item)
            if "main_net_inflow" in row:
                row["main_net_inflow"] = _fmt_yi(row.get("main_net_inflow"))
            if "net_inflow" in row:
                row["net_inflow"] = _fmt_yi(row.get("net_inflow"))
            rows.append(row)
        return rows
    if isinstance(raw, dict):
        compact = dict(raw)
        for key in ("main_net_inflow", "super_large_net_inflow", "large_net_inflow"):
            if key in compact:
                compact[key] = _fmt_yi(compact.get(key))
        return compact
    return None


def _safe_mapping(raw: Any) -> dict[str, Any]:
    return dict(raw) if isinstance(raw, dict) else {}


def _bullet_rows(rows: list[dict[str, Any]], template: str) -> list[str]:
    result = []
    for row in rows:
        try:
            result.append("- " + template.format(**row))
        except KeyError:
            continue
    return result or ["- 暂无可用数据"]


def _name_value_rows(rows: list[dict[str, Any]], key: str) -> list[str]:
    return [f"{row.get('name', '-')}{row.get('code', '')} {row.get(key, '-')}" for row in rows]


def _capital_lines(raw: Any) -> list[str]:
    if isinstance(raw, list):
        rows = []
        for item in raw[:5]:
            if isinstance(item, dict):
                name = item.get("name") or item.get("board_name") or item.get("category") or "-"
                value = item.get("main_net_inflow") or item.get("net_inflow") or item.get("value") or "-"
                rows.append(f"- {name}：{value}")
        return rows or ["- 暂无可用数据"]
    if isinstance(raw, dict):
        return [f"- {key}：{value}" for key, value in list(raw.items())[:5]]
    return ["- 暂无可用数据"]


def _fmt_number(value: Any) -> str:
    try:
        return f"{float(value):.2f}"
    except (TypeError, ValueError):
        return "-"


def _fmt_pct(value: Any) -> str:
    try:
        return f"{float(value):+.2f}%"
    except (TypeError, ValueError):
        return "-"


def _fmt_yi(value: Any) -> str:
    try:
        return f"{float(value) / 100000000:.2f}亿"
    except (TypeError, ValueError):
        return "-"


def _strip_strategy_text(text: str) -> str:
    lines = []
    for line in text.splitlines():
        if any(word in line for word in STRATEGY_BLOCK_WORDS):
            if "边界" in line:
                lines.append(line)
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def main() -> None:
    parser = argparse.ArgumentParser(description="Build reusable bot fact digest")
    parser.add_argument("--date", default="")
    parser.add_argument("--mode", choices=["facts", "daily"], default="facts")
    parser.add_argument("--output", default="")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    target_date = datetime.strptime(args.date, "%Y-%m-%d").date() if args.date else None
    digest = build_market_fact_digest(target_date) if args.mode == "facts" else build_daily_market_markdown(target_date)
    if args.json:
        print(json.dumps(digest.payload, ensure_ascii=False, indent=2))
    else:
        print(digest.markdown)
    if args.output:
        Path(args.output).write_text(digest.markdown, encoding="utf-8")


if __name__ == "__main__":
    main()

