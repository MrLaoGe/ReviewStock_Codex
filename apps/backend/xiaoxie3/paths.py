from __future__ import annotations

from pathlib import Path


def find_repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (
            (parent / "README.md").exists()
            and (parent / "apps" / "backend").is_dir()
            and (parent / "data" / "skills" / "current").is_dir()
        ):
            return parent
    raise RuntimeError("无法定位小蟹决策仓库根目录")


REPO_ROOT = find_repo_root()
APP_ROOT = REPO_ROOT
APPS_DIR = APP_ROOT / "apps"
DATA_DIR = APP_ROOT / "data"
CONFIG_DIR = APP_ROOT / "config"
OPS_DIR = APP_ROOT / "ops"
WORKSPACE = DATA_DIR / "workspace"
RUNTIME_DIR = APP_ROOT / "runtime"
BACKEND_DIR = APPS_DIR / "backend"
FRONTEND_DIR = APPS_DIR / "frontend"
SKILL_ROOT = DATA_DIR / "skills" / "current"
TASK_MANIFEST = SKILL_ROOT / "_shared" / "references" / "task_manifest.json"
STOCK_POOL = DATA_DIR / "stock" / "review_stock_pool.xlsx"
TOKEN_FILE = CONFIG_DIR / "token.json"
LEGACY_INTRADAY_T_JSON = DATA_DIR / "tools" / "日内分时T监控.json"
