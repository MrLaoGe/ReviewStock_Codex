from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from datetime import date
from statistics import fmean
from typing import Any, Iterable

import pandas as pd

from .data_sources.utils import safe_float
from .market_crowding import MarketCrowdingStore


METHOD_VERSION = "theme-leadership-v1"
MAX_HISTORY_DAYS = 60
RANK_LIMIT = 5
MIN_FACTOR_COVERAGE = 0.70
CORE_MIN_MEMBERS = 10
CORE_MIN_MEMBER_COVERAGE = 0.80
THEME_WEIGHTS = {
    "relative_return": 0.30,
    "breadth": 0.25,
    "turnover_attention": 0.20,
    "leader_contribution": 0.15,
    "persistence": 0.10,
}

_EXCLUDED_THEME_TERMS = (
    "国企改革", "央企改革", "地方国资", "国资改革", "基金持股", "机构重仓", "社保重仓",
    "QFII", "融资融券", "沪股通", "深股通", "陆股通", "MSCI", "富时罗素", "标普",
    "高价股", "低价股", "百元股", "破净股", "绩优股", "昨日涨停", "昨日连板", "次新股",
    "送转填权", "预亏预减", "股权转让", "增持", "减持", "国家队", "证金持股",
    "业绩爆雷", "业绩预增", "业绩预亏", "业绩预减", "龙虎榜", "优先股", "中特估",
    "沪台通", "沪港通", "深港通", "转债标的", "债转股", "春节", "国庆", "中秋", "端午",
    "双十一", "双十二", "厄尔尼诺", "拉尼娜",
)
_REGION_TERMS = (
    "北京", "上海", "天津", "重庆", "河北", "河南", "山东", "山西", "陕西", "辽宁", "吉林",
    "黑龙江", "江苏", "浙江", "安徽", "福建", "江西", "湖北", "湖南", "广东", "广西", "海南",
    "四川", "贵州", "云南", "西藏", "甘肃", "青海", "宁夏", "新疆", "内蒙古", "粤港澳",
)
_ST_THEME_RE = re.compile(r"(?:^|[^A-Z])(?:ST|\*ST)(?:$|[^A-Z])", re.IGNORECASE)
_CANONICAL_THEME_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("CPO", ("CPO", "光模块", "硅光", "800G", "1.6T", "光通信")),
    ("PCB", ("PCB", "印制电路板", "覆铜板", "电子布", "陶瓷基板")),
    ("白酒", ("白酒",)),
    ("半导体", ("半导体", "芯片", "闪存", "DRAM", "HBM", "存储", "光刻", "先进封装", "电子特气", "特种气体", "晶圆")),
    ("电子元件", ("MLCC", "被动元件", "电容", "电感")),
    ("AI应用", ("AI应用", "AIGC", "Kimi", "ChatGPT", "文生视频", "词元Token", "大模型应用", "游戏传媒")),
    ("AI算力", ("AI算力", "算力", "数据中心", "液冷服务器", "GPU", "NPU")),
    ("机器人", ("机器人", "减速器", "丝杠", "伺服系统", "机器视觉", "工业母机")),
    ("商业航天", ("商业航天", "卫星互联网", "卫星导航", "航天装备", "遥感技术")),
    ("低空经济", ("低空经济", "飞行汽车", "无人机", "通用航空")),
    ("消费电子", ("消费电子", "苹果概念", "华为手机", "智能穿戴", "MR", "AR眼镜", "折叠屏")),
    ("消费", ("大消费", "新消费", "食品饮料", "乳业", "零售", "免税", "旅游", "酒店餐饮", "邮轮游艇", "家用电器")),
    ("医药", ("医药", "创新药", "中药", "医疗器械", "CXO", "减肥药", "生物制药")),
    ("金融科技", ("金融科技", "跨境支付", "数字货币", "移动支付", "互联网金融")),
    ("券商", ("券商", "证券", "互联网券商")),
    ("银行", ("银行",)),
    ("有色金属", ("有色金属", "稀土", "黄金", "铜", "铝", "锂矿", "小金属")),
    ("化工", ("化工", "氟化工", "磷化工", "煤化工", "工业气体", "氦气")),
    ("石油", ("石油", "油气", "页岩气")),
    ("煤炭", ("煤炭", "焦煤", "焦炭")),
    ("钢铁", ("钢铁", "特钢")),
    ("电网设备", ("电网设备", "配电网", "特高压", "智能电网", "电力物联网")),
    ("核电", ("核电", "核能", "核聚变", "人造太阳")),
    ("光伏", ("光伏", "TOPCon", "HJT", "钙钛矿")),
    ("风电", ("风电",)),
    ("储能", ("储能",)),
    ("电池", ("固态电池", "锂电池", "钠离子电池", "动力电池")),
    ("汽车", ("汽车整车", "新能源汽车", "汽车零部件", "智能汽车", "无人驾驶")),
    ("水利建设", ("水利", "节水灌溉", "排水", "地下管网")),
    ("基建", ("基建", "工程机械", "建筑材料", "水泥")),
    ("农业", ("农业", "种业", "粮食", "养殖", "猪肉")),
    ("军工", ("军工", "国防军工", "军工电子")),
    ("网络安全", ("网络安全", "数据安全", "信息安全", "态势感知")),
    ("软件应用", ("软件", "鸿蒙", "华为HMS", "信创")),
    ("物联网", ("物联网",)),
    ("5G通信", ("5G", "基站射频", "通信设备")),
    ("传媒", ("传媒", "短视频", "影视", "游戏", "文化传媒")),
    ("房地产", ("房地产", "地产", "物业管理")),
    ("环保", ("环保", "固废", "污水处理")),
)


