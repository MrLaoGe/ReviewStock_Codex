from __future__ import annotations

import json
import math
import re
import threading
import time
from collections import defaultdict
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import fmean
from typing import Any, Iterable, Literal

import duckdb
import pandas as pd

from .data_sources import get_data_source_router
from .data_sources.utils import code_only, safe_float
from .industry_classification import INDUSTRY_GROUPS, INDUSTRY_NAME_ALIASES, normalize_industry_name
from .paths import RUNTIME_DIR


METHOD_VERSION = "market-crowding-v1"
HISTORY_DAYS = 756
WARMUP_DAYS = 60
BOOTSTRAP_SESSIONS = HISTORY_DAYS + WARMUP_DAYS
MIN_STOCK_HISTORY = 120
MIN_EFFECTIVE_WEIGHT = 0.70
ESTIMATE_INTERVAL_MINUTES = 15
ESTIMATE_STALE_AFTER_MINUTES = 20
STOCK_BACKFILL_DAYS = 120
BOARD_RANK_LIMIT = 12
HORIZON_WEIGHTS = {5: 0.10, 10: 0.15, 20: 0.30, 40: 0.25, 60: 0.20}
MARKET_WEIGHTS = {
    "top5_amount_concentration": 0.30,
    "turnover_heat": 0.20,
    "amount_expansion": 0.15,
    "price_strength_breadth": 0.15,
    "volatility": 0.10,
    "comovement": 0.10,
}
BOARD_WEIGHTS = {
    "market_amount_share": 0.25,
    "turnover_heat": 0.20,
    "relative_momentum_ma20": 0.15,
    "relative_volatility": 0.15,
    "member_comovement": 0.15,
    "internal_top5_concentration": 0.10,
}
STOCK_WEIGHTS = {
    "market_amount_share": 0.20,
    "turnover_heat": 0.20,
    "ma20_bias_industry_excess": 0.20,
    "relative_volatility": 0.15,
    "amount_expansion": 0.10,
    "industry_correlation": 0.10,
    "valuation": 0.05,
}

SW1_INDUSTRIES = {
    "农林牧渔", "基础化工", "钢铁", "有色金属", "电子", "家用电器", "食品饮料", "纺织服饰",
    "轻工制造", "医药生物", "公用事业", "交通运输", "房地产", "商贸零售", "社会服务", "综合",
    "建筑材料", "建筑装饰", "电力设备", "国防军工", "计算机", "传媒", "通信", "银行", "非银金融",
    "汽车", "机械设备", "煤炭", "石油石化", "环保", "美容护理",
}
SW2_TO_SW1 = {
    "种植业": "农林牧渔", "渔业": "农林牧渔", "林业Ⅱ": "农林牧渔", "饲料": "农林牧渔",
    "农产品加工": "农林牧渔", "养殖业": "农林牧渔", "动物保健Ⅱ": "农林牧渔", "农业综合Ⅱ": "农林牧渔",
    "化学原料": "基础化工", "化学制品": "基础化工", "化学纤维": "基础化工", "塑料": "基础化工",
    "橡胶": "基础化工", "农化制品": "基础化工", "非金属材料Ⅱ": "基础化工",
    "普钢": "钢铁", "特钢Ⅱ": "钢铁", "冶钢原料": "钢铁",
    "工业金属": "有色金属", "贵金属": "有色金属", "小金属": "有色金属", "能源金属": "有色金属", "金属新材料": "有色金属",
    "半导体": "电子", "元件": "电子", "光学光电子": "电子", "消费电子": "电子", "其他电子Ⅱ": "电子", "电子化学品Ⅱ": "电子",
    "白色家电": "家用电器", "黑色家电": "家用电器", "小家电": "家用电器", "厨卫电器": "家用电器",
    "照明设备Ⅱ": "家用电器", "家电零部件Ⅱ": "家用电器", "其他家电Ⅱ": "家用电器",
    "白酒Ⅱ": "食品饮料", "非白酒": "食品饮料", "饮料乳品": "食品饮料", "休闲食品": "食品饮料",
    "调味发酵品Ⅱ": "食品饮料", "食品加工": "食品饮料", "保健品": "食品饮料",
    "纺织制造": "纺织服饰", "服装家纺": "纺织服饰", "饰品": "纺织服饰",
    "造纸": "轻工制造", "包装印刷": "轻工制造", "家居用品": "轻工制造", "文娱用品": "轻工制造",
    "化学制药": "医药生物", "中药Ⅱ": "医药生物", "生物制品": "医药生物", "医疗器械": "医药生物",
    "医疗服务": "医药生物", "医药商业": "医药生物",
    "电力": "公用事业", "燃气Ⅱ": "公用事业", "铁路公路": "交通运输", "航空机场": "交通运输",
    "航运港口": "交通运输", "物流": "交通运输", "房地产开发": "房地产", "房地产服务": "房地产",
    "一般零售": "商贸零售", "贸易Ⅱ": "商贸零售", "旅游及景区": "社会服务", "酒店餐饮": "社会服务",
    "教育": "社会服务", "专业服务": "社会服务", "综合Ⅱ": "综合", "水泥": "建筑材料", "玻璃玻纤": "建筑材料",
    "装修建材": "建筑材料", "房屋建设Ⅱ": "建筑装饰", "装修装饰Ⅱ": "建筑装饰", "工程咨询服务Ⅱ": "建筑装饰",
    "基础建设": "建筑装饰", "专业工程": "建筑装饰", "电池": "电力设备", "光伏设备": "电力设备",
    "风电设备": "电力设备", "电网设备": "电力设备", "电机Ⅱ": "电力设备", "其他电源设备Ⅱ": "电力设备",
    "军工电子Ⅱ": "国防军工", "航空装备Ⅱ": "国防军工", "航天装备Ⅱ": "国防军工", "地面兵装Ⅱ": "国防军工", "航海装备Ⅱ": "国防军工",
    "软件开发": "计算机", "计算机设备": "计算机", "IT服务Ⅱ": "计算机", "广告营销": "传媒", "游戏Ⅱ": "传媒",
    "数字媒体": "传媒", "出版": "传媒", "影视院线": "传媒", "电视广播Ⅱ": "传媒", "通信设备": "通信", "通信服务": "通信",
    "银行Ⅱ": "银行", "证券Ⅱ": "非银金融", "保险Ⅱ": "非银金融", "多元金融": "非银金融",
    "乘用车": "汽车", "商用车": "汽车", "汽车零部件": "汽车", "汽车服务": "汽车", "摩托车及其他": "汽车",
    "通用设备": "机械设备", "专用设备": "机械设备", "仪器仪表": "机械设备", "工程机械": "机械设备", "自动化设备": "机械设备", "轨交设备Ⅱ": "机械设备",
    "煤炭开采": "煤炭", "焦炭Ⅱ": "煤炭", "油气开采Ⅱ": "石油石化", "油服工程": "石油石化", "炼化及贸易": "石油石化",
    "环境治理": "环保", "环保设备Ⅱ": "环保", "个护用品": "美容护理", "化妆品": "美容护理", "医疗美容": "美容护理",
}

_CODE_RE = re.compile(r"^(?:[03468]\d{5}|92\d{4})$")
_LOCK = threading.RLock()
_ROOT = RUNTIME_DIR / "market_crowding"
_DB_PATH = _ROOT / "market_crowding.duckdb"
_SNAPSHOT_DIR = _ROOT / "snapshots"
_PROGRESS_PATH = _ROOT / "bootstrap-progress.json"


def is_duckdb_file_lock_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    return isinstance(exc, duckdb.IOException) and (
        "cannot open file" in text
        or "file is already open" in text
        or "另一个程序正在使用" in text
        or "无法访问" in text
    )


def _now() -> datetime:
    return datetime.now().astimezone()


def _iso(value: datetime | None = None) -> str:
    return (value or _now()).isoformat(timespec="seconds")


def _finite(value: Any) -> float | None:
    number = safe_float(value)
    if number is None or not math.isfinite(number):
        return None
    return float(number)


def _mean(values: Iterable[float | None]) -> float | None:
    cleaned = [float(item) for item in values if item is not None and math.isfinite(float(item))]
    return fmean(cleaned) if cleaned else None


def _weighted_horizons(values: dict[int, float | None]) -> float | None:
    available = [(HORIZON_WEIGHTS[window], values.get(window)) for window in HORIZON_WEIGHTS]
    available = [(weight, float(value)) for weight, value in available if value is not None and math.isfinite(float(value))]
    if not available:
        return None
    total = sum(weight for weight, _value in available)
    return sum(weight * value for weight, value in available) / total


def empirical_percentile(value: float | None, history: Iterable[float | None]) -> float | None:
    """Winsorize at 1/99 percentiles and rank against completed observations only."""
    if value is None or not math.isfinite(float(value)):
        return None
    clean = sorted(float(item) for item in history if item is not None and math.isfinite(float(item)))
    if len(clean) < MIN_STOCK_HISTORY:
        return None
    lower = clean[max(0, math.floor((len(clean) - 1) * 0.01))]
    upper = clean[min(len(clean) - 1, math.ceil((len(clean) - 1) * 0.99))]
    clipped = min(max(float(value), lower), upper)
    winsorized = [min(max(item, lower), upper) for item in clean]
    rank = sum(item <= clipped for item in winsorized)
    return round(rank / len(winsorized) * 100, 4)


def cross_section_percentile(value: float | None, peers: Iterable[float | None]) -> float | None:
    if value is None or not math.isfinite(float(value)):
        return None
    clean = sorted(float(item) for item in peers if item is not None and math.isfinite(float(item)))
    if len(clean) < 5:
        return None
    return round(sum(item <= float(value) for item in clean) / len(clean) * 100, 4)


def blended_percentile(
    value: float | None,
    history: Iterable[float | None],
    peers: Iterable[float | None],
) -> float | None:
    time_score = empirical_percentile(value, history)
    cross_score = cross_section_percentile(value, peers)
    if time_score is None:
        return None
    if cross_score is None:
        return time_score
    return round(time_score * 0.60 + cross_score * 0.40, 4)


def aggregate_component_scores(
    raw_values: dict[str, float | None],
    histories: dict[str, Iterable[float | None]],
    weights: dict[str, float],
    peer_values: dict[str, Iterable[float | None]] | None = None,
) -> tuple[float | None, float, list[dict[str, Any]]]:
    components: list[dict[str, Any]] = []
    effective_weight = 0.0
    weighted_score = 0.0
    for key, weight in weights.items():
        raw = raw_values.get(key)
        if peer_values is None:
            score = empirical_percentile(raw, histories.get(key, []))
        else:
            score = blended_percentile(raw, histories.get(key, []), peer_values.get(key, []))
        available = score is not None
        if available:
            effective_weight += weight
            weighted_score += weight * float(score)
        components.append(
            {
                "id": key,
                "weight": round(weight, 4),
                "raw": None if raw is None else round(float(raw), 6),
                "score": None if score is None else round(float(score), 2),
                "available": available,
            }
        )
    coverage = round(effective_weight, 4)
    if effective_weight < MIN_EFFECTIVE_WEIGHT:
        return None, coverage, components
    return round(weighted_score / effective_weight, 2), coverage, components


def crowding_level(score: float | None) -> str:
    if score is None:
        return "数据不足"
    if score < 20:
        return "冷清"
    if score < 50:
        return "正常"
    if score < 70:
        return "升温"
    if score < 85:
        return "拥挤"
    if score < 95:
        return "高度拥挤"
    return "极端拥挤"


def crowding_trend(current: float | None, five_sessions_ago: float | None) -> str:
    if current is None or five_sessions_ago is None:
        return "数据不足"
    delta = current - five_sessions_ago
    if delta > 5:
        return "升温"
    if delta < -5:
        return "降温"
    return "持平"


def crowding_side(direction_value: float | None) -> str:
    if direction_value is None:
        return "中性"
    if direction_value >= 0.35:
        return "多头拥挤"
    if direction_value <= -0.35:
        return "空头拥挤"
    return "中性"


def _exchange(code: str) -> str:
    clean = code_only(code)
    if clean.startswith(("4", "8", "92")):
        return "BJ"
    if clean.startswith("6"):
        return "SH"
    return "SZ"


def _ts_code(code: str) -> str:
    clean = code_only(code)
    exchange = _exchange(clean)
    return f"{clean}.{exchange}" if clean else ""


def _normalized_code(value: str) -> str:
    return code_only(str(value or "").strip())


def _sw1_name(value: Any) -> str:
    name = normalize_industry_name(value)
    if not name:
        return ""
    name = INDUSTRY_NAME_ALIASES.get(name, name)
    if name in SW1_INDUSTRIES:
        return name
    if name in SW2_TO_SW1:
        return SW2_TO_SW1[name]
    for group in INDUSTRY_GROUPS:
        if name == group.name or name in group.children:
            return group.name
    return ""


def _atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


