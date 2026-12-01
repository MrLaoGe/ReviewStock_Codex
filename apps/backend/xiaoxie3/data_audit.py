from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from .contracts import DataAuditItem, DataAuditProbeResult
from .data_sources import DataResult, get_data_source_router
from .market_events import load_market_event_calendar
from .paths import APP_ROOT, RUNTIME_DIR, STOCK_POOL, TOKEN_FILE


DATA_AUDIT_RUNTIME = RUNTIME_DIR / "data_audit"
ZHITU_TOKEN_REQUIRED_IDS = {"realtime_quotes", "minute_5m", "index_quotes", "market_breadth"}


@dataclass(frozen=True)
class ProbeSpec:
    path: str
    expected_fields: tuple[str, ...] = ()
    timeout: int = 8


DATA_AUDIT_MATRIX: list[DataAuditItem] = [
    DataAuditItem(
        data_id="realtime_quotes",
        category="行情核心",
        priority="高",
        data_name="实时个股行情",
        primary_source="知兔 hs/real/ssjy、hs/public/ssjymore",
        fallback_sources=["同花顺个股当日行情", "东方财富公开行情", "easyquotation/adata"],
        usage="盘中监控、做 T、个股驾驶舱",
        downstream_modules=["实时行情驾驶舱", "做 T 驾驶舱", "个股分析"],
        required_fields=["code", "name", "latest", "change_pct", "volume", "amount", "updated_at"],
        refresh_policy="交易时段按配置间隔轮询，默认 3 秒；失败时读取最近快照",
        rate_limit_policy="只轮询持仓、自选和主线池；同一来源失败后降频并切换兜底",
        probe_method="知兔样本股 000001 实时行情轻量探测",
        stability="待验证",
        adapter_status="待接入",
        gap_rule="缺失时显示最新缓存时间和失败来源，不生成买卖结论",
    ),
    DataAuditItem(
        data_id="minute_5m",
        category="行情核心",
        priority="高",
        data_name="5 分钟分时",
        primary_source="知兔 hs/history/{code}/5m/n",
        fallback_sources=["同花顺当日分时聚合", "东方财富 trends2", "Ashare 新浪/腾讯分钟线"],
        usage="做 T、VWAP、RSI、KDJ、分时趋势",
        downstream_modules=["做 T 驾驶舱", "日内分时 T", "实时行情驾驶舱"],
        required_fields=["time", "open", "high", "low", "close", "volume", "amount"],
        refresh_policy="默认 15 秒刷新，盘后固化为可回放快照",
        rate_limit_policy="只对持仓和观察池做分钟线补齐；盘中失败后退回最新实时价",
        probe_method="知兔样本股当日 5 分钟线轻量探测",
        stability="待验证",
        adapter_status="待接入",
        gap_rule="缺失时停用分时指标，只保留实时价观察",
    ),
    DataAuditItem(
        data_id="index_quotes",
        category="市场状态",
        priority="高",
        data_name="指数行情",
        primary_source="知兔 hz/real/ssjy",
        fallback_sources=["同花顺指数当日行情", "东方财富公开接口", "新浪/腾讯指数行情"],
        usage="市场阶段、情绪、主升判断",
        downstream_modules=["主升决策", "盘前策略", "实时行情驾驶舱"],
        required_fields=["code", "name", "latest", "change_pct", "amount", "updated_at"],
        refresh_policy="交易时段 30-60 秒刷新",
        rate_limit_policy="指数样本少量轮询，失败时保留上一快照并标明时间",
        probe_method="知兔上证指数 000001.SH 实时行情轻量探测",
        stability="待验证",
        adapter_status="待接入",
        gap_rule="缺失时标记市场状态低置信度",
    ),
    DataAuditItem(
        data_id="market_breadth",
        category="市场状态",
        priority="高",
        data_name="市场宽度与强弱池",
        primary_source="知兔 hs/pool/ztgc、dtgc、qsgc、zbgc",
        fallback_sources=["akshare", "本地行情快照自算"],
        usage="主升、尾盘、情绪、炸板率",
        downstream_modules=["主升决策", "尾盘隔夜超短", "晚间复盘"],
        required_fields=["advance_count", "flat_count", "decline_count", "limit_up_count", "limit_down_count", "turnover_amount"],
        refresh_policy="盘中 1-5 分钟刷新，收盘后固化",
        rate_limit_policy="按池子顺序串行拉取；失败池不阻断其他池",
        probe_method="知兔涨停池样本轻量探测",
        stability="待验证",
        adapter_status="待接入",
        gap_rule="缺失时使用上一交易日并标明回退",
    ),
    DataAuditItem(
        data_id="tushare_market_data",
        category="数据基础",
        priority="高",
        data_name="Tushare 结构化主源",
        primary_source="config/token.json 的普通 tushare token 与 TushareProvider",
        fallback_sources=["知兔", "东方财富"],
        usage="验证 Tushare 是否真正可作为正式日K、daily_basic、股票基础信息和交易日历主源",
        downstream_modules=["拥挤度监控", "market-data-source-router", "盘前研究", "数据可得性审计"],
        required_fields=["trade_cal", "stock_basic", "daily_basic"],
        refresh_policy="配置变更、接入排障或手动运行数据审计时轻量探测",
        rate_limit_policy="只做少量样本接口探测，不触发历史批量回补；批量采集仍由拥挤度后台任务负责",
        probe_method="读取普通 tushare token，并验证 trade_cal / stock_basic / daily_basic",
        stability="待验证",
        adapter_status="已接入",
        gap_rule="Tushare 不可用时，下游必须记录 fallback_reason，再按字段级规则降级到知兔或东方财富",
        owning_skill="tushare-market-data",
    ),
    DataAuditItem(
        data_id="market_crowding",
        category="市场状态",
        priority="高",
        data_name="大盘、板块与个股拥挤度",
        primary_source="Tushare交易日批量日K、daily_basic、复权因子与申万成分",
        fallback_sources=["知兔少量OHLCVA缺口", "东方财富末级逐股缺口与盘中全A估算", "本地DuckDB正式快照"],
        usage="识别成交集中、过热、单边共振及潜在去拥挤风险",
        downstream_modules=["实时行情驾驶舱", "拥挤度监控", "盘前研究"],
        required_fields=["trade_date", "snapshot_type", "score", "raw_concentration", "coverage", "components"],
        refresh_policy="07:30补采；交易时段每5分钟估算；15:20起每10分钟检查至16:00，覆盖完整才冻结正式日K",
        rate_limit_policy="816日初始化可恢复且仅后台执行；Tushare不超过150次/分钟；主页只读取已生成快照",
        probe_method="检查DuckDB、正式/估算快照隔离、覆盖率、历史天数和最近采集时间",
        stability="待验证",
        adapter_status="已接入",
        gap_rule="缺失因子降权；有效权重低于70%或范围覆盖不足时score为null",
        owning_skill="market-crowding-monitor",
    ),
    DataAuditItem(
        data_id="capital_flow",
        category="资金与情绪",
        priority="高",
        data_name="资金流",
        primary_source="知兔资金流向/东方财富",
        fallback_sources=["adata", "akshare"],
        usage="板块轮动、主力意图、资金承接",
        downstream_modules=["资金流动监控", "实时行情驾驶舱", "晚间复盘"],
        required_fields=["code", "name", "main_net_inflow", "main_net_inflow_pct", "rank", "updated_at"],
        refresh_policy="分钟级或日度，根据来源标注口径",
        rate_limit_policy="先审计接口可得性，再决定分钟级或日级采样，不做全市场暴力轮询",
        probe_method="当前阶段先做来源登记和依赖可用性检查",
        stability="待验证",
        adapter_status="待接入",
        gap_rule="缺失时不判断资金强化或退潮",
    ),
    DataAuditItem(
        data_id="sector_capital_flow",
        category="资金与情绪",
        priority="高",
        data_name="行业与概念板块资金流",
        primary_source="知兔未提供已确认接口，当前使用东方财富板块资金流",
        fallback_sources=["当天最后成功快照"],
        usage="板块资金实时曲线、轮动观察和历史快照回顾",
        downstream_modules=["资金流动", "实时行情驾驶舱", "晚间复盘"],
        required_fields=["industry", "concept"],
        refresh_policy="交易时段默认 30 秒，可由用户设置为 10-300 秒",
        rate_limit_policy="后端单实例串行采集，前一轮未结束时跳过下一轮",
        probe_method="分别探测东方财富行业和概念板块资金排名",
        stability="待验证",
        adapter_status="已接入",
        gap_rule="只回退当天快照；跨日缓存不得写入当日曲线",
    ),
    DataAuditItem(
        data_id="dragon_tiger",
        category="资金与情绪",
        priority="中",
        data_name="龙虎榜",
        primary_source="adata.sentiment.hot、akshare",
        fallback_sources=["东方财富页面适配"],
        usage="晚间复盘、资金验证",
        downstream_modules=["晚间复盘", "个股分析", "资金流动监控"],
        required_fields=["trade_date", "code", "name", "reason", "buy_amount", "sell_amount", "net_amount"],
        refresh_policy="19:00 后拉取，20:30 补拉一次",
        rate_limit_policy="只按交易日拉取一次全量，失败后晚间补拉",
        probe_method="检查 akshare/adata 依赖是否可导入，后续补接口样本",
        stability="待验证",
        adapter_status="待接入",
        gap_rule="缺失时复盘标记龙虎榜未出或获取失败",
    ),
    DataAuditItem(
        data_id="announcements",
        category="信息面",
        priority="高",
        data_name="公告",
        primary_source="akshare、东方财富公告",
        fallback_sources=["本地新闻事件快照", "手动输入", "本地缓存"],
        usage="早盘、复盘、个股分析、黑天鹅监控",
        downstream_modules=["新闻时报", "盘前策略", "晚间复盘", "个股分析"],
        required_fields=["id", "publish_time", "title", "url", "source", "source_tier", "type", "confidence", "related_codes", "ai_reading"],
        refresh_policy="早盘拉取隔夜公告，19:00 后补拉",
        rate_limit_policy="公告源缓存 1800 秒；失败时回退本地结构化事件快照，不编造公告",
        probe_method="检查 akshare 依赖和东方财富公开页面可访问性",
        stability="待验证",
        adapter_status="部分接入",
        gap_rule="缺失时标记未获取公告；快照回退必须显示过期和低置信度",
    ),
    DataAuditItem(
        data_id="news",
        category="信息面",
        priority="中",
        data_name="新闻",
        primary_source="财联社电报",
        fallback_sources=["财联社电报本地快照", "手动输入"],
        usage="盘前风险、午盘总结、晚间复盘、黑天鹅监控",
        downstream_modules=["新闻时报", "盘前策略", "午盘总结", "晚间复盘"],
        required_fields=["id", "publish_time", "title", "url", "source", "source_tier", "type", "sentiment", "scope", "confidence", "related_codes", "related_sectors", "ai_reading"],
        refresh_policy="盘前、盘中、午盘、晚间窗口只拉取财联社电报；快讯缓存 300 秒，重大风险可手动补充",
        rate_limit_policy="只抓摘要、链接和结构化事件字段，不保存大篇幅正文",
        probe_method="DataSourceRouter 只读取财联社电报，并检查字段、去重和本地快照回退",
        stability="待验证",
        adapter_status="部分接入",
        gap_rule="缺失时只提示财联社电报不可用；快照回退必须显示过期和低置信度，不补写未经证实的内容",
    ),
    DataAuditItem(
        data_id="market_events",
        category="信息面",
        priority="高",
        data_name="市场事件日历",
        primary_source="政府、监管、交易所、主办方、央企和上市公司公告",
        fallback_sources=["可追溯权威媒体", "财联社电报 + 东方财富快讯候选池", "可追溯未确认市场线索"],
        usage="独立网页近期大事件、消息核验和未来板块事件跟踪",
        downstream_modules=["近期大事件"],
        required_fields=["id", "title", "date_precision", "verification_status", "certainty", "affected_sectors", "source_url", "verified_at"],
        refresh_policy="每个交易日 08:35 自动续核；页面“同步并核验”可手动触发。超过 7 天未续核的进行中记录明确提示",
        rate_limit_policy="优先官方直达来源；同一事件更新原记录，不重复抓取和造新记录",
        probe_method="读取事件主表、长期监控表和候选快照，检查确认/流言分层、来源状态、续核时效和 API 可用性",
        stability="中",
        adapter_status="已接入",
        gap_rule="流言必须隔离在未确认分组，事件表无效时整个模块报错而不是补造内容",
        owning_skill="market-event-calendar",
    ),
    DataAuditItem(
        data_id="heatmap",
        category="展示与结构",
        priority="中",
        data_name="A 股热力图",
        primary_source="小蟹原生云图适配器",
        fallback_sources=["a-share-heatmap 东财/新浪思路", "本地快照"],
        usage="市场结构、行业强弱、主线观察",
        downstream_modules=["市场云图", "实时行情驾驶舱"],
        required_fields=["code", "name", "industry", "price", "change_pct", "turnover_amount", "weight", "market_cap_yi", "board"],
        refresh_policy="盘中 1-5 分钟刷新，失败使用快照",
        rate_limit_policy="优先使用缓存快照和增量刷新，避免前端直接打外部源",
        probe_method="检查本地热力图适配边界，暂不拉全市场大样本",
        stability="待验证",
        adapter_status="待接入",
        gap_rule="缺失时显示快照标识，不输出轮动结论",
        owning_skill="market-heatmap",
    ),
    DataAuditItem(
        data_id="trade_actions",
        category="本地输入",
        priority="高",
        data_name="交易动作",
        primary_source="Web 表单/导入工具",
        fallback_sources=["旧 JSON 导入"],
        usage="做 T、收益口径、交易纪律回放",
        downstream_modules=["数据录入中心", "做 T 驾驶舱", "收益口径重构"],
        required_fields=["trade_date", "trade_time", "code", "direction", "price", "shares"],
        refresh_policy="用户录入后立即入库，保留导入原文",
        rate_limit_policy="本地输入不涉及外部限频",
        probe_method="检查本地接口和数据库写入链路",
        stability="高",
        adapter_status="部分接入",
        gap_rule="缺少时间时允许保存但标记低精度",
    ),
    DataAuditItem(
        data_id="stock_pool",
        category="本地输入",
        priority="高",
        data_name="股票池",
        primary_source="review_stock_pool.xlsx",
        fallback_sources=[],
        usage="持仓、关注、复盘范围",
        downstream_modules=["股票池管理", "盘前策略", "日内 T", "晚间复盘"],
        required_fields=["code", "name", "pool", "position", "notes"],
        refresh_policy="启动和手动刷新时读取",
        rate_limit_policy="本地文件不涉及外部限频",
        probe_method="检查 3.0 独立股票池文件是否存在",
        stability="高",
        adapter_status="部分接入",
        gap_rule="缺失时系统进入异常状态",
    ),
]


