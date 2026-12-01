from __future__ import annotations

import http.client
import logging
import math
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from functools import lru_cache

from .config import get_settings, update_local_config
from .contracts import (
    BoardIndexDefinition,
    HomepageBoardIndexSettings,
    MarketMonitorIndexQuote,
)
from .data_sources import get_data_source_router
from .data_sources.utils import safe_float
from .homepage_cache import get_or_build, invalidate


BOARD_CODE_PATTERN = re.compile(r"^BK\d{4}$")
BOARD_LINK_PATTERN = re.compile(r'<a[^>]+href="(?P<href>[^"]+)"[^>]*>(?P<name>[^<]{1,60})</a>')
BOARD_INDEX_SOURCE_URL = "https://data.eastmoney.com/"
BOARD_INDEX_SOURCE_LABEL = "东方财富数据中心板块清单 v2"
logger = logging.getLogger(__name__)
CONCEPT_SECTION_START_CODE = "BK0689"
TONGHUASHUN_CONCEPT_INDEX_CODES = {
    "BK1036": "881121",  # 半导体（同花顺行业）
    "BK0457": "881278",  # 电网设备（同花顺行业）
    "BK0475": "881155",  # 银行Ⅱ兜底：同花顺行业银行
    "BK0825": "881158",  # 新零售兜底：同花顺行业零售
    "BK1128": "886033",  # 共封装光学(CPO)
    "BK0877": "885959",  # PCB概念
    "BK0890": "886112",  # MLCC概念
    "BK0896": "885525",  # 白酒概念
    "BK0963": "886078",  # 商业航天
    "BK0922": "885887",  # 数据中心(AIDC)
    "BK1137": "886042",  # 存储芯片
    "BK0577": "885571",  # 核能核电兜底：同花顺核电
    "BK1408": "885517",  # 机器人概念
}
TONGHUASHUN_BOARD_DETAILS = {
    "BK1036": ("881121", "industry"),
    "BK0457": ("881278", "industry"),
    "BK0475": ("881155", "industry"),
    "BK0825": ("881158", "industry"),
    "BK1128": ("309049", "concept"),
    "BK0877": ("308832", "concept"),
    "BK0890": ("309269", "concept"),
    "BK0896": ("301496", "concept"),
    "BK0963": ("309130", "concept"),
    "BK0922": ("308642", "concept"),
    "BK1137": ("307940", "concept"),
    "BK0577": ("300238", "concept"),
    "BK1408": ("300816", "concept"),
}
TOPIC_NAME_PATTERNS = [
    re.compile(pattern)
    for pattern in (
        r"^\d{4}",
        r"(一季报|中报|三季报|年报|预增|预减|扭亏|亏损|增长|破净|破发)",
        r"(昨日|今日|近期|百日|表现|打板|连板|涨停|跌停|龙虎榜|热股|活跃股|题材股|趋势股)",
        r"(行业龙头|龙头股|龙头)",
        r"(基金重仓|机构重仓|社保重仓|QFII|证金|北向|沪股通|深股通|融资融券)",
        r"(大盘|小盘|中盘|权重|价值|成长|风格|低价|高价|百元股|蓝筹)",
        r"(MSCI|HS300|上证|深证|深成|中证|沪深|创业成份|创业板综|富时|标普)",
        r"(AB股|AH股|B股|A股|茅指数|宁组合|中字头|央企50|国企50)",
        r"(板块)$",
    )
]
COMMON_BOARD_INDEX_FALLBACKS: list[BoardIndexDefinition] = [
    BoardIndexDefinition(code="BK0910", name="专用设备", category="industry", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK1036", name="半导体", category="industry", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK1211", name="汽车", category="industry", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK1237", name="自动化设备", category="industry", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK0448", name="通信设备", category="industry", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK0545", name="通用设备", category="industry", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK1172", name="AI语料", category="concept", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK1128", name="CPO概念", category="concept", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK0877", name="PCB", category="concept", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK1064", name="东数西算", category="concept", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK1101", name="先进封装", category="concept", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK0917", name="半导体概念", category="concept", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK1326", name="半导体设备", category="concept", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK1340", name="印制电路板", category="concept", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK1408", name="机器人", category="concept", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK0952", name="第三代半导体", category="concept", source="东方财富板块页兜底"),
    BoardIndexDefinition(code="BK1157", name="飞行汽车(eVTOL)", category="concept", source="东方财富板块页兜底"),
]


def _is_topic_board_name(name: str) -> bool:
    normalized = name.strip()
    return any(pattern.search(normalized) for pattern in TOPIC_NAME_PATTERNS)


def _heat_score(row: dict[str, object]) -> float:
    amount = max(safe_float(row.get("f6"), 0) or 0, 0)
    change_pct = safe_float(row.get("f3"), 0) or 0
    turnover_rate = max(safe_float(row.get("f8"), 0) or 0, 0)
    advance_count = max(safe_float(row.get("f104"), 0) or 0, 0)
    amount_yi = amount / 100_000_000
    amount_score = min(55, math.log10(amount_yi + 1) * 18)
    change_score = min(24, max(change_pct, 0) * 7 + abs(min(change_pct, 0)) * 2)
    turnover_score = min(16, turnover_rate * 1.4)
    breadth_score = min(5, advance_count / 12)
    return round(min(100, amount_score + change_score + turnover_score + breadth_score), 1)


def _unique_codes(codes: list[str]) -> list[str]:
    unique: list[str] = []
    seen: set[str] = set()
    for code in codes:
        clean = str(code or "").strip().upper()
        if not clean or clean in seen:
            continue
        seen.add(clean)
        unique.append(clean)
    return unique


def _fetch_board_index_source_html() -> str:
    request = urllib.request.Request(
        BOARD_INDEX_SOURCE_URL,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; XiaoXie3/1.0)",
            "Referer": BOARD_INDEX_SOURCE_URL,
        },
    )
    try:
        return urllib.request.urlopen(request, timeout=20).read().decode("utf-8", errors="ignore")
    except http.client.IncompleteRead as exc:
        return exc.partial.decode("utf-8", errors="ignore")


