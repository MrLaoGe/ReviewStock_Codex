from __future__ import annotations

import html
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from .contracts import (
    StrategyHypothesis,
    StrategyReportDataQuality,
    StrategyReportDocument,
    StrategyReportGeneration,
    StrategyReportSection,
)
from .data_sources import get_data_source_router
from .market_events import load_market_event_calendar
from .market_monitor import get_market_monitor_overview
from .news_radar import get_news_radar
from .paths import APP_ROOT, WORKSPACE
from .premarket_forecast import (
    RUN_MODE_0850,
    TZ,
    build_evidence_snapshot,
    build_premarket_forecast,
    build_unavailable_evidence,
    forecast_cutoff,
    settle_premarket_forecast_payload,
)


REPORT_ROOT = WORKSPACE / "outputs" / "strategy_reports"
STAGE_LABELS = {
    "premarket": "盘前决策报告",
    "intraday": "盘中验证报告",
    "postmarket": "盘后复盘报告",
}
VALID_SNAPSHOTS = {
    "premarket": {"0850", "premarket"},
    "intraday": {"1000", "1130", "1400"},
    "postmarket": {"draft", "final"},
}
INTRADAY_STATUS = {"未触发", "初步确认", "部分确认", "已确认", "已失效", "数据不足"}
POSTMARKET_RESULTS = {"命中", "部分命中", "未命中", "未触发", "无法验证"}
FAILURE_TAGS = {
    "高估外围映射",
    "低估情绪风险",
    "主线识别滞后",
    "把轮动误判为主线",
    "有资金但无有效承接",
    "数据缺失",
    "触发条件不清晰",
    "失效条件设置过宽",
}
ROTATION_STRONG_LINE = 70.0
ROTATION_WEAK_LINE = 30.0
ROTATION_SCORE_WEIGHTS = {
    "相对收益": 0.30,
    "板块宽度": 0.25,
    "资金流": 0.20,
    "量价结构": 0.15,
    "龙头中军同步": 0.10,
}
KEY_SECTOR_MARKET_BASKETS = {
    "机器人": ("BK1408",),
    "消费": ("BK1239", "BK1213", "BK1280", "BK1282"),
    "金融": ("BK0475", "BK0473", "BK0474"),
}


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _number(value: Any) -> float | None:
    try:
        if value in (None, ""):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _unique(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(item.strip() for item in items if str(item).strip()))


def _normalize_date(value: str | None) -> str:
    candidate = value or date.today().isoformat()
    return date.fromisoformat(candidate).isoformat()


def _previous_trading_date(trading_date: str) -> str:
    try:
        import exchange_calendars as xcals

        session = xcals.get_calendar("XSHG").previous_session(trading_date)
        return session.date().isoformat()
    except Exception:  # noqa: BLE001 - deterministic weekday fallback keeps the report available
        candidate = date.fromisoformat(trading_date) - timedelta(days=1)
        while candidate.weekday() >= 5:
            candidate -= timedelta(days=1)
        return candidate.isoformat()


def overnight_window(trading_date: str) -> dict[str, str]:
    previous_date = _previous_trading_date(trading_date)
    return {
        "timezone": "Asia/Shanghai",
        "start": f"{previous_date} 15:00",
        "end": f"{trading_date} 08:30",
        "label": f"{previous_date} 15:00 至 {trading_date} 08:30",
    }


def classify_rotation_score(score: float | int | None) -> str:
    value = _number(score)
    if value is None:
        return "数据不足"
    if value >= ROTATION_STRONG_LINE:
        return "强"
    if value <= ROTATION_WEAK_LINE:
        return "弱"
    return "中性"


def qualify_rotation_board(
    *,
    score: float | int | None,
    relative_return_pct: float | int | None,
    breadth_pct: float | int | None,
    confirmations: int = 0,
    valid_factors: int = 5,
    breadth_change_pct: float | int | None = None,
    flow_confirmed: bool = False,
    core_confirmed: bool = False,
) -> str:
    if valid_factors < 3:
        return "数据不足"
    score_class = classify_rotation_score(score)
    relative_return = _number(relative_return_pct)
    breadth = _number(breadth_pct)
    breadth_change = _number(breadth_change_pct)
    if relative_return is None or breadth is None:
        return "数据不足"
    broad_strength = relative_return >= 0.8 and breadth >= 60 and confirmations >= 1
    emerging_strength = (
        relative_return >= 2.0
        and breadth >= 35
        and confirmations >= 2
        and flow_confirmed
        and core_confirmed
    )
    if score_class == "强" and (broad_strength or emerging_strength):
        return "强"
    broad_weakness = relative_return <= -0.8 and breadth <= 40 and confirmations >= 1
    emerging_weakness = (
        relative_return <= -0.8
        and breadth <= 65
        and confirmations >= 2
        and (
            (breadth_change is not None and breadth_change <= -20)
            or (flow_confirmed and core_confirmed)
        )
    )
    if score_class == "弱" and (broad_weakness or emerging_weakness):
        return "弱"
    return "中性"


def normalize_stage_snapshot(stage: str, snapshot: str | None = None) -> tuple[str, str]:
    normalized_stage = stage.strip().lower()
    if normalized_stage not in STAGE_LABELS:
        raise ValueError(f"未知报告阶段：{stage}")
    default_snapshot = {"premarket": "0850", "intraday": "1130", "postmarket": "final"}[normalized_stage]
    normalized_snapshot = (snapshot or default_snapshot).replace(":", "").replace("-", "").lower()
    if normalized_snapshot not in VALID_SNAPSHOTS[normalized_stage]:
        allowed = "、".join(sorted(VALID_SNAPSHOTS[normalized_stage]))
        raise ValueError(f"{normalized_stage} 不支持快照 {normalized_snapshot}，可用值：{allowed}")
    return normalized_stage, normalized_snapshot


def collect_strategy_report_context(stage: str = "premarket", trading_date: str | None = None) -> dict[str, Any]:
    context: dict[str, Any] = {"monitor": {}, "news": {}, "market_events": {}, "stock_pool": {}, "dragon_tiger": {}, "daily_review": {}, "errors": []}
    try:
        context["monitor"] = get_market_monitor_overview().model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001 - a report must survive partial data failure
        context["errors"].append(f"市场监控读取失败：{type(exc).__name__}")
    try:
        context["news"] = get_news_radar(limit=40, force_no_sync=True).model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        context["errors"].append(f"新闻雷达读取失败：{type(exc).__name__}")
    if stage == "premarket":
        try:
            context["market_events"] = load_market_event_calendar(as_of=trading_date).model_dump(mode="json")
        except Exception as exc:  # noqa: BLE001
            context["errors"].append(f"近期大事件读取失败：{type(exc).__name__}")
        try:
            report_date = _normalize_date(trading_date)
            previous_date = _previous_trading_date(report_date)
            router = get_data_source_router()
            requested = {
                code: sector
                for sector, codes in KEY_SECTOR_MARKET_BASKETS.items()
                for code in codes
            }
            rows_by_sector: dict[str, list[dict[str, Any]]] = {name: [] for name in KEY_SECTOR_MARKET_BASKETS}
            now = datetime.now(TZ)
            before_auction = date.fromisoformat(report_date) == now.date() and now <= forecast_cutoff(report_date) + timedelta(minutes=25)
            if before_auction:
                for category in ("industry", "concept"):
                    board_rows, source, _cached, _age, _payload = router.eastmoney.board_list(category, ttl_seconds=300)
                    for row in board_rows:
                        code = str(row.get("f12") or "").strip().upper()
                        change_pct = _number(row.get("f3"))
                        if code not in requested or change_pct is None:
                            continue
                        rows_by_sector[requested[code]].append({
                            "code": code,
                            "name": str(row.get("f14") or code),
                            "trading_date": previous_date,
                            "change_pct": change_pct,
                            "source": f"{source}（盘前上一收盘）",
                        })
            missing_codes = {
                code: sector
                for code, sector in requested.items()
                if not any(item.get("code") == code for item in rows_by_sector[sector])
            }
            if missing_codes:
                with ThreadPoolExecutor(max_workers=len(missing_codes)) as executor:
                    futures = {
                        executor.submit(router.eastmoney.board_daily_quote, code, previous_date): (sector, code)
                        for code, sector in missing_codes.items()
                    }
                    for future in as_completed(futures):
                        sector, _code = futures[future]
                        try:
                            row, source, _cached, _age, _payload = future.result()
                        except Exception:  # noqa: BLE001 - one failed board must not discard the rest of the basket
                            continue
                        if row:
                            rows_by_sector[sector].append({**row, "source": source})
            context["key_sector_market"] = {
                name: rows for name, rows in rows_by_sector.items() if rows
            }
        except Exception as exc:  # noqa: BLE001
            context["errors"].append(f"重点方向上一交易日行情读取失败：{type(exc).__name__}")
    try:
        router = get_data_source_router()
        context["stock_pool"] = router.get("stock_pool").model_dump(mode="json")
    except Exception as exc:  # noqa: BLE001
        context["errors"].append(f"股票池读取失败：{type(exc).__name__}")
    if stage == "postmarket":
        try:
            context["dragon_tiger"] = get_data_source_router().get("dragon_tiger").model_dump(mode="json")
        except Exception as exc:  # noqa: BLE001
            context["errors"].append(f"龙虎榜读取失败：{type(exc).__name__}")
    if stage == "postmarket" and trading_date:
        review_path = WORKSPACE / "outputs" / "daily_reviews" / f"{trading_date}_a_share_review.md"
        if review_path.exists():
            try:
                review_text = review_path.read_text(encoding="utf-8-sig", errors="replace")
                context["daily_review"] = {
                    "path": review_path.relative_to(APP_ROOT).as_posix(),
                    "summary": _summary_text(review_text),
                }
            except OSError as exc:
                context["errors"].append(f"同日详细复盘读取失败：{type(exc).__name__}")
    return context