ZHITU_PROBES: dict[str, ProbeSpec] = {
    "realtime_quotes": ProbeSpec("hs/real/ssjy/000001", ("code", "name")),
    "minute_5m": ProbeSpec("hs/real/five/000001", ("date", "time")),
    "index_quotes": ProbeSpec("hz/real/ssjy/000001.SH", ("code", "name")),
    "market_breadth": ProbeSpec(f"hs/pool/ztgc/{datetime.now():%Y-%m-%d}", ("code", "name")),
}


def list_data_audit_items(include_probe: bool = True) -> list[DataAuditItem]:
    if not include_probe:
        return DATA_AUDIT_MATRIX
    results = {result.data_id: result for result in load_latest_probe_results()}
    merged: list[DataAuditItem] = []
    for item in DATA_AUDIT_MATRIX:
        result = results.get(item.data_id)
        if result:
            adapter_status = item.adapter_status
            if result.status == "可用":
                adapter_status = "已接入"
            elif result.status == "部分可用":
                adapter_status = "部分接入"
            merged.append(
                item.model_copy(
                    update={
                        "probe_status": result.status,
                        "last_checked_at": result.checked_at,
                        "evidence_summary": result.evidence_summary or result.message,
                        "adapter_status": adapter_status,
                    }
                )
            )
        else:
            merged.append(item)
    return merged


