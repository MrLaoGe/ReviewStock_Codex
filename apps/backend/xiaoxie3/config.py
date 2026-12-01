from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from .paths import APP_ROOT, CONFIG_DIR, RUNTIME_DIR


class DatabaseConfig(BaseModel):
    mode: str = Field(default="sqlite", pattern="^(sqlite|mysql)$")
    sqlite_path: str = "runtime/xiaoxie3.sqlite3"
    mysql_url: str = ""


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8130


class NotificationConfig(BaseModel):
    desktop_enabled: bool = True
    web_enabled: bool = True
    dedupe_seconds: int = 300


class VoceChatConfig(BaseModel):
    enabled: bool = False
    base_url: str = "https://qq.mctop1.com"
    api_prefix: str = "/api/bot"
    api_key: str = ""
    group_id: str = ""
    push_time: str = "19:40"
    push_times: list[str] = Field(default_factory=list)
    timeout_seconds: int = Field(default=15, ge=1, le=120)
    retry_count: int = Field(default=2, ge=0, le=10)
    retry_delay_seconds: float = Field(default=2.0, ge=0, le=60)
    summary_source: str = Field(default="market-daily", pattern="^(market-daily|market-facts|postmarket-final|daily-review)$")
    include_report_link: bool = True

    @property
    def effective_push_times(self) -> list[str]:
        return self.push_times or ([self.push_time] if self.push_time else [])


class DataSourceConfig(BaseModel):
    primary: str = "知兔"
    fallbacks: list[str] = Field(default_factory=lambda: ["easyquotation", "Ashare", "akshare", "adata"])


class NewsConfig(BaseModel):
    sync_interval_seconds: int = Field(default=60, ge=10, le=3600)
    high_priority_threshold: int = Field(default=80, ge=1, le=100)
    confirm_priority_threshold: int = Field(default=60, ge=0, le=99)


class TaskScheduleOverride(BaseModel):
    enabled: bool | None = None
    schedule_mode: str | None = Field(default=None, pattern="^(fixed|interval|manual)$")
    schedule_time: str | None = None
    interval_minutes: int | None = Field(default=None, ge=1, le=1440)
    active_window: str | None = None
    timeout_minutes: int | None = Field(default=None, ge=1, le=240)
    trading_days_only: bool | None = None
    weekdays: list[int] | None = Field(default=None, min_length=1, max_length=7)


class SchedulerConfig(BaseModel):
    enabled: bool = True
    poll_interval_minutes: int = Field(default=1, ge=1, le=60)
    timezone: str = "Asia/Shanghai"
    retry_delays_minutes: list[int] = Field(default_factory=lambda: [2, 5, 15])
    default_timeout_minutes: int = Field(default=30, ge=1, le=240)
    catch_up_enabled: bool = True
    open_dates: list[str] = Field(default_factory=list)
    closed_dates: list[str] = Field(default_factory=list)
    task_overrides: dict[str, TaskScheduleOverride] = Field(default_factory=dict)


class HomepageRefreshConfig(BaseModel):
    index_seconds: int = Field(default=60, ge=5, le=3600)
    breadth_seconds: int = Field(default=30, ge=5, le=3600)
    emotion_seconds: int = Field(default=60, ge=5, le=3600)


class HomepageBoardIndicesConfig(BaseModel):
    selected_codes: list[str] = Field(default_factory=list)
    heat_refresh_seconds: int = Field(default=60, ge=10, le=3600)
    display_limit: int = Field(default=50, ge=10, le=200)


class CapitalFlowConfig(BaseModel):
    refresh_interval_seconds: int = Field(default=30, ge=10, le=300)
    retention_trading_days: int = Field(default=60, ge=1, le=500)


