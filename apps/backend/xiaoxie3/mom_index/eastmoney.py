from __future__ import annotations

import json
import logging
import random
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from typing import Any

from ..config import get_settings
from ..data_sources import get_data_source_router
from .constants import MAX_COMMENTS_PER_POST, SOURCE_NAME
from .rules import strip_html

logger = logging.getLogger(__name__)

LIST_URL = "https://gbapi.eastmoney.com/webarticlelist/api/Article/Articlelist"
DETAIL_URL = "https://mguba.eastmoney.com/api/getArticle"
COMMENT_URL = "https://gbapi.eastmoney.com/reply/api/Reply/ArticleNewReplyList"
COMMON_FORM = {
    "deviceid": "ugc",
    "version": "200",
    "plat": "wap",
    "product": "guba",
    "ctoken": "",
    "utoken": "",
}


class GubaError(RuntimeError):
    pass


class VerificationRequired(GubaError):
    pass


class EastmoneyGubaAdapter:
    name = SOURCE_NAME
    _global_rate_lock = threading.Lock()
    _global_last_request_at = 0.0
    _scope_cooldowns: dict[str, float] = {}
    _scope_cooldown_seconds = 300.0

    def __init__(
        self,
        min_interval_seconds: float | None = None,
        timeout_seconds: int | None = None,
        source_cooldown_seconds: float | None = None,
    ) -> None:
        config = get_settings().mom_index
        self.min_interval_seconds = max(0.0, config.eastmoney_min_interval_seconds if min_interval_seconds is None else min_interval_seconds)
        self.timeout_seconds = int(config.eastmoney_timeout_seconds if timeout_seconds is None else timeout_seconds)
        self.source_cooldown_seconds = max(0.0, config.eastmoney_source_cooldown_seconds if source_cooldown_seconds is None else source_cooldown_seconds)
        self.request_jitter_min_seconds = config.request_jitter_min_seconds
        self.request_jitter_max_seconds = config.request_jitter_max_seconds
        self.burst_pause_every_requests = config.burst_pause_every_requests
        self.burst_pause_min_seconds = config.burst_pause_min_seconds
        self.burst_pause_max_seconds = config.burst_pause_max_seconds
        self.major_pause_every_requests = config.major_pause_every_requests
        self.major_pause_min_seconds = config.major_pause_min_seconds
        self.major_pause_max_seconds = config.major_pause_max_seconds
        self._last_request_at = 0.0
        self._rate_lock = threading.Lock()
        self._request_count = 0

    def _wait(self, scope: str = "default") -> None:
        if self.min_interval_seconds <= 0:
            return
        key = str(scope or "default").strip().lower()
        with self._rate_lock, self._global_rate_lock:
            now = time.monotonic()
            cooldown_until = self._scope_cooldowns.get(key, 0.0)
            if cooldown_until and now >= cooldown_until:
                self._scope_cooldowns.pop(key, None)
                cooldown_until = 0.0
            if now < cooldown_until:
                raise VerificationRequired("东方财富来源处于验证页冷却期，已停止请求")
            self._request_count += 1
            elapsed = now - max(self._last_request_at, self._global_last_request_at)
            delay = self.min_interval_seconds + _random_between(self.request_jitter_min_seconds, self.request_jitter_max_seconds)
            if self.burst_pause_every_requests and self._request_count % self.burst_pause_every_requests == 0:
                delay += _random_between(self.burst_pause_min_seconds, self.burst_pause_max_seconds)
            if self.major_pause_every_requests and self._request_count % self.major_pause_every_requests == 0:
                delay += _random_between(self.major_pause_min_seconds, self.major_pause_max_seconds)
            if elapsed < delay:
                time.sleep(delay - elapsed)
            current = time.monotonic()
            self._last_request_at = current
            EastmoneyGubaAdapter._global_last_request_at = current

    @classmethod
    def _mark_verification_cooldown(cls, scope: str, cooldown_seconds: float | None = None) -> None:
        key = str(scope or "default").strip().lower()
        seconds = cls._scope_cooldown_seconds if cooldown_seconds is None else max(0.0, cooldown_seconds)
        with cls._global_rate_lock:
            cls._scope_cooldowns[key] = max(cls._scope_cooldowns.get(key, 0.0), time.monotonic() + seconds)

    @classmethod
    def clear_cooldown(cls, scope: str | None = None) -> None:
        with cls._global_rate_lock:
            if scope is None:
                cls._scope_cooldowns.clear()
            else:
                cls._scope_cooldowns.pop(str(scope).strip().lower(), None)

    def _post_json(self, url: str, data: dict[str, Any], referer: str, *, scope: str = "default") -> dict[str, Any]:
        body = urllib.parse.urlencode({**COMMON_FORM, **data}, doseq=True).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=body,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
                "Referer": referer,
                "Accept": "application/json, text/plain, */*",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        last_error: Exception | None = None
        for attempt in range(3):
            self._wait(scope)
            try:
                raw = urllib.request.urlopen(request, timeout=self.timeout_seconds).read().decode("utf-8", errors="ignore")
                if "身份核实" in raw or "fd_guba_validate" in raw:
                    raise VerificationRequired("东方财富要求身份核实，已停止该来源采集")
                payload = json.loads(raw)
                if not isinstance(payload, dict):
                    raise GubaError("东方财富返回结构不是对象")
                message = str(payload.get("me") or "")
                if "验证" in message or "频繁" in message:
                    self._mark_verification_cooldown(scope, self.source_cooldown_seconds)
                    raise VerificationRequired(message)
                return payload
            except VerificationRequired:
                self._mark_verification_cooldown(scope, self.source_cooldown_seconds)
                raise
            except (TimeoutError, urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError, OSError) as exc:
                last_error = exc
                if attempt < 2:
                    time.sleep((0.9 * (2**attempt)) + random.uniform(0.2, 0.8))
        raise GubaError(f"东方财富请求失败：{type(last_error).__name__ if last_error else 'unknown'}")

    @staticmethod
    def _assert_success(payload: dict[str, Any], required_key: str) -> None:
        if int(payload.get("rc") or 0) != 1:
            message = str(payload.get("me") or "返回状态异常")
            if "验证" in message or "频繁" in message:
                raise VerificationRequired(message)
            raise GubaError(message)
        if required_key not in payload:
            raise GubaError(f"页面结构变化：缺少 {required_key}")

    def search_boards(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        keyword = str(query or "").strip().lower()
        if not keyword:
            return []
        provider = get_data_source_router().eastmoney
        candidates: list[dict[str, Any]] = []
        for category in ("concept", "industry"):
            rows, source, cached, age, _raw = provider.board_list(category, ttl_seconds=900)
            for row in rows:
                code = str(row.get("f12") or "").upper()
                name = str(row.get("f14") or "").strip()
                if keyword not in code.lower() and keyword not in name.lower():
                    continue
                candidates.append(
                    {
                        "board_code": code,
                        "board_name": name,
                        "category": category,
                        "change_pct": _number(row.get("f3")),
                        "amount": _number(row.get("f6")),
                        "source": source,
                        "cached": cached,
                        "cache_age_seconds": age,
                    }
                )
        candidates.sort(key=lambda row: (0 if row["board_name"].lower() == keyword else 1, -float(row.get("amount") or 0)))
        output: list[dict[str, Any]] = []
        for candidate in candidates[: max(1, min(limit, 10))]:
            members, source, cached, age, _raw = provider.board_constituents(candidate["board_code"], ttl_seconds=900)
            preview = [
                {
                    "code": str(item.get("f12") or ""),
                    "name": str(item.get("f14") or ""),
                    "change_pct": _number(item.get("f3")),
                    "amount": _number(item.get("f6")),
                }
                for item in sorted(members, key=lambda item: _number(item.get("f6")), reverse=True)[:5]
            ]
            output.append({**candidate, "constituent_count": len(members), "constituent_preview": preview, "membership_source": source, "membership_cached": cached, "membership_cache_age_seconds": age})
        return output

    def board_constituents(self, board_code: str, force: bool = False) -> list[dict[str, Any]]:
        provider = get_data_source_router().eastmoney
        rows, _source, _cached, _age, _raw = provider.board_constituents(board_code, ttl_seconds=0 if force else 900)
        if not rows:
            raise GubaError(f"板块 {board_code} 无成分数据")
        return rows

    def fetch_posts(self, source_code: str, pages: int = 1, page_size: int = 20) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        seen: set[str] = set()
        requested_source = str(source_code or "").strip().upper()
        for page in range(1, max(1, min(pages, 5)) + 1):
            payload = self._post_json(
                LIST_URL,
                {"code": source_code, "sorttype": 1, "ps": max(1, min(page_size, 100)), "p": page},
                "https://mguba.eastmoney.com/",
                scope=requested_source,
            )
            self._assert_success(payload, "re")
            page_rows = payload.get("re") or []
            if not isinstance(page_rows, list):
                raise GubaError("页面结构变化：帖子列表不是数组")
            for item in page_rows:
                if not isinstance(item, dict):
                    continue
                row_source = str(item.get("stockbar_code") or "").strip().upper()
                if row_source and row_source != requested_source:
                    continue
                post_id = str(item.get("post_id") or "").strip()
                if not post_id or post_id in seen:
                    continue
                seen.add(post_id)
                rows.append(item)
            if len(page_rows) < page_size:
                break
        return rows

    def fetch_post_detail(self, post_id: str, post_type: int = 0, source_code: str = "") -> dict[str, Any]:
        referer = f"https://mguba.eastmoney.com/mguba/article/0/{post_id}"
        try:
            payload = self._post_json(
                f"{DETAIL_URL}?postid={urllib.parse.quote(str(post_id))}",
                {
                    "postid": post_id,
                    "type": post_type,
                    "cutword": "true",
                    "paytext": "true",
                    "location": "WAP|Article|wap|TRUE",
                    "env": "prod",
                    "bizfrom": "ugc",
                },
                referer,
                scope=str(source_code or post_id),
            )
        except VerificationRequired:
            raise
        except GubaError:
            return self._fetch_post_page(post_id, post_type, source_code)
        post = payload.get("post")
        if not isinstance(post, dict) or not post.get("post_id"):
            message = str(payload.get("me") or "正文结构缺失")
            if "验证" in message:
                raise VerificationRequired(message)
            raise GubaError(f"正文不可用：{message}")
        post["content_text"] = strip_html(str(post.get("post_content") or post.get("post_abstract") or ""))
        return post

    def _fetch_post_page(self, post_id: str, post_type: int, source_code: str) -> dict[str, Any]:
        page_url = canonical_post_url(source_code or "0", post_id)
        request = urllib.request.Request(
            page_url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
                "Referer": "https://guba.eastmoney.com/",
                "Accept": "text/html,application/xhtml+xml",
            },
            method="GET",
        )
        try:
            self._wait(str(source_code or post_id))
            raw = urllib.request.urlopen(request, timeout=self.timeout_seconds).read().decode("utf-8", errors="ignore")
        except VerificationRequired:
            raise
        except (TimeoutError, urllib.error.URLError, urllib.error.HTTPError, OSError) as exc:
            raise GubaError(f"东方财富原帖页面请求失败：{type(exc).__name__}") from exc
        if "身份核实" in raw or "fd_guba_validate" in raw:
            self._mark_verification_cooldown(str(source_code or post_id), self.source_cooldown_seconds)
            raise VerificationRequired("东方财富要求身份核实，已停止该来源采集")
        post = _parse_article_page(raw, post_id, post_type)
        if not post.get("post_id") or not post.get("content_text"):
            raise GubaError("原帖页面正文结构缺失")
        return post

    def fetch_comments(self, post_id: str, post_type: int = 0, limit: int = MAX_COMMENTS_PER_POST, source_code: str = "") -> dict[str, Any]:
        cap = max(1, min(int(limit), MAX_COMMENTS_PER_POST))
        page_size = 50
        comments: list[dict[str, Any]] = []
        seen: set[str] = set()
        expected = 0
        referer = f"https://mguba.eastmoney.com/mguba/article/0/{post_id}"
        for page in range(1, cap // page_size + 2):
            payload = self._post_json(
                COMMENT_URL,
                {"postid": post_id, "type": post_type, "ps": page_size, "p": page, "needrich": "false", "sort": 1, "sorttype": 1},
                referer,
                scope=str(source_code or post_id),
            )
            self._assert_success(payload, "re")
            expected = max(expected, int(payload.get("reply_total_count") or payload.get("count") or 0))
            page_rows = payload.get("re") or []
            if not isinstance(page_rows, list):
                raise GubaError("页面结构变化：评论列表不是数组")
            before = len(comments)
            for item in page_rows:
                for row in _flatten_comments(item):
                    comment_id = str(row.get("reply_id") or "")
                    if not comment_id or comment_id in seen:
                        continue
                    seen.add(comment_id)
                    comments.append(row)
                    if len(comments) >= cap:
                        break
                if len(comments) >= cap:
                    break
            if len(comments) >= cap or not page_rows or len(comments) == before:
                break
            if expected and len(comments) >= expected:
                break
        return {"comments": comments, "expected": expected, "truncated": expected > len(comments) and len(comments) >= cap}


class _ArticlePageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: dict[str, list[str]] = {"title": [], "content": [], "username": [], "published": []}
        self._active: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        classes = set(str(attributes.get("class") or "").split())
        if tag == "script":
            return
        kind = ""
        if "newstitle" in classes:
            kind = "title"
        elif classes.intersection({"newstext", "article-content", "app_h5_article", "content"}):
            kind = "content"
        elif "name" in classes:
            kind = "username"
        elif "time" in classes:
            kind = "published"
        if kind:
            self._active.append((kind, tag))

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self._active) - 1, -1, -1):
            if self._active[index][1] == tag:
                del self._active[index:]
                break

    def handle_data(self, data: str) -> None:
        value = " ".join(str(data or "").split())
        if not value or not self._active:
            return
        for kind, _tag in self._active:
            self.parts[kind].append(value)