def run_data_audit_probe(data_id: str | None = None) -> list[DataAuditProbeResult]:
    items = [item for item in DATA_AUDIT_MATRIX if data_id in (None, item.data_id)]
    if data_id and not items:
        raise KeyError(f"未找到数据审计项：{data_id}")

    results = [_probe_item(item) for item in items]
    saved_results = _merge_probe_results(results, partial=data_id is not None)
    DATA_AUDIT_RUNTIME.mkdir(parents=True, exist_ok=True)
    output_path = DATA_AUDIT_RUNTIME / f"probe-{datetime.now():%Y%m%d-%H%M%S}.json"
    output_path.write_text(
        json.dumps([result.model_dump(mode="json") for result in results], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (DATA_AUDIT_RUNTIME / "latest.json").write_text(
        json.dumps([result.model_dump(mode="json") for result in saved_results], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return results


def load_latest_probe_results() -> list[DataAuditProbeResult]:
    latest_path = DATA_AUDIT_RUNTIME / "latest.json"
    if not latest_path.exists():
        return []
    try:
        raw = json.loads(latest_path.read_text(encoding="utf-8-sig"))
        return [DataAuditProbeResult.model_validate(item) for item in raw]
    except Exception:
        return []


def _merge_probe_results(results: list[DataAuditProbeResult], partial: bool) -> list[DataAuditProbeResult]:
    if not partial:
        return results
    by_id = {result.data_id: result for result in load_latest_probe_results()}
    by_id.update({result.data_id: result for result in results})
    ordered: list[DataAuditProbeResult] = []
    for item in DATA_AUDIT_MATRIX:
        result = by_id.get(item.data_id)
        if result:
            ordered.append(result)
    return ordered


def _probe_item(item: DataAuditItem) -> DataAuditProbeResult:
    if item.data_id == "market_events":
        try:
            calendar = load_market_event_calendar()
            return DataAuditProbeResult(
                data_id=item.data_id,
                data_name=item.data_name,
                status="可用",
                source=item.primary_source,
                message=f"已确认 {calendar.confirmed_count} 条，市场流言 {calendar.rumor_count} 条",
                evidence_summary=f"事件表更新于 {calendar.updated_at.isoformat()}，已完成核验分组。",
                field_status=item.required_fields,
            )
        except (OSError, ValueError) as exc:
            return DataAuditProbeResult(
                data_id=item.data_id,
                data_name=item.data_name,
                status="不可用",
                source=item.primary_source,
                message=f"事件表校验失败：{type(exc).__name__}",
                evidence_summary=str(exc),
                field_status=item.required_fields,
            )
    if item.data_id == "tushare_market_data":
        return _probe_tushare_market_data(item)
    if item.data_id == "market_crowding":
        return _probe_market_crowding_tushare(item)
    params: dict[str, Any] = {}
    if item.data_id in {"realtime_quotes", "minute_5m"}:
        params["code"] = "000001"
    elif item.data_id == "index_quotes":
        params["code"] = "000001.SH"
    try:
        result = get_data_source_router().get(item.data_id, params)
        return _probe_from_result(item, result)
    except Exception as exc:
        return DataAuditProbeResult(
            data_id=item.data_id,
            data_name=item.data_name,
            status="不可用",
            source=item.primary_source,
            message=f"正式数据适配器执行失败：{type(exc).__name__}",
            evidence_summary=_safe_error(exc),
            field_status=item.required_fields,
        )
    return DataAuditProbeResult(
        data_id=item.data_id,
        data_name=item.data_name,
        status="未验证",
        source=item.primary_source,
        message="暂无自动探测规则。",
        evidence_summary="需人工补充探测方式。",
    )


def _probe_from_result(item: DataAuditItem, result: DataResult) -> DataAuditProbeResult:
    status = result.status
    if status in {"回退", "过期"}:
        status = "部分可用"
    elif status == "不支持":
        status = "不可用"
    field_status = result.fields.present or item.required_fields
    evidence = result.evidence_summary or result.message
    if result.metadata.cache_hit and result.metadata.cache_age_seconds is not None:
        evidence = f"{evidence} 缓存年龄 {result.metadata.cache_age_seconds} 秒。".strip()
    if result.metadata.warnings:
        evidence = f"{evidence} {'；'.join(result.metadata.warnings)}".strip()
    return DataAuditProbeResult(
        data_id=item.data_id,
        data_name=item.data_name,
        status=status,  # type: ignore[arg-type]
        source=result.source,
        message=result.message,
        evidence_summary=evidence,
        field_status=field_status,
    )


def _probe_tushare_market_data(item: DataAuditItem) -> DataAuditProbeResult:
    router = get_data_source_router()
    token = router.tushare.read_token()
    if not token:
        return DataAuditProbeResult(
            data_id=item.data_id,
            data_name=item.data_name,
            status="缺凭证",
            source="tushare",
            message="未找到普通 tushare token，Tushare 结构化主源不可用。",
            evidence_summary="只确认 token 字段状态，不输出 token 内容。",
            field_status=item.required_fields,
        )

    checks: list[tuple[str, str, int]] = []
    errors: list[str] = []
    latest_trade_date = ""
    try:
        end = datetime.now().date()
        start = end - timedelta(days=30)
        calendar, source, endpoint, _payload = router.tushare.trade_calendar(start.isoformat(), end.isoformat())
        open_days = sorted(str(row.get("trade_date") or "") for row in calendar if row.get("is_open"))
        latest_trade_date = open_days[-1] if open_days else ""
        checks.append(("trade_cal", endpoint, len(calendar)))
    except Exception as exc:
        source = "tushare"
        errors.append(f"trade_cal:{_safe_error(exc)}")

    try:
        rows, _source, endpoint, _payload = router.tushare.stock_basic("L")
        checks.append(("stock_basic", endpoint, len(rows)))
    except Exception as exc:
        errors.append(f"stock_basic:{_safe_error(exc)}")

    if latest_trade_date:
        try:
            rows, _source, endpoint, _payload = router.tushare.daily_basic(latest_trade_date)
            checks.append(("daily_basic", endpoint, len(rows)))
        except Exception as exc:
            errors.append(f"daily_basic:{_safe_error(exc)}")
    else:
        errors.append("daily_basic:no_open_trade_date")

    status = "可用" if len(checks) == 3 and not errors else "部分可用" if checks else "不可用"
    evidence = [f"{api}:{rows} rows via {endpoint}" for api, endpoint, rows in checks]
    if latest_trade_date:
        evidence.append(f"latest_trade_date={latest_trade_date}")
    evidence.extend(errors[:3])
    return DataAuditProbeResult(
        data_id=item.data_id,
        data_name=item.data_name,
        status=status,  # type: ignore[arg-type]
        source=source,
        message="Tushare 普通 token 探测完成；结果只记录接口和行数，不暴露 token。",
        evidence_summary="；".join(evidence),
        field_status=[api for api, _endpoint, _rows in checks] or item.required_fields,
    )


def _probe_market_crowding_tushare(item: DataAuditItem) -> DataAuditProbeResult:
    router = get_data_source_router()
    token = router.tushare.read_token()
    if not token:
        return DataAuditProbeResult(
            data_id=item.data_id,
            data_name=item.data_name,
            status="缺凭证",
            source="tushare",
            message="Tushare token 不可读，拥挤度正式日K、daily_basic 和申万分类无法走主源。",
            evidence_summary="只检查 token 是否存在，不输出 token 内容。",
            field_status=item.required_fields,
        )

    try:
        from .market_crowding import MarketCrowdingStore

        store = MarketCrowdingStore()
        with store.connect() as conn:
            rows = conn.execute(
                """
                SELECT trade_date, source, api, row_count, expected_count, coverage,
                       status, collected_at, fallback_reason, message
                FROM data_source_audit
                WHERE source IN ('tushare', 'market-data-router')
                  AND api IN ('daily', 'daily_basic', 'adj_factor', 'index_classify+index_member_all')
                ORDER BY collected_at DESC
                LIMIT 24
                """
            ).fetchall()
    except Exception as exc:
        rows = []
        store_error = _safe_error(exc)
    else:
        store_error = ""

    if rows:
        latest_trade_date = str(rows[0][0])
        required = {"daily", "daily_basic", "adj_factor"}
        latest_rows = [row for row in rows if str(row[0]) == latest_trade_date and str(row[2]) in required]
        covered = {
            str(row[2])
            for row in latest_rows
            if float(row[5] or 0) >= 0.97 and str(row[6]) in {"已完成", "完成"}
        }
        status = "可用" if required <= covered else "部分可用"
        summary_rows = [
            f"{row[1]}:{row[2]} {float(row[5] or 0):.1%} {row[6]}"
            for row in rows[:6]
        ]
        return DataAuditProbeResult(
            data_id=item.data_id,
            data_name=item.data_name,
            status=status,  # type: ignore[arg-type]
            source="tushare + market-data-router",
            message=f"Tushare token 可读；最近拥挤度回补审计交易日 {latest_trade_date}。",
            evidence_summary="；".join(summary_rows),
            field_status=["daily", "daily_basic", "adj_factor", "index_classify+index_member_all"],
        )

    try:
        end = datetime.now().date()
        start = end - timedelta(days=7)
        calendar, source, endpoint, _payload = router.tushare.trade_calendar(start.isoformat(), end.isoformat())
        status = "部分可用" if calendar else "不可用"
        return DataAuditProbeResult(
            data_id=item.data_id,
            data_name=item.data_name,
            status=status,  # type: ignore[arg-type]
            source=source,
            message="Tushare token 可读，轻量 trade_cal 探测完成；尚未发现拥挤度批量回补审计记录。",
            evidence_summary=f"endpoint={endpoint}；calendar_rows={len(calendar)}；{store_error}".strip("；"),
            field_status=["trade_cal", *item.required_fields],
        )
    except Exception as exc:
        return DataAuditProbeResult(
            data_id=item.data_id,
            data_name=item.data_name,
            status="不可用",
            source="tushare",
            message="Tushare token 可读，但轻量接口探测失败。",
            evidence_summary=_safe_error(exc),
            field_status=["trade_cal", *item.required_fields],
        )


def _probe_stock_pool(item: DataAuditItem) -> DataAuditProbeResult:
    if STOCK_POOL.exists():
        return DataAuditProbeResult(
            data_id=item.data_id,
            data_name=item.data_name,
            status="可用",
            source=str(STOCK_POOL.relative_to(APP_ROOT)),
            message="3.0 独立股票池文件存在。",
            evidence_summary=f"文件大小 {STOCK_POOL.stat().st_size} 字节。",
            field_status=item.required_fields,
        )
    return DataAuditProbeResult(
        data_id=item.data_id,
        data_name=item.data_name,
        status="不可用",
        source=str(STOCK_POOL.relative_to(APP_ROOT)),
        message="未找到 3.0 独立股票池文件。",
        evidence_summary="股票池缺失会影响持仓、关注池、复盘范围和日内 T。",
    )


def _probe_python_dependencies(item: DataAuditItem, modules: tuple[str, ...]) -> DataAuditProbeResult:
    available: list[str] = []
    missing: list[str] = []
    for module in modules:
        try:
            __import__(module)
            available.append(module)
        except Exception:
            missing.append(module)
    if available and not missing:
        status = "部分可用"
        message = "依赖可导入；接口字段样本仍需在适配层分支验证。"
    elif available:
        status = "部分可用"
        message = f"可导入：{'、'.join(available)}；缺失：{'、'.join(missing)}。"
    else:
        status = "未验证"
        message = f"未安装或不可导入：{'、'.join(missing)}；后续需通过 bootstrap 或适配层确认。"
    return DataAuditProbeResult(
        data_id=item.data_id,
        data_name=item.data_name,
        status=status,
        source="、".join(modules),
        message=message,
        evidence_summary="仅检查 Python 依赖可见性，未抓取外部业务数据。",
        field_status=item.required_fields,
    )


def _probe_zhitu_item(item: DataAuditItem, spec: ProbeSpec) -> DataAuditProbeResult:
    tokens = _read_zhitu_tokens()
    if not tokens:
        return DataAuditProbeResult(
            data_id=item.data_id,
            data_name=item.data_name,
            status="缺凭证",
            source="zhituapi",
            message="未找到 config/token.json 或其中没有 zhituapi token。",
            evidence_summary="无 token 时不发起外部请求。",
            field_status=list(spec.expected_fields),
        )

    errors: list[str] = []
    for source, token in tokens:
        url = _build_zhitu_url(spec.path, token)
        try:
            payload = _http_json(url, timeout=spec.timeout)
            shape = _payload_shape(payload)
            found_fields = _find_fields(payload, spec.expected_fields)
            status = "可用" if payload not in (None, [], {}) else "不可用"
            if status == "可用" and spec.expected_fields and len(found_fields) < len(spec.expected_fields):
                status = "部分可用"
            return DataAuditProbeResult(
                data_id=item.data_id,
                data_name=item.data_name,
                status=status,
                source=source,
                message="知兔样本探测完成。",
                evidence_summary=f"响应结构：{shape}；字段命中：{', '.join(found_fields) or '未命中'}。",
                field_status=found_fields or list(spec.expected_fields),
            )
        except Exception as exc:
            errors.append(_safe_error(exc))
        time.sleep(0.15)

    return DataAuditProbeResult(
        data_id=item.data_id,
        data_name=item.data_name,
        status="不可用",
        source="zhituapi",
        message="知兔样本探测失败，已隐藏 token。",
        evidence_summary="；".join(errors[:3]) or "无错误详情。",
        field_status=list(spec.expected_fields),
    )


def _read_zhitu_tokens() -> list[tuple[str, str]]:
    if not TOKEN_FILE.exists():
        return []
    try:
        cfg = json.loads(TOKEN_FILE.read_text(encoding="utf-8-sig"))
    except Exception:
        return []
    tokens: list[tuple[str, str]] = []
    raw_value = cfg.get("zhituapi", [])
    values = [raw_value] if isinstance(raw_value, str) else raw_value
    for item in values or []:
        token = str(item).strip()
        if not token:
            continue
        tokens.append(("zhituapi", token.split("=", 1)[1].strip() if "=" in token else token))
    return tokens


def _build_zhitu_url(path: str, token: str) -> str:
    sep = "&" if "?" in path else "?"
    return f"https://api.zhituapi.com/{path}{sep}token={token}"


def _http_json(url: str, timeout: int) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(request, timeout=timeout).read().decode("utf-8")
    return json.loads(raw)


def _payload_shape(payload: Any) -> str:
    if isinstance(payload, list):
        sample = payload[0] if payload else None
        if isinstance(sample, dict):
            return f"list[{len(payload)}] fields={','.join(list(sample)[:8])}"
        return f"list[{len(payload)}]"
    if isinstance(payload, dict):
        return f"dict fields={','.join(list(payload)[:8])}"
    return type(payload).__name__


def _find_fields(payload: Any, expected_fields: tuple[str, ...]) -> list[str]:
    if not expected_fields:
        return []
    candidates: list[dict[str, Any]] = []
    if isinstance(payload, dict):
        candidates.append(payload)
        for value in payload.values():
            if isinstance(value, dict):
                candidates.append(value)
            elif isinstance(value, list) and value and isinstance(value[0], dict):
                candidates.append(value[0])
    elif isinstance(payload, list) and payload and isinstance(payload[0], dict):
        candidates.append(payload[0])
    found: list[str] = []
    for field in expected_fields:
        if any(field in candidate for candidate in candidates):
            found.append(field)
    return found


def _safe_error(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}"
    message = repr(exc)
    return re.sub(r"token=[^&'\"\s>]+", "token=***", message)
