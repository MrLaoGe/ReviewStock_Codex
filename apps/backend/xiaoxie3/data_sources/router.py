from __future__ import annotations

import json
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache
from datetime import datetime
from typing import Any

from ..config import get_settings
from ..heatmap_market_cap import board_from_code, load_market_cap_snapshot, market_cap_yi_from_raw
from ..market_pass_line import calculate_market_pass_line
from ..paths import RUNTIME_DIR
from .cache import DataSourceCache
from .models import DataResult, DataSourceMetadata, DataSourcePolicy, DataSourceResult, MissingCredentialError
from .providers import CailiansheProvider, EastmoneyProvider, LocalProvider, OptionalPythonProvider, SinaProvider, TonghuashunProvider, TushareProvider, ZhituProvider
from .quality import inspect_fields
from .utils import code_only, code_with_exchange, eastmoney_secid, is_heatmap_excluded_stock, now, safe_error, safe_float

GLOBAL_INDEX_CODES = {"KS11", "N225", "IXIC"}
NEWS_SOURCE_KEYWORDS = ("财联社电报",)
logger = logging.getLogger(__name__)

DATA_SOURCE_NAMES = {
    "realtime_quotes": "实时行情",
    "minute_5m": "五分钟行情",
    "index_quotes": "指数行情",
    "market_breadth": "市场宽度",
    "capital_flow": "资金流",
    "sector_capital_flow": "板块资金流",
    "dragon_tiger": "龙虎榜",
    "announcements": "公告",
    "news": "新闻",
    "event_news": "市场事件线索",
    "heatmap": "市场热力图",
    "stock_pool": "股票池",
    "trade_actions": "交易动作",
    "historical_market_pool": "历史涨跌停情绪池",
}


def _news_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _news_title_fingerprint(value: Any) -> str:
    text = _news_text(value).lower()
    text = re.sub(r"[【】\[\]（）()《》“”\"'，,。.!！?？:：;；、\s]+", "", text)
    text = re.sub(r"^(财联社|同花顺|东方财富|快讯|电报|公告)", "", text)
    return text[:80]


def _news_codes(row: dict[str, Any]) -> list[str]:
    values: list[Any] = [row.get("related_codes"), row.get("code"), row.get("stock_code"), row.get("security_code")]
    codes: list[str] = []
    for value in values:
        if isinstance(value, list):
            candidates = value
        else:
            candidates = re.split(r"[,，;；\s]+", str(value or ""))
        for candidate in candidates:
            match = re.search(r"(?<!\d)([036]\d{5})(?!\d)", str(candidate))
            if match:
                codes.append(match.group(1))
    return list(dict.fromkeys(codes))