def _page_json_value(raw: str, field: str) -> Any:
    match = re.search(rf'"{re.escape(field)}"\s*:\s*("(?:\\.|[^"\\])*"|-?\d+(?:\.\d+)?|null)', raw)
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError:
        return None


def _parse_article_page(raw: str, post_id: str, post_type: int) -> dict[str, Any]:
    parser = _ArticlePageParser()
    parser.feed(raw)
    parser.close()
    title = str(_page_json_value(raw, "post_title") or "").strip()
    content = str(_page_json_value(raw, "post_content") or "").strip()
    published = str(_page_json_value(raw, "post_publish_time") or "").strip()
    username = str(_page_json_value(raw, "user_nickname") or "").strip()
    if not title:
        title = " ".join(parser.parts["title"]).strip()
    if not content:
        content = " ".join(parser.parts["content"]).strip()
    if not published:
        published = " ".join(parser.parts["published"]).strip()
    if not username:
        username = " ".join(parser.parts["username"]).strip()
    return {
        "post_id": str(_page_json_value(raw, "post_id") or post_id),
        "post_title": strip_html(title),
        "post_content": content,
        "content_text": strip_html(content),
        "post_type": int(_page_json_value(raw, "post_type") or post_type),
        "post_publish_time": published,
        "post_user": {"user_nickname": username},
        "post_click_count": _page_json_value(raw, "post_click_count"),
        "post_comment_count": _page_json_value(raw, "post_comment_count"),
    }