@lru_cache(maxsize=1)
def _scrape_board_indices_from_source() -> tuple[datetime, list[BoardIndexDefinition]]:
    html = _fetch_board_index_source_html()
    rows: list[tuple[str, str]] = []
    seen_codes: set[str] = set()
    for match in BOARD_LINK_PATTERN.finditer(html):
        name = match.group("name").strip()
        href = match.group("href").strip()
        code_match = re.search(r"/bkzj/(BK\d{4})\.html", href, re.IGNORECASE)
        if not code_match or not name:
            continue
        code = code_match.group(1).upper()
        if code in seen_codes or _is_topic_board_name(name):
            continue
        seen_codes.add(code)
        rows.append((name, code))

    concept_start = next((index for index, (_name, code) in enumerate(rows) if code == CONCEPT_SECTION_START_CODE), len(rows))
    items = [
        BoardIndexDefinition(
            code=code,
            name=name,
            category="industry" if index < concept_start else "concept",
            source=BOARD_INDEX_SOURCE_LABEL,
        )
        for index, (name, code) in enumerate(rows)
    ]
    existing_codes = {item.code for item in items}
    for fallback in COMMON_BOARD_INDEX_FALLBACKS:
        if fallback.code not in existing_codes and not _is_topic_board_name(fallback.name):
            existing_codes.add(fallback.code)
            items.append(fallback.model_copy(update={"source": f"{BOARD_INDEX_SOURCE_LABEL}补充"}))
    return datetime.now(), items


