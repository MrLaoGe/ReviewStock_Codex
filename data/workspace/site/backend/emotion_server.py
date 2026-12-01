from __future__ import annotations

import argparse
import json
import re
import socket
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, time as dtime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


TZ = timezone(timedelta(hours=8))
INDEX_CODE = "000001.SH"
PERIOD = 26


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (
            (parent / "README.md").exists()
            and (parent / "data" / "workspace" / "WORKSPACE.md").exists()
            and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists()
        ):
            return parent
    raise RuntimeError("Cannot locate ReviewStock repository root")


REPO_ROOT = find_repo_root()
WORKSPACE = REPO_ROOT / "data" / "workspace"
TOKEN_FILES = [REPO_ROOT / "config" / "token.json"]
DAILY_DATA = WORKSPACE / "data" / "daily_data"
EMOTION_CACHE = WORKSPACE / "data" / "runtime" / "emotion_snapshots"


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def arbr_heat(value: float, cold: float, neutral: float, hot: float) -> float:
    if value <= neutral:
        return clamp((value - cold) / (neutral - cold) * 50, 0, 50)
    return 50 + clamp((value - neutral) / (hot - neutral) * 50, 0, 50)


def level_for_score(score: int) -> tuple[str, str]:
    if score >= 75:
        return "热", "hot"
    if score >= 60:
        return "强", "strong"
    if score >= 45:
        return "修复", "repair"
    if score >= 30:
        return "分歧", "split"
    return "冰点", "cold"


def parse_float(value: Any) -> float | None:
    if value in (None, "", "-", "--"):
        return None
    if isinstance(value, str):
        value = value.replace(",", "").replace("%", "").strip()
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def pick_number(row: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for key in keys:
        value = parse_float(row.get(key))
        if value is not None:
            return value
    return None


def normalize_payload(data: Any) -> dict[str, Any] | None:
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                return item
        return None
    if isinstance(data, dict):
        nested = data.get("data") or data.get("result")
        if isinstance(nested, dict):
            return nested
        if isinstance(nested, list):
            return normalize_payload(nested)
        return data
    return None


def load_tokens() -> list[str]:
    token_file = next((path for path in TOKEN_FILES if path.exists()), None)
    if token_file is None:
        return []
    cfg = json.loads(token_file.read_text(encoding="utf-8-sig"))
    values = cfg.get("zhituapi") or []
    if isinstance(values, str):
        values = [values]
    tokens = []
    for value in values:
        token = str(value or "").strip()
        if token:
            tokens.append(token.split("=", 1)[1].strip() if "=" in token else token)
    return tokens


class ZhituClient:
    def __init__(self) -> None:
        self.tokens = load_tokens()
        self.disabled: set[int] = set()
        self.next_index = 0

    def get(self, path: str, timeout: int = 10) -> tuple[Any, dict[str, Any]]:
        if not self.tokens:
            return None, {"source": "zhituapi", "error": "missing token"}
        errors = []
        for _ in range(len(self.tokens)):
            index = self.next_index % len(self.tokens)
            self.next_index += 1
            if index in self.disabled:
                continue
            sep = "&" if "?" in path else "?"
            url = f"https://api.zhituapi.com/{path}{sep}token={urllib.parse.quote(self.tokens[index])}"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                raw = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8")
                data = json.loads(raw)
                if data not in (None, [], {}):
                    return data, {"source": "zhituapi", "token_index": index}
                errors.append({"token_index": index, "error": "empty response"})
            except Exception as exc:
                message = repr(exc)
                errors.append({"token_index": index, "error": message})
                if any(marker in message for marker in ("401", "403", "429", "额度", "频控", "limit")):
                    self.disabled.add(index)
            time.sleep(0.05)
        return None, {"source": "zhituapi", "errors": errors}


def now_china() -> datetime:
    return datetime.now(TZ)


def is_trading_session(dt: datetime) -> bool:
    if dt.weekday() >= 5:
        return False
    current = dt.time()
    return dtime(9, 30) <= current <= dtime(11, 30) or dtime(13, 0) <= current <= dtime(15, 0)


def is_trading_day(dt: datetime) -> bool:
    return dt.weekday() < 5


def is_snapshot_session(dt: datetime) -> bool:
    return is_trading_day(dt) and not is_trading_session(dt)


def query_flag(query: dict[str, list[str]], name: str) -> bool:
    value = (query.get(name) or [""])[0]
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def latest_history(date_value: str) -> list[dict[str, Any]]:
    exact = DAILY_DATA / date_value / "raw" / f"index_{INDEX_CODE}_history.json"
    candidates = []
    if exact.exists():
        candidates.append(exact)
    for path in sorted(DAILY_DATA.glob(f"*/raw/index_{INDEX_CODE}_history.json"), reverse=True):
        if path not in candidates and path.parent.parent.name <= date_value:
            candidates.append(path)
    for path in candidates:
        try:
            rows = json.loads(path.read_text(encoding="utf-8-sig"))
        except json.JSONDecodeError:
            continue
        rows = [row for row in rows if str(row.get("t", ""))[:10] < date_value]
        if len(rows) >= PERIOD - 1:
            return rows
    return []


def fetch_realtime_index(client: ZhituClient) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    for path in (f"hz/real/ssjy/{INDEX_CODE}", f"hz/latest/fsjy/{INDEX_CODE}/d?limit=1"):
        data, meta = client.get(path)
        row = normalize_payload(data)
        if row:
            meta["path"] = path
            return row, meta
    return None, {"source": "zhituapi", "error": "no realtime index row"}


def scaled_price(value: Any) -> float | None:
    number = parse_float(value)
    if number is None:
        return None
    return number / 100 if abs(number) > 100000 else number


def fetch_public_index() -> tuple[dict[str, Any] | None, dict[str, Any]]:
    urls = [
        (
            "eastmoney",
            "https://push2.eastmoney.com/api/qt/stock/get?secid=1.000001&fields=f43,f44,f45,f46,f57,f58,f60",
        ),
        (
            "tencent",
            "https://qt.gtimg.cn/q=sh000001",
        ),
    ]
    errors = []
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "https://quote.eastmoney.com/",
    }
    for source, url in urls:
        try:
            req = urllib.request.Request(url, headers=headers)
            raw = urllib.request.urlopen(req, timeout=8).read()
            if source == "eastmoney":
                payload = json.loads(raw.decode("utf-8")).get("data") or {}
                row = {
                    "p": scaled_price(payload.get("f43")),
                    "h": scaled_price(payload.get("f44")),
                    "l": scaled_price(payload.get("f45")),
                    "o": scaled_price(payload.get("f46")),
                    "yc": scaled_price(payload.get("f60")),
                }
            else:
                text = raw.decode("gbk", errors="ignore")
                values = text.split('"', 2)[1].split("~") if '"' in text else []
                row = {
                    "p": parse_float(values[3]) if len(values) > 3 else None,
                    "yc": parse_float(values[4]) if len(values) > 4 else None,
                    "o": parse_float(values[5]) if len(values) > 5 else None,
                    "h": parse_float(values[33]) if len(values) > 33 else None,
                    "l": parse_float(values[34]) if len(values) > 34 else None,
                }
            if row.get("p") is not None:
                return row, {"source": source, "path": url.split("?", 1)[0]}
            errors.append({"source": source, "error": "empty public quote"})
        except Exception as exc:
            errors.append({"source": source, "error": repr(exc)})
    return None, {"source": "public", "errors": errors}