def _summary_text(text: str, limit: int = 220) -> str:
    items = []
    for line in text.splitlines():
        stripped = line.strip().strip("|")
        if not stripped or stripped.startswith("#") or stripped.startswith("---"):
            continue
        items.append(stripped)
        if len(" ".join(items)) >= limit:
            break
    return " ".join(items)[:limit]


def _emotion_score(monitor: dict[str, Any]) -> float | None:
    emotion = _as_dict(monitor.get("emotion_summary"))
    composite = _as_dict(emotion.get("composite_latest"))
    latest = _as_dict(emotion.get("latest"))
    return _number(composite.get("score")) or _number(latest.get("score"))


def _market_tone(score: float | None, breadth: dict[str, Any]) -> str:
    advance = _number(breadth.get("advance_count")) or 0
    decline = _number(breadth.get("decline_count")) or 0
    if score is not None and score >= 75:
        return "风险偏热"
    if advance > decline * 1.25:
        return "进攻"
    if decline > advance * 1.25:
        return "防守"
    if score is not None and score < 30:
        return "冰点观察"
    return "均衡分歧"


def _industry_rows(monitor: dict[str, Any], key: str, limit: int = 5) -> list[dict[str, Any]]:
    rankings = _as_dict(monitor.get("industry_rankings"))
    rows = []
    for item in _as_list(rankings.get(key))[:limit]:
        row = _as_dict(item)
        rows.append({
            "方向": str(row.get("name") or "未知"),
            "涨跌幅": row.get("change_pct"),
            "成交额": row.get("amount"),
            "样本": str(row.get("extra") or ""),
        })
    return rows


def _news_rows(news: dict[str, Any], limit: int = 8) -> list[dict[str, Any]]:
    rows = []
    for item in _as_list(news.get("events"))[:limit]:
        event = _as_dict(item)
        insight = _as_dict(event.get("insight"))
        rows.append({
            "事件": str(event.get("title") or "")[:100],
            "类型": str(event.get("type") or ""),
            "方向": str(event.get("sentiment") or "中性"),
            "板块/股票": "、".join([*_as_list(event.get("related_sectors")), *_as_list(event.get("related_codes"))])[:80],
            "优先级": insight.get("priority_score", 0),
            "验证条件": "；".join(_as_list(insight.get("watch_conditions"))[:2]),
        })
    return rows


def _stock_rows(stock_pool: dict[str, Any], limit: int = 12) -> list[dict[str, Any]]:
    rows = []
    for item in _as_list(stock_pool.get("data"))[:limit]:
        row = _as_dict(item)
        rows.append({
            "股票": str(row.get("name") or row.get("notes") or "待识别")[:36],
            "代码": str(row.get("code") or ""),
            "分组": str(row.get("pool") or row.get("sheet") or ""),
            "观察条件": "结合所属板块、成交承接和关键结构验证",
            "风险条件": "弱于板块且量价结构转弱时降低关注",
        })
    return rows


def _dragon_tiger_rows(context: dict[str, Any], limit: int = 10) -> list[dict[str, Any]]:
    rows = []
    for item in _as_list(_as_dict(context.get("dragon_tiger")).get("data"))[:limit]:
        row = _as_dict(item)
        rows.append({
            "事件": f"{row.get('name') or '未知股票'} {row.get('code') or ''}".strip(),
            "类型": "龙虎榜",
            "方向": "资金行为",
            "板块/股票": str(row.get("code") or ""),
            "优先级": "复盘证据",
            "验证条件": str(row.get("reason") or "结合净额、上榜原因和次日承接验证")[:100],
        })
    return rows


def _index_items(monitor: dict[str, Any]) -> list[str]:
    items = []
    for index in _as_list(monitor.get("indexes"))[:5]:
        row = _as_dict(index)
        latest = row.get("latest")
        change = row.get("change_pct")
        if latest is None and change is None:
            continue
        items.append(f"{row.get('name') or row.get('code')}：{latest if latest is not None else '--'}，{change if change is not None else '--'}%")
    return items


def assess_data_quality(context: dict[str, Any]) -> StrategyReportDataQuality:
    monitor = _as_dict(context.get("monitor"))
    news = _as_dict(context.get("news"))
    stock_pool = _as_dict(context.get("stock_pool"))
    missing: list[str] = []
    warnings: list[str] = [str(item) for item in _as_list(context.get("errors"))]
    sources: list[str] = []
    fallback = False

    if not monitor:
        missing.append("市场监控")
    for status in _as_list(monitor.get("data_status")):
        row = _as_dict(status)
        source = str(row.get("source") or "")
        if source:
            sources.append(source)
        state = str(row.get("status") or "")
        if state in {"不可用", "失败", "error"}:
            missing.append(str(row.get("name") or row.get("data_id") or "未知市场数据"))
        if row.get("cache_hit") or state in {"过期", "fallback"}:
            fallback = True
        warnings.extend(str(item) for item in _as_list(row.get("warnings")))

    news_state = str(news.get("source_state") or "empty")
    if news_state in {"empty", "error"}:
        missing.append("新闻情报")
    if news_state == "fallback":
        fallback = True
    if news.get("source_message"):
        warnings.append(str(news["source_message"]))
    if stock_pool.get("source"):
        sources.append(str(stock_pool["source"]))
    if str(stock_pool.get("status") or "不可用") == "不可用":
        missing.append("股票池")

    missing = _unique(missing)
    if len(missing) >= 3 and not monitor:
        state, confidence = "不可用", "低"
    elif missing:
        state, confidence = "部分可用", "低" if len(missing) >= 2 else "中"
    elif fallback:
        state, confidence = "缓存回退", "中"
    else:
        state, confidence = "完整", "高"
    return StrategyReportDataQuality(
        state=state,
        confidence=confidence,
        missing=missing,
        warnings=_unique(warnings)[:20],
        sources=_unique(sources)[:20],
    )


def _base_hypotheses(context: dict[str, Any]) -> list[StrategyHypothesis]:
    monitor = _as_dict(context.get("monitor"))
    breadth = _as_dict(monitor.get("breadth"))
    score = _emotion_score(monitor)
    strong = _industry_rows(monitor, "strong", 1)
    core = str(strong[0].get("方向")) if strong else "当前领先板块"
    news_summary = _as_dict(_as_dict(context.get("news")).get("summary"))
    high_news = int(_number(news_summary.get("high_priority_events")) or 0)
    return [
        StrategyHypothesis(
            id="P1",
            statement="市场宽度与主要指数形成同向确认",
            trigger_conditions=["上涨家数持续高于下跌家数", "主要指数多数维持正向"],
            validation_metrics=["上涨/下跌家数", "主要指数涨跌幅", "成交额"],
            invalid_conditions=["指数上涨但下跌家数显著占优", "成交承接持续不足"],
            weight=3,
            confidence="中" if breadth else "低",
        ),
        StrategyHypothesis(
            id="P2",
            statement=f"{core}保持日内核心方向并形成扩散",
            trigger_conditions=["板块维持强度排名前列", "核心个股与板块成交同步"],
            validation_metrics=["板块涨幅", "板块成交额", "涨停扩散"],
            invalid_conditions=["板块冲高回落并跌出强度前列", "核心个股集体弱于市场"],
            weight=2,
            confidence="中" if strong else "低",
        ),
        StrategyHypothesis(
            id="P3",
            statement="情绪警戒不会演变为全市场风险扩散" if score is not None and score >= 75 else "情绪保持可控，未出现快速风险扩散",
            trigger_conditions=["情绪值跨越风险区或快速下行", "跌停与高位亏钱效应同步扩散"],
            validation_metrics=["综合情绪值", "跌停数", "高位板块强度"],
            invalid_conditions=["情绪恶化但风险仓位纪律未及时提升"],
            weight=3,
            confidence="高" if score is not None else "低",
        ),
        StrategyHypothesis(
            id="P4",
            statement="高优先级新闻只在价格与成交确认后升级为盘面主线",
            trigger_conditions=[f"当前高优先级事件 {high_news} 条", "关联板块出现成交与强度共振"],
            validation_metrics=["高优先级事件数", "关联板块涨幅", "成交额与核心股承接"],
            invalid_conditions=["只有消息刺激但板块无扩散", "低置信快讯被当作确定事实"],
            weight=1,
            confidence="中" if high_news else "低",
        ),
    ]