def _live_board_rows_by_code(heat_refresh_seconds: int) -> tuple[datetime, str, dict[str, dict[str, object]]]:
    router = get_data_source_router()
    rows_by_code: dict[str, dict[str, object]] = {}
    source_parts: list[str] = []
    updated_at = datetime.now()
    for category in ("industry", "concept"):
        try:
            rows, source, cached, age, payload = router.eastmoney.board_list(
                category,
                ttl_seconds=heat_refresh_seconds,
            )
        except Exception:
            continue
        source_parts.append(f"{category}:{source}")
        payload_updated_at = str((payload or {}).get("updated_at") or "") if isinstance(payload, dict) else ""
        for row in rows:
            code = str(row.get("f12") or "").strip().upper()
            if BOARD_CODE_PATTERN.match(code):
                rows_by_code[code] = {
                    **row,
                    "_xiaoxie_source": source,
                    "_xiaoxie_cached": cached,
                    "_xiaoxie_cache_age_seconds": age,
                    "_xiaoxie_updated_at": payload_updated_at,
                }

    current_at = datetime.now()
    selected_codes = set(get_settings().homepage_board_indices.selected_codes)
    fallback_codes: dict[str, str] = {}
    for board_code, index_code in TONGHUASHUN_CONCEPT_INDEX_CODES.items():
        if board_code not in selected_codes:
            continue
        # 知兔当前只提供板块目录与成分，不提供板块指数行情字段；同花顺因此是首个可用报价源。
        fallback_codes[board_code] = index_code

    if fallback_codes:
        fallback_sources: set[str] = set()
        with ThreadPoolExecutor(max_workers=min(7, len(fallback_codes))) as executor:
            futures = {
                executor.submit(router.tonghuashun.concept_index_quote, index_code, heat_refresh_seconds): board_code
                for board_code, index_code in fallback_codes.items()
            }
            for future in as_completed(futures):
                board_code = futures[future]
                try:
                    quote, source, cached, age, _payload = future.result()
                except Exception as exc:
                    logger.warning("同花顺板块指数 %s 刷新失败：%s", board_code, exc)
                    continue
                if not quote:
                    continue
                existing = rows_by_code.get(board_code) or {}
                breadth = None
                breadth_source = ""
                breadth_cached = False
                breadth_age = None
                detail = TONGHUASHUN_BOARD_DETAILS.get(board_code)
                if detail:
                    detail_code, detail_category = detail
                    try:
                        breadth, breadth_source, breadth_cached, breadth_age, _breadth_payload = router.tonghuashun.board_breadth(
                            detail_code,
                            detail_category,
                            heat_refresh_seconds,
                        )
                    except Exception as exc:
                        logger.warning("同花顺板块宽度 %s 刷新失败：%s", board_code, exc)
                cache_ages = [value for value in (age, breadth_age) if value is not None]
                merged_source = " | ".join(part for part in (source, breadth_source) if part)
                rows_by_code[board_code] = {
                    "f12": board_code,
                    "f14": str(existing.get("f14") or quote.get("name") or board_code),
                    "f2": quote.get("latest"),
                    "f3": quote.get("change_pct"),
                    "f5": quote.get("volume"),
                    "f6": quote.get("amount"),
                    "f104": (breadth or {}).get("advance_count", existing.get("f104")),
                    "f105": (breadth or {}).get("decline_count", existing.get("f105")),
                    "_xiaoxie_source": merged_source or source,
                    "_xiaoxie_cached": cached or breadth_cached,
                    "_xiaoxie_cache_age_seconds": max(cache_ages) if cache_ages else None,
                    "_xiaoxie_updated_at": quote.get("updated_at"),
                }
                fallback_sources.add(merged_source or source)
        source_parts.extend(sorted(fallback_sources))
    return current_at, " | ".join(source_parts), rows_by_code


