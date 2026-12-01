from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from .config import VoceChatConfig


logger = logging.getLogger(__name__)


class VoceChatConfigError(RuntimeError):
    pass


class VoceChatSendError(RuntimeError):
    pass


@dataclass(frozen=True)
class VoceChatResponse:
    ok: bool
    status_code: int
    body: str


class VoceChatClient:
    def __init__(self, config: VoceChatConfig):
        self.config = config

    def check_config(self) -> None:
        if not self.config.base_url.strip():
            raise VoceChatConfigError("VoceChat base_url 未配置")
        if not self.config.api_key.strip():
            raise VoceChatConfigError("VoceChat api_key 未配置")
        if not self.config.group_id.strip():
            raise VoceChatConfigError("VoceChat group_id 未配置")

    def send_text(self, text: str) -> VoceChatResponse:
        return self._send_to_group(text, "text/plain")

    def send_markdown(self, markdown: str) -> VoceChatResponse:
        return self._send_to_group(markdown, "text/markdown")

    def send_report_link(self, title: str, url: str, note: str = "") -> VoceChatResponse:
        message = f"### {title}\n\n{note}\n\n[打开日报]({url})".strip()
        return self.send_markdown(message)

    def send_file(self, *_args: Any, **_kwargs: Any) -> VoceChatResponse:
        raise NotImplementedError("VoceChat 文件发送接口尚未接入")

    def _send_to_group(self, content: str, content_type: str) -> VoceChatResponse:
        self.check_config()
        if not content.strip():
            raise VoceChatSendError("VoceChat 消息内容为空")

        request = urllib.request.Request(
            self._group_url(),
            data=content.encode("utf-8"),
            headers={
                "Content-Type": content_type,
                "x-api-key": self.config.api_key,
                "User-Agent": "xiaoxie3-vocechat-bot/1.0",
            },
            method="POST",
        )
        attempts = self.config.retry_count + 1
        last_error: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.config.timeout_seconds) as response:
                    status = int(response.status)
                    body = response.read().decode("utf-8", errors="replace")
                if 200 <= status < 300:
                    return VoceChatResponse(ok=True, status_code=status, body=body)
                raise VoceChatSendError(f"VoceChat 返回 HTTP {status}: {_compact_body(body)}")
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, VoceChatSendError) as exc:
                last_error = exc
                status = getattr(exc, "code", None)
                body = ""
                if isinstance(exc, urllib.error.HTTPError):
                    body = exc.read().decode("utf-8", errors="replace")
                logger.warning(
                    "VoceChat send attempt %s/%s failed: status=%s error=%s body=%s",
                    attempt,
                    attempts,
                    status,
                    type(exc).__name__,
                    _compact_body(body),
                )
                if attempt < attempts:
                    time.sleep(self.config.retry_delay_seconds)
        raise VoceChatSendError(f"VoceChat 发送失败，已重试 {self.config.retry_count} 次：{last_error}")

    def _group_url(self) -> str:
        base_url = self.config.base_url.rstrip("/")
        api_prefix = "/" + self.config.api_prefix.strip("/")
        group_id = urllib.parse.quote(str(self.config.group_id).strip(), safe="")
        return f"{base_url}{api_prefix}/send_to_group/{group_id}"


def _compact_body(body: str, limit: int = 500) -> str:
    text = body.strip()
    if not text:
        return ""
    try:
        parsed = json.loads(text)
        text = json.dumps(parsed, ensure_ascii=False, separators=(",", ":"))
    except json.JSONDecodeError:
        pass
    return text[:limit]
