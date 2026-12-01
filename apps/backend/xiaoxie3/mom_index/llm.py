from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from ..config import get_settings


@dataclass(slots=True)
class LlmBatchResult:
    items: dict[str, dict[str, Any]]
    model: str
    metadata: dict[str, Any]


class MomIndexLlmClient:
    def configured(self) -> bool:
        settings = get_settings().llm
        return bool(_secret(settings.api_key) and settings.model.strip())

    @property
    def model(self) -> str:
        return get_settings().llm.model.strip()

    def analyze(self, items: list[dict[str, Any]]) -> LlmBatchResult:
        if not items:
            return LlmBatchResult({}, self.model, {"count": 0})
        if len(items) > 50:
            raise ValueError("单批LLM分析不得超过50条")
        llm = get_settings().llm
        api_key = _secret(llm.api_key)
        model = llm.model.strip()
        if not api_key or not model:
            raise RuntimeError("LLM未配置")
        mode = llm.api_mode.strip().lower().replace("-", "_")
        is_responses = mode in {"responses", "response"}
        endpoint = f"{llm.base_url.rstrip('/')}/{'responses' if is_responses else 'chat/completions'}"
        compact_items = [
            {
                "id": str(item["entity_id"]),
                "type": item.get("entity_type"),
                "text": str(item.get("text") or "")[:4000],
                "rule": {
                    "newbie_score": item.get("newbie_score"),
                    "greed_score": item.get("greed_score"),
                    "fear_score": item.get("fear_score"),
                    "buy_intent": item.get("buy_intent"),
                    "sell_intent": item.get("sell_intent"),
                },
            }
            for item in items
        ]
        system_prompt = (
            "你是A股公开论坛散户行为分析器。只分析文本表达，不给投资建议，只输出JSON。"
            "逐条返回小白程度、贪婪、恐慌、买入意图、卖出意图，分数均为0到100；confidence为0到1。"
            "不要因为观点正确与否加分，专业论证应降低小白分；短问句、追涨、求助、跟风和恐慌可提高小白分。"
            "输出格式必须是{\"items\":[{\"id\":\"...\",\"newbie_score\":0,\"greed_score\":0,"
            "\"fear_score\":0,\"buy_intent\":0,\"sell_intent\":0,\"labels\":[],\"confidence\":0.0,\"reason\":\"\"}]}。"
        )
        user_payload = json.dumps({"items": compact_items}, ensure_ascii=False)
        if is_responses:
            payload = {
                "model": model,
                "input": [
                    {"role": "system", "content": [{"type": "input_text", "text": system_prompt}]},
                    {"role": "user", "content": [{"type": "input_text", "text": user_payload}]},
                ],
                "text": {"format": {"type": "json_object"}},
                "max_output_tokens": 6000,
            }
        else:
            payload = {
                "model": model,
                "temperature": 0.1,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_payload}],
            }
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "xiaoxie3-mom-index/1.0",
            },
            method="POST",
        )
        try:
            raw = urllib.request.urlopen(request, timeout=llm.timeout_seconds).read().decode("utf-8", errors="ignore")
        except (TimeoutError, urllib.error.URLError, urllib.error.HTTPError, OSError) as exc:
            raise RuntimeError(f"LLM请求失败：{type(exc).__name__}") from exc
        response = json.loads(raw)
        content = _response_text(response, is_responses)
        parsed = _extract_json(content)
        result: dict[str, dict[str, Any]] = {}
        requested = {str(item["entity_id"]) for item in items}
        for row in parsed.get("items") or []:
            if not isinstance(row, dict):
                continue
            entity_id = str(row.get("id") or "")
            if entity_id not in requested:
                continue
            result[entity_id] = {
                "newbie_score": _score(row.get("newbie_score")),
                "greed_score": _score(row.get("greed_score")),
                "fear_score": _score(row.get("fear_score")),
                "buy_intent": _score(row.get("buy_intent")),
                "sell_intent": _score(row.get("sell_intent")),
                "labels": [str(value)[:40] for value in (row.get("labels") or []) if str(value).strip()][:8],
                "confidence": _confidence(row.get("confidence")),
                "reason": str(row.get("reason") or "")[:500],
            }
        if not result:
            raise RuntimeError("LLM结构化结果为空")
        return LlmBatchResult(result, model, {"usage": response.get("usage") or {}, "mode": "responses" if is_responses else "chat_completions"})


def _response_text(response: dict[str, Any], responses_mode: bool) -> str:
    if not responses_mode:
        return str(response["choices"][0]["message"]["content"])
    if isinstance(response.get("output_text"), str):
        return response["output_text"]
    for output in response.get("output") or []:
        for content in output.get("content") or []:
            text = content.get("text") or content.get("content")
            if isinstance(text, str) and text.strip():
                return text
    raise RuntimeError("LLM响应缺少文本")


def _extract_json(value: str) -> dict[str, Any]:
    text = str(value or "").strip()
    text = re.sub(r"^```(?:json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    match = re.search(r"\{.*\}", text, flags=re.S)
    if match:
        text = match.group(0)
    result = json.loads(text)
    if not isinstance(result, dict):
        raise RuntimeError("LLM结果不是对象")
    return result


def _score(value: Any) -> float:
    try:
        return round(max(0.0, min(100.0, float(value))), 2)
    except (TypeError, ValueError):
        raise RuntimeError("LLM分数字段非法")


def _confidence(value: Any) -> float:
    try:
        return round(max(0.0, min(1.0, float(value))), 3)
    except (TypeError, ValueError):
        raise RuntimeError("LLM置信度非法")


def _secret(value: str) -> str:
    text = str(value or "").strip()
    if not text or text in {"YOUR_API_KEY", "your-api-key", "sk-你的新Key"} or "请填" in text:
        return ""
    return text