def _news_similarity(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    left_core = left.rstrip(".…")
    right_core = right.rstrip(".…")
    if len(left_core) >= 14 and right_core.startswith(left_core):
        return 0.97
    if len(right_core) >= 14 and left_core.startswith(right_core):
        return 0.97
    prefix = 0
    for left_char, right_char in zip(left_core, right_core):
        if left_char != right_char:
            break
        prefix += 1
    if prefix >= 18:
        return 0.94
    if left in right or right in left:
        return min(len(left), len(right)) / max(len(left), len(right))
    left_terms = {left[index : index + 2] for index in range(max(0, len(left) - 1))}
    right_terms = {right[index : index + 2] for index in range(max(0, len(right) - 1))}
    if not left_terms or not right_terms:
        return 0.0
    return len(left_terms & right_terms) / len(left_terms | right_terms)


def _merge_news_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    fingerprints: list[tuple[str, list[str], dict[str, Any]]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title_fp = _news_title_fingerprint(row.get("title") or row.get("summary") or row.get("content"))
        summary_fp = _news_title_fingerprint(row.get("summary") or row.get("content") or row.get("title"))
        if not title_fp:
            continue
        codes = _news_codes(row)
        target_index: int | None = None
        for index, (existing_fp, existing_codes, _existing_row) in enumerate(fingerprints):
            code_overlap = bool(codes and existing_codes and set(codes) & set(existing_codes))
            both_uncoded = not codes and not existing_codes
            threshold = 0.82 if code_overlap else 0.92 if both_uncoded else 0.96
            existing_summary_fp = _news_title_fingerprint(_existing_row.get("summary") or _existing_row.get("content") or _existing_row.get("title"))
            if max(_news_similarity(title_fp, existing_fp), _news_similarity(summary_fp, existing_summary_fp)) >= threshold:
                target_index = index
                break
        if target_index is None:
            merged.append(dict(row))
            fingerprints.append((title_fp, codes, merged[-1]))
            continue

        target = fingerprints[target_index][2]
        source = _news_text(row.get("source"))
        if source and source not in _news_text(target.get("source")):
            target["source"] = f"{target.get('source') or ''} + {source}".strip(" +")
        raw_sources = [item for item in str(target.get("raw_sources") or target.get("source") or "").split(" + ") if item]
        if source and source not in raw_sources:
            raw_sources.append(source)
        target["raw_sources"] = " + ".join(raw_sources)
        target["related_codes"] = list(dict.fromkeys([*_news_codes(target), *codes]))
        if len(_news_text(row.get("summary") or row.get("content"))) > len(_news_text(target.get("summary") or target.get("content"))):
            target["summary"] = row.get("summary") or row.get("content")
        if not target.get("url") and row.get("url"):
            target["url"] = row.get("url")
    return merged


def _filter_news_rows_by_source(rows: Any) -> list[dict[str, Any]]:
    if not isinstance(rows, list):
        return []
    filtered: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        source_text = " ".join(
            str(row.get(key) or "")
            for key in ("source", "raw_source", "raw_sources")
        )
        if any(keyword in source_text for keyword in NEWS_SOURCE_KEYWORDS):
            filtered.append(row)
    return filtered


class DataSourceRouter:
    def __init__(self) -> None:
        self.cache = DataSourceCache()
        self.tushare = TushareProvider()
        self.zhitu = ZhituProvider()
        self.eastmoney = EastmoneyProvider(self.cache)
        self.cailianshe = CailiansheProvider(self.cache)
        self.tonghuashun = TonghuashunProvider(self.cache)
        self.sina = SinaProvider(self.cache)
        self.local = LocalProvider()
        self.optional = OptionalPythonProvider()

    def get(self, data_id: str, params: dict[str, Any] | None = None, policy: DataSourcePolicy | None = None) -> DataResult:
        params = params or {}
        policy = policy or DataSourcePolicy()
        handlers = {
            "realtime_quotes": self._realtime_quote,
            "minute_5m": self._minute_5m,
            "index_quotes": self._index_quote,
            "market_breadth": self._market_breadth,
            "capital_flow": self._capital_flow,
            "sector_capital_flow": self._sector_capital_flow,
            "dragon_tiger": self._dragon_tiger,
            "announcements": self._announcements,
            "news": self._news,
            "event_news": self._event_news,
            "heatmap": self._heatmap_nodes,
            "stock_pool": self._stock_pool,
            "trade_actions": self._trade_actions,
        }
        handler = handlers.get(data_id)
        if not handler:
            return self._finalize(
                DataResult(
                    data_id=data_id,
                    status="不支持",
                    source="DataSourceRouter",
                    message=f"未支持的数据源 ID：{data_id}",
                    metadata=DataSourceMetadata(confidence="低"),
                ),
                policy,
            )
        try:
            result = handler(params, policy)
        except Exception as exc:
            result = DataResult(
                data_id=data_id,
                status="不可用",
                source="DataSourceRouter",
                message="数据源适配器执行失败。",
                error=safe_error(exc),
                metadata=DataSourceMetadata(confidence="低", warnings=[safe_error(exc)]),
            )
        return self._finalize(self._with_cached_result_fallback(result), policy)

    def _finalize(self, result: DataResult, policy: DataSourcePolicy) -> DataResult:
        result.fields = inspect_fields(result.data_id, result.data, result.data)
        try:
            payload = result.model_dump(mode="json")
            self.cache.save_result_snapshot(result.data_id, payload, archive=policy.archive)
        except OSError as exc:
            result.metadata.warnings.append("数据源快照写入失败")
            logger.warning(
                "后端数据更新失败：%s 快照无法写入，异常：%s",
                DATA_SOURCE_NAMES.get(result.data_id, result.data_id),
                type(exc).__name__,
            )
            return result

        data_name = DATA_SOURCE_NAMES.get(result.data_id, result.data_id)
        cache_text = "缓存数据" if result.metadata.cache_hit else "最新数据"
        message = "后端数据更新：%s，状态：%s，来源：%s，类型：%s"
        args = (data_name, result.status, result.source or "未知", cache_text)
        if result.status in {"不可用", "缺凭证", "不支持"}:
            logger.warning(message, *args)
        elif result.status in {"部分可用", "过期", "未验证"} or result.metadata.warnings:
            logger.warning(message, *args)
        else:
            logger.info(message, *args)
        return result

    def _with_cached_result_fallback(self, result: DataResult) -> DataResult:
        if result.status not in {"不可用", "缺凭证"}:
            return result
        cached_payload, age = self.cache.load_latest_result_payload(result.data_id)
        if not isinstance(cached_payload, dict):
            if result.data_id == "market_breadth":
                return self._market_breadth_from_heatmap_snapshot(result)
            if result.data_id == "heatmap":
                return self._heatmap_from_market_snapshot(result)
            return result
        if cached_payload.get("data") in (None, [], {}):
            if result.data_id == "market_breadth":
                return self._market_breadth_from_heatmap_snapshot(result)
            if result.data_id == "heatmap":
                return self._heatmap_from_market_snapshot(result)
            return result
        try:
            cached = DataResult.model_validate(cached_payload)
        except Exception:
            if result.data_id == "market_breadth":
                return self._market_breadth_from_heatmap_snapshot(result)
            if result.data_id == "heatmap":
                return self._heatmap_from_market_snapshot(result)
            return result
        if result.data_id == "news":
            filtered_news = _filter_news_rows_by_source(cached.data)
            if not filtered_news:
                return result
            cached.data = filtered_news
            cached.source = "财联社电报"
            cached.message = "财联社电报实时请求失败，当前仅回退财联社电报本地快照。"
        if cached.status in {"不可用", "缺凭证", "不支持", "未验证"}:
            return result
        if result.data_id == "index_quotes" and result.metadata.endpoint:
            cached_code = str((cached.data or {}).get("code") or "").upper()
            requested_code = str(result.metadata.endpoint or "").upper()
            if cached_code and requested_code and cached_code != requested_code:
                return result
        warnings = list(cached.metadata.warnings)
        warnings.append("实时数据源不可用，已回退到最近一次本地快照。")
        if result.message:
            warnings.append(result.message)
        if result.error:
            warnings.append(result.error)
        warnings = list(dict.fromkeys(warnings))
        cached.status = "过期"
        cached.source = self._snapshot_source(cached.source)
        cached.message = "实时数据源不可用，当前返回最近一次本地快照。"
        cached.metadata.cache_hit = True
        cached.metadata.cache_age_seconds = age
        cached.metadata.is_fallback = True
        cached.metadata.confidence = "低"
        cached.metadata.warnings = warnings
        cached.error = result.error or result.message or None
        if result.data_id == "news":
            cached.source = self._snapshot_source("财联社电报")
            cached.message = "财联社电报实时请求失败，当前仅回退财联社电报本地快照。"
        return cached

    def _market_breadth_from_heatmap_snapshot(self, result: DataResult) -> DataResult:
        path = RUNTIME_DIR / "market_heatmap" / "latest.json"
        if not path.exists():
            return result
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:
            return result
        summary = payload.get("summary") or {}
        required = ("advance_count", "flat_count", "decline_count", "limit_up_count", "limit_down_count", "turnover_amount")
        if not isinstance(summary, dict) or any(key not in summary for key in required):
            return result
        age = max(0, int(time.time() - path.stat().st_mtime))
        warnings = ["市场宽度实时取数失败，已从 runtime/market_heatmap/latest.json 读取摘要。"]
        if result.message:
            warnings.append(result.message)
        if result.error:
            warnings.append(result.error)
        warnings = list(dict.fromkeys(warnings))
        pass_return_keys = (
            "pass_return_pct",
            "pass_return_sample_count",
            "pass_return_coverage",
            "pass_return_status",
            "pass_return_is_stale",
            "pass_return_method_version",
            "pass_return_refresh_seconds",
            "pass_return_updated_at",
        )
        snapshot_data = {key: summary.get(key) for key in required}
        snapshot_data.update({key: summary.get(key) for key in pass_return_keys if key in summary})
        if snapshot_data.get("pass_return_pct") is not None:
            snapshot_data["pass_return_status"] = "过期"
            snapshot_data["pass_return_is_stale"] = True
        snapshot_data.update({"stock_count": payload.get("stock_count"), "updated_at": payload.get("updated_at")})
        return DataResult(
            data_id="market_breadth",
            status="过期",
            source=self._snapshot_source(payload.get("source") or "本地热力图快照", "本地热力图快照"),
            message="市场宽度实时数据源不可用，当前返回最近一次本地热力图摘要。",
            data=snapshot_data,
            evidence_summary=f"本地热力图摘要样本 {payload.get('stock_count') or 0} 只。",
            metadata=DataSourceMetadata(
                updated_at=datetime.fromtimestamp(path.stat().st_mtime),
                cache_hit=True,
                cache_age_seconds=age,
                endpoint_family="local_heatmap_snapshot",
                is_fallback=True,
                confidence="低",
                warnings=warnings,
            ),
            error=result.error or result.message or None,
        )

    def _heatmap_from_market_snapshot(self, result: DataResult) -> DataResult:
        path = RUNTIME_DIR / "market_heatmap" / "latest.json"
        if not path.exists():
            return result
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:
            return result
        nodes: list[dict[str, Any]] = []
        for industry in payload.get("industries") or []:
            if not isinstance(industry, dict):
                continue
            industry_name = str(industry.get("name") or "未分类")
            for child in industry.get("children") or []:
                if not isinstance(child, dict):
                    continue
                item = dict(child)
                item.setdefault("industry", industry_name)
                item.setdefault("sub_industry", industry_name)
                item.setdefault("source", payload.get("source") or "本地热力图快照")
                nodes.append(item)
        if not nodes:
            return result
        age = max(0, int(time.time() - path.stat().st_mtime))
        warnings = ["实时热力图取数失败，已回退到 runtime/market_heatmap/latest.json。"]
        if result.message:
            warnings.append(result.message)
        if result.error:
            warnings.append(result.error)
        warnings = list(dict.fromkeys(warnings))
        return DataResult(
            data_id="heatmap",
            status="过期",
            source=self._snapshot_source(payload.get("source") or "本地热力图快照", "本地热力图快照"),
            message="实时热力图数据源不可用，当前返回最近一次本地热力图快照。",
            data=nodes,
            evidence_summary=f"本地热力图快照样本 {len(nodes)} 只。",
            metadata=DataSourceMetadata(
                updated_at=datetime.fromtimestamp(path.stat().st_mtime),
                cache_hit=True,
                cache_age_seconds=age,
                endpoint_family="local_heatmap_snapshot",
                is_fallback=True,
                confidence="低",
                warnings=warnings,
            ),
            error=result.error or result.message or None,
        )

    def _zhitu_warning(self, exc: Exception) -> str:
        if isinstance(exc, MissingCredentialError):
            return "知兔缺凭证，未发起外部请求"
        return f"知兔不可用：{safe_error(exc)}"

    def _cache_status(self, default_status: str, cached: bool, age: int | None, ttl_seconds: int) -> str:
        if cached and age is not None and age > ttl_seconds:
            return "过期"
        return default_status

    def _snapshot_source(self, source: Any, suffix: str = "本地快照") -> str:
        text = str(source or suffix)
        for item in ("本地快照", "本地热力图快照"):
            text = text.replace(f"（{item}）", "")
        return f"{text}（{suffix}）"

    def _parse_snapshot_time(self, value: Any) -> datetime | None:
        if not value:
            return None
        text = str(value)
        try:
            return datetime.fromisoformat(text)
        except (TypeError, ValueError):
            pass
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S"):
            try:
                return datetime.strptime(text[:19], fmt)
            except (TypeError, ValueError):
                continue
        return None

    def _market_breadth_previous_turnover(
        self,
        *,
        current_reference_at: datetime | None,
        current_turnover_amount: float | None,
    ) -> dict[str, Any]:
        history_root = self.cache.path("market_breadth", "latest.json").parent / "history"
        if not history_root.exists() or current_reference_at is None:
            return {}

        current_date = current_reference_at.date()
        current_seconds = (
            current_reference_at.hour * 3600
            + current_reference_at.minute * 60
            + current_reference_at.second
        )
        candidate_date = None
        candidate_score: tuple[int, int] | None = None
        candidate_payload: dict[str, Any] | None = None

        for path in history_root.rglob("*.json"):
            try:
                payload = json.loads(path.read_text(encoding="utf-8-sig"))
            except Exception:
                continue
            if not isinstance(payload, dict):
                continue
            data = payload.get("data")
            if not isinstance(data, dict):
                continue
            turnover_amount = safe_float(data.get("turnover_amount"))
            if turnover_amount is None:
                continue
            reference_at = (
                self._parse_snapshot_time(data.get("source_updated_at"))
                or self._parse_snapshot_time(data.get("updated_at"))
                or self._parse_snapshot_time(payload.get("updated_at"))
            )
            if reference_at is None or reference_at.date() >= current_date:
                continue

            if candidate_date is None or reference_at.date() > candidate_date:
                candidate_date = reference_at.date()
                candidate_score = None
                candidate_payload = None
            if reference_at.date() != candidate_date:
                continue

            reference_seconds = reference_at.hour * 3600 + reference_at.minute * 60 + reference_at.second
            is_after_current = 1 if reference_seconds > current_seconds else 0
            distance = abs(reference_seconds - current_seconds)
            score = (is_after_current, distance)
            if candidate_score is None or score < candidate_score:
                candidate_score = score
                candidate_payload = {
                    "previous_turnover_amount": round(turnover_amount, 2),
                    "previous_turnover_reference_at": reference_at.isoformat(),
                    "previous_turnover_reference_date": reference_at.date().isoformat(),
                }

        if not candidate_payload:
            return {}

        try:
            import exchange_calendars as xcals

            expected_date = xcals.get_calendar("XSHG").previous_session(current_date.isoformat()).date()
        except Exception:
            weekday_gap = 3 if current_date.weekday() == 0 else 1
            expected_date = current_date.fromordinal(current_date.toordinal() - weekday_gap)
        if candidate_date != expected_date:
            return {
                "previous_turnover_expected_date": expected_date.isoformat(),
                "previous_turnover_reference_status": "缺少上一交易日快照",
            }

        previous_turnover_amount = safe_float(candidate_payload.get("previous_turnover_amount"))
        if previous_turnover_amount is None:
            return {}
        if current_turnover_amount is not None:
            candidate_payload["previous_turnover_delta"] = round(current_turnover_amount - previous_turnover_amount, 2)
        return candidate_payload

    def _realtime_quote(self, params: dict[str, Any], policy: DataSourcePolicy) -> DataResult:
        code = code_only(params.get("code") or "000001") or "000001"
        warnings: list[str] = []
        try:
            data, source, endpoint, raw = self.zhitu.realtime_quote(code)
            if data:
                # Zhitu can return a usable latest price while omitting the
                # name or previous close/change field. Enrich only missing
                # fields from the next public quote source without replacing
                # Zhitu's primary snapshot.
                if data.get("change_pct") is None or not str(data.get("name") or "").strip() or str(data.get("name") or "").strip() == code:
                    try:
                        supplement, _supplement_source, _cached, _age, _raw = self.eastmoney.quote(code, "realtime_quotes")
                        if supplement:
                            updates = {}
                            if data.get("change_pct") is None and supplement.get("change_pct") is not None:
                                updates["change_pct"] = supplement["change_pct"]
                            if not str(data.get("name") or "").strip() and str(supplement.get("name") or "").strip():
                                updates["name"] = supplement["name"]
                            if updates:
                                data = {**data, **updates}
                    except Exception as exc:
                        warnings.append(f"东方财富行情字段补充失败：{safe_error(exc)}")
                return DataResult(
                    data_id="realtime_quotes",
                    status="可用",
                    source=source,
                    message="知兔实时行情已接入并完成字段归一化。",
                    data=data,
                    evidence_summary=f"原始字段：{','.join(list(raw)[:12]) if isinstance(raw, dict) else type(raw).__name__}",
                    metadata=DataSourceMetadata(endpoint=endpoint, endpoint_family="zhitu", confidence="高"),
                )
            warnings.append("知兔实时行情响应为空或缺少价格字段")
        except Exception as exc:
            warnings.append(self._zhitu_warning(exc))

        if not policy.allow_fallback:
            status = "缺凭证" if any("缺凭证" in item for item in warnings) else "不可用"
            return DataResult(
                data_id="realtime_quotes",
                status=status,
                source="zhituapi",
                message="实时行情未获取到知兔有效样本。",
                metadata=DataSourceMetadata(confidence="低", warnings=warnings),
                error="；".join(warnings),
            )

        try:
            data, source, cached, age, _raw = self.tonghuashun.stock_quote(code, ttl_seconds=30)
            if data:
                if not str(data.get("name") or "").strip() or str(data.get("name") or "").strip() == code:
                    try:
                        supplement, _supplement_source, _supplement_cached, _supplement_age, _supplement_raw = self.eastmoney.quote(code, "realtime_quotes")
                        if supplement and str(supplement.get("name") or "").strip() and str(supplement.get("name") or "").strip() != code:
                            data = {**data, "name": supplement["name"]}
                    except Exception as exc:
                        warnings.append(f"东方财富股票名称补充失败：{safe_error(exc)}")
                status = self._cache_status("回退", cached, age, 30)
                return DataResult(
                    data_id="realtime_quotes",
                    status=status,  # type: ignore[arg-type]
                    source=source,
                    message="知兔不可用时已按优先级回退到同花顺个股行情。",
                    data=data,
                    evidence_summary="同花顺当日行情已完成日期校验和字段归一化。",
                    metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, endpoint_family="tonghuashun", is_fallback=True, confidence="低" if status == "过期" else "中", warnings=warnings),
                )
            warnings.append("同花顺个股行情响应为空、跨日或缺少价格字段")
        except Exception as exc:
            warnings.append(f"同花顺个股行情请求失败：{safe_error(exc)}")

        data, source, cached, age, raw = self.eastmoney.quote(code, "realtime_quotes")
        if data:
            status = self._cache_status("回退", cached, age, 10)
            return DataResult(
                data_id="realtime_quotes",
                status=status,  # type: ignore[arg-type]
                source=source,
                message="知兔和同花顺不可用时已回退到东方财富公开行情。",
                data=data,
                evidence_summary="公开行情字段已归一化。",
                metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, endpoint_family="eastmoney", is_fallback=True, confidence="低" if status == "过期" else "中", warnings=warnings),
            )
        return DataResult(
            data_id="realtime_quotes",
            status="不可用",
            source="知兔/同花顺/东方财富",
            message="实时行情未获取到有效样本。",
            metadata=DataSourceMetadata(confidence="低", warnings=warnings),
            error="；".join(warnings),
        )

    def _index_quote(self, params: dict[str, Any], policy: DataSourcePolicy) -> DataResult:
        requested = str(params.get("code") or "000001.SH").strip().upper().lstrip("^")
        if requested in GLOBAL_INDEX_CODES:
            return self._global_index_quote(requested)
        code = code_with_exchange(requested)
        ttl_seconds = get_settings().homepage_refresh.index_seconds
        warnings: list[str] = []
        stale_eastmoney_result: DataResult | None = None

        try:
            data, source, endpoint, raw = self.zhitu.index_quote(code)
            if data:
                return DataResult(
                    data_id="index_quotes",
                    status="可用",
                    source=source,
                    message="知兔指数行情已按第一优先级接入并完成字段归一化。",
                    data=data,
                    evidence_summary=f"原始字段：{','.join(list(raw)[:12]) if isinstance(raw, dict) else type(raw).__name__}",
                    metadata=DataSourceMetadata(endpoint=endpoint, endpoint_family="zhitu", confidence="高"),
                )
            warnings.append("知兔指数行情响应为空或缺少价格字段")
        except Exception as exc:
            warnings.append(self._zhitu_warning(exc))

        if not policy.allow_fallback:
            return DataResult(
                data_id="index_quotes",
                status="不可用",
                source="zhituapi",
                message="指数行情未获取到知兔有效样本。",
                metadata=DataSourceMetadata(endpoint=code, confidence="低", warnings=warnings),
                error="；".join(warnings),
            )

        try:
            data, source, cached, age, _raw = self.tonghuashun.index_quote(code, ttl_seconds=ttl_seconds)
            if data:
                status = self._cache_status("回退", cached, age, ttl_seconds)
                return DataResult(
                    data_id="index_quotes",
                    status=status,  # type: ignore[arg-type]
                    source=source,
                    message="知兔不可用时已按优先级回退到同花顺指数行情。",
                    data=data,
                    evidence_summary="同花顺当日指数已完成日期校验和字段归一化。",
                    metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, endpoint_family="tonghuashun", is_fallback=True, confidence="低" if status == "过期" else "中", warnings=warnings),
                )
            warnings.append("同花顺指数行情响应为空、跨日或未覆盖该指数")
        except Exception as exc:
            warnings.append(f"同花顺指数行情请求失败：{safe_error(exc)}")

        data, source, cached, age, _raw = self.eastmoney.ulist(
            [eastmoney_secid(code)],
            ["f12", "f14", "f2", "f3", "f5", "f6", "f124"],
            f"eastmoney_index_{code}.json",
            ttl_seconds=ttl_seconds,
            data_id="index_quotes",
        )
        data = None if not data else {
            "code": str(data[0].get("f12") or code),
            "name": str(data[0].get("f14") or ""),
            "latest": safe_float(data[0].get("f2")),
            "change_pct": safe_float(data[0].get("f3")),
            "volume": safe_float(data[0].get("f5")),
            "amount": safe_float(data[0].get("f6")),
            "updated_at": datetime.fromtimestamp(int(data[0].get("f124") or time.time())).isoformat() if data[0].get("f124") else now().isoformat(),
        }
        if data:
            status = self._cache_status("可用", cached, age, ttl_seconds)
            result = DataResult(
                data_id="index_quotes",
                status=status,  # type: ignore[arg-type]
                source=source,
                message="知兔和同花顺不可用时已回退到东方财富指数行情。",
                data=data,
                evidence_summary="公开行情字段已归一化。",
                metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, endpoint_family="eastmoney", is_fallback=status == "过期", confidence="低" if status == "过期" else "高"),
            )
            if status != "过期":
                return result
            stale_eastmoney_result = result
            warnings.append("东方财富指数行情直连刷新失败，已命中过期缓存")

        try:
            data, source, cached, age, _raw = self.sina.index_quote(code, ttl_seconds=ttl_seconds)
            if data:
                status = self._cache_status("可用", cached, age, ttl_seconds)
                return DataResult(
                    data_id="index_quotes",
                    status=status,  # type: ignore[arg-type]
                    source=source,
                    message="新浪指数行情已接入并完成字段归一化。",
                    data=data,
                    evidence_summary="公开行情字段已归一化。",
                    metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, endpoint_family="sina", is_fallback=True, confidence="低" if status == "过期" else "高", warnings=warnings),
                )
            warnings.append("新浪指数行情响应为空或缺少价格字段")
        except Exception as exc:
            warnings.append(f"新浪指数行情请求失败：{safe_error(exc)}")

        if stale_eastmoney_result:
            stale_eastmoney_result.metadata.warnings = warnings
            return stale_eastmoney_result

        return DataResult(
            data_id="index_quotes",
            status="不可用",
            source="知兔/同花顺/东方财富/新浪",
            message="指数行情未获取到有效样本。",
            metadata=DataSourceMetadata(endpoint=code, confidence="低", warnings=warnings),
            error="；".join(warnings),
        )

    def _global_index_quote(self, code: str) -> DataResult:
        warnings: list[str] = ["知兔当前登记口径未覆盖海外指数，已使用公开源兜底"]
        try:
            data, source, cached, age, _raw = self.eastmoney.global_index_quote(code, "index_quotes")
            if data:
                status = self._cache_status("可用", cached, age, 20)
                return DataResult(
                    data_id="index_quotes",
                    status=status,  # type: ignore[arg-type]
                    source=source,
                    message="东方财富全球指数行情已接入并完成字段归一化。",
                    data=data,
                    evidence_summary="全球指数公开行情字段已归一化。",
                    metadata=DataSourceMetadata(endpoint=code, cache_hit=cached, cache_age_seconds=age, endpoint_family="eastmoney_global", is_fallback=True, confidence="低" if status == "过期" else "中", warnings=warnings),
                )
            warnings.append("东方财富全球指数响应为空或代码不匹配")
        except Exception as exc:
            warnings.append(f"东方财富全球指数请求失败：{safe_error(exc)}")

        try:
            data, source, cached, age, _raw = self.sina.tencent_global_index_quote(code)
            if data:
                status = self._cache_status("可用", cached, age, 20)
                return DataResult(
                    data_id="index_quotes",
                    status=status,  # type: ignore[arg-type]
                    source=source,
                    message="腾讯全球指数行情已接入并完成字段归一化。",
                    data=data,
                    evidence_summary="全球指数公开行情字段已归一化。",
                    metadata=DataSourceMetadata(endpoint=code, cache_hit=cached, cache_age_seconds=age, endpoint_family="tencent_global", is_fallback=True, confidence="低" if status == "过期" else "中", warnings=warnings),
                )
            warnings.append("腾讯全球指数响应为空或未支持该代码")
        except Exception as exc:
            warnings.append(f"腾讯全球指数请求失败：{safe_error(exc)}")

        return DataResult(
            data_id="index_quotes",
            status="不可用",
            source="东方财富全球指数/腾讯全球指数",
            message="海外指数行情未获取到有效样本。",
            metadata=DataSourceMetadata(endpoint=code, confidence="低", warnings=warnings),
            error="；".join(warnings),
        )

    def _minute_5m(self, params: dict[str, Any], policy: DataSourcePolicy) -> DataResult:
        code = code_only(params.get("code") or "000001") or "000001"
        warnings: list[str] = []
        try:
            rows, source, endpoint, raw = self.zhitu.minute_5m(code)
            if rows:
                return DataResult(
                    data_id="minute_5m",
                    status="可用",
                    source=source,
                    message="知兔 5 分钟/五日分时已按官方路径接入。",
                    data=rows,
                    evidence_summary=f"样本 {len(rows)} 条。",
                    metadata=DataSourceMetadata(endpoint=endpoint, endpoint_family="zhitu", confidence="高"),
                )
            warnings.append("知兔分钟线响应为空")
        except Exception as exc:
            warnings.append(self._zhitu_warning(exc))

        if not policy.allow_fallback:
            return DataResult(
                data_id="minute_5m",
                status="不可用",
                source="zhituapi",
                message="5 分钟行情未获取到知兔有效样本。",
                metadata=DataSourceMetadata(confidence="低", warnings=warnings),
                error="；".join(warnings),
            )

        try:
            rows, source, cached, age, _raw = self.tonghuashun.stock_minute_5m(code, ttl_seconds=30)
            if rows:
                status = self._cache_status("回退", cached, age, 30)
                return DataResult(
                    data_id="minute_5m",
                    status=status,  # type: ignore[arg-type]
                    source=source,
                    message="知兔不可用时已按优先级回退到同花顺分时并聚合为 5 分钟。",
                    data=rows,
                    evidence_summary=f"当日 5 分钟样本 {len(rows)} 条。",
                    metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, endpoint_family="tonghuashun", is_fallback=True, confidence="低" if status == "过期" else "中", warnings=warnings),
                )
            warnings.append("同花顺当日分时响应为空或跨日")
        except Exception as exc:
            warnings.append(f"同花顺当日分时请求失败：{safe_error(exc)}")

        rows, cached, age, _raw = self.eastmoney.trends_5m(code)
        if rows:
            status = self._cache_status("回退", cached, age, 20)
            return DataResult(
                data_id="minute_5m",
                status=status,  # type: ignore[arg-type]
                source="东方财富 trends2",
                message="知兔和同花顺不可用，已使用东方财富分钟行情兜底。",
                data=rows,
                evidence_summary=f"样本 {len(rows)} 条。",
                metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, endpoint_family="eastmoney", is_fallback=True, confidence="低" if status == "过期" else "中", warnings=warnings),
            )
        return DataResult(
            data_id="minute_5m",
            status="不可用",
            source="知兔/同花顺/东方财富",
            message="5 分钟分时未获取到有效样本。",
            metadata=DataSourceMetadata(confidence="低", warnings=warnings),
            error="；".join(warnings),
        )

    def _market_breadth(self, params: dict[str, Any], policy: DataSourcePolicy) -> DataResult:
        warnings: list[str] = []
        date_text = str(params.get("date") or datetime.now().strftime("%Y-%m-%d"))
        compact_date = date_text.replace("-", "")[:8]
        pool_counts: dict[str, int] = {}
        pool_status: dict[str, dict[str, Any]] = {}
        breadth_ttl_seconds = get_settings().homepage_refresh.breadth_seconds

        with ThreadPoolExecutor(max_workers=5) as executor:
            breadth_future = executor.submit(self._heatmap_quotes_with_realtime_fallback, ttl_seconds=breadth_ttl_seconds)
            pool_futures = {
                executor.submit(self.eastmoney.market_pool, pool, date_text, 60): pool
                for pool in ("ztgc", "dtgc", "qsgc", "zbgc")
            }
            rows, source, cached, age = breadth_future.result()
            for future in as_completed(pool_futures):
                pool = pool_futures[future]
                try:
                    pool_rows, pool_source, pool_cached, pool_age, payload = future.result()
                    payload_data = (payload or {}).get("data") if isinstance(payload, dict) else {}
                    returned_date = str((payload_data or {}).get("qdate") or "").replace("-", "")[:8]
                    if returned_date != compact_date:
                        pool_status[pool] = {
                            "status": "缺失",
                            "coverage": 0.0,
                            "source": pool_source,
                            "reason": f"返回日期{returned_date or '缺失'}不匹配请求日{compact_date}",
                        }
                        warnings.append(f"东方财富{pool}池日期不匹配，未将其计为零。")
                        continue
                    pool_counts[pool] = len(pool_rows)
                    pool_status[pool] = {
                        "status": "正式池",
                        "coverage": 1.0,
                        "source": pool_source,
                        "cache_hit": bool(pool_cached),
                        "cache_age_seconds": pool_age,
                    }
                except Exception as exc:
                    pool_status[pool] = {
                        "status": "缺失",
                        "coverage": 0.0,
                        "source": "东方财富情绪池",
                        "reason": safe_error(exc),
                    }
                    warnings.append(f"东方财富{pool}池不可用：{safe_error(exc)}")

        if not rows:
            return DataResult(
                data_id="market_breadth",
                status="不可用",
                source=source or "东方财富全A/新浪实时行情",
                message="市场宽度公开行情列表无数据。",
                metadata=DataSourceMetadata(confidence="低", warnings=warnings),
            )
        sina_times = [self._parse_snapshot_time(row.get("sina_time")) for row in rows if row.get("sina_time")]
        has_realtime_overlay = bool(sina_times) and "新浪实时行情" in source
        realtime_overlay_cached = has_realtime_overlay and "新浪实时行情缓存" in source
        breadth_rows = [row for row in rows if row.get("sina_time")] if has_realtime_overlay else rows
        pct_values = [value for row in breadth_rows if (value := safe_float(row.get("f3"))) is not None]
        uncovered_count = max(len(rows) - len(breadth_rows), 0)
        if uncovered_count:
            warnings.append(f"全 A 底座共 {len(rows)} 只，当日实时行情覆盖 {len(breadth_rows)} 只；未覆盖的 {uncovered_count} 只不计入涨跌家数。")
        effective_cached = realtime_overlay_cached if has_realtime_overlay else cached
        effective_age = age if cached else None
        if not effective_cached:
            effective_age = None
        default_status = "部分可用" if uncovered_count else "可用"
        status = self._cache_status(default_status, effective_cached, effective_age, breadth_ttl_seconds)
        current_reference_at = max((item for item in sina_times if item is not None), default=None) or datetime.now()
        current_turnover_amount = round(sum(safe_float(row.get("f6"), 0) or 0 for row in breadth_rows) / 100000000, 2)
        pass_line = calculate_market_pass_line(
            breadth_rows,
            total_stock_count=len(rows),
            updated_at=current_reference_at,
        )
        if status == "过期":
            pass_line["pass_return_is_stale"] = True
            pass_line["pass_return_status"] = "过期" if pass_line.get("pass_return_pct") is not None else "数据不足"
        if pass_line.get("pass_return_pct") is None:
            previous_payload, _previous_age = self.cache.load_latest_result_payload("market_breadth")
            previous_data = previous_payload.get("data") if isinstance(previous_payload, dict) else None
            previous_value = safe_float((previous_data or {}).get("pass_return_pct")) if isinstance(previous_data, dict) else None
            if previous_value is not None:
                pass_line["pass_return_pct"] = round(previous_value, 2)
                pass_line["pass_return_status"] = "过期"
                pass_line["pass_return_is_stale"] = True
                pass_line["pass_return_updated_at"] = previous_data.get("pass_return_updated_at") or previous_data.get("updated_at")
                warnings.append("及格收益率实时覆盖不足 90%，已保留上一有效参考值。")
        limit_up_estimated = "ztgc" not in pool_counts
        limit_down_estimated = "dtgc" not in pool_counts
        if limit_up_estimated:
            pool_status["ztgc"] = {
                **pool_status.get("ztgc", {}),
                "status": "阈值估算",
                "coverage": 0.6,
                "source": "全A实时涨跌幅",
            }
            warnings.append("涨停池缺失，当前仅用全A阈值估算，未按固定10%涨跌幅宣称正式涨停数。")
        if limit_down_estimated:
            pool_status["dtgc"] = {
                **pool_status.get("dtgc", {}),
                "status": "阈值估算",
                "coverage": 0.6,
                "source": "全A实时涨跌幅",
            }
            warnings.append("跌停池缺失，当前仅用全A阈值估算，未按固定10%涨跌幅宣称正式跌停数。")

        data = {
            "advance_count": sum(1 for pct in pct_values if pct > 0),
            "flat_count": sum(1 for pct in pct_values if pct == 0),
            "decline_count": sum(1 for pct in pct_values if pct < 0),
            "limit_up_count": pool_counts["ztgc"] if "ztgc" in pool_counts else sum(1 for pct in pct_values if pct >= 9.8),
            "limit_down_count": pool_counts["dtgc"] if "dtgc" in pool_counts else sum(1 for pct in pct_values if pct <= -9.8),
            "strong_pool_count": pool_counts.get("qsgc"),
            "broken_limit_count": pool_counts.get("zbgc"),
            "pool_status": pool_status,
            "turnover_amount": current_turnover_amount,
            "stock_count": len(rows),
            "priced_stock_count": len(breadth_rows),
            "uncovered_stock_count": uncovered_count,
            "updated_at": datetime.now().isoformat(),
            "source_updated_at": current_reference_at.isoformat() if current_reference_at else None,
            "cache_hit": effective_cached,
            "cache_age_seconds": effective_age,
            "is_stale": status == "过期",
        }
        data.update(pass_line)
        data.update(
            self._market_breadth_previous_turnover(
                current_reference_at=current_reference_at,
                current_turnover_amount=current_turnover_amount,
            )
        )
        return DataResult(
            data_id="market_breadth",
            status=status,  # type: ignore[arg-type]
            source=f"{source} + 东方财富情绪池" if pool_counts else source,
            message="市场宽度使用独立全 A 口径；涨跌家数和成交额只统计当日实时覆盖样本，强弱池按东方财富返回日期校验。",
            data=data,
            evidence_summary=f"全 A 底座 {len(rows)} 只，实时覆盖 {len(breadth_rows)} 只。",
            metadata=DataSourceMetadata(cache_hit=effective_cached, cache_age_seconds=effective_age, endpoint_family="eastmoney/sina", is_fallback=status == "过期", confidence="低" if status == "过期" else "中" if uncovered_count or len(pool_counts) < 4 else "高", warnings=warnings),
        )

    def _capital_flow(self, params: dict[str, Any], policy: DataSourcePolicy) -> DataResult:
        try:
            rows, source, cached, age, _raw = self.eastmoney.capital_flow()
        except Exception as exc:
            return DataResult(
                data_id="capital_flow",
                status="不可用",
                source="东方财富资金流",
                message=f"资金流公开接口请求失败：{type(exc).__name__}。",
                metadata=DataSourceMetadata(confidence="低", warnings=[safe_error(exc)]),
                error=safe_error(exc),
            )
        if rows:
            status = self._cache_status("部分可用", cached, age, 60)
            return DataResult(
                data_id="capital_flow",
                status=status,  # type: ignore[arg-type]
                source=source,
                message="资金流已接入东方财富公开排行；字段口径后续继续校准。",
                data=rows,
                evidence_summary=f"样本 {len(rows)} 条。",
                metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, endpoint_family="eastmoney", is_fallback=status == "过期", confidence="低" if status == "过期" else "中"),
            )
        return DataResult(data_id="capital_flow", status="不可用", source="东方财富资金流", message="资金流公开接口未返回有效样本。", metadata=DataSourceMetadata(confidence="低"))

    def _sector_capital_flow(self, params: dict[str, Any], policy: DataSourcePolicy) -> DataResult:
        ttl_seconds = policy.ttl_seconds if policy.ttl_seconds is not None else get_settings().capital_flow.refresh_interval_seconds
        categories: dict[str, list[dict[str, Any]]] = {"industry": [], "concept": []}
        sources: list[str] = []
        warnings: list[str] = []
        cached_flags: list[bool] = []
        cache_ages: list[int] = []
        stale_flags: list[bool] = []
        for category, label in (("industry", "行业"), ("concept", "概念")):
            try:
                rows, source, cached, age, _payload = self.eastmoney.sector_capital_flow(category, ttl_seconds=ttl_seconds)
                if isinstance(_payload, dict) and _payload.get("refresh_error"):
                    warnings.append(f"{label}板块实时请求失败：{_payload['refresh_error']}")
            except Exception as exc:
                warnings.append(f"{label}板块资金流获取失败：{safe_error(exc)}")
                continue
            categories[category] = rows
            sources.append(source)
            cached_flags.append(cached)
            stale_flags.append(cached and age is not None and age > max(ttl_seconds * 3, 180))
            if age is not None:
                cache_ages.append(age)
            if not rows:
                warnings.append(f"{label}板块资金流返回为空")

        available_count = sum(bool(rows) for rows in categories.values())
        if available_count == 0:
            return DataResult(
                data_id="sector_capital_flow",
                status="不可用",
                source="东方财富板块资金流",
                message="行业和概念板块资金流均未返回有效数据。",
                data=categories,
                metadata=DataSourceMetadata(confidence="低", warnings=warnings),
            )
        max_age = max(cache_ages) if cache_ages else None
        is_stale = bool(stale_flags) and all(stale_flags)
        status = "过期" if is_stale else "部分可用" if available_count < 2 or warnings or any(stale_flags) else "可用"
        return DataResult(
            data_id="sector_capital_flow",
            status=status,
            source=" | ".join(sources),
            message=f"已获取 {len(categories['industry'])} 个行业板块和 {len(categories['concept'])} 个概念板块资金流。",
            data=categories,
            evidence_summary=f"行业 {len(categories['industry'])} 条，概念 {len(categories['concept'])} 条。",
            metadata=DataSourceMetadata(
                cache_hit=any(cached_flags),
                cache_age_seconds=max_age,
                endpoint_family="eastmoney",
                is_fallback=True,
                confidence="低" if is_stale else "中",
                warnings=warnings,
            ),
        )

    def _dragon_tiger(self, params: dict[str, Any], policy: DataSourcePolicy) -> DataResult:
        rows, source, cached, age, _raw = self.eastmoney.dragon_tiger()
        status = self._cache_status("部分可用", cached, age, 1800)
        message = "龙虎榜已接入东方财富公开数据；按最新披露日返回。" if rows else "龙虎榜接口可访问，但当前返回为空；可能为非披露时段。"
        return DataResult(
            data_id="dragon_tiger",
            status=status,  # type: ignore[arg-type]
            source=source,
            message=message,
            data=rows,
            evidence_summary=f"样本 {len(rows)} 条。" if rows else "接口已接入，需按交易日验证。",
            metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, endpoint_family="eastmoney", is_fallback=status == "过期", confidence="低" if status == "过期" else "中"),
        )

    def _announcements(self, params: dict[str, Any], policy: DataSourcePolicy) -> DataResult:
        rows, source, cached, age, _raw = self.eastmoney.announcements()
        if rows:
            status = self._cache_status("部分可用", cached, age, 1800)
            return DataResult(
                data_id="announcements",
                status=status,  # type: ignore[arg-type]
                source=source,
                message="公告已接入东方财富公开公告池。",
                data=rows,
                evidence_summary=f"样本 {len(rows)} 条。",
                metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, endpoint_family="eastmoney", is_fallback=status == "过期", confidence="低" if status == "过期" else "中"),
            )
        return DataResult(data_id="announcements", status="不可用", source=source, message="公告接口未返回有效样本。", metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, confidence="低"))

    def _news(self, params: dict[str, Any], policy: DataSourcePolicy) -> DataResult:
        ttl_seconds = policy.ttl_seconds if policy.ttl_seconds is not None else get_settings().news.sync_interval_seconds
        try:
            source_rows, source, cached, age, _raw = self.cailianshe.telegraph(ttl_seconds=ttl_seconds)
        except Exception as exc:
            return DataResult(
                data_id="news",
                status="不可用",
                source="财联社电报",
                message="财联社电报请求失败；其他新闻渠道已按当前策略暂停抓取。",
                metadata=DataSourceMetadata(confidence="低", warnings=[safe_error(exc)]),
                error=safe_error(exc),
            )
        rows = _merge_news_rows(source_rows)
        if rows:
            status = self._cache_status("部分可用", cached, age, ttl_seconds)
            return DataResult(
                data_id="news",
                status=status,  # type: ignore[arg-type]
                source=source,
                message="新闻源已收窄为财联社电报；其他新闻渠道暂不抓取。",
                data=rows,
                evidence_summary=f"样本 {len(rows)} 条。",
                metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, endpoint_family="cls", is_fallback=status == "过期", confidence="低" if status == "过期" else "中"),
            )
        return DataResult(
            data_id="news",
            status="不可用",
            source=source,
            message="财联社电报未返回有效样本；其他新闻渠道已按当前策略暂停抓取。",
            metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, confidence="低"),
        )

    def _event_news(self, params: dict[str, Any], policy: DataSourcePolicy) -> DataResult:
        """Dedicated source for long-horizon event discovery; it never changes news-radar policy."""
        ttl_seconds = policy.ttl_seconds if policy.ttl_seconds is not None else 300
        rows: list[dict[str, Any]] = []
        sources: list[str] = []
        warnings: list[str] = []
        cache_hit = True
        cache_age: int | None = None
        try:
            cls_rows, cls_source, cls_cached, cls_age, _raw = self.cailianshe.telegraph(ttl_seconds=ttl_seconds)
            rows.extend(cls_rows)
            sources.append(cls_source)
            cache_hit = cache_hit and cls_cached
            cache_age = cls_age if cache_age is None else max(cache_age, cls_age or 0)
        except Exception as exc:
            warnings.append(f"财联社：{safe_error(exc)}")
        try:
            em_rows, em_source, em_cached, em_age, _raw = self.eastmoney.news()
            rows.extend(em_rows)
            sources.append(em_source)
            cache_hit = cache_hit and em_cached
            cache_age = em_age if cache_age is None else max(cache_age, em_age or 0)
        except Exception as exc:
            warnings.append(f"东方财富快讯：{safe_error(exc)}")
        merged = _merge_news_rows(rows)
        if merged:
            status = self._cache_status("部分可用", cache_hit, cache_age, ttl_seconds)
            return DataResult(
                data_id="event_news",
                status=status,  # type: ignore[arg-type]
                source=" + ".join(dict.fromkeys(sources)) or "市场事件线索",
                message="用于长期市场事件候选归集；命中后仍须人工核验。",
                data=merged,
                evidence_summary=f"样本 {len(merged)} 条。",
                metadata=DataSourceMetadata(
                    cache_hit=cache_hit,
                    cache_age_seconds=cache_age,
                    endpoint_family="cls/eastmoney",
                    is_fallback=status == "过期",
                    confidence="低" if status == "过期" else "中",
                    warnings=warnings,
                ),
            )
        return DataResult(
            data_id="event_news",
            status="不可用",
            source=" + ".join(dict.fromkeys(sources)) or "市场事件线索",
            message="财联社与东方财富快讯均未返回有效事件线索。",
            metadata=DataSourceMetadata(cache_hit=cache_hit, cache_age_seconds=cache_age, confidence="低", warnings=warnings),
        )

    def _heatmap_quotes_with_realtime_fallback(self, page_limit: int = 80, ttl_seconds: int = 60) -> tuple[list[dict[str, Any]], str, bool, int | None]:
        rows, source, cached, age, _raw = self.eastmoney.all_a_quotes(page_limit=page_limit, ttl_seconds=ttl_seconds, data_id="heatmap")
        if rows and "缓存" not in source:
            return rows, source, cached, age
        if not rows:
            return rows, source, cached, age
        quote_map, sina_source, sina_cached, sina_age, _sina_raw = self.sina.realtime_quotes([str(row.get("f12") or "") for row in rows])
        if not quote_map:
            return rows, source, cached, age
        merged = []
        for row in rows:
            code = code_only(row.get("f12"))
            quote = quote_map.get(code)
            merged.append({**row, **quote} if quote else row)
        # The Eastmoney roster can be stale while Sina prices are current. Keep
        # the roster for names and classifications, but report freshness from
        # the price overlay so downstream breadth is not mislabeled as stale.
        effective_cached = sina_cached
        effective_age = sina_age if sina_cached else None
        return merged, f"{sina_source}（覆盖 {len(quote_map)} 只；底座 {source}）", effective_cached, effective_age

    def _heatmap_nodes(self, params: dict[str, Any], policy: DataSourcePolicy) -> DataResult:
        limit = int(params.get("limit") or 0)
        rows, source, cached, age = self._heatmap_quotes_with_realtime_fallback(page_limit=80, ttl_seconds=60)
        if not rows:
            return DataResult(data_id="heatmap", status="不可用", source=source, message="热力图未获取到全 A 行情样本。", metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, confidence="低"))
        ranked = sorted(rows, key=lambda row: abs(safe_float(row.get("f6"), 0) or 0), reverse=True)
        if limit > 0:
            ranked = ranked[:limit]
        market_cap_snapshot = load_market_cap_snapshot()
        missing_market_cap_count = 0
        nodes: list[dict[str, Any]] = []
        for row in ranked:
            code = str(row.get("f12") or "")
            if not code or not row.get("f14") or is_heatmap_excluded_stock(row):
                continue
            snapshot_item = market_cap_snapshot.get(code_only(code), {})
            market_cap_yi = snapshot_item.get("market_cap_yi")
            market_cap_source = snapshot_item.get("market_cap_source") or "zhitu"
            if market_cap_yi in (None, "", 0):
                market_cap_yi = market_cap_yi_from_raw(row.get("f20")) or 0
                market_cap_source = "eastmoney" if market_cap_yi else "fallback"
            if not market_cap_yi:
                missing_market_cap_count += 1
            turnover_amount = round((safe_float(row.get("f6"), 0) or 0) / 100000000, 2)
            nodes.append(
                {
                    "code": code,
                    "name": str(row.get("f14") or ""),
                    "industry": str(row.get("f100") or "未分类"),
                    "sub_industry": str(row.get("f100") or "未分类"),
                    "price": safe_float(row.get("f2")),
                    "change_pct": safe_float(row.get("f3"), 0) or 0,
                    "turnover_amount": turnover_amount,
                    "weight": max(turnover_amount, 0.1),
                    "market_cap_yi": round(float(market_cap_yi or 0), 2),
                    "market_cap_source": market_cap_source if market_cap_source in {"zhitu", "eastmoney"} else "fallback",
                    "board": board_from_code(code),
                    "source": source,
                }
            )
        evidence = f"全市场样本 {len(nodes)} 只。"
        warnings: list[str] = []
        if missing_market_cap_count:
            warnings.append(f"有 {missing_market_cap_count} 只缺少市值，已归入 0~100 亿区间。")
        status = self._cache_status("可用", cached, age, 60)
        return DataResult(
            data_id="heatmap",
            status=status,  # type: ignore[arg-type]
            source=source,
            message="热力图已接入统一数据源适配层；市值优先读取本地知兔快照，缺失时使用东方财富总市值兜底。",
            data=nodes,
            evidence_summary=evidence,
            metadata=DataSourceMetadata(cache_hit=cached, cache_age_seconds=age, endpoint_family="eastmoney/sina", is_fallback=status == "过期", confidence="低" if status == "过期" else "高" if nodes else "低", warnings=warnings),
        )

    def _stock_pool(self, params: dict[str, Any], policy: DataSourcePolicy) -> DataResult:
        try:
            data, source, message = self.local.stock_pool()
        except Exception as exc:
            return DataResult(data_id="stock_pool", status="不可用", source="review_stock_pool.xlsx", message=f"股票池读取失败：{type(exc).__name__}", metadata=DataSourceMetadata(confidence="低"), error=safe_error(exc))
        if data and isinstance(data[0], dict):
            status = "可用"
        elif data:
            status = "部分可用"
        else:
            status = "不可用"
        return DataResult(data_id="stock_pool", status=status, source=source, message="3.0 股票池文件已接入。" if data else message, data=data, evidence_summary=message, metadata=DataSourceMetadata(endpoint_family="local", confidence="高" if data else "低"))

    def _trade_actions(self, params: dict[str, Any], policy: DataSourcePolicy) -> DataResult:
        data, source, message = self.local.trade_actions()
        return DataResult(data_id="trade_actions", status="部分可用", source=source, message=message, data=data, evidence_summary="本地链路无需外部 token。", metadata=DataSourceMetadata(endpoint_family="local", confidence="中"))

    def historical_market_pool(self, pool_type: str, trade_date: str) -> dict[str, Any]:
        """Get one dated market pool and preserve every fallback decision."""
        pool_type = str(pool_type or "").strip()
        trade_date = str(trade_date or "")[:10]
        tushare_limit = {"ztgc": "U", "dtgc": "D", "zbgc": "Z"}.get(pool_type)
        warnings: list[str] = []
        if tushare_limit:
            try:
                rows, source, endpoint, _payload = self.tushare.limit_list(trade_date, tushare_limit)
                return {"rows": rows, "source": source, "api": endpoint, "coverage": 1.0, "fallback_reason": "", "warnings": warnings}
            except Exception as exc:
                warnings.append(f"Tushare {pool_type} 不可用：{safe_error(exc)}")
        else:
            warnings.append(f"Tushare 不提供与 {pool_type} 同口径的历史池")
        requested_date = trade_date.replace("-", "")
        if requested_date != datetime.now().strftime("%Y%m%d"):
            warnings.append("东方财富公开情绪池仅用于请求当日兜底，不用于历史回放")
        else:
            try:
                rows, source, _cached, _age, payload = self.eastmoney.market_pool(pool_type, trade_date)
                data = (payload or {}).get("data") if isinstance(payload, dict) else {}
                returned_date = str((data or {}).get("qdate") or "")
                if returned_date == requested_date:
                    normalized = []
                    for row in rows:
                        code = code_only(row.get("code") or row.get("c"))
                        if code:
                            normalized.append({"code": code, "trade_date": trade_date, "name": str(row.get("name") or row.get("n") or "")})
                    return {
                        "rows": normalized,
                        "source": source,
                        "api": "push2ex.eastmoney.com/ztb",
                        "coverage": 1.0,
                        "fallback_reason": "；".join(warnings),
                        "warnings": warnings,
                    }
                warnings.append(f"东方财富 {pool_type} 返回日期 {returned_date or '空'} 与请求日期 {requested_date} 不一致")
            except Exception as exc:
                warnings.append(f"东方财富 {pool_type} 不可用：{safe_error(exc)}")
        return {
            "rows": [],
            "source": "历史情绪池不可用",
            "api": "tushare/eastmoney",
            "coverage": 0.0,
            "fallback_reason": "；".join(warnings),
            "warnings": warnings,
        }

    # Compatibility helpers used by legacy scripts and adapters.
    def zhitu_json(self, path: str, timeout: int = 8) -> tuple[Any, str]:
        payload, source, _endpoint = self.zhitu.json(path, timeout=timeout)
        return payload, source

    def eastmoney_ulist(self, secids: list[str], fields: list[str], cache_name: str, ttl_seconds: int = 15) -> tuple[list[dict[str, Any]], str]:
        rows, source, _cached, _age, _raw = self.eastmoney.ulist(secids, fields, cache_name, ttl_seconds=ttl_seconds)
        return rows, source

    def eastmoney_all_a_quotes(self, page_size: int = 100, page_limit: int = 80, ttl_seconds: int = 900) -> tuple[list[dict[str, Any]], str]:
        rows, source, _cached, _age, _raw = self.eastmoney.all_a_quotes(page_size=page_size, page_limit=page_limit, ttl_seconds=ttl_seconds)
        return rows, source

    def eastmoney_board_daily_history(self, code: str, start_date: str, end_date: str, ttl_seconds: int = 86_400) -> tuple[list[dict[str, Any]], str]:
        rows, source, _cached, _age, _raw = self.eastmoney.board_daily_history(code, start_date, end_date, ttl_seconds=ttl_seconds)
        return rows, source

    def sina_realtime_quotes(self, codes: list[str], ttl_seconds: int = 30) -> tuple[dict[str, dict[str, Any]], str]:
        rows, source, _cached, _age, _raw = self.sina.realtime_quotes(codes, ttl_seconds=ttl_seconds)
        return rows, source

    def heatmap_quotes_with_realtime_fallback(self, page_limit: int = 80, ttl_seconds: int = 60) -> tuple[list[dict[str, Any]], str]:
        rows, source, _cached, _age = self._heatmap_quotes_with_realtime_fallback(page_limit=page_limit, ttl_seconds=ttl_seconds)
        return rows, source

    def realtime_quote(self, code: str = "000001") -> DataSourceResult:
        return DataSourceResult.from_data_result(self.get("realtime_quotes", {"code": code}))

    def index_quote(self, code: str = "000001.SH") -> DataSourceResult:
        return DataSourceResult.from_data_result(self.get("index_quotes", {"code": code}))

    def minute_5m(self, code: str = "000001") -> DataSourceResult:
        return DataSourceResult.from_data_result(self.get("minute_5m", {"code": code}))

    def market_breadth(self) -> DataSourceResult:
        return DataSourceResult.from_data_result(self.get("market_breadth"))

    def capital_flow(self) -> DataSourceResult:
        return DataSourceResult.from_data_result(self.get("capital_flow"))

    def sector_capital_flow(self) -> DataSourceResult:
        return DataSourceResult.from_data_result(self.get("sector_capital_flow"))

    def dragon_tiger(self) -> DataSourceResult:
        return DataSourceResult.from_data_result(self.get("dragon_tiger"))

    def announcements(self) -> DataSourceResult:
        return DataSourceResult.from_data_result(self.get("announcements"))

    def news(self) -> DataSourceResult:
        return DataSourceResult.from_data_result(self.get("news"))

    def heatmap_nodes(self, limit: int = 0) -> DataSourceResult:
        return DataSourceResult.from_data_result(self.get("heatmap", {"limit": limit}))

    def stock_pool(self) -> DataSourceResult:
        return DataSourceResult.from_data_result(self.get("stock_pool"))

    def trade_actions(self) -> DataSourceResult:
        return DataSourceResult.from_data_result(self.get("trade_actions"))


@lru_cache(maxsize=1)
def get_data_source_router() -> DataSourceRouter:
    return DataSourceRouter()
