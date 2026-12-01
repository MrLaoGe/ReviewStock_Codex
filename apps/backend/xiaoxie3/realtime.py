from __future__ import annotations

from datetime import datetime

from .contracts import ActionCard, ActionLevel, DataBlockStatus, DataState, MarketOverview
from .data_sources import get_data_source_router


def get_market_overview() -> MarketOverview:
    service = get_data_source_router()
    quote = service.realtime_quote("000001")
    capital = service.capital_flow()
    heatmap = service.heatmap_nodes(limit=120)
    blocks = [
        DataBlockStatus(
            name="实时行情",
            state=DataState.available if quote.status == "可用" else DataState.partial if quote.status == "部分可用" else DataState.failed,
            source=quote.source,
            updated_at=datetime.now(),
            is_fallback=quote.status == "部分可用",
            reason=quote.message,
            confidence="高" if quote.status == "可用" else "中" if quote.status == "部分可用" else "低",
        ),
        DataBlockStatus(
            name="资金流",
            state=DataState.partial if capital.status in {"可用", "部分可用"} else DataState.failed,
            source=capital.source,
            updated_at=datetime.now(),
            is_fallback=capital.status == "部分可用",
            reason=capital.message,
            confidence="中" if capital.status in {"可用", "部分可用"} else "低",
        ),
        DataBlockStatus(
            name="热力图",
            state=DataState.available if heatmap.status == "可用" else DataState.fallback,
            source=heatmap.source,
            updated_at=datetime.now(),
            is_fallback=heatmap.status != "可用",
            reason=heatmap.message,
            confidence="高" if heatmap.status == "可用" else "中",
        ),
    ]
    card = ActionCard(
        id="market-data-audit",
        module="实时驾驶舱",
        title="先完成数据可得性审计",
        current_conclusion="实时驾驶舱骨架已建立，正式行动判断必须等数据源稳定性审计完成。",
        can_do="只能观察",
        should_do="不应该基于占位数据交易",
        how_to_do=["先跑数据审计", "确认实时行情、资金流、热力图都有稳定来源", "再启用策略行动卡"],
        position_suggestion="只观察",
        trigger_conditions=["实时行情可用", "资金流可用", "数据状态不是缺失或失败"],
        invalid_conditions=["数据源全部失败", "数据日期过期", "关键字段缺失"],
        next_check_time="阶段 0 数据可得性审计完成后",
        confidence="高",
        reasons=["3.0 边界要求缺数据不能误判或编造结论"],
        action_level=ActionLevel.watch,
    )
    return MarketOverview(
        updated_at=datetime.now(),
        stage="数据审计阶段",
        conclusion="当前不输出交易动作，只展示 3.0 实时模块的数据接入状态",
        data_blocks=blocks,
        action_cards=[card],
    )