def _premarket_sections(context: dict[str, Any], forecast: Any) -> tuple[str, list[StrategyReportSection]]:
    overnight = _as_dict(context.get("overnight"))
    rotation = _as_dict(context.get("market_rotation"))
    alert = _as_dict(rotation.get("alert"))
    rotation_rows = [
        *[{"分组": "强", **_as_dict(row)} for row in _as_list(rotation.get("strongest"))[:5]],
        *[{"分组": "弱", **_as_dict(row)} for row in _as_list(rotation.get("weakest"))[:5]],
    ]
    sections = [
        StrategyReportSection(id="us-market", title="隔夜美股情况", table=_as_list(overnight.get("us_market"))),
        StrategyReportSection(id="global-news", title="隔夜全球重要资讯", table=_as_list(overnight.get("global_news"))),
        StrategyReportSection(id="domestic-news", title="隔夜国内重要资讯", table=_as_list(overnight.get("domestic_news"))),
        StrategyReportSection(
            id="market-rotation",
            title="板块轮动",
            summary=str(alert.get("title") or ""),
            items=[str(item) for item in _as_list(alert.get("evidence"))],
            table=rotation_rows,
        ),
        StrategyReportSection(id="today-forecast", title="今日预测", summary=forecast.summary),
    ]
    return forecast.summary, sections