def _finite(value: Any) -> float | None:
    number = safe_float(value)
    if number is None or not math.isfinite(number):
        return None
    return float(number)


def _mean(values: Iterable[float | None]) -> float | None:
    clean = [float(value) for value in values if value is not None and math.isfinite(float(value))]
    return fmean(clean) if clean else None


def canonical_theme_name(name: str) -> str | None:
    """Map noisy source concepts to a stable, medium-grained tradable theme."""
    clean = str(name or "").strip()
    if len(clean) < 2 or _ST_THEME_RE.search(clean):
        return None
    if any(term.lower() in clean.lower() for term in _EXCLUDED_THEME_TERMS):
        return None
    if any(term in clean for term in _REGION_TERMS):
        return None
    lowered = clean.lower()
    for canonical, aliases in _CANONICAL_THEME_ALIASES:
        if any(alias.lower() in lowered for alias in aliases):
            return canonical
    return None


def theme_is_eligible(name: str) -> bool:
    return canonical_theme_name(name) is not None


def cross_section_signal(value: float | None, peers: Iterable[float | None]) -> float | None:
    """Map a cross section to -1..1 with tied observations at their average rank."""
    if value is None or not math.isfinite(float(value)):
        return None
    clean = sorted(float(item) for item in peers if item is not None and math.isfinite(float(item)))
    if len(clean) < 5:
        return None
    target = float(value)
    lower = sum(item < target for item in clean)
    equal = sum(item == target for item in clean)
    position = lower + max(0, equal - 1) / 2
    return round(position / (len(clean) - 1) * 2 - 1, 6)


def aggregate_theme_signals(signals: dict[str, float | None]) -> tuple[float | None, float]:
    available = [
        (THEME_WEIGHTS[key], value)
        for key, value in signals.items()
        if key in THEME_WEIGHTS and value is not None and math.isfinite(float(value))
    ]
    coverage = round(sum(weight for weight, _value in available), 4)
    if coverage < MIN_FACTOR_COVERAGE:
        return None, coverage
    score = sum(weight * float(value) for weight, value in available) / coverage
    return round(max(-1.0, min(1.0, score)), 4), coverage