class MarketCrowdingStore:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or _DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.ensure_schema()

    @contextmanager
    def connect(self) -> Iterable[duckdb.DuckDBPyConnection]:
        with _LOCK:
            for attempt in range(8):
                try:
                    with duckdb.connect(str(self.db_path)) as conn:
                        yield conn
                    return
                except duckdb.IOException as exc:
                    if not is_duckdb_file_lock_error(exc) or attempt == 7:
                        raise
                    time.sleep(2 * (attempt + 1))

    def ensure_schema(self) -> None:
        with _LOCK, self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS stock_master (
                    code VARCHAR PRIMARY KEY, name VARCHAR, exchange VARCHAR,
                    listing_date DATE, sw1_code VARCHAR, sw1_name VARCHAR,
                    is_st BOOLEAN DEFAULT FALSE, is_active BOOLEAN DEFAULT TRUE,
                    source VARCHAR, updated_at TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS daily_bars (
                    trade_date DATE, code VARCHAR, open DOUBLE, high DOUBLE, low DOUBLE,
                    close DOUBLE, volume DOUBLE, amount DOUBLE, turnover_rate DOUBLE,
                    change_pct DOUBLE, pe_ttm DOUBLE, pb DOUBLE, float_market_cap DOUBLE,
                    source VARCHAR, source_status VARCHAR, captured_at TIMESTAMP,
                    PRIMARY KEY (trade_date, code)
                );
                CREATE TABLE IF NOT EXISTS intraday_quotes (
                    trade_date DATE, captured_at TIMESTAMP, code VARCHAR, name VARCHAR,
                    close DOUBLE, open DOUBLE, high DOUBLE, low DOUBLE, volume DOUBLE,
                    amount DOUBLE, turnover_rate DOUBLE, change_pct DOUBLE, pe_ttm DOUBLE,
                    pb DOUBLE, float_market_cap DOUBLE, sw1_name VARCHAR, source VARCHAR,
                    PRIMARY KEY (captured_at, code)
                );
                CREATE TABLE IF NOT EXISTS board_memberships (
                    trade_date DATE, board_type VARCHAR, board_code VARCHAR, board_name VARCHAR,
                    stock_code VARCHAR, is_reconstructed BOOLEAN, source VARCHAR,
                    PRIMARY KEY (trade_date, board_type, board_code, stock_code)
                );
                CREATE TABLE IF NOT EXISTS crowding_scores (
                    trade_date DATE, snapshot_type VARCHAR, scope_type VARCHAR,
                    scope_id VARCHAR, scope_name VARCHAR, score DOUBLE,
                    raw_concentration DOUBLE, level VARCHAR, side VARCHAR, trend VARCHAR,
                    coverage DOUBLE, components_json VARCHAR, source_status VARCHAR,
                    warnings_json VARCHAR, as_of TIMESTAMP, method_version VARCHAR,
                    PRIMARY KEY (trade_date, snapshot_type, scope_type, scope_id)
                );
                CREATE TABLE IF NOT EXISTS market_risk_opportunity_daily (
                    trade_date DATE, method_version VARCHAR, as_of TIMESTAMP,
                    risk_score DOUBLE, opportunity_score DOUBLE, recommended_position INTEGER,
                    data_coverage DOUBLE, hard_risk BOOLEAN, snapshot_json VARCHAR,
                    validation_status VARCHAR, created_at TIMESTAMP,
                    PRIMARY KEY (trade_date, method_version)
                );
                CREATE TABLE IF NOT EXISTS crowding_watchlist (
                    code VARCHAR PRIMARY KEY, created_at TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS stock_backfill_status (
                    code VARCHAR PRIMARY KEY, status VARCHAR, requested_days INTEGER,
                    completed_dates INTEGER, missing_dates INTEGER, updated_at TIMESTAMP,
                    error VARCHAR
                );
                CREATE TABLE IF NOT EXISTS trade_calendar (
                    trade_date DATE PRIMARY KEY, is_open BOOLEAN, source VARCHAR, collected_at TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS data_source_audit (
                    trade_date DATE, source VARCHAR, api VARCHAR, collected_at TIMESTAMP,
                    row_count INTEGER, expected_count INTEGER, coverage DOUBLE, status VARCHAR,
                    fallback_reason VARCHAR, confidence VARCHAR, message VARCHAR,
                    PRIMARY KEY (trade_date, source, api)
                );
                CREATE TABLE IF NOT EXISTS board_membership_intervals (
                    membership_key VARCHAR PRIMARY KEY, board_type VARCHAR, board_code VARCHAR,
                    board_name VARCHAR, stock_code VARCHAR, valid_from DATE, valid_to DATE,
                    is_reconstructed BOOLEAN, source VARCHAR, captured_at TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS idx_daily_bars_code_date ON daily_bars(code, trade_date);
                CREATE INDEX IF NOT EXISTS idx_scores_scope_date ON crowding_scores(scope_type, scope_id, trade_date);
                CREATE INDEX IF NOT EXISTS idx_risk_opportunity_daily_method_date ON market_risk_opportunity_daily(method_version, trade_date);
                CREATE INDEX IF NOT EXISTS idx_membership_intervals_board ON board_membership_intervals(board_type, board_code);
                """
            )
            for statement in (
                "ALTER TABLE stock_master ADD COLUMN IF NOT EXISTS market VARCHAR",
                "ALTER TABLE stock_master ADD COLUMN IF NOT EXISTS list_status VARCHAR",
                "ALTER TABLE stock_master ADD COLUMN IF NOT EXISTS delisting_date DATE",
                "ALTER TABLE daily_bars ADD COLUMN IF NOT EXISTS pre_close DOUBLE",
                "ALTER TABLE daily_bars ADD COLUMN IF NOT EXISTS adj_factor DOUBLE",
                "ALTER TABLE daily_bars ADD COLUMN IF NOT EXISTS turnover_rate_f DOUBLE",
                "ALTER TABLE daily_bars ADD COLUMN IF NOT EXISTS volume_ratio DOUBLE",
                "ALTER TABLE daily_bars ADD COLUMN IF NOT EXISTS pe DOUBLE",
                "ALTER TABLE daily_bars ADD COLUMN IF NOT EXISTS total_share DOUBLE",
                "ALTER TABLE daily_bars ADD COLUMN IF NOT EXISTS float_share DOUBLE",
                "ALTER TABLE daily_bars ADD COLUMN IF NOT EXISTS free_share DOUBLE",
                "ALTER TABLE daily_bars ADD COLUMN IF NOT EXISTS total_market_cap DOUBLE",
                "ALTER TABLE daily_bars ADD COLUMN IF NOT EXISTS ohlcv_source VARCHAR",
                "ALTER TABLE daily_bars ADD COLUMN IF NOT EXISTS basic_source VARCHAR",
                "ALTER TABLE daily_bars ADD COLUMN IF NOT EXISTS adj_source VARCHAR",
            ):
                conn.execute(statement)
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS daily_bars_quarantine AS
                SELECT *, CAST(NULL AS VARCHAR) AS quarantine_reason,
                          CAST(NULL AS TIMESTAMP) AS quarantined_at
                FROM daily_bars WHERE FALSE
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS crowding_scores_quarantine AS
                SELECT *, CAST(NULL AS VARCHAR) AS quarantine_reason,
                          CAST(NULL AS TIMESTAMP) AS quarantined_at
                FROM crowding_scores WHERE FALSE
                """
            )
            conn.execute(
                """
                INSERT INTO crowding_scores_quarantine
                SELECT s.*, '非法或旧编码快照类型', CURRENT_TIMESTAMP
                FROM crowding_scores s
                WHERE s.snapshot_type NOT IN ('正式日K', '盘中估算')
                  AND NOT EXISTS (
                    SELECT 1 FROM crowding_scores_quarantine q
                    WHERE q.trade_date=s.trade_date AND q.snapshot_type=s.snapshot_type
                      AND q.scope_type=s.scope_type AND q.scope_id=s.scope_id
                  )
                """
            )
            conn.execute(
                "DELETE FROM crowding_scores WHERE snapshot_type NOT IN ('正式日K', '盘中估算')"
            )
            conn.execute(
                """
                INSERT INTO crowding_scores_quarantine
                SELECT s.*, '个股只保留正式日K', CURRENT_TIMESTAMP
                FROM crowding_scores s
                WHERE s.scope_type='stock' AND s.snapshot_type='盘中估算'
                  AND NOT EXISTS (
                    SELECT 1 FROM crowding_scores_quarantine q
                    WHERE q.trade_date=s.trade_date AND q.snapshot_type=s.snapshot_type
                      AND q.scope_type=s.scope_type AND q.scope_id=s.scope_id
                  )
                """
            )
            conn.execute(
                "DELETE FROM crowding_scores WHERE scope_type='stock' AND snapshot_type='盘中估算'"
            )
            conn.execute(
                """
                INSERT INTO crowding_scores_quarantine
                SELECT s.*, '非Tushare申万一级行业代码', CURRENT_TIMESTAMP
                FROM crowding_scores s
                WHERE s.scope_type='board_industry'
                  AND NOT EXISTS (
                    SELECT 1 FROM board_membership_intervals bmi
                    WHERE bmi.board_type='industry' AND bmi.board_code=s.scope_id
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM crowding_scores_quarantine q
                    WHERE q.trade_date=s.trade_date AND q.snapshot_type=s.snapshot_type
                      AND q.scope_type=s.scope_type AND q.scope_id=s.scope_id
                  )
                """
            )
            conn.execute(
                """
                DELETE FROM crowding_scores s
                WHERE s.scope_type='board_industry'
                  AND NOT EXISTS (
                    SELECT 1 FROM board_membership_intervals bmi
                    WHERE bmi.board_type='industry' AND bmi.board_code=s.scope_id
                  )
                """
            )

    def upsert_master(self, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        values = [
            (
                row["code"], row.get("name", ""), row.get("exchange", _exchange(row["code"])),
                row.get("listing_date") or None, row.get("sw1_code", ""), row.get("sw1_name", ""),
                bool(row.get("is_st")), bool(row.get("is_active", True)), row.get("source", ""), _now(),
                row.get("market", ""), row.get("list_status", ""), row.get("delisting_date") or None,
            )
            for row in rows
        ]
        with _LOCK, self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO stock_master (
                  code, name, exchange, listing_date, sw1_code, sw1_name, is_st, is_active,
                  source, updated_at, market, list_status, delisting_date
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(code) DO UPDATE SET
                  name=excluded.name, exchange=excluded.exchange,
                  listing_date=COALESCE(excluded.listing_date, stock_master.listing_date),
                  sw1_code=CASE WHEN excluded.sw1_code='' THEN stock_master.sw1_code ELSE excluded.sw1_code END,
                  sw1_name=CASE WHEN excluded.sw1_name='' THEN stock_master.sw1_name ELSE excluded.sw1_name END,
                  is_st=excluded.is_st, is_active=excluded.is_active,
                  market=CASE WHEN excluded.market='' THEN stock_master.market ELSE excluded.market END,
                  list_status=CASE WHEN excluded.list_status='' THEN stock_master.list_status ELSE excluded.list_status END,
                  delisting_date=COALESCE(excluded.delisting_date, stock_master.delisting_date),
                  source=excluded.source, updated_at=excluded.updated_at
                """,
                values,
            )

    def upsert_daily_bars(self, rows: list[dict[str, Any]]) -> int:
        prepared = []
        for row in rows:
            code = _normalized_code(str(row.get("code") or ""))
            trade_date = str(row.get("trade_date") or "")[:10]
            if not code or not trade_date:
                continue
            prepared.append(
                (
                    trade_date, code, _finite(row.get("open")), _finite(row.get("high")),
                    _finite(row.get("low")), _finite(row.get("close")), _finite(row.get("volume")),
                    _finite(row.get("amount")), _finite(row.get("turnover_rate")),
                    _finite(row.get("change_pct")), _finite(row.get("pe_ttm")), _finite(row.get("pb")),
                    _finite(row.get("float_market_cap")), str(row.get("source") or ""),
                    str(row.get("source_status") or "可用"), _now(),
                    _finite(row.get("pre_close")), _finite(row.get("adj_factor")),
                    _finite(row.get("turnover_rate_f")), _finite(row.get("volume_ratio")),
                    _finite(row.get("pe")), _finite(row.get("total_share")),
                    _finite(row.get("float_share")), _finite(row.get("free_share")),
                    _finite(row.get("total_market_cap")),
                    str(row.get("ohlcv_source") or ""), str(row.get("basic_source") or ""),
                    str(row.get("adj_source") or ""),
                )
            )
        if not prepared:
            return 0
        columns = [
            "trade_date", "code", "open", "high", "low", "close", "volume", "amount",
            "turnover_rate", "change_pct", "pe_ttm", "pb", "float_market_cap", "source",
            "source_status", "captured_at", "pre_close", "adj_factor", "turnover_rate_f",
            "volume_ratio", "pe", "total_share", "float_share", "free_share",
            "total_market_cap", "ohlcv_source", "basic_source", "adj_source",
        ]
        frame = pd.DataFrame.from_records(prepared, columns=columns)
        with _LOCK, self.connect() as conn:
            conn.register("incoming_daily_bars", frame)
            conn.execute(
                """
                INSERT INTO daily_bars (
                  trade_date, code, open, high, low, close, volume, amount, turnover_rate,
                  change_pct, pe_ttm, pb, float_market_cap, source, source_status, captured_at,
                  pre_close, adj_factor, turnover_rate_f, volume_ratio, pe, total_share,
                  float_share, free_share, total_market_cap, ohlcv_source, basic_source, adj_source
                ) SELECT
                  trade_date, code, open, high, low, close, volume, amount, turnover_rate,
                  change_pct, pe_ttm, pb, float_market_cap, source, source_status, captured_at,
                  pre_close, adj_factor, turnover_rate_f, volume_ratio, pe, total_share,
                  float_share, free_share, total_market_cap, ohlcv_source, basic_source, adj_source
                FROM incoming_daily_bars
                ON CONFLICT(trade_date, code) DO UPDATE SET
                  open=excluded.open, high=excluded.high, low=excluded.low, close=excluded.close,
                  volume=excluded.volume, amount=excluded.amount,
                  turnover_rate=COALESCE(excluded.turnover_rate, daily_bars.turnover_rate),
                  change_pct=excluded.change_pct, pe_ttm=COALESCE(excluded.pe_ttm, daily_bars.pe_ttm),
                  pb=COALESCE(excluded.pb, daily_bars.pb), pe=COALESCE(excluded.pe, daily_bars.pe),
                  float_market_cap=COALESCE(excluded.float_market_cap, daily_bars.float_market_cap),
                  pre_close=COALESCE(excluded.pre_close, daily_bars.pre_close),
                  adj_factor=COALESCE(excluded.adj_factor, daily_bars.adj_factor),
                  turnover_rate_f=COALESCE(excluded.turnover_rate_f, daily_bars.turnover_rate_f),
                  volume_ratio=COALESCE(excluded.volume_ratio, daily_bars.volume_ratio),
                  total_share=COALESCE(excluded.total_share, daily_bars.total_share),
                  float_share=COALESCE(excluded.float_share, daily_bars.float_share),
                  free_share=COALESCE(excluded.free_share, daily_bars.free_share),
                  total_market_cap=COALESCE(excluded.total_market_cap, daily_bars.total_market_cap),
                  ohlcv_source=CASE WHEN excluded.ohlcv_source='' THEN daily_bars.ohlcv_source ELSE excluded.ohlcv_source END,
                  basic_source=CASE WHEN excluded.basic_source='' THEN daily_bars.basic_source ELSE excluded.basic_source END,
                  adj_source=CASE WHEN excluded.adj_source='' THEN daily_bars.adj_source ELSE excluded.adj_source END,
                  source=excluded.source, source_status=excluded.source_status, captured_at=excluded.captured_at
                """,
            )
            conn.unregister("incoming_daily_bars")
        return len(prepared)

    def upsert_trade_calendar(self, rows: list[dict[str, Any]], source: str) -> int:
        prepared = [
            (row.get("trade_date"), bool(row.get("is_open")), source, _now())
            for row in rows
            if row.get("trade_date")
        ]
        if not prepared:
            return 0
        with _LOCK, self.connect() as conn:
            conn.executemany("INSERT OR REPLACE INTO trade_calendar VALUES (?, ?, ?, ?)", prepared)
        return len(prepared)

    def quarantine_unmatched_trade_date(self, trade_date: str, valid_codes: set[str]) -> int:
        if not valid_codes:
            return 0
        reason = "Tushare完整交易日批次未包含的旧源残留"
        with _LOCK, self.connect() as conn:
            conn.execute("CREATE TEMP TABLE valid_daily_codes(code VARCHAR PRIMARY KEY)")
            conn.executemany("INSERT INTO valid_daily_codes VALUES (?)", [(code,) for code in sorted(valid_codes)])
            candidates = int(
                conn.execute(
                    """
                    SELECT COUNT(*) FROM daily_bars d
                    LEFT JOIN valid_daily_codes v USING(code)
                    WHERE d.trade_date=CAST(? AS DATE) AND v.code IS NULL
                    """,
                    [trade_date],
                ).fetchone()[0]
                or 0
            )
            if candidates:
                conn.execute(
                    """
                    INSERT INTO daily_bars_quarantine
                    SELECT d.*, ?, ? FROM daily_bars d
                    LEFT JOIN valid_daily_codes v USING(code)
                    WHERE d.trade_date=CAST(? AS DATE) AND v.code IS NULL
                      AND NOT EXISTS (
                        SELECT 1 FROM daily_bars_quarantine q
                        WHERE q.trade_date=d.trade_date AND q.code=d.code AND q.quarantine_reason=?
                      )
                    """,
                    [reason, _now(), trade_date, reason],
                )
                conn.execute(
                    """
                    DELETE FROM daily_bars d
                    WHERE d.trade_date=CAST(? AS DATE)
                      AND NOT EXISTS (SELECT 1 FROM valid_daily_codes v WHERE v.code=d.code)
                    """,
                    [trade_date],
                )
            conn.execute("DROP TABLE valid_daily_codes")
        return candidates

    def record_source_audit(
        self,
        trade_date: str,
        source: str,
        api: str,
        row_count: int,
        expected_count: int,
        status: str,
        *,
        fallback_reason: str = "",
        confidence: str = "高",
        message: str = "",
    ) -> None:
        coverage = min(1.0, row_count / expected_count) if expected_count else (1.0 if row_count else 0.0)
        with _LOCK, self.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO data_source_audit
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [trade_date, source, api, _now(), row_count, expected_count, coverage, status,
                 fallback_reason, confidence, message],
            )

    def replace_membership_intervals(self, board_type: str, rows: list[dict[str, Any]]) -> int:
        prepared = []
        for row in rows:
            board_code = str(row.get("board_code") or "")
            stock_code = _normalized_code(str(row.get("stock_code") or row.get("code") or ""))
            valid_from = str(row.get("valid_from") or "")[:10] or None
            valid_to = str(row.get("valid_to") or "")[:10] or None
            if not board_code or not stock_code:
                continue
            key = "|".join([board_type, board_code, stock_code, valid_from or "", valid_to or ""])
            prepared.append(
                (
                    key, board_type, board_code, str(row.get("board_name") or board_code), stock_code,
                    valid_from, valid_to, bool(row.get("is_reconstructed")), str(row.get("source") or ""), _now(),
                )
            )
        with _LOCK, self.connect() as conn:
            conn.execute("DELETE FROM board_membership_intervals WHERE board_type=?", [board_type])
            if prepared:
                frame = pd.DataFrame.from_records(
                    prepared,
                    columns=[
                        "membership_key", "board_type", "board_code", "board_name", "stock_code",
                        "valid_from", "valid_to", "is_reconstructed", "source", "captured_at",
                    ],
                )
                conn.register("incoming_membership_intervals", frame)
                conn.execute("INSERT INTO board_membership_intervals SELECT * FROM incoming_membership_intervals")
                conn.unregister("incoming_membership_intervals")
        return len(prepared)

    def save_intraday_quotes(self, rows: list[dict[str, Any]], captured_at: datetime) -> int:
        prepared = []
        for row in rows:
            code = _normalized_code(str(row.get("code") or ""))
            if not code:
                continue
            prepared.append(
                (
                    captured_at.date().isoformat(), captured_at, code, row.get("name", ""),
                    _finite(row.get("close")), _finite(row.get("open")), _finite(row.get("high")),
                    _finite(row.get("low")), _finite(row.get("volume")), _finite(row.get("amount")),
                    _finite(row.get("turnover_rate")), _finite(row.get("change_pct")),
                    _finite(row.get("pe_ttm")), _finite(row.get("pb")), _finite(row.get("float_market_cap")),
                    row.get("sw1_name", ""), row.get("source", ""),
                )
            )
        with _LOCK, self.connect() as conn:
            if prepared:
                conn.executemany("INSERT OR REPLACE INTO intraday_quotes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", prepared)
            conn.execute("DELETE FROM intraday_quotes WHERE captured_at < ?", [captured_at - timedelta(days=7)])
        return len(prepared)

    def watchlist(self) -> list[str]:
        with self.connect() as conn:
            return [row[0] for row in conn.execute("SELECT code FROM crowding_watchlist ORDER BY created_at, code").fetchall()]

    def replace_watchlist(self, codes: list[str]) -> list[str]:
        with _LOCK, self.connect() as conn:
            conn.execute("DELETE FROM crowding_watchlist")
            conn.executemany("INSERT INTO crowding_watchlist VALUES (?, ?)", [(code, _now()) for code in codes])
        return codes

    def stock_backfill_status(self, codes: list[str] | None = None) -> dict[str, dict[str, Any]]:
        query = """
            SELECT code, status, requested_days, completed_dates, missing_dates, updated_at, error
            FROM stock_backfill_status
        """
        params: list[Any] = []
        if codes:
            placeholders = ",".join("?" for _ in codes)
            query += f" WHERE code IN ({placeholders})"
            params = list(codes)
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return {
            row[0]: {
                "code": row[0],
                "status": row[1],
                "requested_days": int(row[2] or 0),
                "completed_dates": int(row[3] or 0),
                "missing_dates": int(row[4] or 0),
                "updated_at": row[5].isoformat() if row[5] else "",
                "error": row[6] or "",
            }
            for row in rows
        }

    def save_stock_backfill_status(
        self,
        code: str,
        status: str,
        requested_days: int,
        completed_dates: int,
        missing_dates: int,
        error: str = "",
    ) -> None:
        with _LOCK, self.connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO stock_backfill_status
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    code,
                    status,
                    int(requested_days),
                    int(completed_dates),
                    int(missing_dates),
                    _now(),
                    error,
                ],
            )

    def stock_score_counts(self, codes: list[str], dates: list[str]) -> dict[str, int]:
        if not codes or not dates:
            return {code: 0 for code in codes}
        code_placeholders = ",".join("?" for _ in codes)
        date_placeholders = ",".join("?" for _ in dates)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT scope_id, COUNT(DISTINCT trade_date)
                FROM crowding_scores
                WHERE scope_type='stock' AND snapshot_type='正式日K'
                  AND scope_id IN ({code_placeholders})
                  AND trade_date IN ({date_placeholders})
                GROUP BY scope_id
                """,
                [*codes, *dates],
            ).fetchall()
        counts = {code: 0 for code in codes}
        counts.update({str(code): int(count or 0) for code, count in rows})
        return counts

    def missing_stock_score_dates(self, code: str, dates: list[str]) -> list[str]:
        if not dates:
            return []
        placeholders = ",".join("?" for _ in dates)
        with self.connect() as conn:
            existing = {
                str(row[0])
                for row in conn.execute(
                    f"""
                    SELECT trade_date FROM crowding_scores
                    WHERE scope_type='stock' AND snapshot_type='正式日K'
                      AND scope_id=? AND trade_date IN ({placeholders})
                    """,
                    [code, *dates],
                ).fetchall()
            }
        return [trade_date for trade_date in dates if trade_date not in existing]

    def valid_codes(self, codes: list[str]) -> set[str]:
        if not codes:
            return set()
        placeholders = ",".join("?" for _ in codes)
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT code FROM stock_master WHERE is_active AND code IN ({placeholders})", codes
            ).fetchall()
        return {row[0] for row in rows}

    def save_score(self, item: dict[str, Any]) -> None:
        self.save_scores([item])

    def save_scores(self, items: list[dict[str, Any]]) -> None:
        if not items:
            return
        columns = [
            "trade_date", "snapshot_type", "scope_type", "scope_id", "scope_name", "score",
            "raw_concentration", "level", "side", "trend", "coverage", "components_json",
            "source_status", "warnings_json", "as_of", "method_version",
        ]
        records = [
            [
                item["trade_date"], item["snapshot_type"], item["scope_type"], item["scope_id"],
                item["scope_name"], item.get("score"), item.get("raw_concentration"), item["level"],
                item["side"], item["trend"], item["coverage"],
                json.dumps(item["components"], ensure_ascii=False), item["source_status"],
                json.dumps(item["warnings"], ensure_ascii=False), item["as_of"], METHOD_VERSION,
            ]
            for item in items
        ]
        frame = pd.DataFrame.from_records(records, columns=columns)
        with _LOCK, self.connect() as conn:
            conn.register("incoming_crowding_scores", frame)
            conn.execute(
                """
                INSERT OR REPLACE INTO crowding_scores
                SELECT * FROM incoming_crowding_scores
                """,
            )
            conn.unregister("incoming_crowding_scores")

    def history(self, scope_type: str, scope_id: str, days: int = 60) -> list[dict[str, Any]]:
        snapshot_filter = "snapshot_type='正式日K'" if scope_type == "stock" else "snapshot_type IN ('正式日K', '盘中估算')"
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT trade_date, snapshot_type, score, raw_concentration, level, side, trend,
                       coverage, components_json, source_status, warnings_json, as_of
                FROM crowding_scores
                WHERE scope_type=? AND scope_id=?
                  AND {snapshot_filter}
                ORDER BY trade_date DESC, CASE WHEN snapshot_type='正式日K' THEN 0 ELSE 1 END
                LIMIT ?
                """,
                [scope_type, scope_id, max(1, min(int(days), 756))],
            ).fetchall()
        return [
            {
                "trade_date": str(row[0]), "snapshot_type": row[1], "score": row[2],
                "raw_concentration": row[3], "level": row[4], "side": row[5], "trend": row[6],
                "coverage": row[7], "components": json.loads(row[8] or "[]"),
                "source_status": row[9], "warnings": json.loads(row[10] or "[]"),
                "as_of": row[11].isoformat() if row[11] else "", "method_version": METHOD_VERSION,
            }
            for row in reversed(rows)
        ]


class MarketCrowdingService:
    def __init__(self, store: MarketCrowdingStore | None = None) -> None:
        self.store = store or MarketCrowdingStore()
        from .theme_leadership import ThemeLeadershipService

        self.theme_leadership = ThemeLeadershipService(self.store)
        self.router = get_data_source_router()
        self.progress_path = (
            _PROGRESS_PATH
            if self.store.db_path.resolve() == _DB_PATH.resolve()
            else self.store.db_path.with_name("bootstrap-progress.json")
        )
        self.snapshot_dir = (
            _SNAPSHOT_DIR
            if self.store.db_path.resolve() == _DB_PATH.resolve()
            else self.store.db_path.with_name("snapshots")
        )
        self._board_raw_cache: dict[str, dict[str, list[tuple[str, dict[str, float | None]]]]] = {}
        self._stock_backfill_lock = threading.Lock()
        self._stock_backfill_running: set[str] = set()

    def _invalidate_factor_cache(self) -> None:
        self._board_raw_cache.clear()

    def refresh_stock_master(self) -> dict[str, Any]:
        rows: list[dict[str, Any]] = []
        sources: list[str] = []
        warnings: list[str] = []
        try:
            by_code: dict[str, dict[str, Any]] = {}
            for list_status in ("D", "P", "L"):
                source_rows, source, _endpoint, _payload = self.router.tushare.stock_basic(list_status)
                sources.append(source)
                for item in source_rows:
                    code = _normalized_code(str(item.get("code") or ""))
                    if code and _CODE_RE.fullmatch(code):
                        by_code[code] = item
            rows = list(by_code.values())
        except Exception as exc:
            warnings.append(f"Tushare股票清单失败：{type(exc).__name__}")
        for market in (() if rows else ("hs", "bj")):
            try:
                source_rows, source, _endpoint, _payload = self.router.zhitu.stock_list(market)
                sources.append(source)
                for item in source_rows:
                    code = _normalized_code(str(item.get("dm") or item.get("code") or ""))
                    name = str(item.get("mc") or item.get("name") or "").strip()
                    if code and _CODE_RE.fullmatch(code):
                        rows.append(
                            {
                                "code": code, "name": name, "exchange": _exchange(code),
                                "is_st": "ST" in name.upper(), "is_active": True, "source": source,
                            }
                        )
            except Exception as exc:
                warnings.append(f"知兔{market.upper()}股票清单失败：{type(exc).__name__}")
        if not rows:
            quote_rows, source, _cached, _age, _payload = self.router.eastmoney.all_a_quotes(
                ttl_seconds=900, data_id="market_crowding_master"
            )
            sources.append(source)
            for item in quote_rows:
                code = _normalized_code(str(item.get("f12") or ""))
                name = str(item.get("f14") or "").strip()
                if code:
                    rows.append(
                        {
                            "code": code, "name": name, "exchange": _exchange(code),
                            "sw1_name": _sw1_name(item.get("f100")), "is_st": "ST" in name.upper(),
                            "is_active": True, "source": source,
                        }
                    )
        self.store.upsert_master(rows)
        return {"count": len(rows), "sources": sorted(set(sources)), "warnings": warnings}

    def refresh_sw1_memberships(self, trade_date: str | None = None) -> dict[str, Any]:
        trade_date = trade_date or self._latest_completed_trade_date()
        classifications, source, _endpoint, _payload = self.router.tushare.sw1_classifications()
        if len(classifications) != 31:
            raise RuntimeError(f"申万一级行业数量异常：{len(classifications)}")
        intervals: list[dict[str, Any]] = []
        current_rows: list[tuple[str, str, str]] = []
        errors: list[str] = []
        for classification in classifications:
            board_code = str(classification.get("index_code") or "")
            board_name = str(classification.get("industry_name") or "").strip()
            if not board_code or not board_name:
                continue
            for flag in ("N", "Y"):
                try:
                    members, _source, _member_endpoint, _member_payload = self.router.tushare.sw1_members(board_code, flag)
                except Exception as exc:
                    errors.append(f"{board_code}:{flag}:{type(exc).__name__}")
                    continue
                for member in members:
                    intervals.append(
                        {
                            "board_code": board_code,
                            "board_name": board_name,
                            "stock_code": member.get("code"),
                            "valid_from": member.get("in_date") or None,
                            "valid_to": member.get("out_date") or None,
                            "is_reconstructed": False,
                            "source": source,
                        }
                    )
                    if flag == "Y":
                        current_rows.append((board_code, board_name, str(member.get("code") or "")))
        if errors:
            raise RuntimeError("申万成分获取不完整：" + "；".join(errors[:10]))
        interval_count = self.store.replace_membership_intervals("industry", intervals)
        self._invalidate_factor_cache()
        with _LOCK, self.store.connect() as conn:
            conn.execute("UPDATE stock_master SET sw1_code='', sw1_name='' WHERE is_active")
            if current_rows:
                conn.executemany(
                    "UPDATE stock_master SET sw1_code=?, sw1_name=?, source=? WHERE code=?",
                    [(board_code, board_name, source, code) for board_code, board_name, code in current_rows if code],
                )
            conn.execute("DELETE FROM board_memberships WHERE board_type='industry' AND trade_date=?", [trade_date])
            conn.executemany(
                "INSERT OR REPLACE INTO board_memberships VALUES (?, 'industry', ?, ?, ?, FALSE, ?)",
                [(trade_date, board_code, board_name, code, source) for board_code, board_name, code in current_rows if code],
            )
        self.store.record_source_audit(
            trade_date, source, "index_classify+index_member_all", len(current_rows), len(current_rows), "完成",
            message=f"31个申万一级行业，{interval_count}条成员有效期记录",
        )
        return {
            "status": "已完成", "trade_date": trade_date, "industries": len(classifications),
            "current_members": len(current_rows), "intervals": interval_count, "source": source,
        }

    def _trade_sessions(self, end_date: str, count: int = BOOTSTRAP_SESSIONS) -> list[str]:
        end = date.fromisoformat(end_date)
        start = end - timedelta(days=max(1_800, int(count * 1.8)))
        rows, source, _endpoint, _payload = self.router.tushare.trade_calendar(start.isoformat(), end_date)
        self.store.upsert_trade_calendar(rows, source)
        sessions = sorted(row["trade_date"] for row in rows if row.get("is_open") and row.get("trade_date") <= end_date)
        return sessions[-count:]

    def _audit_complete(self, trade_date: str) -> bool:
        with _LOCK, self.store.connect() as conn:
            rows = conn.execute(
                """
                SELECT api, status, coverage FROM data_source_audit
                WHERE trade_date=? AND source IN ('market-data-router', 'tushare')
                  AND api IN ('daily', 'daily_basic', 'adj_factor')
                ORDER BY CASE WHEN source='market-data-router' THEN 0 ELSE 1 END
                """,
                [trade_date],
            ).fetchall()
        status: dict[str, tuple[str, float]] = {}
        for api, value, coverage in rows:
            status.setdefault(str(api), (str(value), float(coverage or 0)))
        return all(status.get(api, ("", 0))[0] == "完成" and status[api][1] >= 0.97 for api in ("daily", "daily_basic", "adj_factor"))

    def _fallback_daily_rows(self, codes: set[str], trade_date: str) -> tuple[list[dict[str, Any]], list[str]]:
        rows: list[dict[str, Any]] = []
        warnings: list[str] = []
        for code in sorted(codes):
            selected: dict[str, Any] | None = None
            try:
                candidates, source, _endpoint, _payload = self.router.zhitu.daily_history(code, trade_date, trade_date)
                selected = next((row for row in candidates if row.get("trade_date") == trade_date), None)
                if selected:
                    selected = {**selected, "source": source, "ohlcv_source": f"{source}:daily_history"}
            except Exception as exc:
                warnings.append(f"{code}:zhitu:{type(exc).__name__}")
            if selected is None:
                try:
                    candidates, source, _cached, _age, _payload = self.router.eastmoney.stock_daily_history(
                        code, trade_date, trade_date, ttl_seconds=86_400
                    )
                    selected = next((row for row in candidates if row.get("trade_date") == trade_date), None)
                    if selected:
                        selected = {**selected, "source": source, "ohlcv_source": f"{source}:daily_history"}
                except Exception as exc:
                    warnings.append(f"{code}:eastmoney:{type(exc).__name__}")
            if selected:
                rows.append({**selected, "code": code, "trade_date": trade_date})
        return rows, warnings

    def _backfill_trade_date(self, trade_date: str) -> dict[str, Any]:
        errors: list[str] = []
        daily_rows: list[dict[str, Any]] = []
        basic_rows: list[dict[str, Any]] = []
        adj_rows: list[dict[str, Any]] = []
        fetches = dict((
            ("daily", self.router.tushare.daily),
            ("daily_basic", self.router.tushare.daily_basic),
            ("adj_factor", self.router.tushare.adj_factors),
        ))
        results: dict[str, tuple[list[dict[str, Any]], str]] = {}
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="tushare-date") as executor:
            future_names = {executor.submit(fetch, trade_date): api_name for api_name, fetch in fetches.items()}
            for future in as_completed(future_names):
                api_name = future_names[future]
                try:
                    rows, source, _endpoint, _payload = future.result()
                    results[api_name] = (rows, source)
                except Exception as exc:
                    errors.append(f"{api_name}:{type(exc).__name__}")
                    self.store.record_source_audit(
                        trade_date, "tushare", api_name, 0, 0, "失败",
                        confidence="低", message=type(exc).__name__,
                    )
        for api_name, (rows, _source) in results.items():
            if api_name == "daily":
                daily_rows = rows
            elif api_name == "daily_basic":
                basic_rows = rows
            else:
                adj_rows = rows
        if errors:
            return {"trade_date": trade_date, "status": "失败", "rows": 0, "errors": errors}
        expected_codes = {
            str(row.get("code") or "") for row in [*daily_rows, *basic_rows, *adj_rows] if row.get("code")
        }
        expected = len(expected_codes)
        if not daily_rows:
            return {"trade_date": trade_date, "status": "失败", "rows": 0, "errors": errors or ["daily:empty"]}
        daily_by_code = {row["code"]: row for row in daily_rows}
        basic_by_code = {row["code"]: row for row in basic_rows}
        adj_by_code = {row["code"]: row for row in adj_rows}
        fallback_limit = min(30, max(1, math.ceil(expected * 0.03)))
        missing_daily = set(basic_by_code) - set(daily_by_code)
        fallback_warnings: list[str] = []
        if 0 < len(missing_daily) <= fallback_limit:
            fallback_rows, fallback_warnings = self._fallback_daily_rows(missing_daily, trade_date)
            daily_by_code.update({row["code"]: row for row in fallback_rows})
        elif len(missing_daily) > fallback_limit:
            fallback_warnings.append(f"daily缺口{len(missing_daily)}只，超过逐股兜底上限{fallback_limit}只")
        merged: list[dict[str, Any]] = []
        for daily_row in daily_by_code.values():
            code = daily_row["code"]
            basic = basic_by_code.get(code, {})
            adj = adj_by_code.get(code, {})
            ohlcv_source = str(daily_row.get("ohlcv_source") or "tushare:daily")
            merged.append(
                {
                    **daily_row,
                    **{key: value for key, value in basic.items() if key not in {"code", "trade_date", "source"}},
                    **{key: value for key, value in adj.items() if key not in {"code", "trade_date", "source"}},
                    "source": "market-data-router",
                    "source_status": "正式回补" if len(basic_rows) / expected >= 0.97 and len(adj_rows) / expected >= 0.97 else "部分回补",
                    "ohlcv_source": ohlcv_source,
                    "basic_source": "tushare:daily_basic" if basic else "",
                    "adj_source": "tushare:adj_factor" if adj else "",
                }
            )
        inserted = self.store.upsert_daily_bars(merged)
        self._invalidate_factor_cache()
        for api_name, count in (("daily", len(daily_rows)), ("daily_basic", len(basic_rows)), ("adj_factor", len(adj_rows))):
            coverage = count / expected if expected else 0.0
            self.store.record_source_audit(
                trade_date, "tushare", api_name, count, expected,
                "完成" if coverage >= 0.97 else "部分完成",
                confidence="高" if coverage >= 0.97 else "低",
                message=f"覆盖{coverage:.2%}",
            )
        effective_counts = {
            "daily": len(daily_by_code),
            "daily_basic": sum(code in basic_by_code for code in daily_by_code),
            "adj_factor": sum(code in adj_by_code for code in daily_by_code),
        }
        for api_name, count in effective_counts.items():
            coverage = count / expected if expected else 0.0
            self.store.record_source_audit(
                trade_date, "market-data-router", api_name, count, expected,
                "完成" if coverage >= 0.97 else "部分完成",
                confidence="高" if coverage >= 0.97 else "低",
                fallback_reason="；".join(fallback_warnings[-10:]),
                message=f"Tushare优先，少量OHLCVA缺口按知兔、东方财富补齐；覆盖{coverage:.2%}",
            )
        quarantined = 0
        if self._audit_complete(trade_date):
            quarantined = self.store.quarantine_unmatched_trade_date(trade_date, set(daily_by_code))
        return {
            "trade_date": trade_date,
            "status": "已完成" if self._audit_complete(trade_date) else "部分完成",
            "rows": inserted,
            "daily": len(daily_by_code),
            "daily_basic": len(basic_rows),
            "adj_factor": len(adj_rows),
            "quarantined_legacy_rows": quarantined,
            "errors": fallback_warnings,
        }

    def _quote_rows(self, ttl_seconds: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        fetch_errors: list[str] = []
        rows: list[dict[str, Any]] = []
        source = ""
        cached = False
        age: int | None = None
        for data_id, candidate_ttl in (
            ("market_crowding_quotes", ttl_seconds),
            ("heatmap", 86_400),
            ("market_breadth", 86_400 * 30),
        ):
            try:
                rows, source, cached, age, _payload = self.router.eastmoney.all_a_quotes(
                    page_limit=80, ttl_seconds=candidate_ttl, data_id=data_id
                )
                if rows:
                    if data_id != "market_crowding_quotes":
                        source = f"{source}（{data_id}共享缓存）"
                    break
            except Exception as exc:
                fetch_errors.append(f"{data_id}:{type(exc).__name__}")
        if not rows:
            raise RuntimeError("全A行情新抓取和共享缓存均不可用：" + "；".join(fetch_errors))
        # The all-A cache can be several sessions old when the bulk Eastmoney
        # endpoint is unavailable. Reuse its universe, then overlay the
        # current Sina quote stream so market/board estimates remain intraday.
        if cached:
            base_source = source
            try:
                quote_map, realtime_source, realtime_cached, realtime_age, _ = self.router.sina.realtime_quotes(
                    [str(row.get("f12") or "") for row in rows]
                )
            except Exception as exc:
                quote_map = {}
                realtime_source = ""
                realtime_cached = False
                realtime_age = None
                fetch_errors.append(f"sina_overlay:{type(exc).__name__}")
            if quote_map:
                rows = [
                    {**row, **quote_map.get(_normalized_code(str(row.get("f12") or "")), {})}
                    for row in rows
                ]
                source = f"{realtime_source}（覆盖{len(quote_map)}只；底座{base_source}）"
                cached = realtime_cached
                age = realtime_age
        source_times = [
            datetime.fromtimestamp(float(value)).astimezone()
            for item in rows
            if (value := _finite(item.get("f124"))) is not None and value > 0
        ]
        for item in rows:
            value = str(item.get("sina_time") or "").strip()
            if not value:
                continue
            try:
                source_times.append(datetime.fromisoformat(value).astimezone())
            except ValueError:
                continue
        source_time = max(source_times) if source_times else None
        with self.store.connect() as conn:
            history_days = {
                row[0]: int(row[1]) for row in conn.execute("SELECT code, COUNT(*) FROM daily_bars GROUP BY code").fetchall()
            }
            master_by_code = {
                row[0]: {
                    "listing_date": str(row[1]) if row[1] else "",
                    "sw1_code": str(row[2] or ""),
                    "sw1_name": str(row[3] or ""),
                }
                for row in conn.execute(
                    "SELECT code, listing_date, sw1_code, sw1_name FROM stock_master"
                ).fetchall()
            }
        prepared: list[dict[str, Any]] = []
        master_rows: list[dict[str, Any]] = []
        excluded_stale = 0
        for item in rows:
            item_time: datetime | None = None
            try:
                if item.get("sina_time"):
                    item_time = datetime.fromisoformat(str(item["sina_time"])).astimezone()
                elif (timestamp := _finite(item.get("f124"))) is not None and timestamp > 0:
                    item_time = datetime.fromtimestamp(timestamp).astimezone()
            except (ValueError, TypeError, OverflowError):
                pass
            if item_time is None or source_time is None or item_time.date() != source_time.date():
                excluded_stale += 1
                continue
            code = _normalized_code(str(item.get("f12") or ""))
            name = str(item.get("f14") or "").strip()
            if not code or not _CODE_RE.fullmatch(code):
                continue
            master = master_by_code.get(code, {})
            sw1_name = str(master.get("sw1_name") or _sw1_name(item.get("f100")))
            sw1_code = str(master.get("sw1_code") or "")
            prepared.append(
                {
                    "code": code, "name": name, "open": _finite(item.get("f17")),
                    "high": _finite(item.get("f15")), "low": _finite(item.get("f16")),
                    "close": _finite(item.get("f2")), "volume": _finite(item.get("f5")),
                    "amount": _finite(item.get("f6")), "turnover_rate": _finite(item.get("f8")),
                    "change_pct": _finite(item.get("f3")), "pe_ttm": _finite(item.get("f9")),
                    "pb": _finite(item.get("f23")), "float_market_cap": _finite(item.get("f21")),
                    "sw1_code": sw1_code, "sw1_name": sw1_name,
                    "history_days": history_days.get(code, 0),
                    "listing_date": master.get("listing_date", ""), "source": source,
                    "source_updated_at": _iso(item_time),
                }
            )
            master_rows.append(
                {
                    "code": code, "name": name, "exchange": _exchange(code),
                    "sw1_code": sw1_code, "sw1_name": sw1_name,
                    "is_st": "ST" in name.upper(), "is_active": True, "source": source,
                }
            )
        self.store.upsert_master(master_rows)
        if excluded_stale:
            fetch_errors.append(f"排除跨日或无时间行情{excluded_stale}只，未将旧缓存冒充本次样本")
        data_date = source_time.date().isoformat() if source_time else ""
        return prepared, {
            "source": source, "cache_hit": cached, "cache_age_seconds": age, "count": len(prepared),
            "data_date": data_date, "captured_at": _iso(source_time) if source_time else "",
            "is_stale": bool(data_date and data_date != date.today().isoformat()), "fallback_errors": fetch_errors,
            "expected_quote_count": len(rows), "excluded_stale_count": excluded_stale,
        }

    def _load_daily_quote_rows(self, trade_date: str) -> list[dict[str, Any]]:
        """Load one completed session and resolve SW1 membership as it existed that day."""
        with self.store.connect() as conn:
            rows = conn.execute(
                """
                WITH history AS (
                  SELECT code, COUNT(*) AS history_days
                  FROM daily_bars WHERE trade_date<=CAST(? AS DATE) GROUP BY code
                ), membership AS (
                  SELECT stock_code,
                         ARG_MAX(board_code, COALESCE(valid_from, DATE '1900-01-01')) AS sw1_code,
                         ARG_MAX(board_name, COALESCE(valid_from, DATE '1900-01-01')) AS sw1_name
                  FROM board_membership_intervals
                  WHERE board_type='industry'
                    AND (valid_from IS NULL OR valid_from<=CAST(? AS DATE))
                    AND (valid_to IS NULL OR valid_to>=CAST(? AS DATE))
                  GROUP BY stock_code
                )
                SELECT d.code, m.name, d.open, d.high, d.low, d.close, d.volume, d.amount,
                       d.turnover_rate, d.change_pct, d.pe_ttm, d.pb, d.float_market_cap,
                       COALESCE(ms.sw1_code, m.sw1_code, '') AS sw1_code,
                       COALESCE(ms.sw1_name, m.sw1_name, '') AS sw1_name,
                       d.source, COALESCE(h.history_days, 0) AS history_days, m.listing_date
                FROM daily_bars d
                LEFT JOIN stock_master m USING(code)
                LEFT JOIN history h USING(code)
                LEFT JOIN membership ms ON ms.stock_code=d.code
                WHERE d.trade_date=CAST(? AS DATE)
                  AND COALESCE(m.is_active, TRUE) AND NOT COALESCE(m.is_st, FALSE)
                """,
                [trade_date, trade_date, trade_date, trade_date],
            ).fetchall()
        fields = [
            "code", "name", "open", "high", "low", "close", "volume", "amount",
            "turnover_rate", "change_pct", "pe_ttm", "pb", "float_market_cap",
            "sw1_code", "sw1_name", "source", "history_days", "listing_date",
        ]
        return [dict(zip(fields, row)) for row in rows]

    @staticmethod
    def _eligible_quote(row: dict[str, Any]) -> bool:
        history_days = int(row.get("history_days") or 0)
        known_listing_date = bool(str(row.get("listing_date") or ""))
        return (
            "ST" not in str(row.get("name") or "").upper()
            and (_finite(row.get("close")) or 0) > 0
            and (_finite(row.get("amount")) or 0) > 0
            and (not known_listing_date or history_days >= 60)
        )

    def _market_series(self, target_date: str, intraday_rows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        with self.store.connect() as conn:
            history = conn.execute(
                """
                WITH aged AS (
                  SELECT d.trade_date, d.code, d.close * COALESCE(NULLIF(d.adj_factor, 0), 1) AS close,
                         d.amount, d.turnover_rate, d.change_pct, m.listing_date,
                         AVG(d.close * COALESCE(NULLIF(d.adj_factor, 0), 1)) OVER (PARTITION BY d.code ORDER BY d.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) AS ma20,
                         STDDEV_SAMP(d.change_pct) OVER (PARTITION BY d.code ORDER BY d.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) AS vol20,
                         COUNT(*) OVER (PARTITION BY d.code ORDER BY d.trade_date ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS history_days
                  FROM daily_bars d
                  LEFT JOIN stock_master m USING(code)
                  WHERE d.trade_date >= CAST(? AS DATE) - INTERVAL 1500 DAY
                    AND d.trade_date <= CAST(? AS DATE)
                    AND d.close > 0 AND d.amount > 0
                    AND COALESCE(m.is_active, TRUE) AND NOT COALESCE(m.is_st, FALSE)
                ), base AS (
                  SELECT *,
                         ROW_NUMBER() OVER (PARTITION BY trade_date ORDER BY amount DESC NULLS LAST) AS amount_rank,
                         COUNT(*) OVER (PARTITION BY trade_date) AS stock_count
                  FROM aged WHERE listing_date IS NULL OR history_days >= 60
                ), daily AS (
                  SELECT trade_date, COUNT(*) AS stock_count, SUM(amount) AS total_amount,
                         SUM(CASE WHEN amount_rank <= CEIL(stock_count * 0.05) THEN amount ELSE 0 END) / NULLIF(SUM(amount), 0) AS concentration,
                         AVG(turnover_rate) AS turnover_heat,
                         AVG(CASE WHEN change_pct > 0 THEN 1.0 ELSE 0.0 END) AS advance_ratio,
                         AVG(CASE WHEN change_pct < 0 THEN 1.0 ELSE 0.0 END) AS decline_ratio,
                         AVG(CASE WHEN ma20 > 0 AND close > ma20 THEN 1.0 ELSE 0.0 END) AS above_ma20,
                         AVG(vol20) AS volatility, AVG(change_pct) AS direction
                  FROM base GROUP BY trade_date
                )
                SELECT trade_date, stock_count, total_amount, concentration, turnover_heat,
                       advance_ratio, decline_ratio, above_ma20, volatility, direction,
                       AVG(total_amount) OVER (ORDER BY trade_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING) AS amount_ma20
                FROM daily ORDER BY trade_date
                """,
                [target_date, target_date],
            ).fetchall()
        result = [
            {
                "trade_date": str(row[0]), "stock_count": int(row[1] or 0), "total_amount": _finite(row[2]),
                "top5_amount_concentration": _finite(row[3]), "turnover_heat": _finite(row[4]),
                "advance_ratio": _finite(row[5]), "decline_ratio": _finite(row[6]), "above_ma20": _finite(row[7]),
                "volatility": _finite(row[8]), "direction": _finite(row[9]), "amount_ma20": _finite(row[10]),
            }
            for row in history
        ]
        for item in result:
            breadth = _mean([item["advance_ratio"], item["above_ma20"]])
            item["price_strength_breadth"] = None if breadth is None else abs(breadth - 0.5) * 2
            item["comovement"] = max(item["advance_ratio"] or 0, item["decline_ratio"] or 0)
            item["instant_concentration"] = item["top5_amount_concentration"]
        if intraday_rows is not None:
            eligible = [row for row in intraday_rows if self._eligible_quote(row)]
            amounts = sorted((_finite(row.get("amount")) or 0 for row in eligible), reverse=True)
            total_amount = sum(amounts)
            count = len(eligible)
            latest = {
                "trade_date": target_date,
                "stock_count": count,
                "total_amount": total_amount,
                "top5_amount_concentration": sum(amounts[: max(1, math.ceil(count * 0.05))]) / total_amount if total_amount else None,
                "turnover_heat": _mean(_finite(row.get("turnover_rate")) for row in eligible),
                "advance_ratio": sum((_finite(row.get("change_pct")) or 0) > 0 for row in eligible) / count if count else None,
                "decline_ratio": sum((_finite(row.get("change_pct")) or 0) < 0 for row in eligible) / count if count else None,
                "above_ma20": None,
                "volatility": None,
                "direction": _mean(_finite(row.get("change_pct")) for row in eligible),
                "amount_ma20": result[-1].get("amount_ma20") if result else None,
            }
            latest["price_strength_breadth"] = abs((latest["advance_ratio"] or 0.5) - 0.5) * 2
            latest["comovement"] = max(latest["advance_ratio"] or 0, latest["decline_ratio"] or 0)
            latest["instant_concentration"] = latest["top5_amount_concentration"]
            result = [item for item in result if item["trade_date"] != target_date]
            result.append(latest)
        smoothed_factors = (
            "top5_amount_concentration", "turnover_heat", "price_strength_breadth", "volatility", "comovement"
        )
        raw_factor_series = {factor: [entry.get(factor) for entry in result] for factor in smoothed_factors}
        for index, item in enumerate(result):
            prior = result[:index]
            amount_windows: dict[int, float | None] = {}
            for window in HORIZON_WEIGHTS:
                sample = [entry.get("total_amount") for entry in prior[-window:]]
                baseline = _mean(sample) if len(sample) >= window else None
                amount_windows[window] = (
                    item["total_amount"] / baseline
                    if item.get("total_amount") is not None and (baseline or 0) > 0 else None
                )
            item["amount_expansion"] = _weighted_horizons(amount_windows)
            for factor in smoothed_factors:
                values: dict[int, float | None] = {}
                for window in HORIZON_WEIGHTS:
                    sample = raw_factor_series[factor][max(0, index - window + 1) : index + 1]
                    values[window] = _mean(sample) if len(sample) >= window else None
                item[factor] = _weighted_horizons(values)
        return result

    def _market_item(
        self,
        trade_date: str,
        snapshot_type: str,
        as_of: str,
        quote_rows: list[dict[str, Any]] | None,
        source_status: str,
        warnings: list[str],
    ) -> dict[str, Any]:
        series = self._market_series(trade_date, quote_rows)
        current = next((item for item in reversed(series) if item["trade_date"] == trade_date), series[-1] if series else {})
        prior = [item for item in series if item.get("trade_date", "") < trade_date][-HISTORY_DAYS:]
        raw = {key: _finite(current.get(key)) for key in MARKET_WEIGHTS}
        histories = {key: [_finite(item.get(key)) for item in prior] for key in MARKET_WEIGHTS}
        score, factor_coverage, components = aggregate_component_scores(raw, histories, MARKET_WEIGHTS)
        expected = 0
        with self.store.connect() as conn:
            expected = int(
                conn.execute(
                    """
                    WITH history AS (SELECT code, COUNT(*) AS days FROM daily_bars GROUP BY code)
                    SELECT COUNT(*) FROM stock_master m LEFT JOIN history h USING(code)
                    WHERE m.is_active AND NOT m.is_st AND (m.listing_date IS NULL OR h.days >= 60)
                    """
                ).fetchone()[0]
                or 0
            )
        quoted = int(current.get("stock_count") or 0)
        stock_coverage = min(1.0, quoted / expected) if expected else (1.0 if quoted else 0.0)
        final_warnings = list(warnings)
        if snapshot_type == "正式日K" and stock_coverage < 0.90:
            score = None
            final_warnings.append("正式值全市场有效股票覆盖率低于90%，不输出综合分数")
        elif snapshot_type == "正式日K" and stock_coverage < 0.97:
            final_warnings.append("全市场有效股票覆盖率低于97%，置信度为低")
        if factor_coverage < MIN_EFFECTIVE_WEIGHT:
            final_warnings.append("有效因子权重低于70%，需先完成至少120个历史交易日回补")
        previous = self.store.history("market", "all-a", 6)
        five_ago = previous[-6].get("score") if len(previous) >= 6 else None
        item = {
            "method_version": METHOD_VERSION, "trade_date": trade_date, "as_of": as_of,
            "snapshot_type": snapshot_type, "scope_type": "market", "scope_id": "all-a", "scope_name": "全A",
            "score": score, "raw_concentration": _finite(current.get("instant_concentration")),
            "level": crowding_level(score),
            "side": crowding_side(_finite(current.get("direction"))) if score is not None else "中性",
            "trend": crowding_trend(score, _finite(five_ago)), "coverage": round(stock_coverage, 4),
            "factor_coverage": factor_coverage, "components": components, "source_status": source_status,
            "warnings": list(dict.fromkeys(final_warnings)),
        }
        self.store.save_score(item)
        return item

    def _board_items(
        self,
        trade_date: str,
        snapshot_type: str,
        as_of: str,
        quote_rows: list[dict[str, Any]],
        board_type: Literal["industry", "concept"],
    ) -> list[dict[str, Any]]:
        eligible = [row for row in quote_rows if self._eligible_quote(row)]
        total_amount = sum(_finite(row.get("amount")) or 0 for row in eligible)
        groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        if board_type == "industry":
            for row in eligible:
                name = str(row.get("sw1_name") or "").strip()
                code = str(row.get("sw1_code") or "").strip()
                if name and code:
                    groups[(code, name)].append(row)
        else:
            with self.store.connect() as conn:
                memberships = conn.execute(
                    """
                    SELECT board_code, board_name, stock_code
                    FROM board_memberships
                    WHERE board_type='concept' AND trade_date=(SELECT MAX(trade_date) FROM board_memberships WHERE board_type='concept')
                    """
                ).fetchall()
            by_code = {row["code"]: row for row in eligible}
            for board_code, board_name, stock_code in memberships:
                if stock_code in by_code:
                    groups[(board_code, board_name)].append(by_code[stock_code])
        raw_by_board: dict[str, dict[str, float | None]] = {}
        meta: dict[str, tuple[str, int, float, float | None]] = {}
        for (board_code, board_name), members in groups.items():
            amounts = sorted((_finite(row.get("amount")) or 0 for row in members), reverse=True)
            board_amount = sum(amounts)
            changes = [_finite(row.get("change_pct")) for row in members]
            direction = _mean(changes)
            advance = sum((value or 0) > 0 for value in changes) / len(members)
            decline = sum((value or 0) < 0 for value in changes) / len(members)
            raw_by_board[board_code] = {
                "market_amount_share": board_amount / total_amount if total_amount else None,
                "turnover_heat": _mean(_finite(row.get("turnover_rate")) for row in members),
                "relative_momentum_ma20": abs(direction or 0),
                "relative_volatility": _sample_std(changes),
                "member_comovement": max(advance, decline),
                "internal_top5_concentration": sum(amounts[:5]) / board_amount if board_amount else None,
            }
            meta[board_code] = (board_name, len(members), direction or 0.0, board_amount)
        peer_values = {
            factor: [values.get(factor) for values in raw_by_board.values()]
            for factor in BOARD_WEIGHTS
        }
        with self.store.connect() as conn:
            if board_type == "industry":
                expected_rows = conn.execute(
                    """
                    SELECT bmi.board_code, COUNT(DISTINCT bmi.stock_code)
                    FROM board_membership_intervals bmi
                    JOIN stock_master m ON m.code=bmi.stock_code
                    WHERE bmi.board_type='industry'
                      AND (bmi.valid_from IS NULL OR bmi.valid_from<=CAST(? AS DATE))
                      AND (bmi.valid_to IS NULL OR bmi.valid_to>=CAST(? AS DATE))
                      AND m.is_active AND NOT m.is_st
                    GROUP BY bmi.board_code
                    """,
                    [trade_date, trade_date],
                ).fetchall()
            else:
                expected_rows = conn.execute(
                    """
                    SELECT board_code, COUNT(DISTINCT stock_code)
                    FROM board_memberships
                    WHERE board_type='concept'
                      AND trade_date=(SELECT MAX(trade_date) FROM board_memberships WHERE board_type='concept')
                    GROUP BY board_code
                    """
                ).fetchall()
            previous_rows = conn.execute(
                """
                SELECT scope_id, score FROM (
                  SELECT scope_id, score,
                         ROW_NUMBER() OVER (PARTITION BY scope_id ORDER BY trade_date DESC) AS position
                  FROM crowding_scores
                  WHERE scope_type=? AND snapshot_type='正式日K' AND trade_date<CAST(? AS DATE)
                ) ranked WHERE position=5
                """,
                [f"board_{board_type}", trade_date],
            ).fetchall()
        expected_by_board = {str(code): int(count or 0) for code, count in expected_rows}
        five_ago_by_board = {str(code): _finite(score) for code, score in previous_rows}
        output: list[dict[str, Any]] = []
        for board_code, raw in raw_by_board.items():
            board_name, count, direction, _amount = meta[board_code]
            histories = self._board_factor_histories(board_type, board_code, trade_date)
            score, factor_coverage, components = aggregate_component_scores(raw, histories, BOARD_WEIGHTS, peer_values)
            expected_members = expected_by_board.get(board_code, 0)
            coverage = min(1.0, count / expected_members) if expected_members else 0.0
            warnings: list[str] = []
            if count < 10:
                score = None
                warnings.append("有效成分股少于10只")
            if coverage < 0.80:
                score = None
                warnings.append("有效成分覆盖率低于80%")
            if factor_coverage < MIN_EFFECTIVE_WEIGHT:
                warnings.append("历史因子样本或有效权重不足")
            if board_type == "concept":
                warnings.append("概念历史采用当前成分回溯，存在成分漂移偏差")
            five_ago = five_ago_by_board.get(board_code)
            item = {
                "method_version": METHOD_VERSION, "trade_date": trade_date, "as_of": as_of,
                "snapshot_type": snapshot_type, "scope_type": f"board_{board_type}", "scope_id": board_code,
                "scope_name": board_name, "score": score,
                "raw_concentration": raw.get("internal_top5_concentration"), "level": crowding_level(score),
                "side": crowding_side(direction) if score is not None else "中性",
                "trend": crowding_trend(score, _finite(five_ago)),
                "coverage": coverage, "factor_coverage": factor_coverage, "member_count": count,
                "components": components, "source_status": "Tushare历史日K+当前行情", "warnings": warnings,
            }
            output.append(item)
        self.store.save_scores(output)
        return sorted(output, key=lambda item: (item["score"] is not None, item["score"] or -1), reverse=True)[:BOARD_RANK_LIMIT]

    def _board_expected_members(
        self, board_type: str, board_code: str, board_name: str, trade_date: str
    ) -> int:
        with self.store.connect() as conn:
            if board_type == "industry":
                return int(
                    conn.execute(
                        """
                        SELECT COUNT(DISTINCT bmi.stock_code)
                        FROM board_membership_intervals bmi
                        JOIN stock_master m ON m.code=bmi.stock_code
                        WHERE bmi.board_type='industry' AND bmi.board_code=?
                          AND (bmi.valid_from IS NULL OR bmi.valid_from<=CAST(? AS DATE))
                          AND (bmi.valid_to IS NULL OR bmi.valid_to>=CAST(? AS DATE))
                          AND m.is_active AND NOT m.is_st
                        """,
                        [board_code, trade_date, trade_date],
                    ).fetchone()[0]
                    or 0
                )
            return int(
                conn.execute(
                    """
                    SELECT COUNT(DISTINCT stock_code) FROM board_memberships
                    WHERE board_type='concept' AND board_code=?
                      AND trade_date=(SELECT MAX(trade_date) FROM board_memberships WHERE board_type='concept')
                    """,
                    [board_code],
                ).fetchone()[0]
                or 0
            )

    def _board_factor_histories(self, board_type: str, board_code: str, trade_date: str) -> dict[str, list[float | None]]:
        histories = {key: [] for key in BOARD_WEIGHTS}
        if board_type not in self._board_raw_cache:
            with self.store.connect() as conn:
                rows = conn.execute(
                """
                WITH market AS (
                  SELECT trade_date, SUM(amount) AS market_amount,
                         STDDEV_SAMP(change_pct) AS market_vol
                  FROM daily_bars
                  WHERE trade_date >= (SELECT MAX(trade_date) FROM daily_bars) - INTERVAL 1500 DAY
                    AND close > 0 AND amount > 0
                  GROUP BY trade_date
                ), base AS (
                  SELECT bmi.board_code, d.trade_date, d.amount, d.turnover_rate, d.change_pct,
                          ROW_NUMBER() OVER (
                            PARTITION BY bmi.board_code, d.trade_date ORDER BY d.amount DESC NULLS LAST
                          ) AS amount_rank
                  FROM daily_bars d
                  JOIN board_membership_intervals bmi
                    ON bmi.stock_code=d.code AND bmi.board_type=?
                   AND (
                     bmi.is_reconstructed
                     OR ((bmi.valid_from IS NULL OR d.trade_date>=bmi.valid_from)
                         AND (bmi.valid_to IS NULL OR d.trade_date<=bmi.valid_to))
                   )
                  WHERE d.trade_date >= (SELECT MAX(trade_date) FROM daily_bars) - INTERVAL 1500 DAY
                    AND d.close > 0 AND d.amount > 0
                ), board AS (
                  SELECT board_code, trade_date, COUNT(*) AS member_count, SUM(amount) AS board_amount,
                         SUM(CASE WHEN amount_rank <= 5 THEN amount ELSE 0 END) AS top5_amount,
                         AVG(turnover_rate) AS turnover_heat, AVG(change_pct) AS direction,
                         STDDEV_SAMP(change_pct) AS board_vol,
                         AVG(CASE WHEN change_pct > 0 THEN 1.0 ELSE 0.0 END) AS advance_ratio,
                         AVG(CASE WHEN change_pct < 0 THEN 1.0 ELSE 0.0 END) AS decline_ratio
                  FROM base GROUP BY board_code, trade_date
                )
                SELECT b.board_code, b.trade_date,
                       b.board_amount / NULLIF(m.market_amount, 0) AS market_amount_share,
                       b.turnover_heat, ABS(b.direction) AS relative_momentum_ma20,
                       b.board_vol / NULLIF(m.market_vol, 0) AS relative_volatility,
                       GREATEST(b.advance_ratio, b.decline_ratio) AS member_comovement,
                       b.top5_amount / NULLIF(b.board_amount, 0) AS internal_top5_concentration
                FROM board b JOIN market m USING(trade_date)
                WHERE b.member_count >= 10
                ORDER BY b.board_code, b.trade_date
                """,
                    [board_type],
                ).fetchall()
            grouped: dict[str, list[tuple[str, dict[str, float | None]]]] = defaultdict(list)
            for row in rows:
                grouped[str(row[0])].append(
                    (
                        str(row[1]),
                        {
                            "market_amount_share": _finite(row[2]), "turnover_heat": _finite(row[3]),
                            "relative_momentum_ma20": _finite(row[4]), "relative_volatility": _finite(row[5]),
                            "member_comovement": _finite(row[6]),
                            "internal_top5_concentration": _finite(row[7]),
                        },
                    )
                )
            weighted_grouped: dict[str, list[tuple[str, dict[str, float | None]]]] = {}
            for code, dated_records in grouped.items():
                raw_records = [record for _record_date, record in dated_records]
                weighted_records: list[tuple[str, dict[str, float | None]]] = []
                for index, (record_date, _record) in enumerate(dated_records):
                    weighted: dict[str, float | None] = {}
                    for factor in BOARD_WEIGHTS:
                        window_values: dict[int, float | None] = {}
                        for window in HORIZON_WEIGHTS:
                            sample = [
                                item.get(factor)
                                for item in raw_records[max(0, index - window + 1) : index + 1]
                            ]
                            window_values[window] = _mean(sample) if len(sample) >= window else None
                        weighted[factor] = _weighted_horizons(window_values)
                    weighted_records.append((record_date, weighted))
                weighted_grouped[code] = weighted_records
            self._board_raw_cache[board_type] = weighted_grouped
        weighted_records = [
            record for record_date, record in self._board_raw_cache[board_type].get(board_code, [])
            if record_date < trade_date
        ]
        if len(weighted_records) < MIN_STOCK_HISTORY:
            return histories
        histories = {
            factor: [record.get(factor) for record in weighted_records][-HISTORY_DAYS:]
            for factor in BOARD_WEIGHTS
        }
        return histories

    def _stock_items(self, trade_date: str, snapshot_type: str, as_of: str, quote_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return self._stock_items_for_codes(self.store.watchlist(), trade_date, snapshot_type, as_of, quote_rows)

    def _stock_items_for_codes(
        self,
        codes: list[str],
        trade_date: str,
        snapshot_type: str,
        as_of: str,
        quote_rows: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        codes = list(dict.fromkeys(_normalized_code(code) for code in codes if _normalized_code(code)))
        by_code = {row["code"]: row for row in quote_rows if self._eligible_quote(row)}
        all_amount = sum(_finite(row.get("amount")) or 0 for row in by_code.values())
        peer_raw: dict[str, list[float | None]] = {key: [] for key in STOCK_WEIGHTS}
        current_raw: dict[str, dict[str, float | None]] = {}
        stock_histories: dict[str, dict[str, list[float | None]]] = {}
        for code in codes:
            raw, histories = self._stock_factors(code, trade_date, by_code.get(code), all_amount)
            current_raw[code] = raw
            stock_histories[code] = histories
            for key in STOCK_WEIGHTS:
                peer_raw[key].append(raw.get(key))
        output: list[dict[str, Any]] = []
        for code in codes:
            quote = by_code.get(code) or {}
            raw = current_raw[code]
            score, factor_coverage, components = aggregate_component_scores(raw, stock_histories[code], STOCK_WEIGHTS, peer_raw)
            with self.store.connect() as conn:
                info = conn.execute("SELECT name FROM stock_master WHERE code=?", [code]).fetchone()
                bars = int(conn.execute("SELECT COUNT(*) FROM daily_bars WHERE code=? AND trade_date<=?", [code, trade_date]).fetchone()[0] or 0)
            warnings: list[str] = []
            if bars < MIN_STOCK_HISTORY:
                score = None
                warnings.append(f"有效日K仅{bars}根，少于120根")
            if factor_coverage < MIN_EFFECTIVE_WEIGHT:
                warnings.append("有效因子权重低于70%")
            previous = self.store.history("stock", code, 6)
            five_ago = previous[-6].get("score") if len(previous) >= 6 else None
            item = {
                "method_version": METHOD_VERSION, "trade_date": trade_date, "as_of": as_of,
                "snapshot_type": snapshot_type, "scope_type": "stock", "scope_id": code,
                "scope_name": str(quote.get("name") or (info[0] if info else code)), "score": score,
                "raw_concentration": raw.get("market_amount_share"), "level": crowding_level(score),
                "side": crowding_side(_finite(quote.get("change_pct"))) if score is not None else "中性",
                "trend": crowding_trend(score, _finite(five_ago)),
                "coverage": min(1.0, bars / MIN_STOCK_HISTORY), "factor_coverage": factor_coverage,
                "components": components, "source_status": "Tushare日K+daily_basic", "warnings": warnings,
            }
            self.store.save_score(item)
            output.append(item)
        return self._attach_stock_history_meta(output)

    def _stock_history_dates(self, days: int = STOCK_BACKFILL_DAYS) -> list[str]:
        with self.store.connect() as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT trade_date
                FROM daily_bars
                ORDER BY trade_date DESC
                LIMIT ?
                """,
                [max(1, min(int(days), HISTORY_DAYS))],
            ).fetchall()
        return [str(row[0]) for row in reversed(rows)]

    def _stock_history_meta(self, codes: list[str], days: int = STOCK_BACKFILL_DAYS) -> dict[str, dict[str, Any]]:
        codes = list(dict.fromkeys(_normalized_code(code) for code in codes if _normalized_code(code)))
        dates = self._stock_history_dates(days)
        counts = self.store.stock_score_counts(codes, dates)
        statuses = self.store.stock_backfill_status(codes)
        total = len(dates)
        output: dict[str, dict[str, Any]] = {}
        for code in codes:
            history_points = counts.get(code, 0)
            missing = max(0, total - history_points)
            stored = statuses.get(code, {})
            status = str(stored.get("status") or "")
            if missing == 0 and total:
                status = "done"
            elif status not in {"pending", "running", "partial", "failed"}:
                status = "partial" if history_points else "pending"
            output[code] = {
                "backfill_status": status,
                "history_points": history_points,
                "missing_history_dates": missing,
            }
        return output

    def _attach_stock_history_meta(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        meta = self._stock_history_meta([str(item.get("scope_id") or "") for item in items])
        for item in items:
            item.update(meta.get(str(item.get("scope_id") or ""), {}))
        return items

    def _stock_placeholder(self, code: str) -> dict[str, Any]:
        meta = self._stock_history_meta([code]).get(code, {})
        with self.store.connect() as conn:
            info = conn.execute("SELECT name FROM stock_master WHERE code=?", [code]).fetchone()
        status = str(meta.get("backfill_status") or "pending")
        label = "历史补齐中" if status in {"pending", "running"} else ("部分可用" if status == "partial" else "数据不足")
        return {
            "method_version": METHOD_VERSION,
            "trade_date": self._latest_completed_trade_date(),
            "as_of": _iso(),
            "snapshot_type": "正式日K",
            "scope_type": "stock",
            "scope_id": code,
            "scope_name": str(info[0] if info else code),
            "score": None,
            "raw_concentration": None,
            "level": label,
            "side": "中性",
            "trend": label,
            "coverage": 0.0,
            "factor_coverage": 0.0,
            "components": [],
            "source_status": "等待自选股历史回补",
            "warnings": ["自选股历史拥挤度正在补齐"],
            **meta,
        }

    def _official_watchlist_items(self) -> list[dict[str, Any]]:
        codes = self.store.watchlist()
        if not codes:
            return []
        path = self.snapshot_dir / "official-latest.json"
        payload: dict[str, Any] = {}
        if path.exists():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError):
                payload = {}
        by_code = {
            str(item.get("scope_id") or ""): item
            for item in payload.get("watchlist") or []
            if item.get("snapshot_type") == "正式日K"
        }
        latest_by_code: dict[str, dict[str, Any]] = {}
        for code in codes:
            history = self.store.history("stock", code, 1)
            if history:
                latest = history[-1]
                latest["scope_type"] = "stock"
                latest["scope_id"] = code
                latest["scope_name"] = by_code.get(code, {}).get("scope_name") or self._stock_placeholder(code)["scope_name"]
                latest["factor_coverage"] = by_code.get(code, {}).get("factor_coverage", 0.0)
                latest["member_count"] = by_code.get(code, {}).get("member_count")
                latest_by_code[code] = latest
        items = [latest_by_code.get(code) or by_code.get(code) or self._stock_placeholder(code) for code in codes]
        return self._attach_stock_history_meta(items)

    def _stock_raw_missing_dates(self, code: str, dates: list[str]) -> list[str]:
        if not dates:
            return []
        placeholders = ",".join("?" for _ in dates)
        with self.store.connect() as conn:
            existing = {
                str(row[0])
                for row in conn.execute(
                    f"""
                    SELECT trade_date FROM daily_bars
                    WHERE code=? AND trade_date IN ({placeholders})
                    """,
                    [code, *dates],
                ).fetchall()
            }
        return [trade_date for trade_date in dates if trade_date not in existing]

    def _ensure_stock_raw_dates(self, code: str, dates: list[str]) -> list[str]:
        missing = self._stock_raw_missing_dates(code, dates)
        if not missing:
            return []
        errors: list[str] = []
        ts_code = _ts_code(code)
        start_date, end_date = missing[0], missing[-1]
        try:
            daily_rows, _source, _endpoint, _payload = self.router.tushare.stock_daily(ts_code, start_date, end_date)
        except Exception as exc:
            daily_rows = []
            errors.append(f"daily:{type(exc).__name__}")
        try:
            basic_rows, _source, _endpoint, _payload = self.router.tushare.stock_daily_basic(ts_code, start_date, end_date)
        except Exception as exc:
            basic_rows = []
            errors.append(f"daily_basic:{type(exc).__name__}")
        try:
            adj_rows, _source, _endpoint, _payload = self.router.tushare.stock_adj_factors(ts_code, start_date, end_date)
        except Exception as exc:
            adj_rows = []
            errors.append(f"adj_factor:{type(exc).__name__}")

        daily_by_date = {str(row.get("trade_date")): row for row in daily_rows if row.get("trade_date")}
        basic_by_date = {str(row.get("trade_date")): row for row in basic_rows if row.get("trade_date")}
        adj_by_date = {str(row.get("trade_date")): row for row in adj_rows if row.get("trade_date")}
        merged: list[dict[str, Any]] = []
        for trade_date in missing:
            daily = daily_by_date.get(trade_date)
            if not daily:
                continue
            basic = basic_by_date.get(trade_date, {})
            adj = adj_by_date.get(trade_date, {})
            merged.append(
                {
                    **daily,
                    **{key: value for key, value in basic.items() if key not in {"code", "trade_date", "source"}},
                    **{key: value for key, value in adj.items() if key not in {"code", "trade_date", "source"}},
                    "source": "market-data-router",
                    "source_status": "单股按需回补",
                    "ohlcv_source": "tushare:daily:stock",
                    "basic_source": "tushare:daily_basic:stock" if basic else "",
                    "adj_source": "tushare:adj_factor:stock" if adj else "",
                }
            )
        if merged:
            self.store.upsert_daily_bars(merged)
            self._invalidate_factor_cache()
        unresolved = sorted(set(missing) - set(daily_by_date))
        if unresolved:
            errors.append(f"raw_missing:{len(unresolved)}")
        return errors

    def _update_official_watchlist_snapshot(self) -> None:
        official_path = self.snapshot_dir / "official-latest.json"
        if official_path.exists():
            try:
                payload = json.loads(official_path.read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError):
                payload = self._empty_overview()
        else:
            payload = self._empty_overview()
        payload["watchlist"] = self._official_watchlist_items()
        payload.setdefault("update_policy", {})["stock_mode"] = "正式日K"
        _atomic_json(official_path, payload)

    def backfill_watchlist_stock_history(self, code: str, days: int = STOCK_BACKFILL_DAYS) -> dict[str, Any]:
        code = _normalized_code(code)
        dates = self._stock_history_dates(days)
        requested_days = len(dates)
        missing_scores = self.store.missing_stock_score_dates(code, dates)
        self.store.save_stock_backfill_status(code, "running", requested_days, requested_days - len(missing_scores), len(missing_scores))
        errors = self._ensure_stock_raw_dates(code, dates)
        completed = requested_days - len(missing_scores)
        for trade_date in missing_scores:
            try:
                if self._stock_raw_missing_dates(code, [trade_date]):
                    errors.append(f"{trade_date}:raw_missing")
                    continue
                quote_rows = self._load_daily_quote_rows(trade_date)
                items = self._stock_items_for_codes([code], trade_date, "正式日K", f"{trade_date}T15:20:00+08:00", quote_rows)
                if items:
                    completed += 1
            except Exception as exc:
                errors.append(f"{trade_date}:{type(exc).__name__}")
            remaining = max(0, requested_days - completed)
            self.store.save_stock_backfill_status(code, "running", requested_days, completed, remaining, ";".join(errors[-5:]))
        # The latest stock row may have been created before its previous five
        # formal daily-K scores existed. Recompute the tail after backfill so
        # five-day trend is refreshed instead of staying at "数据不足".
        for trade_date in dates[-6:]:
            try:
                if self._stock_raw_missing_dates(code, [trade_date]):
                    continue
                quote_rows = self._load_daily_quote_rows(trade_date)
                self._stock_items_for_codes([code], trade_date, "正式日K", f"{trade_date}T15:20:00+08:00", quote_rows)
            except Exception as exc:
                errors.append(f"{trade_date}:tail:{type(exc).__name__}")
        meta = self._stock_history_meta([code], days).get(code, {})
        history_points = int(meta.get("history_points") or 0)
        missing = int(meta.get("missing_history_dates") or 0)
        if missing == 0:
            status = "done"
        elif history_points > 0:
            status = "partial"
        else:
            status = "failed" if errors else "pending"
        self.store.save_stock_backfill_status(code, status, requested_days, history_points, missing, ";".join(errors[-5:]))
        self._update_official_watchlist_snapshot()
        return {
            "code": code,
            "status": status,
            "requested_days": requested_days,
            "completed_dates": history_points,
            "missing_dates": missing,
            "errors": errors,
        }

    def _enqueue_stock_backfills(self, codes: list[str], days: int = STOCK_BACKFILL_DAYS) -> list[str]:
        pending: list[str] = []
        dates = self._stock_history_dates(days)
        for code in list(dict.fromkeys(_normalized_code(item) for item in codes if _normalized_code(item))):
            missing = self.store.missing_stock_score_dates(code, dates)
            if not missing:
                self.store.save_stock_backfill_status(code, "done", len(dates), len(dates), 0)
                continue
            with self._stock_backfill_lock:
                if code in self._stock_backfill_running:
                    pending.append(code)
                    continue
                self._stock_backfill_running.add(code)
            self.store.save_stock_backfill_status(code, "pending", len(dates), len(dates) - len(missing), len(missing))
            pending.append(code)

            def runner(stock_code: str = code) -> None:
                try:
                    self.backfill_watchlist_stock_history(stock_code, days)
                finally:
                    with self._stock_backfill_lock:
                        self._stock_backfill_running.discard(stock_code)

            threading.Thread(target=runner, name=f"crowding-stock-{code}", daemon=True).start()
        return pending

    def _stock_factors(
        self,
        code: str,
        trade_date: str,
        quote: dict[str, Any] | None,
        all_amount: float,
    ) -> tuple[dict[str, float | None], dict[str, list[float | None]]]:
        with self.store.connect() as conn:
            industry_row = conn.execute(
                """
                SELECT sw1_name,
                       (SELECT adj_factor FROM daily_bars WHERE code=? AND adj_factor IS NOT NULL ORDER BY trade_date DESC LIMIT 1)
                FROM stock_master WHERE code=?
                """,
                [code, code],
            ).fetchone()
            industry_name = str(industry_row[0] or "") if industry_row else ""
            latest_adj_factor = _finite(industry_row[1]) if industry_row else None
            rows = conn.execute(
                """
                WITH market AS (
                  SELECT trade_date, SUM(amount) AS total_amount, STDDEV_SAMP(change_pct) AS market_vol
                  FROM daily_bars WHERE trade_date<=? GROUP BY trade_date
                ), industry AS (
                  SELECT d.trade_date, AVG(d.change_pct) AS industry_change
                  FROM daily_bars d JOIN stock_master sm USING(code)
                  WHERE sm.sw1_name=? AND d.trade_date<=?
                  GROUP BY d.trade_date
                ), stock AS (
                  SELECT d.trade_date, d.close * COALESCE(NULLIF(d.adj_factor, 0), 1) AS close,
                         d.amount, d.turnover_rate, d.change_pct, d.pe_ttm, d.pb,
                         m.total_amount, m.market_vol, i.industry_change,
                         AVG(d.close * COALESCE(NULLIF(d.adj_factor, 0), 1)) OVER (ORDER BY d.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) AS ma20,
                         AVG(d.amount) OVER (ORDER BY d.trade_date ROWS BETWEEN 19 PRECEDING AND 1 PRECEDING) AS amount_ma20,
                         STDDEV_SAMP(d.change_pct) OVER (ORDER BY d.trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) AS vol20
                  FROM daily_bars d JOIN market m USING(trade_date) LEFT JOIN industry i USING(trade_date)
                  WHERE d.code=? AND d.trade_date<=?
                )
                SELECT * FROM stock ORDER BY trade_date DESC LIMIT 817
                """,
                [trade_date, industry_name, trade_date, code, trade_date],
            ).fetchall()
        records = [
            {
                "trade_date": str(row[0]), "close": _finite(row[1]), "amount": _finite(row[2]),
                "turnover": _finite(row[3]), "change": _finite(row[4]), "pe": _finite(row[5]), "pb": _finite(row[6]),
                "total_amount": _finite(row[7]), "market_vol": _finite(row[8]), "industry_change": _finite(row[9]),
                "ma20": _finite(row[10]), "amount_ma20": _finite(row[11]), "vol20": _finite(row[12]),
            }
            for row in reversed(rows)
        ]
        if quote and (not records or records[-1]["trade_date"] < trade_date):
            quote_close = _finite(quote.get("close"))
            adjusted_quote_close = quote_close * latest_adj_factor if quote_close is not None and latest_adj_factor else quote_close
            recent_closes = [entry.get("close") for entry in records[-19:]] + [adjusted_quote_close]
            recent_changes = [entry.get("change") for entry in records[-19:]] + [_finite(quote.get("change_pct"))]
            recent_amounts = [entry.get("amount") for entry in records[-20:]]
            records.append(
                {
                    "trade_date": trade_date, "close": adjusted_quote_close, "amount": _finite(quote.get("amount")),
                    "turnover": _finite(quote.get("turnover_rate")), "change": _finite(quote.get("change_pct")),
                    "pe": _finite(quote.get("pe_ttm")), "pb": _finite(quote.get("pb")),
                    "total_amount": all_amount, "market_vol": _sample_std(
                        _finite(item.get("change_pct")) for item in [quote]
                    ),
                    "industry_change": None, "ma20": _mean(recent_closes),
                    "amount_ma20": _mean(recent_amounts), "vol20": _sample_std(recent_changes),
                }
            )

        def metrics(item: dict[str, Any], index: int) -> dict[str, float | None]:
            close = item.get("close")
            ma20 = item.get("ma20")
            pe = item.get("pe")
            pb = item.get("pb")
            valuation_values = [value for value in (pe, pb) if value is not None and value > 0]
            bias = abs(close / ma20 - 1) if close is not None and (ma20 or 0) > 0 else None
            share_windows: dict[int, float | None] = {}
            turnover_windows: dict[int, float | None] = {}
            trend_windows: dict[int, float | None] = {}
            volatility_windows: dict[int, float | None] = {}
            expansion_windows: dict[int, float | None] = {}
            correlation_windows: dict[int, float | None] = {}
            for window in HORIZON_WEIGHTS:
                recent = records[max(0, index - window + 1) : index + 1]
                prior = records[max(0, index - window) : index]
                share_windows[window] = _mean(
                    entry["amount"] / entry["total_amount"]
                    if entry.get("amount") is not None and (entry.get("total_amount") or 0) > 0 else None
                    for entry in recent
                ) if len(recent) >= window else None
                turnover_windows[window] = _mean(entry.get("turnover") for entry in recent) if len(recent) >= window else None
                start_close = prior[0].get("close") if len(prior) >= window else None
                return_strength = abs(close / start_close - 1) if close is not None and (start_close or 0) > 0 else None
                excess_strength = _mean(
                    abs(float(entry["change"]) - float(entry["industry_change"])) / 100
                    if entry.get("change") is not None and entry.get("industry_change") is not None else None
                    for entry in recent
                )
                trend_windows[window] = _mean([return_strength, excess_strength])
                stock_vol = _sample_std(entry.get("change") for entry in recent)
                market_vol = _mean(entry.get("market_vol") for entry in recent)
                volatility_windows[window] = stock_vol / market_vol if stock_vol is not None and (market_vol or 0) > 0 else None
                amount_baseline = _mean(entry.get("amount") for entry in prior) if len(prior) >= window else None
                expansion_windows[window] = item["amount"] / amount_baseline if item.get("amount") is not None and (amount_baseline or 0) > 0 else None
                correlation_windows[window] = abs(value) if (value := _correlation(
                    [entry.get("change") for entry in recent],
                    [entry.get("industry_change") for entry in recent],
                )) is not None else None
            return {
                "market_amount_share": _weighted_horizons(share_windows),
                "turnover_heat": _weighted_horizons(turnover_windows),
                "ma20_bias_industry_excess": _mean([bias, _weighted_horizons(trend_windows)]),
                "relative_volatility": _weighted_horizons(volatility_windows),
                "amount_expansion": _weighted_horizons(expansion_windows),
                "industry_correlation": _weighted_horizons(correlation_windows),
                "valuation": _mean(valuation_values),
            }

        historical_metrics = [metrics(item, index) for index, item in enumerate(records)]
        histories = {key: [item.get(key) for item in historical_metrics[:-1]][-HISTORY_DAYS:] for key in STOCK_WEIGHTS}
        current = historical_metrics[-1] if historical_metrics else {key: None for key in STOCK_WEIGHTS}
        if quote and records and records[-1]["trade_date"] == trade_date:
            current = dict(current)
            current.update(
                {
                    "valuation": _mean([value for value in (_finite(quote.get("pe_ttm")), _finite(quote.get("pb"))) if value is not None and value > 0]),
                }
            )
        return current, histories

    def refresh(self, mode: Literal["estimate", "official", "recalculate"] = "recalculate") -> dict[str, Any]:
        captured_at = _now()
        trade_date = captured_at.date().isoformat()
        quote_rows: list[dict[str, Any]] = []
        source_meta: dict[str, Any] = {"source": "本地正式日K", "cache_hit": False, "count": 0}
        warnings: list[str] = []
        if mode == "estimate":
            quote_rows, source_meta = self._quote_rows(240)
            warnings.extend(source_meta.get("fallback_errors") or [])
            source_trade_date = str(source_meta.get("data_date") or "")
            if source_trade_date and source_trade_date != trade_date:
                warnings.append(f"全A行情实际数据日为{source_trade_date}，未伪装为{trade_date}快照")
                trade_date = source_trade_date
            self.store.save_intraday_quotes(quote_rows, captured_at)
        elif mode == "official":
            trade_date = self._latest_completed_trade_date()
            backfill = self._backfill_trade_date(trade_date)
            if backfill.get("status") != "已完成":
                raise RuntimeError(
                    f"Tushare {trade_date} 收盘数据覆盖不足，未冻结正式拥挤度："
                    f"{';'.join(backfill.get('errors') or [str(backfill.get('status'))])}"
                )
            quote_rows = self._load_daily_quote_rows(trade_date)
            source_meta = {
                "source": "tushare", "cache_hit": False, "count": len(quote_rows),
                "data_date": trade_date, "captured_at": _iso(captured_at), "is_stale": False,
            }
        else:
            with self.store.connect() as conn:
                latest = conn.execute("SELECT MAX(trade_date) FROM daily_bars").fetchone()[0]
                if latest:
                    trade_date = str(latest)
                    quote_rows = self._load_daily_quote_rows(trade_date)
                    source_meta["count"] = len(quote_rows)
        snapshot_type = "盘中估算" if mode == "estimate" else "正式日K"
        if not quote_rows:
            warnings.append("没有可用于本次计算的行情快照")
        market = self._market_item(
            trade_date, snapshot_type, _iso(captured_at), quote_rows or None, source_meta["source"], warnings
        )
        industries = self._board_items(trade_date, snapshot_type, _iso(captured_at), quote_rows, "industry")
        concepts = self._board_items(trade_date, snapshot_type, _iso(captured_at), quote_rows, "concept")
        self.theme_leadership.calculate(
            trade_date, snapshot_type, _iso(captured_at), quote_rows
        )
        stocks = (
            self._official_watchlist_items()
            if mode == "estimate"
            else self._stock_items(trade_date, snapshot_type, _iso(captured_at), quote_rows)
        )
        if mode == "estimate" and len(stocks) < len(self.store.watchlist()):
            warnings.append("部分自选股尚无正式日K拥挤度，等待收盘数据或手动正式重算")
        progress = self.bootstrap_status()
        payload = {
            "method_version": METHOD_VERSION, "trade_date": trade_date, "as_of": _iso(captured_at),
            "snapshot_type": snapshot_type, "market": market, "industry_rankings": industries,
            "concept_rankings": concepts, "watchlist": stocks, "source_status": source_meta,
            "bootstrap": progress, "update_policy": {
                "market_board_mode": "盘中估算", "market_board_interval_minutes": ESTIMATE_INTERVAL_MINUTES,
                "stock_mode": "正式日K",
            },
            "warnings": list(dict.fromkeys(warnings + market["warnings"])),
        }
        _atomic_json(self.snapshot_dir / ("estimate-latest.json" if mode == "estimate" else "official-latest.json"), payload)
        return payload

    def recalculate_history(self, days: int = 60, *, force_themes: bool = False) -> dict[str, Any]:
        with self.store.connect() as conn:
            dates = [
                str(row[0])
                for row in conn.execute(
                    "SELECT DISTINCT trade_date FROM daily_bars ORDER BY trade_date DESC LIMIT ?",
                    [max(1, min(int(days), 60))],
                ).fetchall()
            ]
            crowding_completed_dates = {
                str(row[0])
                for row in conn.execute(
                    """
                    SELECT trade_date
                    FROM crowding_scores
                    WHERE snapshot_type='正式日K'
                    GROUP BY trade_date
                    HAVING COUNT(*) FILTER (WHERE scope_type='market')>=1
                       AND COUNT(*) FILTER (WHERE scope_type='board_industry')>=31
                       AND COUNT(*) FILTER (WHERE scope_type='board_concept')>=1
                    """
                ).fetchall()
            }
            theme_completed_dates = {
                str(row[0])
                for row in conn.execute(
                    """
                    SELECT trade_date FROM theme_leadership_daily
                    WHERE snapshot_type='official'
                    GROUP BY trade_date HAVING COUNT(*)>=5
                    """
                ).fetchall()
            }
        dates.reverse()
        if force_themes:
            theme_completed_dates = set()
        completed_dates = crowding_completed_dates & theme_completed_dates
        pending_dates = [trade_date for trade_date in dates if trade_date not in completed_dates]
        state: dict[str, Any] = {
            "status": "回算中", "phase": "最近60日正式分数与主线日历", "total_dates": len(dates),
            "completed_dates": len(dates) - len(pending_dates), "errors": [], "updated_at": _iso(),
        }
        _atomic_json(self.progress_path, state)
        latest_payload: dict[str, Any] | None = None
        completed_before = len(dates) - len(pending_dates)
        for index, trade_date in enumerate(pending_dates, start=1):
            try:
                quote_rows = self._load_daily_quote_rows(trade_date)
                as_of = f"{trade_date}T15:20:00+08:00"
                source_meta = {"source": "tushare", "count": len(quote_rows), "data_date": trade_date}
                self.theme_leadership.calculate(trade_date, "正式日K", as_of, quote_rows)
                if trade_date in crowding_completed_dates:
                    state.update(completed_dates=completed_before + index, last_trade_date=trade_date, updated_at=_iso())
                    _atomic_json(self.progress_path, state)
                    continue
                market = self._market_item(trade_date, "正式日K", as_of, None, "tushare", [])
                industries = self._board_items(trade_date, "正式日K", as_of, quote_rows, "industry")
                concepts = self._board_items(trade_date, "正式日K", as_of, quote_rows, "concept")
                stocks = self._stock_items(trade_date, "正式日K", as_of, quote_rows)
                latest_payload = {
                    "method_version": METHOD_VERSION, "trade_date": trade_date, "as_of": as_of,
                    "snapshot_type": "正式日K", "market": market, "industry_rankings": industries,
                    "concept_rankings": concepts, "watchlist": stocks, "source_status": source_meta,
                    "update_policy": {
                        "market_board_mode": "盘中估算", "market_board_interval_minutes": ESTIMATE_INTERVAL_MINUTES,
                        "stock_mode": "正式日K",
                    },
                    "warnings": list(dict.fromkeys(market.get("warnings") or [])),
                }
            except Exception as exc:
                state["errors"] = (state["errors"] + [f"{trade_date}:{type(exc).__name__}"])[-30:]
            state.update(completed_dates=completed_before + index, last_trade_date=trade_date, updated_at=_iso())
            _atomic_json(self.progress_path, state)
        latest_date = dates[-1] if dates else ""
        if latest_payload is not None and latest_payload.get("trade_date") == latest_date:
            _atomic_json(self.snapshot_dir / "official-latest.json", latest_payload)
        snapshot_trade_date = ""
        snapshot_path = self.snapshot_dir / "official-latest.json"
        if snapshot_path.exists():
            try:
                snapshot_trade_date = str(json.loads(snapshot_path.read_text(encoding="utf-8")).get("trade_date") or "")
            except Exception:
                snapshot_trade_date = ""
        state.update(
            status="已完成" if not state["errors"] else "部分完成",
            phase="完成", finished_at=_iso(), snapshot_trade_date=snapshot_trade_date,
        )
        _atomic_json(self.progress_path, state)
        return state

    def overview(self) -> dict[str, Any]:
        candidates = [self.snapshot_dir / "estimate-latest.json", self.snapshot_dir / "official-latest.json"]
        now = _now()
        selected: tuple[str, int, datetime, dict[str, Any]] | None = None
        for path in candidates:
            if path.exists():
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                    as_of = datetime.fromisoformat(payload["as_of"])
                    age = (now - as_of.astimezone()).total_seconds()
                    if path.name.startswith("estimate") and age > ESTIMATE_STALE_AFTER_MINUTES * 60:
                        payload.setdefault("warnings", []).append("盘中估算快照已过期，等待下一次估算或正式收盘刷新")
                    if age > 36 * 3600:
                        payload.setdefault("warnings", []).append("拥挤度快照已过期，等待补拉或正式收盘刷新")
                    trade_date = str(payload.get("trade_date") or "")
                    snapshot_rank = 2 if path.name.startswith("official") else 1
                    candidate = (trade_date, snapshot_rank, as_of, payload)
                    if selected is None or candidate[:3] > selected[:3]:
                        selected = candidate
                except Exception:
                    continue
        if selected is not None:
            payload = selected[3]
            payload["watchlist"] = self._official_watchlist_items()
            payload.setdefault("update_policy", {
                "market_board_mode": "盘中估算",
                "market_board_interval_minutes": ESTIMATE_INTERVAL_MINUTES,
                "stock_mode": "正式日K",
            })
            payload["bootstrap"] = self.bootstrap_status()
            return payload
        return self._empty_overview()

    def _empty_overview(self) -> dict[str, Any]:
        progress = self.bootstrap_status()
        warning = "尚无拥挤度快照，请先执行历史初始化或正式日K刷新"
        return {
            "method_version": METHOD_VERSION, "trade_date": "", "as_of": _iso(), "snapshot_type": "待初始化",
            "market": {
                "method_version": METHOD_VERSION, "trade_date": "", "as_of": _iso(), "snapshot_type": "待初始化",
                "scope_type": "market", "scope_id": "all-a", "scope_name": "全A", "score": None,
                "raw_concentration": None, "level": "数据不足", "side": "中性", "trend": "数据不足",
                "coverage": 0.0, "factor_coverage": 0.0, "components": [], "source_status": "待初始化", "warnings": [warning],
            },
            "industry_rankings": [], "concept_rankings": [], "watchlist": [],
            "source_status": {"source": "本地DuckDB", "count": 0}, "bootstrap": progress,
            "update_policy": {
                "market_board_mode": "盘中估算", "market_board_interval_minutes": ESTIMATE_INTERVAL_MINUTES,
                "stock_mode": "正式日K",
            },
            "warnings": [warning],
        }

    def bootstrap_status(self) -> dict[str, Any]:
        warehouse = self._warehouse_status()
        stock_history = self._stock_history_status()
        if self.progress_path.exists():
            try:
                progress = json.loads(self.progress_path.read_text(encoding="utf-8"))
                if isinstance(progress, dict):
                    for key, value in stock_history.items():
                        progress.setdefault(key, value)
                    progress.update(warehouse)
                    warehouse_trade_date = str(warehouse.get("warehouse_trade_date") or "")
                    target_trade_date = str(progress.get("target_trade_date") or "")
                    if warehouse_trade_date and (not target_trade_date or warehouse_trade_date > target_trade_date):
                        progress["target_trade_date"] = warehouse_trade_date
                    snapshot_trade_date = str(warehouse.get("snapshot_trade_date") or "")
                    if snapshot_trade_date:
                        progress["snapshot_trade_date"] = snapshot_trade_date
                    if warehouse.get("trading_days", 0) >= BOOTSTRAP_SESSIONS and not progress.get("errors"):
                        progress["status"] = "已完成"
                    return progress
            except Exception:
                pass
        if warehouse.get("trading_days", 0):
            return {**stock_history, **warehouse}
        return stock_history

    def _stock_history_status(self) -> dict[str, Any]:
        with self.store.connect() as conn:
            count = int(
                conn.execute(
                    """
                    SELECT COUNT(*)
                    FROM (
                        SELECT d.code
                        FROM daily_bars d
                        JOIN stock_master m ON m.code=d.code
                        WHERE m.is_active AND NOT m.is_st
                        GROUP BY d.code
                        HAVING COUNT(*)>=?
                    )
                    """,
                    [MIN_STOCK_HISTORY],
                ).fetchone()[0]
                or 0
            )
            total = int(
                conn.execute("SELECT COUNT(*) FROM stock_master WHERE is_active AND NOT is_st").fetchone()[0]
                or 0
            )
            days = int(conn.execute("SELECT COUNT(DISTINCT trade_date) FROM daily_bars").fetchone()[0] or 0)
        return {
            "status": "待初始化" if count == 0 else ("已完成" if total and count >= total else "部分完成"),
            "completed_stocks": count,
            "total_stocks": total,
            "trading_days": days,
        }

    def _warehouse_status(self) -> dict[str, Any]:
        snapshot_trade_date = ""
        snapshot_path = self.snapshot_dir / "official-latest.json"
        if snapshot_path.exists():
            try:
                snapshot_trade_date = str(json.loads(snapshot_path.read_text(encoding="utf-8")).get("trade_date") or "")
            except Exception:
                snapshot_trade_date = ""
        try:
            with self.store.connect() as conn:
                latest = conn.execute("SELECT MAX(trade_date) FROM daily_bars").fetchone()[0]
                trading_days = int(conn.execute("SELECT COUNT(DISTINCT trade_date) FROM daily_bars").fetchone()[0] or 0)
                latest_trade_date = str(latest) if latest else ""
                latest_rows = 0
                latest_factor_rows = 0
                latest_expected = 0
                latest_coverage = 0.0
                latest_audit_complete = False
                if latest_trade_date:
                    latest_rows, latest_factor_rows = conn.execute(
                        """
                        SELECT COUNT(*),
                               SUM(CASE WHEN turnover_rate IS NOT NULL
                                          AND adj_factor IS NOT NULL
                                          AND float_market_cap IS NOT NULL
                                        THEN 1 ELSE 0 END)
                        FROM daily_bars
                        WHERE trade_date=?
                        """,
                        [latest_trade_date],
                    ).fetchone()
                    audit_rows = conn.execute(
                        """
                        SELECT api, row_count, expected_count, coverage, status
                        FROM data_source_audit
                        WHERE trade_date=? AND source='market-data-router'
                          AND api IN ('daily', 'daily_basic', 'adj_factor')
                        """,
                        [latest_trade_date],
                    ).fetchall()
                    latest_expected = max((int(row[2] or 0) for row in audit_rows), default=int(latest_rows or 0))
                    coverage_values = [float(row[3] or 0) for row in audit_rows]
                    latest_coverage = min(coverage_values) if coverage_values else (
                        min(1.0, float(latest_rows or 0) / latest_expected) if latest_expected else 0.0
                    )
                    completed = {
                        str(row[0])
                        for row in audit_rows
                        if float(row[3] or 0) >= 0.97 and str(row[4]) in {"完成", "已完成"}
                    }
                    latest_audit_complete = {"daily", "daily_basic", "adj_factor"} <= completed
        except Exception as exc:
            return {"status": "待初始化", "warehouse_error": type(exc).__name__}
        status = "已完成" if trading_days >= BOOTSTRAP_SESSIONS and latest_audit_complete else (
            "部分完成" if trading_days else "待初始化"
        )
        return {
            "status": status,
            "warehouse_trade_date": latest_trade_date,
            "snapshot_trade_date": snapshot_trade_date,
            "trading_days": trading_days,
            "required_trading_days": BOOTSTRAP_SESSIONS,
            "latest_daily_rows": int(latest_rows or 0),
            "latest_factor_rows": int(latest_factor_rows or 0),
            "latest_expected_rows": int(latest_expected or 0),
            "latest_coverage": round(float(latest_coverage or 0.0), 6),
            "latest_audit_complete": latest_audit_complete,
        }

    def initialize_history(self, max_stocks: int | None = None, workers: int = 6) -> dict[str, Any]:
        master = self.refresh_stock_master()
        target = self._latest_completed_trade_date()
        sessions = self._trade_sessions(target, BOOTSTRAP_SESSIONS)
        if len(sessions) < BOOTSTRAP_SESSIONS:
            raise RuntimeError(f"Tushare交易日历仅返回{len(sessions)}个有效交易日")
        pending = [trade_date for trade_date in sessions if not self._audit_complete(trade_date)]
        if max_stocks is not None:
            pending = pending[: max(0, int(max_stocks))]
        state = {
            "status": "回补中", "phase": "日K与基础指标", "started_at": _iso(),
            "completed_sessions": len(sessions) - len(pending), "total_sessions": len(sessions),
            "pending_this_run": len(pending), "last_trade_date": "", "errors": [],
            "master": master,
        }
        _atomic_json(self.progress_path, state)
        completed_before = len(sessions) - len(pending)
        max_workers = max(1, min(int(workers), 6))
        with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="crowding-history") as executor:
            future_dates = {
                executor.submit(self._backfill_trade_date, trade_date): trade_date for trade_date in pending
            }
            for processed, future in enumerate(as_completed(future_dates), start=1):
                trade_date = future_dates[future]
                try:
                    result = future.result()
                except Exception as exc:
                    result = {"status": "失败", "errors": [type(exc).__name__], "rows": 0}
                if result["status"] != "已完成":
                    state["errors"] = (
                        state["errors"]
                        + [f"{trade_date}: {';'.join(result.get('errors') or [result['status']])}"]
                    )[-30:]
                state.update(
                    completed_sessions=completed_before + processed,
                    last_trade_date=trade_date,
                    current_result=result,
                    updated_at=_iso(),
                )
                _atomic_json(self.progress_path, state)
        state.update(phase="申万一级成分", updated_at=_iso())
        _atomic_json(self.progress_path, state)
        try:
            sw1 = self.refresh_sw1_memberships(target)
        except Exception as exc:
            sw1 = {"status": "失败", "error": type(exc).__name__}
            state["errors"] = (state["errors"] + [f"申万一级:{type(exc).__name__}"])[-30:]
        state.update(phase="概念成分", sw1=sw1, updated_at=_iso())
        _atomic_json(self.progress_path, state)
        membership = self.refresh_concept_memberships(max_boards=None if max_stocks is None else 0)
        state.update(phase="最近60日分数回算", membership=membership, master=master, updated_at=_iso())
        _atomic_json(self.progress_path, state)
        recalculation = self.recalculate_history(60)
        recalculation.update(membership=membership, sw1=sw1, master=master)
        _atomic_json(self.progress_path, recalculation)
        return recalculation

    def refresh_concept_memberships(self, max_boards: int | None = None) -> dict[str, Any]:
        if max_boards == 0:
            return {"status": "跳过", "boards": 0, "members": 0}
        warnings: list[str] = []
        source = "unknown"
        try:
            self.router.tushare.api(
                "ths_index", {"exchange": "A", "type": "N"},
                ("ts_code", "name", "count", "exchange", "list_date", "type"), attempts=1,
            )
        except Exception as exc:
            warnings.append(f"Tushare概念接口不可用，已降级知兔：{type(exc).__name__}")
        try:
            sector_rows, source, _endpoint, _payload = self.router.zhitu.sector_list()
            boards = [
                {"code": str(row.get("dm") or ""), "name": str(row.get("mc") or "")}
                for row in sector_rows
                if str(row.get("mc") or "").startswith("GN")
            ]
        except Exception as exc:
            warnings.append(f"知兔概念列表不可用：{type(exc).__name__}")
            boards_raw, source, _cached, _age, _payload = self.router.eastmoney.board_list("concept", ttl_seconds=86_400)
            boards = [{"code": str(row.get("f12") or ""), "name": str(row.get("f14") or "")} for row in boards_raw]
        if max_boards is not None:
            boards = boards[:max_boards]
        trade_date = self._latest_completed_trade_date()
        rows: list[tuple[Any, ...]] = []
        intervals: list[dict[str, Any]] = []
        for board in boards:
            board_code = str(board.get("code") or "")
            raw_name = str(board.get("name") or board_code)
            board_name = raw_name[2:] if raw_name.startswith("GN") else raw_name
            if not board_code:
                continue
            try:
                if raw_name.startswith("GN"):
                    members, member_source, _endpoint, _payload = self.router.zhitu.sector_members(raw_name)
                    normalized = [(_normalized_code(str(member.get("dm") or "")), member_source) for member in members]
                else:
                    members, member_source, _cached, _age, _payload = self.router.eastmoney.board_constituents(board_code)
                    normalized = [(_normalized_code(str(member.get("f12") or "")), member_source) for member in members]
                valid_members = [(stock_code, member_source) for stock_code, member_source in normalized if stock_code]
                if len(valid_members) < 10:
                    continue
                for stock_code, member_source in valid_members:
                    rows.append((trade_date, "concept", board_code, board_name, stock_code, True, member_source))
                    intervals.append(
                        {
                            "board_code": board_code, "board_name": board_name, "stock_code": stock_code,
                            "valid_from": None, "valid_to": None, "is_reconstructed": True, "source": member_source,
                        }
                    )
            except Exception as exc:
                warnings.append(f"{board_name}:{type(exc).__name__}")
            time.sleep(0.03)
        with _LOCK, self.store.connect() as conn:
            if rows:
                conn.execute("DELETE FROM board_memberships WHERE board_type='concept' AND trade_date=?", [trade_date])
                frame = pd.DataFrame.from_records(
                    rows,
                    columns=[
                        "trade_date", "board_type", "board_code", "board_name", "stock_code",
                        "is_reconstructed", "source",
                    ],
                )
                conn.register("incoming_concept_memberships", frame)
                conn.execute("INSERT OR REPLACE INTO board_memberships SELECT * FROM incoming_concept_memberships")
                conn.unregister("incoming_concept_memberships")
        if intervals:
            self.store.replace_membership_intervals("concept", intervals)
            self._invalidate_factor_cache()
        existing = self._latest_concept_membership_status()
        if not rows and existing["members"]:
            fallback_reason = "本轮概念成分刷新未取得有效成员，复用最近一次有效概念成员快照"
            warnings.append(fallback_reason)
            self.store.record_source_audit(
                trade_date, source, "concept_memberships", existing["members"], existing["members"], "缓存复用",
                fallback_reason=fallback_reason,
                confidence="中",
                message=f"复用{existing['trade_date']}概念成分；{existing['boards']}个概念，{existing['members']}条成员",
            )
            return {
                "status": "缓存复用",
                "trade_date": existing["trade_date"],
                "boards": existing["boards"],
                "candidate_boards": len(boards),
                "members": existing["members"],
                "source": existing["source"] or source,
                "warnings": warnings[-20:],
            }
        self.store.record_source_audit(
            trade_date, source, "concept_memberships", len(rows), len(rows), "完成" if rows else "失败",
            confidence="中" if rows else "低", message=f"当前成分回溯；{len(boards)}个候选概念",
        )
        return {
            "status": "可用" if rows else "数据不足", "boards": len({row[2] for row in rows}),
            "candidate_boards": len(boards), "members": len(rows), "source": source, "warnings": warnings[-20:],
        }

    def _latest_concept_membership_status(self) -> dict[str, Any]:
        with self.store.connect() as conn:
            latest = conn.execute(
                "SELECT MAX(trade_date) FROM board_memberships WHERE board_type='concept'"
            ).fetchone()[0]
            if latest is None:
                return {"trade_date": "", "boards": 0, "members": 0, "stocks": 0, "source": ""}
            row = conn.execute(
                """
                SELECT COUNT(*) AS members,
                       COUNT(DISTINCT board_code) AS boards,
                       COUNT(DISTINCT stock_code) AS stocks,
                       string_agg(DISTINCT source, '+') AS source
                FROM board_memberships
                WHERE board_type='concept' AND trade_date=?
                """,
                [latest],
            ).fetchone()
        return {
            "trade_date": str(latest),
            "members": int(row[0] or 0),
            "boards": int(row[1] or 0),
            "stocks": int(row[2] or 0),
            "source": str(row[3] or ""),
        }

    def freeze_industry_memberships(self, trade_date: str) -> int:
        with _LOCK, self.store.connect() as conn:
            members = conn.execute(
                "SELECT code, sw1_name FROM stock_master WHERE is_active AND NOT is_st AND sw1_name<>''"
            ).fetchall()
            rows = [
                (trade_date, "industry", f"SW1:{name}", name, code, False, "知兔/东方财富申万分类快照")
                for code, name in members
            ]
            if rows:
                conn.executemany("INSERT OR REPLACE INTO board_memberships VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
        return len(rows)

    def catch_up(self, max_stocks: int | None = None) -> dict[str, Any]:
        master = self.refresh_stock_master()
        target = self._latest_completed_trade_date()
        sessions = self._trade_sessions(target, 30)
        with self.store.connect() as conn:
            initialized_days = int(conn.execute("SELECT COUNT(DISTINCT trade_date) FROM daily_bars").fetchone()[0] or 0)
        if not initialized_days:
            result = {
                "status": "等待手动初始化", "target_trade_date": target,
                "completed_stocks": 0, "total_stocks": 0,
                "message": "本地仓库尚无历史日K；07:30补采不会隐式启动816日全量初始化",
                "updated_at": _iso(),
            }
            _atomic_json(self.progress_path, result)
            return result
        pending = [trade_date for trade_date in sessions if not self._audit_complete(trade_date)]
        if max_stocks is not None:
            pending = pending[: max(0, int(max_stocks))]
        errors: list[str] = []
        updated = 0
        for trade_date in pending:
            backfill = self._backfill_trade_date(trade_date)
            updated += int(backfill.get("rows") or 0)
            if backfill.get("status") != "已完成":
                errors.append(f"{trade_date}:{';'.join(backfill.get('errors') or [backfill.get('status', '失败')])}")
        try:
            sw1 = self.refresh_sw1_memberships(target)
        except Exception as exc:
            sw1 = {"status": "失败", "error": type(exc).__name__}
            errors.append(f"申万一级:{type(exc).__name__}")
        with self.store.connect() as conn:
            concept_date = conn.execute("SELECT MAX(trade_date) FROM board_memberships WHERE board_type='concept'").fetchone()[0]
        membership = self.refresh_concept_memberships() if not concept_date or (date.fromisoformat(str(concept_date)) < date.fromisoformat(target) - timedelta(days=7)) else {"status": "未到刷新周期", "trade_date": str(concept_date)}
        theme_repair = self.repair_completed_theme_snapshots(sessions)
        errors.extend(theme_repair["errors"])
        result = {
            "status": "已完成" if not errors else "部分完成", "target_trade_date": target,
            "completed_sessions": len(sessions) - len(errors), "total_sessions": len(sessions),
            "pending_sessions": len(pending), "inserted_bars": updated, "errors": errors[-30:],
            "membership": membership, "sw1": sw1, "master": master,
            "theme_repair": theme_repair, "updated_at": _iso(),
        }
        _atomic_json(self.progress_path, result)
        return result

    def repair_completed_theme_snapshots(self, sessions: list[str]) -> dict[str, Any]:
        """Publish missing formal themes only after local daily-data audits pass."""
        with self.store.connect() as conn:
            completed = {
                str(row[0]) for row in conn.execute(
                    "SELECT DISTINCT trade_date FROM theme_leadership_daily WHERE snapshot_type='official'"
                ).fetchall()
            }
        repaired: list[str] = []
        errors: list[str] = []
        for trade_date in sessions:
            if trade_date in completed or not self._audit_complete(trade_date):
                continue
            try:
                rows = self._load_daily_quote_rows(trade_date)
                if rows and self.theme_leadership.calculate(
                    trade_date, "正式日K", _iso(), rows
                ):
                    repaired.append(trade_date)
            except Exception as exc:
                errors.append(f"主线正式快照{trade_date}:{type(exc).__name__}")
        return {"repaired_dates": repaired, "errors": errors}

    @staticmethod
    def _latest_completed_trade_date() -> str:
        today = date.today()
        cutoff = _now().replace(hour=15, minute=20, second=0, microsecond=0)
        try:
            import exchange_calendars as xcals

            calendar = xcals.get_calendar("XSHG")
            sessions = calendar.sessions_in_range(today - timedelta(days=20), today)
            dates = [session.date() for session in sessions]
            completed = [item for item in dates if item < today or (item == today and _now() >= cutoff)]
            if completed:
                return completed[-1].isoformat()
        except Exception:
            pass
        candidate = today if _now() >= cutoff else today - timedelta(days=1)
        while candidate.weekday() >= 5:
            candidate -= timedelta(days=1)
        return candidate.isoformat()

    def set_watchlist(self, codes: list[str]) -> dict[str, Any]:
        normalized = list(dict.fromkeys(_normalized_code(code) for code in codes if _normalized_code(code)))
        if len(normalized) > 30:
            raise ValueError("拥挤度自选股最多30只")
        invalid_format = [code for code in normalized if not _CODE_RE.fullmatch(code)]
        if invalid_format:
            raise ValueError(f"无效A股代码：{'、'.join(invalid_format)}")
        valid = self.store.valid_codes(normalized)
        if len(valid) != len(normalized):
            if not valid and normalized:
                self.refresh_stock_master()
                valid = self.store.valid_codes(normalized)
            invalid = [code for code in normalized if code not in valid]
            if invalid:
                raise ValueError(f"股票清单中不存在或已失效：{'、'.join(invalid)}")
        saved = self.store.replace_watchlist(normalized)
        pending = self._enqueue_stock_backfills(saved)
        self._update_official_watchlist_snapshot()
        return {"codes": saved, "count": len(saved), "pending_backfills": pending, "updated_at": _iso()}

    def refresh_watchlist(self) -> dict[str, Any]:
        """Refresh formal daily-K scores without recomputing market or boards."""
        trade_date = self._latest_completed_trade_date()
        as_of = _iso()
        quote_rows = self._load_daily_quote_rows(trade_date)
        watchlist = self._stock_items(trade_date, "正式日K", as_of, quote_rows)
        self._enqueue_stock_backfills(self.store.watchlist())
        official_path = self.snapshot_dir / "official-latest.json"
        if official_path.exists():
            try:
                payload = json.loads(official_path.read_text(encoding="utf-8"))
            except (OSError, ValueError, TypeError):
                payload = self._empty_overview()
        else:
            payload = self._empty_overview()
        payload["watchlist"] = watchlist
        payload.setdefault("update_policy", {})["stock_mode"] = "正式日K"
        _atomic_json(official_path, payload)
        return self.overview()


def _sample_std(values: Iterable[float | None]) -> float | None:
    clean = [float(value) for value in values if value is not None and math.isfinite(float(value))]
    if len(clean) < 2:
        return None
    mean = fmean(clean)
    return math.sqrt(sum((value - mean) ** 2 for value in clean) / (len(clean) - 1))


def _correlation(left: Iterable[float | None], right: Iterable[float | None]) -> float | None:
    pairs = [
        (float(a), float(b))
        for a, b in zip(left, right)
        if a is not None and b is not None and math.isfinite(float(a)) and math.isfinite(float(b))
    ]
    if len(pairs) < 10:
        return None
    left_mean = fmean(item[0] for item in pairs)
    right_mean = fmean(item[1] for item in pairs)
    covariance = sum((a - left_mean) * (b - right_mean) for a, b in pairs)
    left_scale = math.sqrt(sum((a - left_mean) ** 2 for a, _b in pairs))
    right_scale = math.sqrt(sum((b - right_mean) ** 2 for _a, b in pairs))
    if left_scale == 0 or right_scale == 0:
        return None
    return covariance / (left_scale * right_scale)


_SERVICE: MarketCrowdingService | None = None


def get_market_crowding_service() -> MarketCrowdingService:
    global _SERVICE
    if _SERVICE is None:
        _SERVICE = MarketCrowdingService()
    return _SERVICE


def get_crowding_overview() -> dict[str, Any]:
    try:
        return get_market_crowding_service().overview()
    except duckdb.IOException as exc:
        if not is_duckdb_file_lock_error(exc):
            raise
        warning = "拥挤度数据库正在被后台任务占用，稍后自动恢复"
        now = _iso()
        return {
            "method_version": METHOD_VERSION,
            "trade_date": "",
            "as_of": now,
            "snapshot_type": "暂不可用",
            "market": {
                "method_version": METHOD_VERSION,
                "trade_date": "",
                "as_of": now,
                "snapshot_type": "暂不可用",
                "scope_type": "market",
                "scope_id": "all-a",
                "scope_name": "全A",
                "score": None,
                "raw_concentration": None,
                "level": "数据不足",
                "side": "中性",
                "trend": "数据不足",
                "coverage": 0.0,
                "factor_coverage": 0.0,
                "components": [],
                "source_status": "DuckDB文件占用",
                "warnings": [warning],
            },
            "industry_rankings": [],
            "concept_rankings": [],
            "watchlist": [],
            "source_status": {"source": "本地DuckDB", "count": 0, "status": "文件占用"},
            "bootstrap": {"status": "等待数据库释放", "updated_at": now},
            "update_policy": {
                "market_board_mode": "盘中估算",
                "market_board_interval_minutes": ESTIMATE_INTERVAL_MINUTES,
                "stock_mode": "正式日K",
            },
            "warnings": [warning],
        }


def get_crowding_history(scope_type: str, scope_id: str, days: int = 60) -> dict[str, Any]:
    allowed = {"market", "board_industry", "board_concept", "stock"}
    if scope_type not in allowed:
        raise ValueError("scope_type必须是market、board_industry、board_concept或stock")
    try:
        points = get_market_crowding_service().store.history(scope_type, scope_id, days)
    except duckdb.IOException as exc:
        if not is_duckdb_file_lock_error(exc):
            raise
        points = []
    return {
        "method_version": METHOD_VERSION, "scope_type": scope_type, "scope_id": scope_id,
        "points": points,
    }


def update_crowding_watchlist(codes: list[str]) -> dict[str, Any]:
    return get_market_crowding_service().set_watchlist(codes)


def refresh_crowding_watchlist() -> dict[str, Any]:
    return get_market_crowding_service().refresh_watchlist()


def refresh_market_crowding(mode: Literal["estimate", "official", "recalculate", "catch-up", "bootstrap"]) -> dict[str, Any]:
    service = get_market_crowding_service()
    if mode == "bootstrap":
        return service.initialize_history()
    if mode == "catch-up":
        return service.catch_up()
    return service.refresh(mode)