def fetch_index_bar(client: ZhituClient, date_value: str) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    row, meta = fetch_realtime_index(client)
    bar = realtime_to_bar(row or {}, date_value) if row else None
    if bar:
        return bar, meta
    row, public_meta = fetch_public_index()
    bar = realtime_to_bar(row or {}, date_value) if row else None
    if bar:
        public_meta["fallbackFrom"] = meta
        return bar, public_meta
    return None, meta


def cache_path(date_value: str) -> Path:
    return EMOTION_CACHE / f"{date_value}.json"


def load_cached_emotion(date_value: str) -> dict[str, Any] | None:
    path = cache_path(date_value)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError:
        return None
    emotion = payload.get("emotion") if isinstance(payload, dict) else None
    return emotion if isinstance(emotion, dict) else None


def save_cached_emotion(date_value: str, payload: dict[str, Any]) -> None:
    try:
        EMOTION_CACHE.mkdir(parents=True, exist_ok=True)
        cache_path(date_value).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        return


def realtime_to_bar(row: dict[str, Any], date_value: str) -> dict[str, Any] | None:
    close = pick_number(row, ("p", "c", "close", "current", "price", "last", "now", "最新价", "现价", "收盘"))
    open_ = pick_number(row, ("o", "open", "今开", "开盘"))
    high = pick_number(row, ("h", "high", "最高"))
    low = pick_number(row, ("l", "low", "最低"))
    prev_close = pick_number(row, ("yc", "pre_close", "prev_close", "prevClose", "previousClose", "pc", "昨收", "昨收价"))
    if close is None:
        return None
    open_ = open_ if open_ is not None else close
    high = high if high is not None else max(open_, close)
    low = low if low is not None else min(open_, close)
    prev_close = prev_close if prev_close is not None else open_
    return {
        "t": f"{date_value} 00:00:00",
        "o": open_,
        "h": max(high, open_, close),
        "l": min(low, open_, close),
        "c": close,
        "pc": prev_close,
    }


