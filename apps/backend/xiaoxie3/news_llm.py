from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from .config import get_settings
from .contracts import NewsEvent, NewsInsight


@dataclass
class LlmInsightResult:
    insight: NewsInsight | None
    status: str
    raw_payload: dict[str, Any]


def llm_configured() -> bool:
    llm = get_settings().llm
    return bool(_secret_value(llm.api_key) and llm.model.strip())


def llm_model_name() -> str:
    return get_settings().llm.model.strip()


def llm_api_mode() -> str:
    mode = get_settings().llm.api_mode.strip().lower().replace("-", "_")
    if mode in {"responses", "response"}:
        return "responses"
    return "chat_completions"


def generate_llm_insight(event: NewsEvent, fallback: NewsInsight, timeout: int | None = None) -> LlmInsightResult:
    llm = get_settings().llm
    api_key = _secret_value(llm.api_key)
    model = llm.model.strip()
    if not api_key or not model:
        return LlmInsightResult(None, "缺配置", {"reason": "missing_llm_config"})

    mode = llm_api_mode()
    base_url = llm.base_url.rstrip("/")
    endpoint = _endpoint_for_mode(base_url, mode)
    payload = _responses_payload(model, event, fallback) if mode == "responses" else _chat_completions_payload(model, event, fallback)
    request_timeout = timeout or llm.timeout_seconds
    raw = ""
    last_error: dict[str, Any] = {}
    retry_statuses = {400, 408, 409, 429, 500, 502, 503, 504}
    for attempt in range(1, 3):
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "xiaoxie3-news-radar/1.0",
            },
            method="POST",
        )
        try:
            raw = urllib.request.urlopen(request, timeout=request_timeout).read().decode("utf-8", errors="ignore")
            last_error = {}
            break
        except TimeoutError:
            last_error = {"reason": "timeout", "mode": mode, "attempt": attempt}
            if attempt < 2:
                time.sleep(1.5)
                continue
            return LlmInsightResult(None, "超时", last_error)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="ignore")
            last_error = {
                "reason": _safe_error(exc),
                "status_code": exc.code,
                "body": _safe_text(body),
                "mode": mode,
                "attempt": attempt,
            }
            if exc.code in retry_statuses and attempt < 2:
                time.sleep(1.5)
                continue
            return LlmInsightResult(None, "失败", last_error)
        except urllib.error.URLError as exc:
            last_error = {"reason": _safe_error(exc), "mode": mode, "attempt": attempt}
            if attempt < 2:
                time.sleep(1.5)
                continue
            return LlmInsightResult(None, "失败", last_error)
        except Exception as exc:
            return LlmInsightResult(None, "失败", {"reason": _safe_error(exc), "mode": mode, "attempt": attempt})

    if last_error:
        return LlmInsightResult(None, "失败", last_error)

    try:
        response = json.loads(raw)
        content = _extract_response_text(response, mode)
        data = _extract_json(content)
        insight = NewsInsight(
            event_id=event.id,
            generated_by="llm",
            llm_status="可用",
            llm_model=model,
            impact_path=str(data.get("impact_path") or fallback.impact_path),
            affected_targets=_string_list(data.get("affected_targets")) or fallback.affected_targets,
            evidence=_string_list(data.get("evidence")) or fallback.evidence,
            watch_conditions=_string_list(data.get("watch_conditions")) or fallback.watch_conditions,
            invalid_conditions=_string_list(data.get("invalid_conditions")) or fallback.invalid_conditions,
            actionability=fallback.actionability,
            investor_note=str(data.get("investor_note") or fallback.investor_note),
            risk_score=fallback.risk_score,
            catalyst_score=fallback.catalyst_score,
            priority_score=fallback.priority_score,
        )
        return LlmInsightResult(insight, "可用", {"model": model, "mode": mode, "usage": response.get("usage") or {}})
    except Exception as exc:
        return LlmInsightResult(None, "失败", {"reason": _safe_error(exc), "mode": mode})