class MomIndexConfig(BaseModel):
    eastmoney_min_interval_seconds: float = Field(default=2.8, ge=0, le=30)
    eastmoney_timeout_seconds: int = Field(default=20, ge=1, le=120)
    eastmoney_source_cooldown_seconds: float = Field(default=1800.0, ge=0, le=86400)
    auto_recovery_enabled: bool = True
    auto_recovery_cooldown_minutes: int = Field(default=90, ge=1, le=10080)
    auto_recovery_max_cooldown_minutes: int = Field(default=720, ge=1, le=10080)
    auto_recovery_max_sources_per_topic: int = Field(default=2, ge=0, le=20)
    recovery_probe_only: bool = True
    recovery_probe_page_size: int = Field(default=3, ge=1, le=20)
    quiet_hours_enabled: bool = True
    quiet_start_hour: int = Field(default=22, ge=0, le=23)
    quiet_end_hour: int = Field(default=7, ge=0, le=23)
    topic_gap_base_seconds: float = Field(default=0.55, ge=0, le=60)
    topic_gap_per_topic_seconds: float = Field(default=0.18, ge=0, le=10)
    topic_gap_max_seconds: float = Field(default=6.0, ge=0, le=300)
    source_gap_base_seconds: float = Field(default=0.20, ge=0, le=60)
    source_gap_per_topic_seconds: float = Field(default=0.04, ge=0, le=10)
    source_gap_per_source_seconds: float = Field(default=0.03, ge=0, le=10)
    source_gap_max_seconds: float = Field(default=2.5, ge=0, le=300)
    collect_initial_list_pages: int = Field(default=1, ge=1, le=5)
    collect_incremental_list_pages: int = Field(default=1, ge=1, le=5)
    collect_list_page_size: int = Field(default=12, ge=1, le=100)
    max_detail_posts_per_source_per_run: int = Field(default=4, ge=0, le=100)
    max_comment_posts_per_source_per_run: int = Field(default=1, ge=0, le=20)
    max_comments_per_post_per_run: int = Field(default=120, ge=1, le=1000)
    request_jitter_min_seconds: float = Field(default=0.8, ge=0, le=30)
    request_jitter_max_seconds: float = Field(default=2.4, ge=0, le=30)
    burst_pause_every_requests: int = Field(default=5, ge=0, le=1000)
    burst_pause_min_seconds: float = Field(default=8.0, ge=0, le=300)
    burst_pause_max_seconds: float = Field(default=18.0, ge=0, le=300)
    major_pause_every_requests: int = Field(default=24, ge=0, le=5000)
    major_pause_min_seconds: float = Field(default=45.0, ge=0, le=600)
    major_pause_max_seconds: float = Field(default=90.0, ge=0, le=600)
    human_jitter_min_seconds: float = Field(default=0.6, ge=0, le=30)
    human_jitter_max_seconds: float = Field(default=2.0, ge=0, le=30)
    human_pause_probability: float = Field(default=0.3, ge=0, le=1)
    human_pause_min_seconds: float = Field(default=3.0, ge=0, le=300)
    human_pause_max_seconds: float = Field(default=9.0, ge=0, le=300)


class PortfolioConfig(BaseModel):
    own_capital_position: int = Field(default=0, ge=0, le=100)
    financing_position: int = Field(default=0, ge=0, le=100)

    @property
    def total_position(self) -> int:
        return min(self.own_capital_position + self.financing_position, 200)


class LlmConfig(BaseModel):
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    model: str = ""
    api_mode: str = Field(default="chat_completions", pattern="^(chat_completions|chat-completions|responses|response)$")
    news_limit: int = Field(default=8, ge=0, le=30)
    news_concurrency: int = Field(default=16, ge=1, le=20)
    news_min_priority: int = Field(default=55, ge=0, le=100)
    timeout_seconds: int = Field(default=45, ge=1, le=120)


class Settings(BaseModel):
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    notifications: NotificationConfig = Field(default_factory=NotificationConfig)
    vocechat: VoceChatConfig = Field(default_factory=VoceChatConfig)
    data_sources: DataSourceConfig = Field(default_factory=DataSourceConfig)
    news: NewsConfig = Field(default_factory=NewsConfig)
    scheduler: SchedulerConfig = Field(default_factory=SchedulerConfig)
    homepage_refresh: HomepageRefreshConfig = Field(default_factory=HomepageRefreshConfig)
    homepage_board_indices: HomepageBoardIndicesConfig = Field(default_factory=HomepageBoardIndicesConfig)
    capital_flow: CapitalFlowConfig = Field(default_factory=CapitalFlowConfig)
    mom_index: MomIndexConfig = Field(default_factory=MomIndexConfig)
    portfolio: PortfolioConfig = Field(default_factory=PortfolioConfig)
    llm: LlmConfig = Field(default_factory=LlmConfig)

    @property
    def database_url(self) -> str:
        if self.database.mode == "mysql":
            if not self.database.mysql_url:
                raise RuntimeError("当前选择 MySQL，但未配置 mysql_url")
            return self.database.mysql_url
        sqlite_path = Path(self.database.sqlite_path)
        if not sqlite_path.is_absolute():
            sqlite_path = APP_ROOT / sqlite_path
        sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{sqlite_path.as_posix()}"


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _configured_paths() -> tuple[Path, Path]:
    configured = Path(os.environ.get("XIAOXIE3_CONFIG", CONFIG_DIR / "config.local.json"))
    read_path = configured if configured.exists() else CONFIG_DIR / "config.example.json"
    write_path = configured if configured.name != "config.example.json" else CONFIG_DIR / "config.local.json"
    return read_path, write_path