def _parse_board_updated_at(value: object) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _board_row_is_stale(row_updated_at: datetime, current_at: datetime, cache_age_seconds: int | None, refresh_seconds: int) -> bool:
    if row_updated_at.date() != current_at.date():
        return True
    if row_updated_at > current_at + timedelta(minutes=5):
        return True
    current_clock = current_at.strftime("%H:%M")
    during_trading = "09:30" <= current_clock <= "11:30" or "13:00" <= current_clock <= "15:00"
    return during_trading and cache_age_seconds is not None and cache_age_seconds > max(refresh_seconds * 3, 180)


def _board_breadth(row: dict[str, object]) -> tuple[int | None, int | None, float | None]:
    advance_value = safe_float(row.get("f104"))
    decline_value = safe_float(row.get("f105"))
    advance_count = max(0, int(advance_value)) if advance_value is not None else None
    decline_count = max(0, int(decline_value)) if decline_value is not None else None
    if advance_count is None or decline_count is None:
        return advance_count, decline_count, None
    priced_count = advance_count + decline_count
    breadth_ratio = round(advance_count / priced_count * 100, 1) if priced_count else None
    return advance_count, decline_count, breadth_ratio


def _quote_from_board_definition(item: BoardIndexDefinition, current_at: datetime | None = None) -> MarketMonitorIndexQuote:
    current_at = current_at or datetime.now()
    missing_timestamp = item.data_updated_at is None
    stale = item.data_status == "过期" or missing_timestamp
    if item.data_updated_at is not None:
        stale = stale or _board_row_is_stale(
            item.data_updated_at,
            current_at,
            item.cache_age_seconds,
            get_settings().homepage_board_indices.heat_refresh_seconds,
        )
    status = "过期" if stale else item.data_status
    message = item.data_message
    if missing_timestamp:
        status = "不可用"
        message = "板块行情缺少原始更新时间，已阻止数值进入市场监控。"
    elif stale and not message:
        message = f"板块行情停留在 {item.data_updated_at:%Y-%m-%d %H:%M}，未作为今日行情展示。"
    return MarketMonitorIndexQuote(
        code=item.code,
        name=item.name,
        category=item.category,
        latest=None if stale else item.latest,
        change_pct=None if stale else item.change_pct,
        amount=None if stale else item.amount,
        advance_count=None if stale else item.advance_count,
        decline_count=None if stale else item.decline_count,
        breadth_ratio=None if stale else item.breadth_ratio,
        heat_score=0 if stale else item.heat_score,
        heat_rank=None if stale else item.heat_rank,
        updated_at=item.data_updated_at.isoformat() if item.data_updated_at else None,
        source=item.source,
        status=status,
        message=message or "自定义扩展板块指数，按热度排序",
    )