def _endpoint_for_mode(base_url: str, mode: str) -> str:
    if mode == "responses":
        return f"{base_url}/responses"
    return f"{base_url}/chat/completions"


def _system_prompt() -> str:
    return (
        "你是A股新闻情报分析器。只输出JSON，不输出买卖命令。"
        "必须包含 impact_path, affected_targets, evidence, watch_conditions, "
        "invalid_conditions, investor_note。"
        "优先级、风险分、催化分和可操作性由规则引擎确定，不要输出或改写这些字段。"
        "明确不要生成无条件买卖建议。"
    )


def _chat_completions_payload(model: str, event: NewsEvent, fallback: NewsInsight) -> dict[str, Any]:
    return {
        "model": model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": _system_prompt()},
            {"role": "user", "content": json.dumps(_event_payload(event, fallback), ensure_ascii=False)},
        ],
    }


def _responses_payload(model: str, event: NewsEvent, fallback: NewsInsight) -> dict[str, Any]:
    return {
        "model": model,
        "input": [
            {
                "role": "system",
                "content": [{"type": "input_text", "text": _system_prompt()}],
            },
            {
                "role": "user",
                "content": [{"type": "input_text", "text": json.dumps(_event_payload(event, fallback), ensure_ascii=False)}],
            },
        ],
        "text": {"format": {"type": "json_object"}},
        "max_output_tokens": 1200,
    }


def _event_payload(event: NewsEvent, fallback: NewsInsight) -> dict[str, Any]:
    return {
        "event": {
            "id": event.id,
            "source": event.source,
            "source_tier": event.source_tier,
            "publish_time": event.publish_time,
            "title": event.title,
            "summary": event.summary[:800],
            "type": event.type,
            "scope": event.scope,
            "sentiment": event.sentiment,
            "confidence": event.confidence,
            "market_state": event.market_state,
            "related_codes": event.related_codes,
            "related_sectors": event.related_sectors,
            "tags": event.tags,
        },
        "rule_baseline": fallback.model_dump(mode="json"),
        "guardrails": [
            "不输出无条件买卖建议",
            "说明影响路径、观察条件和失效条件",
            "未验证消息降级为观察线索",
        ],
    }


def _extract_response_text(response: dict[str, Any], mode: str) -> str:
    if mode == "chat_completions":
        return str(response["choices"][0]["message"]["content"])
    if isinstance(response.get("output_text"), str) and response["output_text"].strip():
        return response["output_text"]
    for output_item in response.get("output", []) or []:
        if not isinstance(output_item, dict):
            continue
        for content_item in output_item.get("content", []) or []:
            if not isinstance(content_item, dict):
                continue
            text = content_item.get("text") or content_item.get("content")
            if isinstance(text, str) and text.strip():
                return text
    raise ValueError("llm_response_text_missing")


def _extract_json(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    match = re.search(r"\{.*\}", text, flags=re.S)
    if match:
        text = match.group(0)
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("llm_result_not_object")
    return data


def _string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [item.strip() for item in re.split(r"[,，、\n]", value) if item.strip()]
    return []


def _safe_error(exc: Exception) -> str:
    message = repr(exc)
    message = re.sub(r"Bearer\s+[^'\"\s]+", "Bearer ***", message)
    message = re.sub(r"api[_-]?key[=:][^&'\"\s]+", "api_key=***", message, flags=re.I)
    return message[:300]


def _safe_text(value: str) -> str:
    text = re.sub(r"Bearer\s+[^'\"\s]+", "Bearer ***", value or "")
    text = re.sub(r"sk-[A-Za-z0-9_\-]+", "sk-***", text)
    text = re.sub(r"api[_-]?key[=:][^&'\"\s]+", "api_key=***", text, flags=re.I)
    return text[:800]


def _secret_value(value: str) -> str:
    text = str(value or "").strip()
    placeholders = {"sk-你的新Key", "sk-your-new-key", "YOUR_API_KEY", "your-api-key", "填入新生成的key"}
    if not text or text in placeholders or "请填" in text:
        return ""
    return text