def _load_document(trading_date: str, filename: str) -> StrategyReportDocument | None:
    path = REPORT_ROOT / trading_date / filename
    if not path.exists():
        return None
    try:
        return StrategyReportDocument.model_validate_json(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _load_premarket_document(trading_date: str) -> StrategyReportDocument | None:
    return _load_document(trading_date, "premarket-0850.json") or _load_document(trading_date, "premarket.json")


def _intraday_hypotheses(context: dict[str, Any], trading_date: str) -> list[StrategyHypothesis]:
    premarket = _load_premarket_document(trading_date)
    if not premarket:
        return []
    monitor = _as_dict(context.get("monitor"))
    breadth = _as_dict(monitor.get("breadth"))
    advance = _number(breadth.get("advance_count"))
    decline = _number(breadth.get("decline_count"))
    score = _emotion_score(monitor)
    strong = _industry_rows(monitor, "strong", 1)
    high_news = int(_number(_as_dict(_as_dict(context.get("news")).get("summary")).get("high_priority_events")) or 0)
    updated: list[StrategyHypothesis] = []
    for item in premarket.hypotheses:
        status = "数据不足"
        evidence: list[str] = []
        if item.id == "P1" and advance is not None and decline is not None:
            ratio = advance / max(decline, 1)
            status = "已确认" if ratio >= 1.35 else "初步确认" if ratio >= 1.05 else "已失效" if ratio < 0.75 else "部分确认"
            evidence = [f"上涨/下跌家数 {int(advance)}/{int(decline)}"]
        elif item.id == "P2" and strong:
            change = _number(strong[0].get("涨跌幅"))
            status = "已确认" if change is not None and change >= 2 else "部分确认" if change is not None and change > 0 else "已失效"
            evidence = [f"当前强度第一：{strong[0].get('方向')}，涨跌幅 {change if change is not None else '--'}%"]
        elif item.id == "P3" and score is not None:
            limit_down = int(_number(breadth.get("limit_down_count")) or 0)
            status = "已失效" if score >= 80 and limit_down >= 10 else "部分确认" if score >= 75 else "已确认"
            evidence = [f"综合情绪 {round(score)}", f"跌停 {limit_down} 只"]
        elif item.id == "P4":
            status = "初步确认" if high_news else "未触发"
            evidence = [f"高优先级事件 {high_news} 条"]
        if status not in INTRADAY_STATUS:
            status = "数据不足"
        updated.append(item.model_copy(update={"status": status, "evidence": evidence, "score": None, "failure_tags": []}))
    return updated


def _intraday_sections(context: dict[str, Any], hypotheses: list[StrategyHypothesis], snapshot: str) -> tuple[str, list[StrategyReportSection]]:
    monitor = _as_dict(context.get("monitor"))
    news = _as_dict(context.get("news"))
    breadth = _as_dict(monitor.get("breadth"))
    score = _emotion_score(monitor)
    tone = _market_tone(score, breadth)
    confirmed = len([item for item in hypotheses if item.status in {"初步确认", "部分确认", "已确认"}])
    invalid = len([item for item in hypotheses if item.status == "已失效"])
    summary = f"{snapshot[:2]}:{snapshot[2:]} 快照：市场处于{tone}，盘前命题 {confirmed} 条获得证据、{invalid} 条失效。下一时段继续验证成交、宽度和主线承接。"
    sections = [
        StrategyReportSection(id="current", title="当前盘面结论", summary=summary),
        StrategyReportSection(id="deviation", title="盘前预期与实际偏差", items=[f"已确认/部分确认：{confirmed} 条", f"已失效：{invalid} 条", f"数据不足：{len([item for item in hypotheses if item.status == '数据不足'])} 条"]),
        StrategyReportSection(id="structure", title="市场实时结构", items=[*_index_items(monitor), f"上涨/下跌：{breadth.get('advance_count', '--')}/{breadth.get('decline_count', '--')}", f"涨停/跌停：{breadth.get('limit_up_count', '--')}/{breadth.get('limit_down_count', '--')}", f"综合情绪：{round(score) if score is not None else '缺失'}"]),
        StrategyReportSection(id="hypotheses", title="命题验证看板", table=[{"ID": item.id, "命题": item.statement, "状态": item.status, "当前证据": "；".join(item.evidence), "后续验证": "；".join(item.validation_metrics)} for item in hypotheses]),
        StrategyReportSection(id="mainlines", title="主线与轮动", table=_industry_rows(monitor, "strong", 8)),
        StrategyReportSection(id="watchlist", title="股票池状态", table=_stock_rows(_as_dict(context.get("stock_pool")))),
        StrategyReportSection(id="news", title="新增新闻与公告", table=_news_rows(news, 6)),
        StrategyReportSection(id="risks", title="风险预警", items=_risk_items(context)),
        StrategyReportSection(id="next", title="下一时段观察清单", items=["市场宽度是否继续支持指数方向", "成交额能否维持有效承接", "核心方向是否扩散而非只靠少数个股", "已失效命题是否出现新的独立证据"]),
    ]
    return summary, sections


def _risk_items(context: dict[str, Any]) -> list[str]:
    monitor = _as_dict(context.get("monitor"))
    breadth = _as_dict(monitor.get("breadth"))
    score = _emotion_score(monitor)
    items = []
    if score is None:
        items.append("情绪数据缺失，风险判断降级")
    elif score >= 75:
        items.append(f"综合情绪 {round(score)}，进入偏热警戒区")
    advance = _number(breadth.get("advance_count"))
    decline = _number(breadth.get("decline_count"))
    if advance is not None and decline is not None and decline > advance * 1.3:
        items.append(f"下跌家数 {int(decline)} 显著高于上涨家数 {int(advance)}")
    limit_down = int(_number(breadth.get("limit_down_count")) or 0)
    if limit_down >= 10:
        items.append(f"跌停数量达到 {limit_down} 只，关注亏钱效应扩散")
    if not items:
        items.append("暂未触发系统级风险阈值，继续观察成交与主线承接")
    return items


def _postmarket_hypotheses(context: dict[str, Any], trading_date: str) -> list[StrategyHypothesis]:
    intraday = None
    for snapshot in ("1400", "1130", "1000"):
        intraday = _load_document(trading_date, f"intraday-{snapshot}.json")
        if intraday:
            break
    source = intraday or _load_premarket_document(trading_date)
    if not source:
        return []
    result_map = {
        "已确认": ("命中", 1.0, []),
        "部分确认": ("部分命中", 0.5, []),
        "初步确认": ("部分命中", 0.5, []),
        "已失效": ("未命中", 0.0, ["主线识别滞后"]),
        "未触发": ("未触发", None, []),
        "数据不足": ("无法验证", None, ["数据缺失"]),
        "待验证": ("无法验证", None, ["数据缺失"]),
    }
    results = []
    for item in source.hypotheses:
        status, score, tags = result_map.get(item.status, ("无法验证", None, ["数据缺失"]))
        safe_tags = [tag for tag in tags if tag in FAILURE_TAGS]
        results.append(item.model_copy(update={"status": status, "score": score, "failure_tags": safe_tags}))
    return results


def weighted_accuracy(hypotheses: list[StrategyHypothesis]) -> float | None:
    scored = [item for item in hypotheses if item.score is not None]
    denominator = sum(item.weight for item in scored)
    if denominator <= 0:
        return None
    return round(sum(item.weight * float(item.score) for item in scored) / denominator * 100, 1)


def _postmarket_sections(context: dict[str, Any], hypotheses: list[StrategyHypothesis], snapshot: str) -> tuple[str, list[StrategyReportSection]]:
    monitor = _as_dict(context.get("monitor"))
    breadth = _as_dict(monitor.get("breadth"))
    score = _emotion_score(monitor)
    tone = _market_tone(score, breadth)
    accuracy = weighted_accuracy(hypotheses)
    daily_review = _as_dict(context.get("daily_review"))
    event_rows = [*_news_rows(_as_dict(context.get("news")), 10), *_dragon_tiger_rows(context, 10)]
    summary = f"盘后结论：市场最终处于{tone}；盘前命题加权准确率为 {accuracy if accuracy is not None else '无法计算'}%。{('晚间终版已补齐当前可用数据。' if snapshot == 'final' else '当前为收盘初版，晚间数据待补齐。')}"
    failures = _unique(tag for item in hypotheses for tag in item.failure_tags)
    sections = [
        StrategyReportSection(id="conclusion", title="今日结论", summary=summary, items=[f"综合情绪：{round(score) if score is not None else '缺失'}", f"最大判断偏差：{failures[0] if failures else '未发现重复性高影响偏差'}"]),
        StrategyReportSection(id="market", title="市场结果", items=[*_index_items(monitor), f"上涨/下跌：{breadth.get('advance_count', '--')}/{breadth.get('decline_count', '--')}", f"涨停/跌停：{breadth.get('limit_up_count', '--')}/{breadth.get('limit_down_count', '--')}"], table=_industry_rows(monitor, "strong", 8)),
        StrategyReportSection(id="hypotheses", title="盘前命题结算", table=[{"ID": item.id, "命题": item.statement, "结果": item.status, "权重": item.weight, "关键证据": "；".join(item.evidence), "失败原因": "；".join(item.failure_tags), "得分": item.score} for item in hypotheses]),
        StrategyReportSection(id="intraday-review", title="盘中判断复核", items=["核对每次状态变化是否有市场宽度、成交或主线证据", "检查是否用盘中新叙事覆盖原始失效条件", "数据不足的命题不计入准确率"]),
        StrategyReportSection(id="lifecycle", title="主线生命周期", table=[{**row, "阶段": "扩散/分化待连续数据确认"} for row in _industry_rows(monitor, "strong", 8)]),
        StrategyReportSection(id="events", title="新闻、公告与龙虎榜验证", items=[f"同日详细复盘：{daily_review.get('summary')}" if daily_review else "同日详细复盘尚未生成或不可用"], table=event_rows),
        StrategyReportSection(id="watchlist", title="股票池复核", table=_stock_rows(_as_dict(context.get("stock_pool")))),
        StrategyReportSection(id="learning", title="模型学习", items=failures or ["未出现需要立即修订模型的重复性高影响错误"]),
        StrategyReportSection(id="handoff", title="次日传递清单", items=["延续方向必须重新接受隔夜信息与开盘成交验证", "今日失效命题不得原样滚入次日", "保留未触发事件作为待验证线索", "数据缺口在下一次盘前生成前补齐"]),
        StrategyReportSection(id="audit", title="数据审计与低置信说明", items=[]),
    ]
    return summary, sections


def build_strategy_report(
    stage: str,
    *,
    trading_date: str | None = None,
    snapshot: str | None = None,
    context: dict[str, Any] | None = None,
) -> StrategyReportDocument:
    started = time.perf_counter()
    report_date = _normalize_date(trading_date)
    normalized_stage, normalized_snapshot = normalize_stage_snapshot(stage, snapshot)
    report_context = context if context is not None else collect_strategy_report_context(normalized_stage, report_date)
    quality = assess_data_quality(report_context)
    if normalized_stage == "postmarket" and normalized_snapshot == "final":
        final_missing = []
        if not _as_dict(report_context.get("daily_review")):
            final_missing.append("同日详细复盘")
        dragon_tiger = _as_dict(report_context.get("dragon_tiger"))
        if not dragon_tiger or str(dragon_tiger.get("status") or "不可用") == "不可用":
            final_missing.append("龙虎榜")
        if final_missing:
            quality = quality.model_copy(update={
                "state": "部分可用",
                "confidence": "低" if quality.confidence == "低" else "中",
                "missing": _unique([*quality.missing, *final_missing]),
            })
    if normalized_stage == "premarket":
        hypotheses = []
        evidence = _as_dict(report_context.get("_forecast_evidence"))
        if not evidence:
            evidence = build_evidence_snapshot(
                report_date,
                report_context,
                status="debug" if context is not None and report_context.get("_debug_sample") else "live",
            )
        forecast = build_premarket_forecast(evidence)
        if forecast.missing:
            quality = quality.model_copy(update={
                "state": "部分可用",
                "confidence": "低" if forecast.status == "无法回放" else quality.confidence,
                "missing": _unique([*quality.missing, *forecast.missing]),
                "warnings": _unique([*quality.warnings, *forecast.warnings]),
            })
        summary, sections = _premarket_sections(report_context, forecast)
    elif normalized_stage == "intraday":
        hypotheses = []
        summary = ""
        sections = []
    else:
        hypotheses = []
        summary = ""
        sections = []

    audit = next((section for section in sections if section.id == "audit"), None)
    if audit:
        audit.items = [
            f"数据状态：{quality.state}，置信度：{quality.confidence}",
            *[f"缺失：{item}" for item in quality.missing],
            *quality.warnings[:8],
        ]
    status = "规则兜底" if quality.state in {"完整", "缓存回退"} else "数据不完整"
    label = STAGE_LABELS[normalized_stage]
    snapshot_label = {
        "0850": " 08:50",
        "premarket": "",
        "1000": " 10:00",
        "1130": " 11:30",
        "1400": " 14:00",
        "draft": " 收盘初版",
        "final": " 晚间终版",
    }[normalized_snapshot]
    duration = round((time.perf_counter() - started) * 1000)
    return StrategyReportDocument(
        report_id=f"strategy:{report_date}:{normalized_stage}:{normalized_snapshot}",
        trading_date=report_date,
        stage=normalized_stage,
        snapshot=normalized_snapshot,
        status=status,
        title=f"{report_date} {label}{snapshot_label}",
        summary=summary,
        hypotheses=hypotheses,
        sections=sections,
        forecast=forecast if normalized_stage == "premarket" else None,
        data_quality=quality,
        source_refs=_unique([*quality.sources, *([item.url for item in forecast.evidence_refs if item.url] if normalized_stage == "premarket" else [])]),
        generation=StrategyReportGeneration(duration_ms=duration),
    )


def render_strategy_report_markdown(document: StrategyReportDocument) -> str:
    lines = [
        f"# {document.title}",
        "",
        document.summary,
        "",
        f"- 报告阶段：{STAGE_LABELS[document.stage]}",
        f"- 快照：{document.snapshot}",
        f"- 数据状态：{document.data_quality.state} / {document.data_quality.confidence}",
        f"- 生成方式：{document.generation.generated_by} / {document.generation.llm_status}",
        "",
    ]
    for section in document.sections:
        if section.id == "today-forecast":
            continue
        lines.extend([f"## {section.title}", ""])
        if section.summary:
            lines.extend([section.summary, ""])
        lines.extend(f"- {item}" for item in section.items)
        if section.items:
            lines.append("")
        if section.table:
            headers = list(dict.fromkeys(key for row in section.table for key in row.keys()))
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("| " + " | ".join("---" for _ in headers) + " |")
            for row in section.table:
                values = [str(row.get(header, "")).replace("|", "\\|").replace("\n", " ") for header in headers]
                lines.append("| " + " | ".join(values) + " |")
            lines.append("")
    if document.forecast:
        forecast = document.forecast
        lines.extend(["## 今日预测", "", forecast.summary, "", "### 指数预测", ""])
        lines.extend([
            "| 指数 | 方向倾向 | 置信度 | 证据覆盖 | 开盘前主要驱动 | 开盘后失效条件 |",
            "| --- | --- | --- | --- | --- | --- |",
        ])
        for item in forecast.indexes:
            lines.append(f"| {item.name} | {item.direction} | {item.confidence} | {item.feature_coverage * 100:.0f}% | {'；'.join(item.drivers)} | {'；'.join(item.risks)} |")
        lines.extend(["", "### 申万一级行业", ""])
        if forecast.sw_industries:
            lines.extend(["| 行业 | 方向 | 影响周期 | 主要原因 | 主要风险 |", "| --- | --- | --- | --- | --- |"])
            for item in forecast.sw_industries:
                lines.append(f"| {item.name} | {item.direction} | {item.impact_horizon} | {'；'.join(item.reasons)} | {'；'.join(item.risks)} |")
        else:
            lines.append("数据缺失：未取得可验证的申万一级行业数据。")
        lines.extend(["", "### 重点方向", "", "| 板块 | 方向 | 主要原因 | 主要风险 |", "| --- | --- | --- | --- |"])
        for item in forecast.key_sectors:
            lines.append(f"| {item.name} | {item.direction} | {'；'.join(item.reasons)} | {'；'.join(item.risks)} |")
        lines.extend([
            "",
            "### 今日行情结构",
            "",
            f"- 主状态：{forecast.market_structure.primary}",
            f"- 辅助状态：{'、'.join(forecast.market_structure.secondary) or '无'}",
            *[f"- {item}" for item in forecast.market_structure.rationale],
            "",
            "### 三种情景",
            "",
            "| 情景 | 描述 | 成立条件 | 失效条件 |",
            "| --- | --- | --- | --- |",
        ])
        for item in forecast.scenarios:
            lines.append(f"| {item.name} | {item.description} | {'；'.join(item.confirmation)} | {'；'.join(item.invalidation)} |")
        lines.extend(["", "### 开盘后15分钟关键观察点", "", *[f"{index}. {item}" for index, item in enumerate(forecast.opening_observations, 1)]])
        lines.extend(["", "### 风险与反证", "", *[f"- {item}" for item in forecast.counter_evidence]])
        linked_refs = [item for item in forecast.evidence_refs if item.url]
        if linked_refs:
            lines.extend(["", "### 关键事实依据", ""])
            lines.extend(f"- [{item.title}]({item.url}) · {item.publisher} · {item.published_at or '时间未提供'}" for item in linked_refs)
        lines.append("")
    if document.stage != "premarket":
        lines.extend(["---", "本报告仅用于信息辅助、复盘参考和纪律训练，不构成投资建议或收益承诺。", ""])
    return "\n".join(lines)


def report_file_stem(stage: str, snapshot: str) -> str:
    if stage == "premarket":
        return "premarket" if snapshot == "premarket" else f"premarket-{snapshot}"
    return f"{stage}-{snapshot}"


def _html_table(rows: list[dict[str, Any]], *, empty: str = "当前暂无内容") -> str:
    if not rows:
        return f'<div class="empty">{html.escape(empty)}</div>'
    headers = list(dict.fromkeys(key for row in rows for key in row.keys()))
    head = "".join(f"<th>{html.escape(str(key))}</th>" for key in headers)
    body = []
    for row in rows:
        cells = []
        for key in headers:
            value = row.get(key, "")
            text = "、".join(str(item) for item in value) if isinstance(value, list) else str(value if value is not None else "")
            if key in {"链接", "url", "URL"} and text.startswith(("http://", "https://")):
                cells.append(f'<td><a href="{html.escape(text, quote=True)}" target="_blank" rel="noreferrer">查看来源</a></td>')
            else:
                cells.append(f"<td>{html.escape(text)}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def _forecast_html(document: StrategyReportDocument) -> str:
    forecast = document.forecast
    if not forecast:
        return ""
    status_badge = "真实公开数据 · 调试样品" if any("真实公开数据" in item for item in forecast.warnings) else forecast.status
    shared_factor_gaps = [item for item in forecast.missing if item in {"隔夜海外", "A股结构", "资金状态", "政策事件", "行业基本面"}]
    shared_gap_html = (
        '<div class="forecast-subhead"><b>共同约束</b>'
        f'<span>{html.escape("、".join(shared_factor_gaps))}未覆盖，已统一反映在证据覆盖率与置信度中</span></div>'
        if shared_factor_gaps else ""
    )
    index_rows = "".join(
        '<article class="forecast-index-row">'
        f'<div class="forecast-index-name"><b>{html.escape(item.name)}</b><span>{html.escape(item.code)}</span></div>'
        f'<div class="forecast-index-direction"><strong>{html.escape(item.direction)}</strong><span>{html.escape(item.confidence)}置信度</span></div>'
        f'<div class="forecast-index-number"><span>证据覆盖</span><b>{item.feature_coverage * 100:.0f}%</b></div>'
        f'<div class="forecast-index-copy"><span>开盘前主要驱动</span><p>{html.escape("；".join(item.drivers) or "数据缺失")}</p></div>'
        f'<div class="forecast-index-copy"><span>开盘后失效条件</span><p>{html.escape("；".join(item.risks) or "指数方向与市场宽度背离")}</p></div>'
        '</article>'
        for item in forecast.indexes
    )
    sw_rows = "".join(
        '<article class="forecast-sector-row">'
        f'<div><b>{html.escape(item.name)}</b><span>申万一级 · {html.escape(item.impact_horizon)}</span></div>'
        f'<strong>{html.escape(item.direction)}</strong>'
        f'<p>{html.escape("；".join(item.reasons) or "暂无可验证驱动")}</p>'
        f'<small>{html.escape("；".join(item.risks) or "暂无额外风险")}</small>'
        '</article>'
        for item in forecast.sw_industries
    ) or '<div class="forecast-empty"><b>申万一级行业数据缺失</b><span>当前来源未携带可验证的 SW1 标识，不使用自定义行业替代。</span></div>'
    sector_rows = "".join(
        '<article class="forecast-sector-row">'
        f'<div><b>{html.escape(item.name)}</b><span>重点方向 · {html.escape(item.impact_horizon)}</span></div>'
        f'<strong>{html.escape(item.direction)}</strong>'
        f'<p>{html.escape("；".join(item.reasons) or "数据缺失")}</p>'
        f'<small>{html.escape("；".join(item.risks) or "等待宽度、成交与核心股确认")}</small>'
        '</article>'
        for item in forecast.key_sectors
    )
    scenario_rows = "".join(
        '<article class="scenario-card">'
        f'<div><b>{html.escape(item.name)}</b>{f"<span>{item.probability * 100:.1f}%</span>" if item.probability is not None else ""}</div>'
        f'<p>{html.escape(item.description)}</p>'
        f'<small>成立：{html.escape("；".join(item.confirmation) or "数据缺失")}</small>'
        f'<small>失效：{html.escape("；".join(item.invalidation) or "数据缺失")}</small>'
        '</article>'
        for item in forecast.scenarios
    )
    observation_items = "".join(f"<li><b>{index:02d}</b><span>{html.escape(item)}</span></li>" for index, item in enumerate(forecast.opening_observations, 1))
    counter_items = "".join(f"<li><b>{index:02d}</b><span>{html.escape(item)}</span></li>" for index, item in enumerate(forecast.counter_evidence, 1))
    rationale = "".join(f"<li>{html.escape(item)}</li>" for item in forecast.market_structure.rationale)
    source_links = "".join(
        f'<a href="{html.escape(item.url, quote=True)}" target="_blank" rel="noreferrer"><b>{html.escape(item.title)}</b><span>{html.escape(item.publisher)} · {html.escape(item.published_at or "时间未提供")}</span></a>'
        for item in forecast.evidence_refs if item.url
    )
    return f"""
    <section class="forecast-shell" id="today-forecast" data-forecast-tabs>
      <div class="forecast-heading"><h2>今日预测</h2><span class="sample-badge">{html.escape(status_badge)} · {html.escape(forecast.method_version)}</span></div>
      <div class="forecast-brief"><div><span>PRE_OPEN_0850</span><p>{html.escape(forecast.summary)}</p></div><div><span>特征覆盖率</span><b>{forecast.feature_coverage * 100:.0f}%</b></div></div>
      <div class="forecast-box">
        <div class="forecast-tabs" role="tablist">
          <button class="forecast-tab" type="button" role="tab" aria-selected="true" data-forecast-tab="indexes">五大指数</button>
          <button class="forecast-tab" type="button" role="tab" aria-selected="false" data-forecast-tab="sectors">行业与重点方向</button>
          <button class="forecast-tab" type="button" role="tab" aria-selected="false" data-forecast-tab="scenarios">结构、情景与验证</button>
        </div>
        <div class="forecast-panel" data-forecast-panel="indexes">{shared_gap_html}{index_rows}</div>
        <div class="forecast-panel" data-forecast-panel="sectors" hidden>
          <div class="forecast-subhead"><b>申万一级行业</b><span>只接受明确 SW1 口径</span></div>{sw_rows}
          <div class="forecast-subhead"><b>重点方向</b><span>与申万行业分开展示</span></div>{sector_rows}
        </div>
        <div class="forecast-panel" data-forecast-panel="scenarios" hidden>
          <div class="market-structure"><div><span>主状态</span><b>{html.escape(forecast.market_structure.primary)}</b></div><div><span>辅助状态</span><b>{html.escape('、'.join(forecast.market_structure.secondary) or '无')}</b></div><ul>{rationale}</ul></div>
          <div class="forecast-subhead"><b>三种情景</b><span>未校准前不输出伪概率</span></div><div class="scenario-grid">{scenario_rows}</div>
          <div class="forecast-check-grid"><div><h3>开盘后15分钟观察点</h3><ol class="forecast-check-list">{observation_items}</ol></div><div><h3>风险与反证</h3><ol class="forecast-check-list counter">{counter_items}</ol></div></div>
          {f'<div class="forecast-subhead"><b>关键事实依据</b><span>逐条保留原始链接</span></div><div class="source-links">{source_links}</div>' if source_links else ''}
        </div>
      </div>
    </section>"""


def _news_rows_html(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return '<div class="empty">当前栏目暂无内容</div>'
    output = []
    for row in rows:
        source = str(row.get("来源") or "")
        source_url = str(row.get("链接") or row.get("URL") or row.get("url") or "")
        source_html = html.escape(source)
        if source_url.startswith(("http://", "https://")):
            source_html = f'<a href="{html.escape(source_url, quote=True)}" target="_blank" rel="noreferrer">{source_html or "查看来源"}</a>'
        output.append(
            '<li class="news-item">'
            f'<time class="news-time">{html.escape(str(row.get("时间") or "--"))}</time>'
            '<div class="news-main">'
            f'<h3>{html.escape(str(row.get("标题") or "未命名消息"))}</h3>'
            f'<p>{html.escape(str(row.get("摘要") or ""))}</p>'
            '<div class="news-tags">'
            f'<span>{html.escape(str(row.get("A股映射") or "暂无明确映射"))}</span><span>{source_html}</span>'
            '</div></div>'
            f'<div class="news-impact"><strong>{html.escape(str(row.get("影响方向") or "中性"))}</strong><span>{html.escape(str(row.get("重要性") or ""))}</span></div>'
            '</li>'
        )
    return '<ul class="news-list">' + "".join(output) + '</ul>'


def _overnight_html(sections: dict[str, StrategyReportSection]) -> str:
    overnight_ids = ("us-market", "global-news", "domestic-news")
    available = [(section_id, sections[section_id]) for section_id in overnight_ids if section_id in sections]
    tabs = []
    panels = []
    for index, (section_id, section) in enumerate(available):
        selected = "true" if index == 0 else "false"
        hidden = "" if index == 0 else " hidden"
        tabs.append(
            f'<button class="overnight-tab" type="button" role="tab" aria-selected="{selected}" '
            f'data-overnight-tab="{section_id}">{html.escape(section.title)}</button>'
        )
        panels.append(
            f'<div class="overnight-panel" role="tabpanel" data-overnight-panel="{section_id}"{hidden}>'
            f'{_news_rows_html(section.table)}</div>'
        )
    return (
        '<section class="overnight-shell" data-overnight-tabs>'
        '<div class="overnight-heading"><h2>隔夜消息</h2><span class="sample-badge">结构化消息</span></div>'
        f'<div class="overnight-box"><div class="overnight-tabs" role="tablist">{"".join(tabs)}</div>{"".join(panels)}</div>'
        '</section>'
    )


def _rotation_rows_html(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return '<div class="empty">当前没有达到强弱标准线的板块</div>'
    output = []
    for row in rows:
        output.append(
            '<article class="rotation-row">'
            f'<div class="rotation-sector"><b>{html.escape(str(row.get("排名") or "--"))}. {html.escape(str(row.get("板块") or "未命名"))}</b><span>{html.escape(str(row.get("昨日涨跌幅") or "--"))}</span></div>'
            f'<div class="rotation-cell"><strong class="stage">{html.escape(str(row.get("阶段") or "待确认"))}</strong><p>{html.escape(str(row.get("强弱原因") or ""))}</p></div>'
            f'<div class="rotation-cell"><strong>{html.escape(str(row.get("今日关注价值") or "待观察"))}</strong><p>{html.escape(str(row.get("今日关注点") or ""))}</p></div>'
            f'<div class="rotation-leaders"><span>龙头 <b>{html.escape(str(row.get("龙头") or "待确认"))}</b></span><span>中军 <b>{html.escape(str(row.get("中军") or "待确认"))}</b></span></div>'
            '</article>'
        )
    return "".join(output)


def _rotation_html(section: StrategyReportSection) -> str:
    strong = [row for row in section.table if row.get("分组") == "强"]
    weak = [row for row in section.table if row.get("分组") == "弱"]
    evidence = "".join(f'<li>{html.escape(item)}</li>' for item in section.items)
    return (
        '<section class="rotation-shell" data-rotation-tabs>'
        '<div class="rotation-heading"><h2>板块轮动</h2><span class="sample-badge">强5 / 弱5 · 不补位</span></div>'
        f'<div class="rotation-alert"><div class="rotation-alert-label">轮动节点</div><div class="rotation-alert-copy"><h3>{html.escape(section.summary)}</h3><ul>{evidence}</ul></div></div>'
        '<div class="rotation-box"><div class="rotation-tabs" role="tablist">'
        f'<button class="rotation-tab" type="button" role="tab" aria-selected="true" data-rotation-tab="strong">昨日强5 · {len(strong)}个达标</button>'
        f'<button class="rotation-tab" type="button" role="tab" aria-selected="false" data-rotation-tab="weak">昨日弱5 · {len(weak)}个达标</button>'
        '</div>'
        f'<div class="rotation-panel" role="tabpanel" data-rotation-panel="strong">{_rotation_rows_html(strong)}</div>'
        f'<div class="rotation-panel" role="tabpanel" data-rotation-panel="weak" hidden>{_rotation_rows_html(weak)}</div>'
        '</div></section>'
    )


def render_strategy_report_html(
    document: StrategyReportDocument,
    *,
    brand_src: str | None = None,
    debug_sample: bool = False,
) -> str:
    sections = {section.id: section for section in document.sections}
    rotation = sections.get("market-rotation")
    if brand_src is None:
        brand_path = APP_ROOT / "apps" / "frontend" / "src" / "assets" / "xiaoxie-strategy-brand.png"
        try:
            brand_src = Path(os.path.relpath(brand_path, REPORT_ROOT / document.trading_date)).as_posix()
        except ValueError:
            brand_src = brand_path.resolve().as_uri()
    debug_label = "DEBUG SAMPLE" if debug_sample else document.snapshot.upper()
    cover_note = "内容调试版" if debug_sample else "规则预测"
    summary_html = f'<p class="summary">{html.escape(document.summary)}</p>' if document.summary else ""
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>{html.escape(document.title)}</title><style>
:root{{--bg:#f6f5f1;--paper:#fff;--ink:#17191f;--muted:#666d78;--line:#d7dbe2;--red:#b42318;--red-soft:#fff0ee;--blue:#1e4f82;--blue-soft:#eef5fb;--green:#126b46;--green-soft:#eef8f3;--font:"Microsoft YaHei UI","PingFang SC",Arial,sans-serif;--mono:"DIN Alternate",Consolas,monospace}}
*{{box-sizing:border-box}}html{{scroll-behavior:smooth;scroll-padding-top:78px}}body{{margin:0;overflow-x:hidden;color:var(--ink);background:var(--bg);font:14px/1.62 var(--font);letter-spacing:0}}a{{color:inherit;text-decoration:none}}.page{{width:min(1320px,calc(100% - 40px));margin:auto;padding-bottom:48px}}.topbar{{position:sticky;top:0;z-index:10;display:flex;align-items:center;justify-content:space-between;gap:20px;min-height:62px;background:rgba(246,245,241,.96);border-bottom:1px solid var(--line);backdrop-filter:blur(10px)}}.brand{{display:flex;align-items:center;gap:10px;white-space:nowrap}}.brand img{{width:32px;height:32px;border-radius:4px;object-fit:cover}}.brand strong{{font-size:17px}}.brand span{{color:var(--muted);font-size:12px}}.phase-nav{{display:flex;gap:6px}}.phase-nav span{{padding:7px 12px;color:var(--muted);font-size:12px}}.phase-nav .active{{color:#fff;background:#20242b;border-radius:4px}}.cover{{display:grid;grid-template-columns:minmax(0,1fr) 280px;margin-top:22px;background:var(--paper);border:1px solid var(--line);border-radius:6px;overflow:hidden}}.cover-main{{min-width:0;padding:38px 42px 32px}}.eyebrow{{margin:0 0 12px;color:var(--red);font:700 12px/1.4 var(--mono)}}h1{{margin:0;font-size:34px;line-height:1.25;overflow-wrap:anywhere}}.summary{{max-width:880px;margin:16px 0 0;color:var(--muted);font-size:15px}}.meta{{display:flex;flex-wrap:wrap;gap:10px 24px;margin-top:28px;padding-top:18px;border-top:1px solid var(--line);color:var(--muted);font-size:12px}}.meta strong{{color:var(--ink)}}.cover-side{{display:flex;flex-direction:column;justify-content:space-between;padding:28px;color:#fff;background:#20242b}}.cover-side img{{width:78px;height:78px;align-self:flex-end;border-radius:6px;object-fit:cover}}.cover-side b{{display:block;font:700 22px/1.2 var(--mono)}}.cover-side span{{display:block;margin-top:8px;color:#c3cad4;font-size:12px}}.sample-badge{{padding:3px 8px;color:var(--red);background:var(--red-soft);border-radius:3px;font-size:11px;font-weight:700}}
.overnight-shell,.rotation-shell,.forecast-shell{{padding-top:30px}}.overnight-heading,.rotation-heading,.forecast-heading{{display:flex;align-items:center;justify-content:space-between;gap:18px;margin-bottom:12px}}.overnight-heading h2,.rotation-heading h2,.forecast-heading h2{{margin:0;font-size:21px}}.overnight-box,.rotation-box,.forecast-box{{overflow:hidden;background:var(--paper);border:1px solid var(--line);border-radius:6px}}.overnight-tabs{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));background:#fafafa;border-bottom:1px solid var(--line)}}.overnight-tab,.rotation-tab,.forecast-tab{{min-height:50px;padding:10px 16px;color:var(--muted);background:transparent;border:0;border-right:1px solid var(--line);border-bottom:3px solid transparent;font:700 14px/1.3 var(--font);cursor:pointer}}.overnight-tab:last-child,.rotation-tab:last-child,.forecast-tab:last-child{{border-right:0}}.overnight-tab[aria-selected=true],.rotation-tab[aria-selected=true],.forecast-tab[aria-selected=true]{{color:var(--ink);background:#fff;border-bottom-color:var(--red)}}.overnight-panel[hidden],.rotation-panel[hidden],.forecast-panel[hidden]{{display:none}}.news-list{{margin:0;padding:0;list-style:none}}.news-item{{display:grid;grid-template-columns:76px minmax(0,1fr) 150px;gap:18px;padding:18px 20px;border-bottom:1px solid var(--line)}}.news-item:last-child{{border-bottom:0}}.news-time{{color:var(--muted);font:700 13px/1.4 var(--mono)}}.news-main h3{{margin:0;font-size:15px}}.news-main p{{margin:6px 0 0;color:var(--muted);font-size:12px}}.news-tags{{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}}.news-tags span{{padding:2px 7px;color:var(--blue);background:var(--blue-soft);border-radius:3px;font-size:11px}}.news-impact{{text-align:right}}.news-impact strong{{display:block;color:var(--red);font-size:13px}}.news-impact span{{display:block;margin-top:6px;color:var(--muted);font-size:11px}}
.rotation-alert{{display:grid;grid-template-columns:88px minmax(0,1fr);overflow:hidden;background:var(--red-soft);border:1px solid #efc2bd;border-radius:6px}}.rotation-alert-label{{display:flex;align-items:center;justify-content:center;padding:18px 12px;color:#fff;background:var(--red);font-weight:700;text-align:center}}.rotation-alert-copy{{padding:17px 20px}}.rotation-alert-copy h3{{margin:0;font-size:16px}}.rotation-alert-copy ul{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:12px 0 0;padding:0;list-style:none}}.rotation-alert-copy li{{color:#70403b;font-size:11px}}.rotation-box{{margin-top:12px}}.rotation-tabs{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));background:#fafafa;border-bottom:1px solid var(--line)}}.rotation-row{{display:grid;grid-template-columns:150px minmax(260px,1.15fr) minmax(250px,1fr) 210px;gap:18px;padding:18px 20px;border-bottom:1px solid var(--line)}}.rotation-row:last-child{{border-bottom:0}}.rotation-sector b{{display:block;font-size:16px}}.rotation-sector span{{display:block;margin-top:5px;color:var(--red);font:700 13px/1.4 var(--mono)}}.rotation-cell strong{{display:block;margin-bottom:6px;font-size:12px}}.rotation-cell p{{margin:0;color:var(--muted);font-size:11px}}.rotation-cell .stage{{color:var(--blue)}}.rotation-leaders span{{display:block;padding:5px 0;color:var(--muted);font-size:11px}}.rotation-leaders b{{color:var(--ink)}}
.forecast-brief{{display:flex;justify-content:space-between;align-items:center;gap:24px;margin-bottom:12px;padding:17px 20px;background:var(--blue-soft);border:1px solid #cadbe8;border-radius:6px}}.forecast-brief p{{margin:4px 0 0;font-size:15px;font-weight:700}}.forecast-brief span,.forecast-index-name span,.forecast-index-direction span,.forecast-index-number span,.forecast-index-copy span,.forecast-sector-row span,.market-structure span,.forecast-subhead span{{display:block;color:var(--muted);font-size:11px}}.forecast-brief>div:last-child{{min-width:110px;text-align:right}}.forecast-brief>div:last-child b{{font-size:22px}}.forecast-tabs{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));background:#fafafa;border-bottom:1px solid var(--line)}}.forecast-index-row{{display:grid;grid-template-columns:150px 120px 100px minmax(240px,1fr) minmax(240px,1fr);gap:18px;align-items:center;padding:17px 20px;border-bottom:1px solid var(--line)}}.forecast-index-row:last-child{{border-bottom:0}}.forecast-index-name b{{display:block;font-size:16px}}.forecast-index-name span{{font-family:var(--mono)}}.forecast-index-direction strong{{color:var(--red)}}.forecast-index-number b{{display:block;margin-top:3px}}.forecast-index-copy p{{margin:3px 0 0;color:var(--muted);font-size:11px}}.forecast-subhead{{display:flex;align-items:center;justify-content:space-between;padding:11px 20px;background:#fafafa;border-bottom:1px solid var(--line)}}.forecast-sector-row{{display:grid;grid-template-columns:170px 90px minmax(260px,1fr) minmax(240px,.8fr);gap:18px;align-items:start;padding:15px 20px;border-bottom:1px solid var(--line)}}.forecast-sector-row strong{{color:var(--blue)}}.forecast-sector-row p,.forecast-sector-row small{{margin:0;color:var(--muted);font-size:11px}}.forecast-empty{{display:flex;flex-direction:column;padding:18px 20px;border-bottom:1px solid var(--line)}}.forecast-empty span{{color:var(--muted);font-size:11px}}.market-structure{{display:grid;grid-template-columns:140px 180px minmax(0,1fr);gap:1px;background:var(--line);border-bottom:1px solid var(--line)}}.market-structure>div,.market-structure>ul{{margin:0;padding:16px 20px;background:var(--paper)}}.market-structure ul{{display:flex;align-items:center;gap:20px;list-style:none;color:var(--muted);font-size:11px}}.scenario-grid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1px;background:var(--line);border-bottom:1px solid var(--line)}}.scenario-card{{padding:16px 20px;background:var(--paper)}}.scenario-card>div{{display:flex;justify-content:space-between;gap:12px}}.scenario-card>div span{{color:var(--red);font-weight:700}}.scenario-card p{{margin:10px 0;color:var(--muted);font-size:12px}}.scenario-card small{{display:block;margin-top:5px;color:var(--muted);font-size:10px}}.forecast-check-grid{{display:grid;grid-template-columns:1fr 1fr;gap:1px;background:var(--line);border-bottom:1px solid var(--line)}}.forecast-check-grid>div{{padding:16px 20px;background:var(--paper)}}.forecast-check-grid h3{{margin:0 0 8px;font-size:13px}}.forecast-check-list{{margin:0;padding:0;list-style:none}}.forecast-check-list li{{display:grid;grid-template-columns:28px 1fr;gap:8px;padding:7px 0;border-bottom:1px solid var(--line);font-size:11px}}.forecast-check-list li:last-child{{border-bottom:0}}.forecast-check-list b{{color:var(--red)}}.forecast-check-list.counter b{{color:var(--blue)}}.source-links{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1px;background:var(--line)}}.source-links a{{display:flex;flex-direction:column;padding:13px 20px;background:var(--paper)}}.source-links span{{color:var(--muted);font-size:10px}}.empty{{padding:18px;color:var(--muted)}}
@media(max-width:900px){{.cover{{grid-template-columns:1fr}}.rotation-row,.forecast-index-row{{grid-template-columns:1fr 1fr}}.forecast-index-copy{{grid-column:1/-1}}.forecast-sector-row{{grid-template-columns:1fr 1fr}}.forecast-sector-row p,.forecast-sector-row small{{grid-column:1/-1}}.market-structure{{grid-template-columns:1fr 1fr}}.market-structure ul{{grid-column:1/-1}}}}
@media(max-width:600px){{.page{{width:min(calc(100% - 24px),1320px)}}.cover,.cover-main,.cover-side,.overnight-shell,.overnight-box,.overnight-tabs,.overnight-panel,.rotation-shell,.rotation-box,.forecast-shell,.forecast-box{{width:100%;min-width:0;max-width:100%}}.cover{{grid-template-columns:minmax(0,1fr)}}.brand span,.phase-nav{{display:none}}.cover-main{{padding:28px 22px 24px;overflow:hidden}}h1{{max-width:100%;font-size:24px;word-break:normal;overflow-wrap:anywhere}}.summary{{max-width:100%;overflow-wrap:anywhere}}.cover-side{{min-height:112px;padding:22px;flex-direction:row-reverse;align-items:center}}.cover-side img{{width:64px;height:64px;align-self:center}}.meta{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}}.forecast-heading{{align-items:flex-start;flex-direction:column;gap:6px}}.forecast-heading .sample-badge{{max-width:100%;overflow-wrap:anywhere}}.overnight-tabs,.forecast-tabs{{grid-template-columns:minmax(0,1fr)}}.news-main,.news-tags,.news-tags span{{min-width:0;max-width:100%}}.news-tags span{{overflow-wrap:anywhere}}.news-item{{grid-template-columns:58px minmax(0,1fr);gap:12px;padding:15px}}.news-impact{{grid-column:2;text-align:left}}.rotation-alert{{grid-template-columns:minmax(0,1fr)}}.rotation-alert-label{{justify-content:flex-start;padding:10px 14px}}.rotation-alert-copy ul,.scenario-grid,.forecast-check-grid,.source-links{{grid-template-columns:minmax(0,1fr)}}.rotation-row,.forecast-index-row,.forecast-sector-row,.market-structure{{grid-template-columns:minmax(0,1fr);gap:12px}}.forecast-index-copy,.forecast-sector-row p,.forecast-sector-row small,.market-structure ul{{grid-column:auto}}.forecast-brief{{align-items:flex-start;flex-direction:column}}.forecast-brief>div:last-child{{text-align:left}}}}
</style></head><body><main class="page">
<header class="topbar"><div class="brand"><img src="{html.escape(brand_src, quote=True)}" alt="小蟹策略标识"><strong>小蟹策略 3.0</strong><span>策略报告{('调试样品' if debug_sample else '')}</span></div><nav class="phase-nav"><span class="active">盘前决策</span><span>盘中验证</span><span>盘后复盘</span></nav></header>
<section class="cover"><div class="cover-main"><p class="eyebrow">PREMARKET / {html.escape(debug_label)}</p><h1>{html.escape(document.title)}</h1>{summary_html}<div class="meta"><span>阶段 <strong>盘前决策</strong></span><span>快照 <strong>{html.escape(document.snapshot)}</strong></span><span>状态 <strong>{html.escape(document.forecast.status if document.forecast else document.status)}</strong></span><span>生成方式 <strong>rule</strong></span></div></div><aside class="cover-side"><img src="{html.escape(brand_src, quote=True)}" alt="小蟹 AI 品牌图"><div><b>{html.escape(document.trading_date)}</b><span>盘前决策 · {cover_note}</span></div></aside></section>
{_overnight_html(sections)}{_rotation_html(rotation) if rotation else ''}{_forecast_html(document)}
</main><script>
const bindTabs=(rootSelector,tabSelector,panelSelector,tabKey,panelKey)=>document.querySelectorAll(rootSelector).forEach(root=>{{const tabs=[...root.querySelectorAll(tabSelector)],panels=[...root.querySelectorAll(panelSelector)];tabs.forEach(tab=>tab.addEventListener('click',()=>{{const target=tab.dataset[tabKey];tabs.forEach(item=>item.setAttribute('aria-selected',String(item===tab)));panels.forEach(panel=>panel.hidden=panel.dataset[panelKey]!==target);}}));}});
bindTabs('[data-overnight-tabs]','[data-overnight-tab]','[data-overnight-panel]','overnightTab','overnightPanel');bindTabs('[data-rotation-tabs]','[data-rotation-tab]','[data-rotation-panel]','rotationTab','rotationPanel');bindTabs('[data-forecast-tabs]','[data-forecast-tab]','[data-forecast-panel]','forecastTab','forecastPanel');
</script></body></html>"""


def save_strategy_report(document: StrategyReportDocument, *, evidence: dict[str, Any] | None = None) -> tuple[Path, ...]:
    target = REPORT_ROOT / document.trading_date
    target.mkdir(parents=True, exist_ok=True)
    stem = report_file_stem(document.stage, document.snapshot)
    json_path = target / f"{stem}.json"
    markdown_path = target / f"{stem}.md"
    html_path = target / f"{stem}.html"
    json_path.write_text(json.dumps(document.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_strategy_report_markdown(document), encoding="utf-8")
    html_path.write_text(render_strategy_report_html(document), encoding="utf-8")
    paths: list[Path] = [json_path, markdown_path, html_path]
    if document.stage == "premarket" and document.snapshot == "0850" and document.forecast:
        evidence_path = target / "premarket-0850-evidence.json"
        forecast_path = target / "today-forecast-0850.json"
        if evidence is not None and not evidence_path.exists():
            evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        forecast_path.write_text(json.dumps(document.forecast.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
        paths.extend([evidence_path, forecast_path])
    return tuple(paths)


def _load_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        return payload if isinstance(payload, dict) else None
    except (OSError, ValueError):
        return None


def generate_strategy_report(
    stage: str,
    *,
    trading_date: str | None = None,
    snapshot: str | None = None,
    dry_run: bool = False,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    report_date = _normalize_date(trading_date)
    normalized_stage, normalized_snapshot = normalize_stage_snapshot(stage, snapshot)
    report_context = context if context is not None else collect_strategy_report_context(normalized_stage, report_date)
    evidence = None
    if normalized_stage == "premarket" and normalized_snapshot == "0850":
        evidence_path = REPORT_ROOT / report_date / "premarket-0850-evidence.json"
        evidence = _load_json(evidence_path)
        if evidence is None:
            now = datetime.now(TZ)
            cutoff = forecast_cutoff(report_date)
            if context is not None:
                evidence = build_evidence_snapshot(report_date, report_context, captured_at=now, status="debug" if report_context.get("_debug_sample") or now > cutoff else "live")
            elif date.fromisoformat(report_date) == now.date() and now <= cutoff + timedelta(minutes=10):
                evidence = build_evidence_snapshot(report_date, report_context, captured_at=now, status="live")
            else:
                evidence = build_unavailable_evidence(report_date, captured_at=now)
        report_context = {**report_context, "_forecast_evidence": evidence}
    document = build_strategy_report(normalized_stage, trading_date=report_date, snapshot=normalized_snapshot, context=report_context)
    output: dict[str, Any] = {
        "ok": True,
        "dry_run": dry_run,
        "report": document.model_dump(mode="json"),
        "outputs": [],
    }
    if not dry_run:
        paths = save_strategy_report(document, evidence=evidence)
        output_paths = []
        for path in paths:
            try:
                output_paths.append(path.relative_to(APP_ROOT).as_posix())
            except ValueError:
                output_paths.append(path.as_posix())
        output["outputs"] = output_paths
    return output


def settle_premarket_forecast(trading_date: str | None = None, *, context: dict[str, Any] | None = None, dry_run: bool = False) -> dict[str, Any]:
    report_date = _normalize_date(trading_date)
    forecast_path = REPORT_ROOT / report_date / "today-forecast-0850.json"
    payload = _load_json(forecast_path)
    if not payload:
        return {"ok": False, "message": "未找到 today-forecast-0850.json，无法结算", "outputs": []}
    from .contracts import PremarketForecast

    forecast = PremarketForecast.model_validate(payload)
    report_context = context if context is not None else collect_strategy_report_context("intraday", report_date)
    settlement = settle_premarket_forecast_payload(forecast, _as_dict(report_context.get("monitor")))
    settlement_path = REPORT_ROOT / report_date / "today-forecast-0850-settlement.json"
    if not dry_run:
        settlement_path.parent.mkdir(parents=True, exist_ok=True)
        settlement_path.write_text(json.dumps(settlement, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        display_path = settlement_path.relative_to(APP_ROOT).as_posix()
    except ValueError:
        display_path = settlement_path.as_posix()
    return {"ok": True, "dry_run": dry_run, "settlement": settlement, "outputs": [] if dry_run else [display_path]}