def _with_heat(
    items: list[BoardIndexDefinition],
    live_rows_by_code: dict[str, dict[str, object]],
    updated_at: datetime,
    refresh_seconds: int = 60,
) -> list[BoardIndexDefinition]:
    enriched: list[tuple[int, BoardIndexDefinition]] = []
    for index, item in enumerate(items):
        row = live_rows_by_code.get(item.code)
        if row:
            row_updated_at = _parse_board_updated_at(row.get("_xiaoxie_updated_at"))
            cache_age_seconds = int(row.get("_xiaoxie_cache_age_seconds")) if row.get("_xiaoxie_cache_age_seconds") is not None else None
            cached = row.get("_xiaoxie_cached") is True
            source = str(row.get("_xiaoxie_source") or item.source)
            advance_count, decline_count, breadth_ratio = _board_breadth(row)
            stale = row_updated_at is None or _board_row_is_stale(row_updated_at, updated_at, cache_age_seconds, refresh_seconds)
            if stale:
                status = "不可用" if row_updated_at is None else "过期"
                message = "板块缓存缺少原始更新时间，未作为今日行情展示。" if row_updated_at is None else f"板块行情停留在 {row_updated_at:%Y-%m-%d %H:%M}，未作为今日行情展示。"
                enriched.append(
                    (
                        index,
                        item.model_copy(
                            update={
                                "latest": None,
                                "change_pct": None,
                                "amount": None,
                                "advance_count": None,
                                "decline_count": None,
                                "breadth_ratio": None,
                                "heat_score": 0,
                                "heat_rank": None,
                                "heat_updated_at": row_updated_at,
                                "source": source,
                                "data_status": status,
                                "data_updated_at": row_updated_at,
                                "cache_age_seconds": cache_age_seconds,
                                "data_message": message,
                            }
                        ),
                    )
                )
                continue
            enriched.append(
                (
                    index,
                    item.model_copy(
                        update={
                            "name": str(row.get("f14") or item.name),
                            "latest": safe_float(row.get("f2")),
                            "change_pct": safe_float(row.get("f3")),
                            "amount": safe_float(row.get("f6")),
                            "advance_count": advance_count,
                            "decline_count": decline_count,
                            "breadth_ratio": breadth_ratio,
                            "heat_score": _heat_score(row),
                            "heat_updated_at": row_updated_at,
                            "source": source,
                            "data_status": "缓存" if cached else "正常",
                            "data_updated_at": row_updated_at,
                            "cache_age_seconds": cache_age_seconds,
                            "data_message": f"板块行情更新于 {row_updated_at:%Y-%m-%d %H:%M}。",
                        }
                    ),
                )
            )
        else:
            enriched.append((index, item.model_copy(update={"heat_score": 0, "heat_rank": None, "data_status": "不可用", "data_message": "当前板块行情未返回。"})))

    sorted_pairs = sorted(
        enriched,
        key=lambda pair: (
            -pair[1].heat_score,
            pair[1].category != "industry",
            pair[0],
        ),
    )
    ranked: list[BoardIndexDefinition] = []
    for rank, (_index, item) in enumerate(sorted_pairs, start=1):
        ranked.append(item.model_copy(update={"heat_rank": rank if item.heat_score > 0 else None}))
    return ranked


def _build_available_board_indices() -> HomepageBoardIndexSettings:
    settings = get_settings().homepage_board_indices
    source = BOARD_INDEX_SOURCE_LABEL
    try:
        updated_at, available_indices = _scrape_board_indices_from_source()
    except Exception:
        updated_at = datetime.now()
        available_indices = COMMON_BOARD_INDEX_FALLBACKS
        source = "fallback: 东方财富板块页兜底"

    heat_updated_at, heat_source, live_rows_by_code = _live_board_rows_by_code(settings.heat_refresh_seconds)
    if heat_source:
        source = f"{source} | 热度:{heat_source}"
    available_indices = _with_heat(available_indices, live_rows_by_code, heat_updated_at, settings.heat_refresh_seconds)
    stale_items = [item.name for item in available_indices if item.data_status in {"过期", "不可用"} and item.code in settings.selected_codes]
    if stale_items:
        logger.warning("板块指数数据质量降级：%s 未通过交易日期校验，数值已停止展示。", "、".join(stale_items))
    selected_codes = _unique_codes(settings.selected_codes)
    selected_order = {code: index for index, code in enumerate(selected_codes)}
    available_indices = sorted(
        available_indices,
        key=lambda item: (
            0 if item.code in selected_order else 1,
            selected_order.get(item.code, 999999),
            -item.heat_score,
            item.heat_rank or 999999,
            item.name,
        ),
    )
    items_by_code = {item.code: item for item in available_indices}
    return HomepageBoardIndexSettings(
        updated_at=updated_at,
        source=source,
        heat_refresh_seconds=settings.heat_refresh_seconds,
        display_limit=settings.display_limit,
        selected_codes=[code for code in selected_codes if code in items_by_code],
        available_indices=available_indices,
    )


def list_available_board_indices() -> HomepageBoardIndexSettings:
    settings = get_settings().homepage_board_indices
    cache_key = (
        "homepage_board_indices:"
        f"{settings.heat_refresh_seconds}:"
        f"{settings.display_limit}:"
        f"{','.join(_unique_codes(settings.selected_codes))}"
    )
    return get_or_build(cache_key, 30, _build_available_board_indices)