def get_writable_config_path() -> Path:
    _read_path, write_path = _configured_paths()
    return write_path


def update_local_config(updates: dict[str, Any]) -> Path:
    read_path, write_path = _configured_paths()
    raw = _load_json(read_path)
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(raw.get(key), dict):
            raw[key].update(value)
        else:
            raw[key] = value
    write_path.parent.mkdir(parents=True, exist_ok=True)
    write_path.write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding="utf-8")
    get_settings.cache_clear()
    return write_path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    config_path, _write_path = _configured_paths()
    env_override = {
        "database": {
            "mode": os.environ.get("XIAOXIE3_DB_MODE") or None,
            "sqlite_path": os.environ.get("XIAOXIE3_SQLITE_PATH") or None,
            "mysql_url": os.environ.get("XIAOXIE3_MYSQL_URL") or None,
        },
        "llm": {
            "base_url": os.environ.get("XIAOXIE3_LLM_BASE_URL") or None,
            "api_key": os.environ.get("XIAOXIE3_LLM_API_KEY") or None,
            "model": os.environ.get("XIAOXIE3_LLM_MODEL") or None,
            "api_mode": os.environ.get("XIAOXIE3_LLM_API_MODE") or None,
            "news_limit": os.environ.get("XIAOXIE3_LLM_NEWS_LIMIT") or None,
            "news_concurrency": os.environ.get("XIAOXIE3_LLM_NEWS_CONCURRENCY") or None,
            "news_min_priority": os.environ.get("XIAOXIE3_LLM_NEWS_MIN_PRIORITY") or None,
            "timeout_seconds": os.environ.get("XIAOXIE3_LLM_TIMEOUT") or None,
        },
        "news": {
            "sync_interval_seconds": os.environ.get("XIAOXIE3_NEWS_SYNC_INTERVAL_SECONDS") or None,
            "high_priority_threshold": os.environ.get("XIAOXIE3_NEWS_HIGH_PRIORITY_THRESHOLD") or None,
            "confirm_priority_threshold": os.environ.get("XIAOXIE3_NEWS_CONFIRM_PRIORITY_THRESHOLD") or None,
        },
        "vocechat": {
            "enabled": os.environ.get("XIAOXIE3_VOCECHAT_ENABLED") or None,
            "base_url": os.environ.get("XIAOXIE3_VOCECHAT_BASE_URL") or None,
            "api_prefix": os.environ.get("XIAOXIE3_VOCECHAT_API_PREFIX") or None,
            "api_key": os.environ.get("XIAOXIE3_VOCECHAT_API_KEY") or None,
            "group_id": os.environ.get("XIAOXIE3_VOCECHAT_GROUP_ID") or None,
            "push_time": os.environ.get("XIAOXIE3_VOCECHAT_PUSH_TIME") or None,
            "push_times": os.environ.get("XIAOXIE3_VOCECHAT_PUSH_TIMES") or None,
            "timeout_seconds": os.environ.get("XIAOXIE3_VOCECHAT_TIMEOUT_SECONDS") or None,
            "retry_count": os.environ.get("XIAOXIE3_VOCECHAT_RETRY_COUNT") or None,
            "retry_delay_seconds": os.environ.get("XIAOXIE3_VOCECHAT_RETRY_DELAY_SECONDS") or None,
            "summary_source": os.environ.get("XIAOXIE3_VOCECHAT_SUMMARY_SOURCE") or None,
            "include_report_link": os.environ.get("XIAOXIE3_VOCECHAT_INCLUDE_REPORT_LINK") or None,
        },
        "homepage_refresh": {
            "index_seconds": os.environ.get("XIAOXIE3_HOMEPAGE_INDEX_REFRESH_SECONDS") or None,
            "breadth_seconds": os.environ.get("XIAOXIE3_HOMEPAGE_BREADTH_REFRESH_SECONDS") or None,
            "emotion_seconds": os.environ.get("XIAOXIE3_HOMEPAGE_EMOTION_REFRESH_SECONDS") or None,
        },
        "homepage_board_indices": {
            "selected_codes": os.environ.get("XIAOXIE3_HOMEPAGE_BOARD_INDEX_CODES") or None,
            "heat_refresh_seconds": os.environ.get("XIAOXIE3_HOMEPAGE_BOARD_HEAT_REFRESH_SECONDS") or None,
            "display_limit": os.environ.get("XIAOXIE3_HOMEPAGE_BOARD_DISPLAY_LIMIT") or None,
        },
        "portfolio": {
            "own_capital_position": os.environ.get("XIAOXIE3_PORTFOLIO_OWN_CAPITAL_POSITION") or None,
            "financing_position": os.environ.get("XIAOXIE3_PORTFOLIO_FINANCING_POSITION") or None,
        },
        "mom_index": {
            "eastmoney_min_interval_seconds": os.environ.get("XIAOXIE3_MOM_EASTMONEY_MIN_INTERVAL_SECONDS") or None,
            "eastmoney_timeout_seconds": os.environ.get("XIAOXIE3_MOM_EASTMONEY_TIMEOUT_SECONDS") or None,
            "eastmoney_source_cooldown_seconds": os.environ.get("XIAOXIE3_MOM_EASTMONEY_SOURCE_COOLDOWN_SECONDS") or None,
            "auto_recovery_enabled": os.environ.get("XIAOXIE3_MOM_AUTO_RECOVERY_ENABLED") or None,
            "auto_recovery_cooldown_minutes": os.environ.get("XIAOXIE3_MOM_AUTO_RECOVERY_COOLDOWN_MINUTES") or None,
            "auto_recovery_max_cooldown_minutes": os.environ.get("XIAOXIE3_MOM_AUTO_RECOVERY_MAX_COOLDOWN_MINUTES") or None,
            "auto_recovery_max_sources_per_topic": os.environ.get("XIAOXIE3_MOM_AUTO_RECOVERY_MAX_SOURCES_PER_TOPIC") or None,
            "recovery_probe_only": os.environ.get("XIAOXIE3_MOM_RECOVERY_PROBE_ONLY") or None,
            "recovery_probe_page_size": os.environ.get("XIAOXIE3_MOM_RECOVERY_PROBE_PAGE_SIZE") or None,
            "quiet_hours_enabled": os.environ.get("XIAOXIE3_MOM_QUIET_HOURS_ENABLED") or None,
            "quiet_start_hour": os.environ.get("XIAOXIE3_MOM_QUIET_START_HOUR") or None,
            "quiet_end_hour": os.environ.get("XIAOXIE3_MOM_QUIET_END_HOUR") or None,
            "topic_gap_base_seconds": os.environ.get("XIAOXIE3_MOM_TOPIC_GAP_BASE_SECONDS") or None,
            "topic_gap_per_topic_seconds": os.environ.get("XIAOXIE3_MOM_TOPIC_GAP_PER_TOPIC_SECONDS") or None,
            "topic_gap_max_seconds": os.environ.get("XIAOXIE3_MOM_TOPIC_GAP_MAX_SECONDS") or None,
            "source_gap_base_seconds": os.environ.get("XIAOXIE3_MOM_SOURCE_GAP_BASE_SECONDS") or None,
            "source_gap_per_topic_seconds": os.environ.get("XIAOXIE3_MOM_SOURCE_GAP_PER_TOPIC_SECONDS") or None,
            "source_gap_per_source_seconds": os.environ.get("XIAOXIE3_MOM_SOURCE_GAP_PER_SOURCE_SECONDS") or None,
            "source_gap_max_seconds": os.environ.get("XIAOXIE3_MOM_SOURCE_GAP_MAX_SECONDS") or None,
            "collect_initial_list_pages": os.environ.get("XIAOXIE3_MOM_COLLECT_INITIAL_LIST_PAGES") or None,
            "collect_incremental_list_pages": os.environ.get("XIAOXIE3_MOM_COLLECT_INCREMENTAL_LIST_PAGES") or None,
            "collect_list_page_size": os.environ.get("XIAOXIE3_MOM_COLLECT_LIST_PAGE_SIZE") or None,
            "max_detail_posts_per_source_per_run": os.environ.get("XIAOXIE3_MOM_MAX_DETAIL_POSTS_PER_SOURCE_PER_RUN") or None,
            "max_comment_posts_per_source_per_run": os.environ.get("XIAOXIE3_MOM_MAX_COMMENT_POSTS_PER_SOURCE_PER_RUN") or None,
            "max_comments_per_post_per_run": os.environ.get("XIAOXIE3_MOM_MAX_COMMENTS_PER_POST_PER_RUN") or None,
            "request_jitter_min_seconds": os.environ.get("XIAOXIE3_MOM_REQUEST_JITTER_MIN_SECONDS") or None,
            "request_jitter_max_seconds": os.environ.get("XIAOXIE3_MOM_REQUEST_JITTER_MAX_SECONDS") or None,
            "burst_pause_every_requests": os.environ.get("XIAOXIE3_MOM_BURST_PAUSE_EVERY_REQUESTS") or None,
            "burst_pause_min_seconds": os.environ.get("XIAOXIE3_MOM_BURST_PAUSE_MIN_SECONDS") or None,
            "burst_pause_max_seconds": os.environ.get("XIAOXIE3_MOM_BURST_PAUSE_MAX_SECONDS") or None,
            "major_pause_every_requests": os.environ.get("XIAOXIE3_MOM_MAJOR_PAUSE_EVERY_REQUESTS") or None,
            "major_pause_min_seconds": os.environ.get("XIAOXIE3_MOM_MAJOR_PAUSE_MIN_SECONDS") or None,
            "major_pause_max_seconds": os.environ.get("XIAOXIE3_MOM_MAJOR_PAUSE_MAX_SECONDS") or None,
            "human_jitter_min_seconds": os.environ.get("XIAOXIE3_MOM_HUMAN_JITTER_MIN_SECONDS") or None,
            "human_jitter_max_seconds": os.environ.get("XIAOXIE3_MOM_HUMAN_JITTER_MAX_SECONDS") or None,
            "human_pause_probability": os.environ.get("XIAOXIE3_MOM_HUMAN_PAUSE_PROBABILITY") or None,
            "human_pause_min_seconds": os.environ.get("XIAOXIE3_MOM_HUMAN_PAUSE_MIN_SECONDS") or None,
            "human_pause_max_seconds": os.environ.get("XIAOXIE3_MOM_HUMAN_PAUSE_MAX_SECONDS") or None,
        },
    }
    raw = _load_json(config_path)
    database_raw = {k: v for k, v in env_override["database"].items() if v}
    if database_raw:
        raw.setdefault("database", {}).update(database_raw)
    llm_raw = {k: v for k, v in env_override["llm"].items() if v}
    if llm_raw:
        raw.setdefault("llm", {}).update(llm_raw)
    news_raw = {k: v for k, v in env_override["news"].items() if v}
    if news_raw:
        raw.setdefault("news", {}).update(news_raw)
    vocechat_raw = {}
    for key, value in env_override["vocechat"].items():
        if value is None:
            continue
        if key == "push_times":
            vocechat_raw[key] = [item.strip() for item in str(value).split(",") if item.strip()]
        else:
            vocechat_raw[key] = value
    if vocechat_raw:
        raw.setdefault("vocechat", {}).update(vocechat_raw)
    homepage_refresh_raw = {k: v for k, v in env_override["homepage_refresh"].items() if v}
    if homepage_refresh_raw:
        raw.setdefault("homepage_refresh", {}).update(homepage_refresh_raw)
    homepage_board_indices_raw = {}
    for key, value in env_override["homepage_board_indices"].items():
        if not value:
            continue
        if key == "selected_codes":
            homepage_board_indices_raw[key] = [item.strip() for item in str(value).split(",") if item.strip()]
        else:
            homepage_board_indices_raw[key] = value
    if homepage_board_indices_raw:
        raw.setdefault("homepage_board_indices", {}).update(homepage_board_indices_raw)
    portfolio_raw = {k: v for k, v in env_override["portfolio"].items() if v is not None}
    if portfolio_raw:
        raw.setdefault("portfolio", {}).update(portfolio_raw)
    mom_index_raw = {k: v for k, v in env_override["mom_index"].items() if v is not None}
    if mom_index_raw:
        raw.setdefault("mom_index", {}).update(mom_index_raw)
    return Settings.model_validate(raw)
