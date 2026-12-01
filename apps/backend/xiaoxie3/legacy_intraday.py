from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from .contracts import ActionCard, ActionLevel, DataBlockStatus, DataState, IntradayTOverview
from .paths import LEGACY_INTRADAY_T_JSON


def _read_text_auto(path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8", "utf-8-sig", "gbk"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


def _legacy_key_variants(key: str) -> list[str]:
    variants = [key]
    try:
        mojibake = key.encode("utf-8").decode("gbk")
        if mojibake not in variants:
            variants.append(mojibake)
    except UnicodeDecodeError:
        pass
    return variants


def _first_value(item: dict[str, Any], keys: list[str], default: Any = None) -> Any:
    for key in keys:
        if key in item:
            return item[key]
    return default


def _normalize_legacy_item(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "启用": bool(_first_value(item, _legacy_key_variants("启用"), False)),
        "代码": str(_first_value(item, _legacy_key_variants("代码"), "")),
        "名称": str(_first_value(item, _legacy_key_variants("名称"), "")),
        "成本价": _first_value(item, _legacy_key_variants("成本价")),
        "持有股数": _first_value(item, _legacy_key_variants("持有股数")),
        "操作记录": _first_value(item, _legacy_key_variants("操作记录"), []),
        "交易边界": _first_value(item, _legacy_key_variants("交易边界"), {}),
        "备注": _first_value(item, _legacy_key_variants("备注"), ""),
    }


def load_intraday_t_overview() -> IntradayTOverview:
    if not LEGACY_INTRADAY_T_JSON.exists():
        return IntradayTOverview(
            source_file=str(LEGACY_INTRADAY_T_JSON),
            positions=[],
            data_state=DataBlockStatus(
                name="日内 T 配置",
                state=DataState.missing,
                source="旧 JSON",
                updated_at=datetime.now(),
                reason="未找到旧日内 T 配置文件",
                confidence="低",
            ),
        )
    try:
        data = json.loads(_read_text_auto(LEGACY_INTRADAY_T_JSON))
        raw_positions = _first_value(data, _legacy_key_variants("监控列表"), [])
        positions = [_normalize_legacy_item(item) for item in raw_positions]
        cards = [
            ActionCard(
                id="intraday-t-migration",
                module="做 T 驾驶舱",
                title="旧 JSON 已接入 Web 预览",
                current_conclusion="当前已读取旧日内 T 配置，后续应通过数据录入中心维护，不再手写 JSON。",
                can_do="可以观察",
                should_do="等 Web 表单和收益口径重构完成后再作为正式执行依据",
                how_to_do=["核对持仓、操作记录、成本和股数", "迁移到数据库后再启用正式做 T 监控"],
                position_suggestion="只观察",
                trigger_conditions=["Web 化日内 T 数据契约完成", "实时行情适配器完成"],
                invalid_conditions=["旧 JSON 日期或股数无法校验"],
                next_check_time="实时 MVP 阶段",
                confidence="中",
                reasons=["当前只是兼容读取旧配置，不直接生成买卖命令"],
                action_level=ActionLevel.watch,
            )
        ]
        return IntradayTOverview(
            source_file=str(LEGACY_INTRADAY_T_JSON),
            positions=positions,
            data_state=DataBlockStatus(
                name="日内 T 配置",
                state=DataState.partial,
                source="旧 JSON",
                updated_at=datetime.now(),
                reason="已读取旧配置；收益口径和 Web 表单将在 3.0 数据录入中心中接管",
                confidence="中",
            ),
            action_cards=cards,
        )
    except Exception as exc:
        return IntradayTOverview(
            source_file=str(LEGACY_INTRADAY_T_JSON),
            positions=[],
            data_state=DataBlockStatus(
                name="日内 T 配置",
                state=DataState.failed,
                source="旧 JSON",
                updated_at=datetime.now(),
                reason=f"读取失败：{exc}",
                confidence="低",
            ),
        )