def save_selected_board_indices(codes: list[str]) -> HomepageBoardIndexSettings:
    catalog = list_available_board_indices()
    available_codes = {item.code for item in catalog.available_indices}
    filtered = [
        code for code in _unique_codes(codes)
        if BOARD_CODE_PATTERN.match(code) and (not available_codes or code in available_codes)
    ]
    update_local_config(
        {
            "homepage_board_indices": {
                "selected_codes": filtered,
            }
        }
    )
    invalidate("homepage_board_indices:")
    invalidate("market_monitor_overview")
    invalidate("homepage_dashboard_summary")
    refreshed = list_available_board_indices()
    refreshed.selected_codes = filtered
    return refreshed


def build_selected_board_index_quotes() -> list[MarketMonitorIndexQuote]:
    catalog = list_available_board_indices()
    item_by_code = {item.code: item for item in catalog.available_indices}
    selected_items = [item_by_code[code] for code in catalog.selected_codes if code in item_by_code]
    selected_items.sort(key=lambda item: (-item.heat_score, item.heat_rank or 999999, item.name))
    quotes: list[MarketMonitorIndexQuote] = []
    for item in selected_items:
        quote = _quote_from_board_definition(item)
        if not quote.source:
            quote.source = catalog.source
        quotes.append(quote)
    return quotes


def _cached_board_rows_by_code() -> dict[str, dict[str, object]]:
    router = get_data_source_router()
    rows_by_code: dict[str, dict[str, object]] = {}
    for category in ("industry", "concept"):
        payload, age = router.cache.load_stale_json(
            f"board_list_{category}",
            f"eastmoney_board_list_{category}.json",
        )
        if not isinstance(payload, dict):
            continue
        rows = payload.get("rows")
        if not isinstance(rows, list):
            rows = ((payload.get("data") or {}).get("diff") or []) if isinstance(payload.get("data"), dict) else []
        updated_at = str(payload.get("updated_at") or "")
        for row in rows:
            if not isinstance(row, dict):
                continue
            code = str(row.get("f12") or "").strip().upper()
            if not BOARD_CODE_PATTERN.match(code):
                continue
            rows_by_code[code] = {
                **row,
                "_xiaoxie_source": "东方财富板块列表本地快照",
                "_xiaoxie_cached": True,
                "_xiaoxie_cache_age_seconds": age,
                "_xiaoxie_updated_at": updated_at,
                "_xiaoxie_category": category,
            }
    return rows_by_code


def build_selected_board_index_quotes_snapshot() -> list[MarketMonitorIndexQuote]:
    """Restore selected cards from local config/cache without making network requests."""
    selected_codes = _unique_codes(get_settings().homepage_board_indices.selected_codes)
    if not selected_codes:
        return []

    cached_rows = _cached_board_rows_by_code()
    fallback_by_code = {item.code: item for item in COMMON_BOARD_INDEX_FALLBACKS}
    definitions: list[BoardIndexDefinition] = []
    for code in selected_codes:
        row = cached_rows.get(code)
        fallback = fallback_by_code.get(code)
        definitions.append(
            BoardIndexDefinition(
                code=code,
                name=str((row or {}).get("f14") or (fallback.name if fallback else code)),
                category=str((row or {}).get("_xiaoxie_category") or (fallback.category if fallback else "concept")),
                source="东方财富板块列表本地快照" if row else "本地已选板块",
                data_message="首屏已恢复勾选状态，后台正在补齐最新行情。",
            )
        )

    enriched = _with_heat(definitions, cached_rows, datetime.now(), get_settings().homepage_board_indices.heat_refresh_seconds)
    enriched_by_code = {item.code: item for item in enriched}
    return [_quote_from_board_definition(enriched_by_code[code]) for code in selected_codes if code in enriched_by_code]
