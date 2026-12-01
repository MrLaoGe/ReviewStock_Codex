from __future__ import annotations

import json
import logging
import subprocess
import sys
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Any

from .contracts import EmotionBoardSnapshot, EmotionTimelinePoint
from .paths import REPO_ROOT, SKILL_ROOT, WORKSPACE


logger = logging.getLogger(__name__)
EMOTION_SNAPSHOT_DIR = WORKSPACE / "data" / "runtime" / "emotion_snapshots"
EMOTION_BOARD_SNAPSHOT_DIR = EMOTION_SNAPSHOT_DIR / "boards"
EMOTION_REFRESH_SCRIPT = SKILL_ROOT / "review-site-builder" / "scripts" / "refresh_market_emotion.py"
TZ = timezone(timedelta(hours=8))
HOURLY_REFRESH_SLOTS = ("09:30", "10:30", "11:30", "13:30", "14:30", "15:00")
EMOTION_INDEXES: dict[str, dict[str, str]] = {
    "shanghai": {"index_code": "000001.SH", "index_name": "上证综指", "index_label": "上证"},
    "shenzhen": {"index_code": "399001.SZ", "index_name": "深证成指", "index_label": "深证"},
    "chinext": {"index_code": "399006.SZ", "index_name": "创业板指", "index_label": "创业板"},
    "star50": {"index_code": "000688.SH", "index_name": "科创50", "index_label": "科创板"},
    "hs300": {"index_code": "000300.SH", "index_name": "沪深300", "index_label": "沪深300"},
}


def _parse_date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        return None


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value)
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _safe_int(value: Any) -> int | None:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def _safe_float(value: Any) -> float | None:
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def _load_emotion_snapshot(path: Path, index_id: str = "shanghai") -> EmotionTimelinePoint | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    date_text = _parse_date(str(payload.get("date") or path.stem))
    emotion = payload.get("emotion")
    if not date_text or not isinstance(emotion, dict):
        return None
    if datetime.strptime(date_text, "%Y-%m-%d").weekday() >= 5:
        return None
    score = _safe_int(emotion.get("score"))
    if score is None:
        return None
    index_meta = EMOTION_INDEXES.get(index_id, EMOTION_INDEXES["shanghai"])
    return EmotionTimelinePoint(
        date=date_text,
        score=max(0, min(100, score)),
        level=str(emotion.get("level") or ""),
        tone=str(emotion.get("tone") or ""),
        index_id=str(payload.get("indexId") or index_id),
        index_code=str(emotion.get("indexCode") or index_meta["index_code"]),
        index_name=str(emotion.get("indexName") or index_meta["index_name"]),
        index_label=str(emotion.get("indexLabel") or index_meta["index_label"]),
        ar=_safe_float(emotion.get("ar")),
        br=_safe_float(emotion.get("br")),
        volume=_safe_float(emotion.get("volume")),
        amount=_safe_float(emotion.get("amount")),
        period=_safe_int(emotion.get("period")),
        method=str(emotion.get("method") or ""),
        source=str(payload.get("source") or ""),
        updated_at=_parse_datetime(payload.get("updatedAt")),
        refresh_slot=str(payload.get("refreshSlot") or "") or None,
    )


def list_emotion_timeline(start: str | None = None, end: str | None = None) -> list[EmotionTimelinePoint]:
    start_date = _parse_date(start)
    end_date = _parse_date(end)
    if not EMOTION_SNAPSHOT_DIR.exists():
        return []
    points: list[EmotionTimelinePoint] = []
    for path in sorted(EMOTION_SNAPSHOT_DIR.glob("*.json")):
        point = _load_emotion_snapshot(path)
        if point is None:
            continue
        if start_date and point.date < start_date:
            continue
        if end_date and point.date > end_date:
            continue
        points.append(point)
    return sorted(points, key=lambda item: item.date)


def _list_emotion_timeline_for_index(index_id: str, start: str | None = None, end: str | None = None) -> list[EmotionTimelinePoint]:
    start_date = _parse_date(start)
    end_date = _parse_date(end)
    if index_id == "shanghai":
        folder = EMOTION_SNAPSHOT_DIR
    else:
        folder = EMOTION_BOARD_SNAPSHOT_DIR / index_id
    if not folder.exists():
        return []
    points: list[EmotionTimelinePoint] = []
    for path in sorted(folder.glob("*.json")):
        point = _load_emotion_snapshot(path, index_id=index_id)
        if point is None:
            continue
        if start_date and point.date < start_date:
            continue
        if end_date and point.date > end_date:
            continue
        points.append(point)
    return sorted(points, key=lambda item: item.date)