def _flatten_comments(item: Any, parent_id: str | None = None) -> list[dict[str, Any]]:
    if not isinstance(item, dict):
        return []
    row = dict(item)
    row["parent_comment_id"] = parent_id
    output = [row]
    current_id = str(row.get("reply_id") or "") or parent_id
    for key in ("child_replys", "fake_child_replys"):
        for child in row.get(key) or []:
            output.extend(_flatten_comments(child, current_id))
    return output


def parse_datetime(value: Any) -> datetime:
    text = str(value or "").strip()
    for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%m-%d %H:%M"):
        try:
            parsed = datetime.strptime(text[:19], pattern)
            if pattern == "%m-%d %H:%M":
                parsed = parsed.replace(year=datetime.now().year)
            return parsed
        except ValueError:
            continue
    raise GubaError(f"无法解析时间：{text[:40]}")


def canonical_post_url(source_code: str, post_id: str) -> str:
    clean_code = re.sub(r"[^0-9A-Za-z]", "", str(source_code or "")).lower()
    clean_id = re.sub(r"\D", "", str(post_id or ""))
    if not clean_code or not clean_id:
        raise GubaError("帖子URL缺少合法代码或ID")
    return f"https://guba.eastmoney.com/news,{clean_code},{clean_id}.html"


def _random_between(left: float, right: float) -> float:
    low = min(float(left), float(right))
    high = max(float(left), float(right))
    return random.uniform(low, high) if high > low else low


def _number(value: Any) -> float:
    try:
        number = float(value)
        return number if number == number else 0.0
    except (TypeError, ValueError):
        return 0.0
