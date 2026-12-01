from __future__ import annotations

import hashlib
import html
import math
import re
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from typing import Any

from .constants import (
    BUY_KEYWORDS,
    FEAR_KEYWORDS,
    GREED_KEYWORDS,
    LEVELS,
    METHOD_VERSION,
    NEWBIE_SIGNALS,
    PRO_SIGNALS,
    SELL_KEYWORDS,
    SPAM_KEYWORDS,
)

GENERIC_USERNAME_RE = re.compile(r"^股友[0-9A-Za-z]{4,}$", re.IGNORECASE)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        value = re.sub(r"\s+", " ", data or "").strip()
        if value:
            self.parts.append(value)


@dataclass(slots=True)
class RuleAnalysis:
    newbie_score: float
    greed_score: float
    fear_score: float
    buy_intent: float
    sell_intent: float
    sentiment_extreme: float
    level: str
    confidence: float
    is_spam: bool
    spam_reason: str = ""
    behavior_weight: float = 1.0
    generic_username: bool = False
    matched_newbie: list[str] = field(default_factory=list)
    matched_professional: list[str] = field(default_factory=list)
    matched_greed: list[str] = field(default_factory=list)
    matched_fear: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    reason: str = ""
    method_version: str = METHOD_VERSION

    def model_dump(self) -> dict[str, Any]:
        return asdict(self)


def strip_html(value: str) -> str:
    if not value:
        return ""
    parser = _TextExtractor()
    parser.feed(value)
    parser.close()
    return re.sub(r"\s+", " ", html.unescape(" ".join(parser.parts))).strip()


def normalize_text(value: str) -> str:
    text = strip_html(value).lower()
    return re.sub(r"[\W_]+", "", text, flags=re.UNICODE)


def content_hash(value: str) -> str:
    return hashlib.sha256(normalize_text(value).encode("utf-8")).hexdigest()


def author_hash(username: str) -> str:
    clean = str(username or "").strip()
    if not clean:
        return ""
    return hashlib.sha256(f"mom-index-v1|{clean}".encode("utf-8")).hexdigest()


def near_text_key(value: str) -> str:
    clean = normalize_text(value)
    if not clean:
        return ""
    grams = sorted({clean[index : index + 2] for index in range(max(1, len(clean) - 1))})
    payload = "|".join(grams[:80])
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:20]


def behavior_weight(char_count: int) -> float:
    length = max(0, int(char_count or 0))
    if length <= 500:
        return 1.0
    if length >= 1000:
        return 0.0
    return round((1000 - length) / 500, 4)


def level_for_score(score: float) -> str:
    for threshold, label in LEVELS:
        if score >= threshold:
            return label
    return "专业倾向"


def _keyword_matches(text: str, words: tuple[str, ...]) -> list[str]:
    lowered = text.lower()
    return [word for word in words if word.lower() in lowered]


def _saturated_score(matches: list[str], unit: float = 22.0) -> float:
    if not matches:
        return 0.0
    return round(min(100.0, unit * len(set(matches)) + 8.0 * math.log1p(len(matches))), 2)


def analyze_text(title: str, content: str, username: str = "") -> RuleAnalysis:
    clean_title = strip_html(title)
    clean_content = strip_html(content)
    full_text = f"{clean_title} {clean_content}".strip()
    lowered = full_text.lower()
    char_count = len(re.sub(r"\s+", "", clean_content))
    weight = behavior_weight(char_count)

    spam_hits = [word for word in SPAM_KEYWORDS if word.lower() in lowered]
    if spam_hits:
        return RuleAnalysis(
            newbie_score=0,
            greed_score=0,
            fear_score=0,
            buy_intent=0,
            sell_intent=0,
            sentiment_extreme=0,
            level="垃圾帖",
            confidence=1.0,
            is_spam=True,
            spam_reason=f"命中垃圾词：{spam_hits[0]}",
            behavior_weight=0,
            reason="垃圾内容完全排除，不参与行为或热度。",
        )

    newbie_points = 0.0
    professional_points = 0.0
    newbie_hits: list[str] = []
    professional_hits: list[str] = []
    for name, (points, words) in NEWBIE_SIGNALS.items():
        hits = _keyword_matches(full_text, words)
        if hits:
            newbie_points += points
            newbie_hits.append(f"{name}:{'/'.join(hits[:3])}")
    for name, (points, words) in PRO_SIGNALS.items():
        hits = _keyword_matches(full_text, words)
        if hits:
            professional_points += points
            professional_hits.append(f"{name}:{'/'.join(hits[:3])}")

    extra_points = 0.0
    labels: list[str] = []
    if clean_title and len(clean_title) < 12 and any(word in clean_title for word in ("涨", "跌", "买", "卖")):
        extra_points += 3
        labels.append("短标题情绪化")
    if clean_title.endswith(("吗", "呢", "？", "?")):
        extra_points += 2
        labels.append("问句求助")
    generic = bool(GENERIC_USERNAME_RE.fullmatch(str(username or "").strip()))
    if generic:
        extra_points += 2
        labels.append("股友默认用户名")

    score = max(0.0, min(100.0, 10 + 4 * (newbie_points + extra_points - professional_points * 0.8)))
    greed_hits = _keyword_matches(full_text, GREED_KEYWORDS)
    fear_hits = _keyword_matches(full_text, FEAR_KEYWORDS)
    buy_hits = _keyword_matches(full_text, BUY_KEYWORDS)
    sell_hits = _keyword_matches(full_text, SELL_KEYWORDS)
    greed_score = _saturated_score(greed_hits)
    fear_score = _saturated_score(fear_hits)
    buy_score = _saturated_score(buy_hits, 20)
    sell_score = _saturated_score(sell_hits, 20)
    signal_count = len(newbie_hits) + len(professional_hits) + len(labels)
    confidence = min(0.95, 0.42 + signal_count * 0.1)
    if not full_text:
        confidence = 0.1

    reason_parts = []
    if newbie_hits:
        reason_parts.append(f"小白信号 {len(newbie_hits)} 类")
    if professional_hits:
        reason_parts.append(f"专业信号 {len(professional_hits)} 类")
    if labels:
        reason_parts.extend(labels)
    if weight < 1:
        reason_parts.append(f"长文行为权重 {weight:.2f}")
    return RuleAnalysis(
        newbie_score=round(score, 2),
        greed_score=greed_score,
        fear_score=fear_score,
        buy_intent=buy_score,
        sell_intent=sell_score,
        sentiment_extreme=max(greed_score, fear_score),
        level=level_for_score(score),
        confidence=round(confidence, 2),
        is_spam=False,
        behavior_weight=weight,
        generic_username=generic,
        matched_newbie=newbie_hits,
        matched_professional=professional_hits,
        matched_greed=greed_hits,
        matched_fear=fear_hits,
        labels=labels,
        reason="；".join(reason_parts) or "未命中强特征，按基础分处理。",
    )