def list_emotion_boards(start: str | None = None, end: str | None = None, limit: int = 120) -> list[EmotionBoardSnapshot]:
    boards: list[EmotionBoardSnapshot] = []
    for index_id, meta in EMOTION_INDEXES.items():
        points = _list_emotion_timeline_for_index(index_id, start=start, end=end)
        if limit > 0:
            points = points[-limit:]
        boards.append(
            EmotionBoardSnapshot(
                index_id=index_id,
                index_code=meta["index_code"],
                index_name=meta["index_name"],
                index_label=meta["index_label"],
                latest=points[-1] if points else None,
                previous=points[-2] if len(points) > 1 else None,
                timeline=points,
            )
        )
    return boards


def _today_value() -> str:
    return datetime.now(TZ).date().isoformat()


def _latest_refresh_slot(dt: datetime | None = None) -> str | None:
    current = (dt or datetime.now(TZ)).time()
    slot: str | None = None
    for text in HOURLY_REFRESH_SLOTS:
        hour, minute = (int(part) for part in text.split(":", 1))
        if current >= dtime(hour, minute):
            slot = text
    return slot


def _snapshot_path(date_value: str, index_id: str = "shanghai") -> Path:
    if index_id == "shanghai":
        return EMOTION_SNAPSHOT_DIR / f"{date_value}.json"
    return EMOTION_BOARD_SNAPSHOT_DIR / index_id / f"{date_value}.json"


def _load_snapshot_payload(date_value: str, index_id: str = "shanghai") -> dict[str, Any] | None:
    path = _snapshot_path(date_value, index_id)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def _composite_snapshots_ready(date_value: str, refresh_slot: str | None) -> bool:
    if not refresh_slot:
        return False
    for index_id in ("shanghai", "chinext", "star50"):
        payload = _load_snapshot_payload(date_value, index_id)
        if not payload or payload.get("refreshSlot") != refresh_slot:
            return False
        emotion = payload.get("emotion")
        if not isinstance(emotion, dict) or emotion.get("score") is None:
            return False
    return True


def refresh_current_emotion_if_due(force: bool = False) -> dict[str, Any]:
    today = _today_value()
    refresh_slot = _latest_refresh_slot()
    cached_payload = _load_snapshot_payload(today)
    if not force and not refresh_slot:
        return {"ok": True, "status": "waiting_first_slot", "date": today}
    if not force and cached_payload and cached_payload.get("refreshSlot") == refresh_slot and _composite_snapshots_ready(today, refresh_slot):
        return {"ok": True, "status": "cached_slot", "date": today, "refreshSlot": refresh_slot}
    if not EMOTION_REFRESH_SCRIPT.exists():
        logger.error("后端数据更新失败：情绪值刷新脚本不存在")
        return {
            "ok": False,
            "status": "missing_script",
            "message": f"emotion refresh script not found: {EMOTION_REFRESH_SCRIPT}",
        }
    command = [sys.executable, str(EMOTION_REFRESH_SCRIPT), "--date", today]
    if force:
        command.append("--force")
    completed = subprocess.run(
        command,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    payload: dict[str, Any] | None = None
    stdout = completed.stdout or ""
    stderr = completed.stderr or ""
    if stdout.strip():
        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError:
            payload = None
    snapshots_ready = _composite_snapshots_ready(today, refresh_slot)
    success = completed.returncode == 0 and snapshots_ready
    if success:
        logger.info("后端数据更新：情绪值，状态：成功，日期：%s，刷新时段：%s", today, refresh_slot or "强制刷新")
    else:
        logger.error("后端数据更新失败：情绪值，日期：%s，退出码：%d", today, completed.returncode)
    return {
        "ok": success,
        "status": "success" if success else "failed",
        "returncode": completed.returncode,
        "payload": payload,
        "output": (stdout + "\n" + stderr)[-4000:],
    }