def compute_emotion(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    if len(rows) < PERIOD:
        return None
    window = rows[-PERIOD:]
    ar_num = sum(float(row.get("h") or 0) - float(row.get("o") or 0) for row in window)
    ar_den = sum(float(row.get("o") or 0) - float(row.get("l") or 0) for row in window)
    br_num = sum(float(row.get("h") or 0) - float(row.get("pc") or 0) for row in window)
    br_den = sum(float(row.get("pc") or 0) - float(row.get("l") or 0) for row in window)
    if ar_den == 0 or br_den == 0:
        return None
    ar = ar_num / ar_den * 100
    br = br_num / br_den * 100
    score = round(arbr_heat(ar, 60, 100, 180) * 0.45 + arbr_heat(br, 40, 100, 400) * 0.55)
    score = max(0, min(100, score))
    level, tone = level_for_score(score)
    return {
        "score": score,
        "level": level,
        "tone": tone,
        "ar": round(ar, 2),
        "br": round(br, 2),
        "period": PERIOD,
        "indexCode": INDEX_CODE,
        "indexName": "上证综指",
        "method": "ARBR-live",
        "summary": f"AR {ar:.2f} / BR {br:.2f} / N={PERIOD}",
    }


def port_is_listening(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.2):
            return True
    except OSError:
        return False


class EmotionHandler(BaseHTTPRequestHandler):
    client = ZhituClient()

    def log_message(self, format: str, *args: Any) -> None:
        return

    def send_json(self, payload: dict[str, Any], status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self) -> None:
        self.send_json({"ok": True})

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/emotion":
            self.send_json({"error": "not found"}, status=404)
            return
        dt = now_china()
        date_value = dt.date().isoformat()
        query = urllib.parse.parse_qs(parsed.query)
        requested_date = (query.get("date") or [date_value])[0]
        trading_session = is_trading_session(dt)
        snapshot_session = query_flag(query, "snapshot") and is_snapshot_session(dt)
        if requested_date != date_value or not (trading_session or snapshot_session):
            self.send_json({"active": False, "date": requested_date, "serverDate": date_value})
            return

        cached = load_cached_emotion(date_value) if snapshot_session else None
        if cached:
            self.send_json(
                {
                    "active": True,
                    "date": date_value,
                    "updatedAt": dt.isoformat(),
                    "emotion": cached,
                    "snapshot": True,
                    "tradingSession": False,
                    "source": "cache",
                }
            )
            return

        history = latest_history(date_value)
        bar, meta = fetch_index_bar(self.client, date_value)
        if not history or not bar:
            cached = load_cached_emotion(date_value)
            self.send_json(
                {
                    "active": True,
                    "date": date_value,
                    "emotion": cached,
                    "source": "cache" if cached else meta.get("source"),
                    "error": None if cached else "insufficient data",
                }
            )
            return
        emotion = compute_emotion([*history[-(PERIOD - 1):], bar])
        if emotion:
            save_cached_emotion(
                date_value,
                {
                    "date": date_value,
                    "updatedAt": dt.isoformat(),
                    "emotion": emotion,
                    "source": meta.get("source"),
                    "path": meta.get("path"),
                },
            )
        self.send_json(
            {
                "active": True,
                "date": date_value,
                "updatedAt": dt.isoformat(),
                "emotion": emotion,
                "snapshot": snapshot_session,
                "tradingSession": trading_session,
                "source": meta.get("source"),
                "path": meta.get("path"),
            }
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Local live emotion proxy for the XiaoXie review site.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--fallback-ports",
        default="8766,8767,8768,8769,8770,8771,8772",
        help="Comma-separated ports to try when --port is busy.",
    )
    args = parser.parse_args()
    ports = [args.port]
    for item in str(args.fallback_ports or "").split(","):
        try:
            port = int(item.strip())
        except ValueError:
            continue
        if port not in ports:
            ports.append(port)

    server = None
    bind_error = None
    for port in ports:
        if port_is_listening(args.host, port):
            bind_error = OSError(f"{args.host}:{port} is already listening")
            continue
        try:
            server = ThreadingHTTPServer((args.host, port), EmotionHandler)
            break
        except OSError as exc:
            bind_error = exc
            code = getattr(exc, "winerror", None) or exc.errno
            if code not in (10013, 10048, 98, 48):
                raise
    if server is None:
        raise bind_error or RuntimeError("Cannot bind live emotion server")
    actual_host, actual_port = server.server_address
    print(json.dumps({"status": "listening", "host": actual_host, "port": actual_port}, ensure_ascii=False))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise
