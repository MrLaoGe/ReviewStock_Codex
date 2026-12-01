from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def find_workspace() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "WORKSPACE.md").exists():
            return parent
        if (parent / "data" / "workspace" / "WORKSPACE.md").exists() and (parent / "data" / "stock" / "review_stock_pool.xlsx").exists():
            return parent / "data" / "workspace"
    raise RuntimeError("Cannot locate ReviewStock workspace root")


WORKSPACE = find_workspace()
REPO_ROOT = WORKSPACE.parents[1] if WORKSPACE.parent.name == "data" else WORKSPACE.parent
ROOT = WORKSPACE


def token_files() -> list[Path]:
    """Use only the token file inside the standalone 3.0 box."""
    candidates = [REPO_ROOT / "config" / "token.json"]
    deduped: list[Path] = []
    for path in candidates:
        if path not in deduped:
            deduped.append(path)
    return deduped


TOKEN_FILES = token_files()
TOKEN_FILE = next((path for path in TOKEN_FILES if path.exists()), TOKEN_FILES[0])


class ApiTokenPool:
    def __init__(self, root: Path = ROOT) -> None:
        self.root = root
        self.tokens = self._read_tokens()
        self.disabled: set[tuple[str, int]] = set()

    def _read_tokens(self) -> dict[str, list[str]]:
        token_file = next((path for path in TOKEN_FILES if path.exists()), None)
        if token_file is None:
            return {"zhituapi": [], "mairuiapi": []}
        cfg = json.loads(token_file.read_text(encoding="utf-8-sig"))
        out: dict[str, list[str]] = {}
        for source in ("zhituapi", "mairuiapi"):
            value = cfg.get(source, [])
            if isinstance(value, str):
                value = [value]
            parsed = []
            for item in value or []:
                token = str(item).strip()
                if not token:
                    continue
                parsed.append(token.split("=", 1)[1].strip() if "=" in token else token)
            out[source] = parsed
        return out

    def counts(self) -> dict[str, int]:
        return {source: len(values) for source, values in self.tokens.items()}

    def request_zhitu(self, path: str, timeout: int = 20, pause: float = 0.15) -> tuple[Any, dict[str, Any]]:
        errors = []
        data, meta = self._request_with_pool("zhituapi", "https://api.zhituapi.com", path, timeout, pause)
        if data not in (None, [], {}):
            return data, meta
        errors.extend(meta.get("errors", []))
        return None, {"source": "zhituapi", "token_index": None, "errors": errors}

    def request_zhitu_plus(self, path: str, timeout: int = 20, pause: float = 0.15) -> tuple[Any, dict[str, Any]]:
        return self.request_zhitu(path, timeout=timeout, pause=pause)

    def request_mairui(self, path: str, timeout: int = 20, pause: float = 0.15) -> tuple[Any, dict[str, Any]]:
        return self._request_with_pool("mairuiapi", "https://api.mairuiapi.com", path, timeout, pause)

    def _request_with_pool(
        self,
        source: str,
        base_url: str,
        path: str,
        timeout: int,
        pause: float,
    ) -> tuple[Any, dict[str, Any]]:
        errors = []
        tokens = self.tokens.get(source, [])
        for index, token in enumerate(tokens):
            if (source, index) in self.disabled:
                continue
            sep = "&" if "?" in path else "?"
            url = f"{base_url}/{path}{sep}token={token}"
            try:
                data = http_json(url, timeout=timeout)
                if data not in (None, [], {}):
                    return data, {"source": source, "token_index": index, "errors": errors}
                errors.append({"source": source, "token_index": index, "error": "empty response"})
            except Exception as exc:
                message = repr(exc)
                errors.append({"source": source, "token_index": index, "error": message})
                if is_token_error(exc, message):
                    self.disabled.add((source, index))
            time.sleep(pause)
        return None, {"source": source, "token_index": None, "errors": errors}


def http_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8")
    return json.loads(raw)


def is_token_error(exc: Exception, message: str) -> bool:
    if isinstance(exc, urllib.error.HTTPError) and exc.code in {401, 403, 429}:
        return True
    return any(text in message for text in ("401", "403", "429", "额度", "频控", "limit"))


def safe_url(url: str) -> str:
    return url.split("token=")[0] + "token=***" if "token=" in url else url