class ThemeLeadershipService:
    def __init__(self, store: MarketCrowdingStore) -> None:
        self.store = store
        self.ensure_schema()

    def ensure_schema(self) -> None:
        with self.store.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS theme_leadership_daily (
                    trade_date DATE,
                    snapshot_type VARCHAR,
                    theme_id VARCHAR,
                    theme_name VARCHAR,
                    rank_leader INTEGER,
                    rank_laggard INTEGER,
                    attack_score DOUBLE,
                    decline_score DOUBLE,
                    change_pct DOUBLE,
                    relative_return DOUBLE,
                    breadth DOUBLE,
                    turnover_attention DOUBLE,
                    leader_contribution DOUBLE,
                    persistence DOUBLE,
                    member_count INTEGER,
                    coverage DOUBLE,
                    factor_coverage DOUBLE,
                    qualification_leader VARCHAR,
                    qualification_laggard VARCHAR,
                    top_stocks_json VARCHAR,
                    bottom_stocks_json VARCHAR,
                    source_status VARCHAR,
                    membership_mode VARCHAR,
                    computed_at TIMESTAMP,
                    method_version VARCHAR,
                    PRIMARY KEY (trade_date, snapshot_type, theme_id)
                );
                CREATE INDEX IF NOT EXISTS idx_theme_leadership_date
                    ON theme_leadership_daily(trade_date, snapshot_type);
                """
            )

    def _concept_memberships(self) -> tuple[list[tuple[str, str, str]], dict[str, int], str]:
        with self.store.connect() as conn:
            rows = conn.execute(
                """
                SELECT board_code, board_name, stock_code
                FROM board_memberships
                WHERE board_type='concept'
                  AND trade_date=(SELECT MAX(trade_date) FROM board_memberships WHERE board_type='concept')
                """
            ).fetchall()
            source_rows = conn.execute(
                """
                SELECT DISTINCT source FROM board_memberships
                WHERE board_type='concept'
                  AND trade_date=(SELECT MAX(trade_date) FROM board_memberships WHERE board_type='concept')
                """
            ).fetchall()
        canonical_members: dict[tuple[str, str], set[str]] = defaultdict(set)
        for _board_code, board_name, stock_code in rows:
            canonical = canonical_theme_name(str(board_name))
            if canonical:
                canonical_members[(f"theme:{canonical}", canonical)].add(str(stock_code))
        eligible_rows = [
            (theme_id, theme_name, stock_code)
            for (theme_id, theme_name), stock_codes in canonical_members.items()
            for stock_code in sorted(stock_codes)
        ]
        expected: dict[str, set[str]] = defaultdict(set)
        for board_code, _board_name, stock_code in eligible_rows:
            expected[board_code].add(stock_code)
        source = "、".join(sorted({str(row[0]) for row in source_rows if row and row[0]})) or "概念成分缓存"
        return eligible_rows, {key: len(value) for key, value in expected.items()}, source

    def _prior_relative_returns(
        self,
        trade_date: str,
        memberships: list[tuple[str, str, str]],
    ) -> dict[str, tuple[int, float | None]]:
        with self.store.connect() as conn:
            rows = conn.execute(
                """
                WITH dates AS (
                  SELECT DISTINCT trade_date FROM daily_bars
                  WHERE trade_date < CAST(? AS DATE)
                  ORDER BY trade_date DESC LIMIT 2
                )
                SELECT d.trade_date, d.code, d.change_pct
                FROM daily_bars d JOIN dates USING(trade_date)
                WHERE d.change_pct IS NOT NULL
                """,
                [trade_date],
            ).fetchall()
        changes_by_date: dict[str, dict[str, float]] = defaultdict(dict)
        for row_date, code, change in rows:
            value = _finite(change)
            if value is not None:
                changes_by_date[str(row_date)][str(code)] = value
        theme_members: dict[str, set[str]] = defaultdict(set)
        for theme_id, _theme_name, stock_code in memberships:
            theme_members[theme_id].add(stock_code)
        result: dict[str, tuple[int, float | None]] = {}
        for theme_id, stock_codes in theme_members.items():
            relative_values: list[float] = []
            for date_changes in changes_by_date.values():
                market_change = _mean(date_changes.values())
                theme_change = _mean(date_changes.get(code) for code in stock_codes)
                if market_change is not None and theme_change is not None:
                    relative_values.append(theme_change - market_change)
            result[theme_id] = (len(relative_values), _mean(relative_values))
        return result

    @staticmethod
    def _valid_quote(row: dict[str, Any]) -> bool:
        return (
            "ST" not in str(row.get("name") or "").upper()
            and (_finite(row.get("close")) or 0) > 0
            and (_finite(row.get("amount")) or 0) > 0
            and _finite(row.get("change_pct")) is not None
        )

    def calculate(
        self,
        trade_date: str,
        snapshot_type: str,
        as_of: str,
        quote_rows: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        api_snapshot_type = "intraday_estimate" if snapshot_type == "盘中估算" else "official"
        memberships, expected_by_board, membership_source = self._concept_memberships()
        quotes = {str(row.get("code") or ""): row for row in quote_rows if self._valid_quote(row)}
        market_change = _mean(_finite(row.get("change_pct")) for row in quotes.values())
        total_amount = sum(_finite(row.get("amount")) or 0 for row in quotes.values())
        average_market_amount = total_amount / len(quotes) if quotes else 0
        groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for board_code, board_name, stock_code in memberships:
            quote = quotes.get(stock_code)
            if quote is not None:
                groups[(board_code, board_name)].append(quote)

        prior_returns = self._prior_relative_returns(trade_date, memberships)
        raw_items: list[dict[str, Any]] = []
        for (board_code, board_name), members in groups.items():
            expected_count = expected_by_board.get(board_code, 0)
            member_count = len(members)
            coverage = min(1.0, member_count / expected_count) if expected_count else 0.0
            if member_count < 3 or coverage < 0.50:
                continue
            changes = [_finite(row.get("change_pct")) for row in members]
            board_change = _mean(changes)
            relative_return = (
                board_change - market_change
                if board_change is not None and market_change is not None
                else None
            )
            breadth = sum((value or 0) > 0 for value in changes) / member_count
            average_amount = sum(_finite(row.get("amount")) or 0 for row in members) / member_count
            mean_turnover = _mean(_finite(row.get("turnover_rate")) for row in members)
            direction_sign = 1 if (relative_return or 0) > 0 else -1 if (relative_return or 0) < 0 else 0
            attention_base = average_amount / average_market_amount if average_market_amount > 0 else None
            turnover_attention_raw = (
                direction_sign * math.log1p(max(0.0, attention_base)) * (1 + max(0.0, mean_turnover or 0) / 100)
                if attention_base is not None
                else None
            )
            amount_leaders = sorted(members, key=lambda row: _finite(row.get("amount")) or 0, reverse=True)[:5]
            leader_amount = sum(_finite(row.get("amount")) or 0 for row in amount_leaders)
            leader_contribution = (
                sum((_finite(row.get("change_pct")) or 0) * (_finite(row.get("amount")) or 0) for row in amount_leaders)
                / leader_amount
                if leader_amount > 0
                else None
            )
            prior_count, prior_value = prior_returns.get(board_code, (0, None))
            persistence = _mean([prior_value, relative_return]) if prior_count >= 2 else None
            top_stocks = [
                str(row.get("name") or row.get("code") or "")
                for row in sorted(members, key=lambda row: _finite(row.get("change_pct")) or -math.inf, reverse=True)[:3]
            ]
            bottom_stocks = [
                str(row.get("name") or row.get("code") or "")
                for row in sorted(members, key=lambda row: _finite(row.get("change_pct")) or math.inf)[:3]
            ]
            raw_items.append(
                {
                    "theme_id": board_code,
                    "theme_name": board_name,
                    "change_pct": board_change,
                    "relative_return": relative_return,
                    "breadth": breadth,
                    "turnover_attention_raw": turnover_attention_raw,
                    "leader_contribution": leader_contribution,
                    "persistence": persistence,
                    "member_count": member_count,
                    "coverage": round(coverage, 4),
                    "top_stocks": top_stocks,
                    "bottom_stocks": bottom_stocks,
                }
            )

        peers = {
            "relative_return": [item["relative_return"] for item in raw_items],
            "breadth": [item["breadth"] for item in raw_items],
            "turnover_attention": [item["turnover_attention_raw"] for item in raw_items],
            "leader_contribution": [item["leader_contribution"] for item in raw_items],
            "persistence": [item["persistence"] for item in raw_items],
        }
        items: list[dict[str, Any]] = []
        for raw in raw_items:
            signals = {
                "relative_return": cross_section_signal(raw["relative_return"], peers["relative_return"]),
                "breadth": cross_section_signal(raw["breadth"], peers["breadth"]),
                "turnover_attention": cross_section_signal(raw["turnover_attention_raw"], peers["turnover_attention"]),
                "leader_contribution": cross_section_signal(raw["leader_contribution"], peers["leader_contribution"]),
                "persistence": cross_section_signal(raw["persistence"], peers["persistence"]),
            }
            attack_score, factor_coverage = aggregate_theme_signals(signals)
            if attack_score is None:
                continue
            decline_score = round(-attack_score, 4)
            common_core = (
                raw["member_count"] >= CORE_MIN_MEMBERS
                and raw["coverage"] >= CORE_MIN_MEMBER_COVERAGE
                and factor_coverage >= MIN_FACTOR_COVERAGE
            )
            leader_core = (
                common_core and attack_score >= 0.35
                and (raw["relative_return"] or 0) > 0 and raw["breadth"] >= 0.55
            )
            laggard_core = (
                common_core and decline_score >= 0.35
                and (raw["relative_return"] or 0) < 0 and raw["breadth"] <= 0.45
            )
            items.append(
                {
                    **raw,
                    "trade_date": trade_date,
                    "snapshot_type": api_snapshot_type,
                    "attack_score": attack_score,
                    "decline_score": decline_score,
                    "factor_coverage": factor_coverage,
                    "qualification_leader": "core" if leader_core else "watch",
                    "qualification_laggard": "core" if laggard_core else "watch",
                    "turnover_attention": signals["turnover_attention"],
                    "computed_at": as_of,
                    "source_status": f"{membership_source}+全A行情",
                    "membership_mode": "current_reconstructed",
                    "method_version": METHOD_VERSION,
                }
            )

        leaders = sorted(items, key=lambda item: (item["attack_score"], item["relative_return"] or -math.inf), reverse=True)
        laggards = sorted(items, key=lambda item: (item["decline_score"], -(item["relative_return"] or math.inf)), reverse=True)
        leader_rank = {item["theme_id"]: index for index, item in enumerate(leaders, start=1)}
        laggard_rank = {item["theme_id"]: index for index, item in enumerate(laggards, start=1)}
        for item in items:
            item["rank_leader"] = leader_rank[item["theme_id"]]
            item["rank_laggard"] = laggard_rank[item["theme_id"]]
        self.save(items, trade_date, api_snapshot_type)
        return items

    def save(self, items: list[dict[str, Any]], trade_date: str, snapshot_type: str) -> None:
        columns = [
            "trade_date", "snapshot_type", "theme_id", "theme_name", "rank_leader", "rank_laggard",
            "attack_score", "decline_score", "change_pct", "relative_return", "breadth",
            "turnover_attention", "leader_contribution", "persistence", "member_count", "coverage",
            "factor_coverage", "qualification_leader", "qualification_laggard", "top_stocks_json",
            "bottom_stocks_json", "source_status", "membership_mode", "computed_at", "method_version",
        ]
        records = [
            [
                item["trade_date"], item["snapshot_type"], item["theme_id"], item["theme_name"],
                item["rank_leader"], item["rank_laggard"], item["attack_score"], item["decline_score"],
                item["change_pct"], item["relative_return"], item["breadth"], item["turnover_attention"],
                item["leader_contribution"], item["persistence"], item["member_count"], item["coverage"],
                item["factor_coverage"], item["qualification_leader"], item["qualification_laggard"],
                json.dumps(item["top_stocks"], ensure_ascii=False),
                json.dumps(item["bottom_stocks"], ensure_ascii=False), item["source_status"],
                item["membership_mode"], item["computed_at"], METHOD_VERSION,
            ]
            for item in items
        ]
        with self.store.connect() as conn:
            conn.execute(
                "DELETE FROM theme_leadership_daily WHERE trade_date=CAST(? AS DATE) AND snapshot_type=?",
                [trade_date, snapshot_type],
            )
            if records:
                frame = pd.DataFrame.from_records(records, columns=columns)
                conn.register("incoming_theme_leadership", frame)
                conn.execute("INSERT OR REPLACE INTO theme_leadership_daily SELECT * FROM incoming_theme_leadership")
                conn.unregister("incoming_theme_leadership")
            conn.execute(
                """
                DELETE FROM theme_leadership_daily
                WHERE trade_date < COALESCE((
                  SELECT MIN(trade_date) FROM (
                    SELECT DISTINCT trade_date FROM theme_leadership_daily
                    ORDER BY trade_date DESC LIMIT ?
                  ) kept_dates
                ), DATE '1900-01-01')
                """,
                [MAX_HISTORY_DAYS],
            )

    def calendar(self, days: int = MAX_HISTORY_DAYS, end_date: str | None = None) -> dict[str, Any]:
        requested_days = max(1, min(int(days), MAX_HISTORY_DAYS))
        if end_date:
            date.fromisoformat(end_date)
        end_filter = end_date or "9999-12-31"
        with self.store.connect() as conn:
            selected_dates = [
                str(row[0])
                for row in conn.execute(
                    """
                    SELECT DISTINCT trade_date FROM theme_leadership_daily
                    WHERE trade_date<=CAST(? AS DATE)
                    ORDER BY trade_date DESC LIMIT ?
                    """,
                    [end_filter, requested_days],
                ).fetchall()
            ]
            if not selected_dates:
                return {
                    "method_version": METHOD_VERSION,
                    "end_date": end_date or "",
                    "as_of": "",
                    "available_days": 0,
                    "days": [],
                    "warnings": ["尚无主线板块日历快照，请先完成拥挤度正式刷新或最近60日回算"],
                }
            placeholders = ",".join("?" for _ in selected_dates)
            rows = conn.execute(
                f"""
                WITH preferred AS (
                  SELECT trade_date,
                         CASE WHEN COUNT(*) FILTER (WHERE snapshot_type='official')>0
                              THEN 'official' ELSE 'intraday_estimate' END AS snapshot_type
                  FROM theme_leadership_daily
                  WHERE trade_date IN ({placeholders})
                  GROUP BY trade_date
                )
                SELECT t.trade_date, t.snapshot_type, t.theme_id, t.theme_name,
                       t.rank_leader, t.rank_laggard, t.attack_score, t.decline_score,
                       t.change_pct, t.relative_return, t.breadth, t.turnover_attention,
                       t.leader_contribution, t.persistence, t.member_count, t.coverage,
                       t.factor_coverage, t.qualification_leader, t.qualification_laggard,
                       t.top_stocks_json, t.bottom_stocks_json, t.source_status,
                       t.membership_mode, t.computed_at
                FROM theme_leadership_daily t
                JOIN preferred p USING(trade_date, snapshot_type)
                ORDER BY t.trade_date, t.theme_id
                """,
                selected_dates,
            ).fetchall()

        grouped: dict[str, dict[str, Any]] = {}
        latest_as_of = ""
        for row in rows:
            trade_date = str(row[0])
            computed_at = row[23].isoformat() if row[23] else ""
            latest_as_of = max(latest_as_of, computed_at)
            day = grouped.setdefault(
                trade_date,
                {"trade_date": trade_date, "snapshot_type": row[1], "leaders": [], "laggards": []},
            )
            common = {
                "theme_id": row[2], "theme_name": row[3], "change_pct": row[8],
                "relative_return": row[9], "breadth": row[10], "turnover_attention": row[11],
                "leader_contribution": row[12], "persistence": row[13],
                "data_quality": {
                    "member_count": int(row[14] or 0), "coverage": float(row[15] or 0),
                    "factor_coverage": float(row[16] or 0), "source": row[21],
                    "membership_mode": row[22],
                },
            }
            if row[4] and int(row[4]) <= RANK_LIMIT:
                day["leaders"].append(
                    {
                        **common, "rank": int(row[4]), "score": row[6],
                        "qualification": row[17], "leader_stocks": json.loads(row[19] or "[]"),
                    }
                )
            if row[5] and int(row[5]) <= RANK_LIMIT:
                day["laggards"].append(
                    {
                        **common, "rank": int(row[5]), "score": row[7],
                        "qualification": row[18], "leader_stocks": json.loads(row[20] or "[]"),
                    }
                )
        calendar_days = [grouped[key] for key in sorted(grouped)]
        for day in calendar_days:
            day["leaders"].sort(key=lambda item: item["rank"])
            day["laggards"].sort(key=lambda item: item["rank"])
        return {
            "method_version": METHOD_VERSION,
            "end_date": calendar_days[-1]["trade_date"],
            "as_of": latest_as_of,
            "available_days": len(calendar_days),
            "days": calendar_days,
            "warnings": ["概念历史采用当前成分回溯，存在成分漂移偏差"],
        }


def get_theme_calendar(days: int = MAX_HISTORY_DAYS, end_date: str | None = None) -> dict[str, Any]:
    from .market_crowding import get_market_crowding_service, is_duckdb_file_lock_error

    try:
        return ThemeLeadershipService(get_market_crowding_service().store).calendar(days, end_date)
    except Exception as exc:
        if not is_duckdb_file_lock_error(exc):
            raise
        return {
            "method_version": METHOD_VERSION,
            "end_date": end_date or "",
            "as_of": "",
            "available_days": 0,
            "days": [],
            "warnings": ["主线板块数据库正在被后台任务占用，稍后自动恢复"],
        }
