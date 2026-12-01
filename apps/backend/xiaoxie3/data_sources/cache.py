from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from ..paths import RUNTIME_DIR


class DataSourceCache:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or (RUNTIME_DIR / "data_sources")
        self.refresh_errors: dict[tuple[str, str], str] = {}

    def _dir(self, data_id: str) -> Path:
        path = self.root / data_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def path(self, data_id: str, name: str) -> Path:
        return self._dir(data_id) / name

    def load_json(self, data_id: str, name: str, ttl_seconds: int | None) -> tuple[Any | None, bool, int | None]:
        path = self.path(data_id, name)
        if not path.exists():
            return None, False, None
        age_seconds = max(0, int(time.time() - path.stat().st_mtime))
        if ttl_seconds is not None and ttl_seconds >= 0 and age_seconds > ttl_seconds:
            return None, False, age_seconds
        try:
            return json.loads(path.read_text(encoding="utf-8-sig")), True, age_seconds
        except Exception:
            return None, False, age_seconds

    def load_stale_json(self, data_id: str, name: str) -> tuple[Any | None, int | None]:
        payload, hit, age_seconds = self.load_json(data_id, name, None)
        return (payload if hit else None), age_seconds

    def load_latest_result_payload(self, data_id: str) -> tuple[Any | None, int | None]:
        candidates = [self.path(data_id, "latest.json")]
        history_dir = self._dir(data_id) / "history"
        if history_dir.exists():
            candidates.extend(sorted(history_dir.rglob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True))
        seen: set[Path] = set()
        for path in candidates:
            if path in seen or not path.exists():
                continue
            seen.add(path)
            age_seconds = max(0, int(time.time() - path.stat().st_mtime))
            try:
                payload = json.loads(path.read_text(encoding="utf-8-sig"))
            except Exception:
                continue
            if isinstance(payload, dict):
                if payload.get("data") in (None, [], {}):
                    continue
                if payload.get("status") in {"不可用", "缺凭证", "不支持", "未验证"}:
                    continue
            return payload, age_seconds
        return None, None

    def save_json(self, data_id: str, name: str, payload: Any) -> Path:
        path = self.path(data_id, name)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def cache_or_fetch(
        self,
        data_id: str,
        name: str,
        ttl_seconds: int,
        fetcher: Callable[[], Any],
    ) -> tuple[Any, bool, int | None]:
        cached, hit, age_seconds = self.load_json(data_id, name, ttl_seconds)
        if hit:
            return cached, True, age_seconds
        try:
            payload = fetcher()
        except Exception as exc:
            from .utils import safe_error
            self.refresh_errors[(data_id, name)] = safe_error(exc)
            stale, stale_age = self.load_stale_json(data_id, name)
            if stale is not None:
                return stale, True, stale_age
            raise
        self.refresh_errors.pop((data_id, name), None)
        self.save_json(data_id, name, payload)
        return payload, False, None

    def save_result_snapshot(self, data_id: str, payload: Any, archive: bool = True) -> None:
        self.save_json(data_id, "latest.json", payload)
        if not archive:
            return
        archive_dir = self._dir(data_id) / "history" / datetime.now().strftime("%Y-%m-%d")
        archive_dir.mkdir(parents=True, exist_ok=True)
        archive_path = archive_dir / f"{datetime.now():%H-%M-%S}.json"
        archive_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
