from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import time
from contextlib import asynccontextmanager
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from .board_indices import list_available_board_indices, save_selected_board_indices
from .capital_flow import (
    capital_flow_constituents,
    capital_flow_history,
    capital_flow_settings,
    capital_flow_snapshot,
    capital_flow_stock,
    collect_capital_flow,
    latest_capital_flow,
    list_capital_flow_dates,
    start_capital_flow_collector,
    stop_capital_flow_collector,
    update_capital_flow_settings,
)
from .config import get_settings
from .contracts import (
    CrowdingHistoryResponse,
    CrowdingOverview,
    CrowdingWatchlistResponse,
    CrowdingWatchlistUpdate,
    ThemeCalendarResponse,
    HomepageBoardIndexSettings,
    HomepageBoardIndexUpdateRequest,
    DataAuditItem,
    DataAuditProbeResult,
    EmotionBoardSnapshot,
    EmotionTrendStage,
    EmotionTimelinePoint,
    HealthStatus,
    HomepageDashboardSummary,
    HomepageRefreshSettings,
    CapitalFlowHistoryResponse,
    CapitalFlowConstituentsResponse,
    CapitalFlowLatestResponse,
    CapitalFlowSettingsResponse,
    CapitalFlowSettingsUpdate,
    CapitalFlowStockResponse,
    MarketHeatmap,
    MarketMonitorOverview,
    MarketRiskOpportunitySnapshot,
    MarketEventCalendarResponse,
    NewsEvent,
    NewsEventDetail,
    NewsEventMarkRequest,
    NewsRadarEvent,
    NewsRadarResponse,
    NotificationItem,
    StrategyReportDetail,
    StrategyReportIndex,
    TradingModelDocument,
    SchedulerConfigUpdate,
    TaskScheduleUpdate,
    StockMonitorCreate,
    StockMonitorResponse,
    StockMonitorUpdate,
)
from .data_audit import list_data_audit_items, run_data_audit_probe
from .data_sources import DataResult, get_data_source_router
from .homepage_dashboard import get_homepage_dashboard_summary
from .legacy_intraday import load_intraday_t_overview
from .market_emotion import list_emotion_boards, list_emotion_timeline, refresh_current_emotion_if_due
from .market_heatmap import (
    get_market_heatmap,
    list_heatmap_replay_dates,
    list_heatmap_replay_timeline,
    load_heatmap_replay_snapshot,
    load_latest_heatmap_replay_snapshot,
)
from .market_monitor import (
    get_current_composite_emotion_timeline,
    get_emotion_trend_stage,
    get_market_monitor_overview,
    get_market_monitor_overview_fast,
)
from .market_crowding import (
    get_crowding_history,
    get_crowding_overview,
    refresh_market_crowding,
    update_crowding_watchlist,
    refresh_crowding_watchlist,
)
from .theme_leadership import get_theme_calendar
from .market_events import load_market_event_calendar, refresh_market_event_candidates
from .mom_index.router import router as mom_index_router
from .news_intelligence import list_news_events
from .news_radar import enrich_news_event, get_news_event_detail, get_news_radar, mark_news_event, sync_news_radar
from .notifications import create_notification
from .paths import APP_ROOT, REPO_ROOT, SKILL_ROOT, STOCK_POOL, TOKEN_FILE
from .reports import get_strategy_report_detail, list_strategy_reports
from .trading_models import load_trading_model_document, open_trading_model_document
from .realtime import get_market_overview
from .repository import WorkbenchRepository
from .skill_graph import build_skill_graph_cached, build_skill_graph_cached_version
from .task_center import list_tasks
from .scheduler import (
    effective_tasks,
    run_manual_task,
    set_scheduler_enabled,
    set_windows_task_enabled,
    stop_current_task,
    sync_windows_schedule,
    task_center_compact_status,
    task_center_status,
    tick as scheduler_tick,
    update_scheduler,
    update_task_schedule,
    windows_task_state,
)
from .trade_import import ImportPreview, parse_trade_text
from .contracts import TradeAction
from .stock_monitor import (
    acknowledge_stock_monitor_alert,
    add_stock_monitor,
    delete_stock_monitor,
    list_stock_monitors,
    refresh_stock_monitors,
    update_stock_monitor,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    start_capital_flow_collector()
    try:
        yield
    finally:
        await stop_capital_flow_collector()


app = FastAPI(title="小蟹 3.0 信息驾驶舱", version="0.1.0", lifespan=lifespan)
logger = logging.getLogger(__name__)
app.include_router(mom_index_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:5174",
        "http://localhost:5174",
        "http://127.0.0.1:5175",
        "http://localhost:5175",
        "http://127.0.0.1:8130",
        "http://127.0.0.1:8131",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def log_backend_update(request: Request, call_next):
    if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
        return await call_next(request)

    started = time.perf_counter()
    operation = f"{request.method} {request.url.path}"
    try:
        response = await call_next(request)
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000)
        logger.error("后端更新操作失败：%s，异常：%s，耗时 %d 毫秒", operation, type(exc).__name__, elapsed_ms)
        raise

    elapsed_ms = round((time.perf_counter() - started) * 1000)
    message = "后端更新操作完成：%s，状态码 %d，耗时 %d 毫秒"
    if response.status_code >= 500:
        logger.error(message, operation, response.status_code, elapsed_ms)
    elif response.status_code >= 400:
        logger.warning(message, operation, response.status_code, elapsed_ms)
    else:
        logger.info(message, operation, response.status_code, elapsed_ms)
    return response


def render_health_html(status: HealthStatus) -> str:
    warning_items = "".join(f"<li>{escape(item)}</li>" for item in status.warnings) or "<li>无</li>"
    token_text = "存在" if status.token_exists else "缺失"
    stock_pool_text = "存在" if status.stock_pool_exists else "缺失"
    return f"""<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>小蟹 3.0 健康检查</title>
    <style>
      :root {{
        --ink: #151515;
        --blue: #416df4;
        --yellow: #ffdc55;
        --mint: #72e2c4;
        --orange: #ff8a36;
        --paper: #fffef7;
      }}
      * {{ box-sizing: border-box; }}
      body {{
        margin: 0;
        min-height: 100vh;
        color: var(--ink);
        font-family: "Microsoft YaHei UI", "Microsoft YaHei", sans-serif;
        background:
          radial-gradient(circle at 12px 12px, rgba(21, 21, 21, 0.08) 0 5px, transparent 6px) 0 0 / 32px 32px,
          linear-gradient(135deg, var(--mint), #ffe18a);
      }}
      main {{
        max-width: 1120px;
        margin: 0 auto;
        padding: 40px 24px 56px;
      }}
      .hero, .panel {{
        border: 5px solid var(--ink);
        border-radius: 20px;
        box-shadow: 8px 8px 0 var(--ink);
      }}
      .hero {{
        background: var(--blue);
        color: white;
        padding: 28px;
      }}
      .tag {{
        display: inline-block;
        border: 3px solid var(--ink);
        border-radius: 999px;
        background: var(--yellow);
        color: var(--ink);
        padding: 8px 14px;
        font-weight: 900;
      }}
      h1 {{
        margin: 18px 0 10px;
        font-size: 52px;
        line-height: 1.05;
      }}
      p {{
        margin: 0;
        font-size: 18px;
        line-height: 1.7;
        font-weight: 700;
      }}
      .grid {{
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 24px;
        margin-top: 28px;
      }}
      .panel {{
        background: var(--paper);
        padding: 24px;
      }}
      .status {{
        display: inline-flex;
        align-items: center;
        gap: 8px;
        border: 3px solid var(--ink);
        border-radius: 999px;
        background: white;
        padding: 8px 14px;
        font-weight: 900;
      }}
      .metrics {{
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 12px;
        margin-top: 18px;
      }}
      .metric {{
        border: 3px solid var(--ink);
        border-radius: 14px;
        background: white;
        padding: 14px;
      }}
      .metric span {{
        display: block;
        color: #4f5667;
        font-size: 14px;
        font-weight: 800;
      }}
      .metric strong {{
        display: block;
        margin-top: 8px;
        font-size: 22px;
      }}
      code {{
        display: block;
        margin-top: 12px;
        border: 3px solid var(--ink);
        border-radius: 12px;
        background: #151515;
        color: #ffdc55;
        padding: 14px;
        white-space: pre-wrap;
        word-break: break-word;
      }}
      ul {{
        margin: 12px 0 0;
        padding-left: 20px;
      }}
      li {{
        margin: 6px 0;
        line-height: 1.6;
        font-weight: 700;
      }}
      .actions {{
        display: flex;
        flex-wrap: wrap;
        gap: 12px;
        margin-top: 18px;
      }}
      a {{
        display: inline-block;
        border: 3px solid var(--ink);
        border-radius: 12px;
        background: var(--orange);
        color: var(--ink);
        padding: 12px 16px;
        font-weight: 900;
        text-decoration: none;
        box-shadow: 4px 4px 0 var(--ink);
      }}
      @media (max-width: 860px) {{
        .grid, .metrics {{
          grid-template-columns: 1fr;
        }}
        h1 {{
          font-size: 40px;
        }}
      }}
    </style>
  </head>
  <body>
    <main>
      <section class="hero">
        <span class="tag">小蟹 3.0</span>
        <h1>后端健康检查</h1>
        <p>这是给浏览器查看的健康页。原始 JSON 仍保留在 <code>/api/health</code>，供前端和脚本调用。</p>
      </section>
      <div class="grid">
        <section class="panel">
          <div class="status">当前状态：{escape(status.status)}</div>
          <div class="metrics">
            <div class="metric"><span>数据库模式</span><strong>{escape(status.database_mode)}</strong></div>
            <div class="metric"><span>Skill 数量</span><strong>{status.skill_count}</strong></div>
            <div class="metric"><span>任务数量</span><strong>{status.task_count}</strong></div>
            <div class="metric"><span>股票池</span><strong>{stock_pool_text}</strong></div>
            <div class="metric"><span>Token</span><strong>{token_text}</strong></div>
            <div class="metric"><span>仓库根目录</span><strong>{escape(status.repo_root)}</strong></div>
          </div>
        </section>
        <section class="panel">
          <strong>数据库连接</strong>
          <code>{escape(status.database_url_masked)}</code>
          <strong>警告</strong>
          <ul>{warning_items}</ul>
          <div class="actions">
            <a href="xiaoxie3://launch">打开 3.0 工作台</a>
            <a href="/api/health">查看原始 JSON</a>
          </div>
        </section>
      </div>
    </main>
  </body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def root_page():
    return HTMLResponse(
        """
<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8" />
    <meta http-equiv="refresh" content="0; url=/health" />
    <title>小蟹 3.0 后端入口</title>
  </head>
  <body>正在跳转到健康页...</body>
</html>
"""
    )


@app.get("/health", response_class=HTMLResponse)
def health_page():
    return HTMLResponse(render_health_html(health()))


@app.get("/api/health", response_model=HealthStatus)
def health() -> HealthStatus:
    settings = get_settings()
    skill_count = len([p for p in SKILL_ROOT.iterdir() if p.is_dir() and not p.name.startswith("_")]) if SKILL_ROOT.exists() else 0
    warnings: list[str] = []
    if not TOKEN_FILE.exists():
        warnings.append("未找到 token.json，实时数据源将不可用")
    if not STOCK_POOL.exists():
        warnings.append("未找到 review_stock_pool.xlsx，持仓和关注池不可用")
    masked_url = settings.database_url
    if settings.database.mode == "mysql" and "@" in masked_url:
        prefix, suffix = masked_url.rsplit("@", 1)
        masked_url = f"{prefix.split(':', 1)[0]}:***@{suffix}"
    return HealthStatus(
        status="正常" if not warnings else "部分可用",
        repo_root=str(REPO_ROOT),
        database_mode=settings.database.mode,
        database_url_masked=masked_url,
        stock_pool_exists=STOCK_POOL.exists(),
        token_exists=TOKEN_FILE.exists(),
        skill_count=skill_count,
        task_count=len(list_tasks()),
        warnings=warnings,
    )


@app.get("/api/settings/homepage-refresh", response_model=HomepageRefreshSettings)
def homepage_refresh_settings() -> HomepageRefreshSettings:
    refresh = get_settings().homepage_refresh
    poll_seconds = max(5, min(refresh.index_seconds, refresh.breadth_seconds, refresh.emotion_seconds))
    return HomepageRefreshSettings(
        index_seconds=refresh.index_seconds,
        breadth_seconds=refresh.breadth_seconds,
        emotion_seconds=refresh.emotion_seconds,
        market_monitor_poll_seconds=poll_seconds,
    )


@app.get("/api/settings/homepage-board-indices", response_model=HomepageBoardIndexSettings)
def homepage_board_index_settings() -> HomepageBoardIndexSettings:
    return list_available_board_indices()


@app.patch("/api/settings/homepage-board-indices", response_model=HomepageBoardIndexSettings)
def update_homepage_board_index_settings(payload: HomepageBoardIndexUpdateRequest) -> HomepageBoardIndexSettings:
    return save_selected_board_indices(payload.selected_codes)


@app.get("/api/settings/capital-flow", response_model=CapitalFlowSettingsResponse)
def get_capital_flow_settings() -> CapitalFlowSettingsResponse:
    return capital_flow_settings()


@app.patch("/api/settings/capital-flow", response_model=CapitalFlowSettingsResponse)
def patch_capital_flow_settings(payload: CapitalFlowSettingsUpdate) -> CapitalFlowSettingsResponse:
    return update_capital_flow_settings(payload.refresh_interval_seconds)


@app.post("/api/capital-flow/refresh")
async def refresh_capital_flow() -> dict:
    return await asyncio.to_thread(collect_capital_flow, force=True)


@app.get("/api/capital-flow/latest", response_model=CapitalFlowLatestResponse)
def get_latest_capital_flow(category: Literal["industry", "subindustry"] = "industry") -> CapitalFlowLatestResponse:
    return latest_capital_flow(category)


@app.get("/api/capital-flow/dates", response_model=list[str])
def get_capital_flow_dates() -> list[str]:
    return list_capital_flow_dates()


@app.get("/api/capital-flow/history", response_model=CapitalFlowHistoryResponse)
def get_capital_flow_history(
    date: str,
    category: Literal["industry", "subindustry"] = "industry",
    board_codes: str = "",
) -> CapitalFlowHistoryResponse:
    codes = list(dict.fromkeys(item.strip() for item in board_codes.split(",") if item.strip()))[:20]
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="日期格式必须为 YYYY-MM-DD") from exc
    return capital_flow_history(date, category, codes or None)


@app.get("/api/capital-flow/stock", response_model=CapitalFlowStockResponse)
def get_capital_flow_stock(
    category: Literal["industry", "subindustry"] = "industry",
    date: str = "",
    window_days: int = 120,
    limit: int = 200,
) -> CapitalFlowStockResponse:
    try:
        return capital_flow_stock(category, end_date=date or None, window_days=window_days, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/capital-flow/constituents", response_model=CapitalFlowConstituentsResponse)
def get_capital_flow_constituents(
    category: Literal["industry", "subindustry"] = "industry",
    board_code: str = "",
) -> CapitalFlowConstituentsResponse:
    if not board_code.strip():
        raise HTTPException(status_code=400, detail="缺少板块代码")
    return capital_flow_constituents(category, board_code)


@app.get("/api/capital-flow/snapshot", response_model=CapitalFlowLatestResponse)
def get_capital_flow_snapshot(
    date: str,
    time: str,
    category: Literal["industry", "subindustry"] = "industry",
) -> CapitalFlowLatestResponse:
    try:
        snapshot = capital_flow_snapshot(date, category, time)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="日期格式必须为 YYYY-MM-DD") from exc
    if snapshot is None:
        raise HTTPException(status_code=404, detail="该时刻没有可用资金流快照")
    return snapshot


@app.get("/api/homepage/dashboard", response_model=HomepageDashboardSummary)
def homepage_dashboard() -> HomepageDashboardSummary:
    return get_homepage_dashboard_summary()


@app.get("/api/data-audit", response_model=list[DataAuditItem])
def data_audit() -> list[DataAuditItem]:
    return list_data_audit_items()


@app.post("/api/data-audit/probe", response_model=list[DataAuditProbeResult])
def data_audit_probe(payload: dict | None = None) -> list[DataAuditProbeResult]:
    data_id = str((payload or {}).get("data_id") or "").strip() or None
    try:
        return run_data_audit_probe(data_id=data_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/data-sources/{data_id}", response_model=DataResult)
def data_source(data_id: str, request: Request) -> DataResult:
    params = dict(request.query_params)
    result = get_data_source_router().get(data_id, params)
    if result.status == "不支持":
        raise HTTPException(status_code=404, detail=result.message)
    return result


@app.get("/api/news/timeline", response_model=list[NewsEvent])
def news_timeline(
    limit: int = 80,
    type: str | None = None,
    sentiment: str | None = None,
    scope: str | None = None,
    confidence: str | None = None,
    refresh_key: str | None = None,
) -> list[NewsEvent]:
    _ = refresh_key
    return list_news_events(limit=limit, type_filter=type, sentiment=sentiment, scope=scope, confidence=confidence)


@app.get("/api/market-events", response_model=MarketEventCalendarResponse)
def market_events(as_of: str | None = None) -> MarketEventCalendarResponse:
    try:
        return load_market_event_calendar(as_of=as_of)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=f"市场事件日历不可用：{type(exc).__name__}") from exc


@app.post("/api/market-events/refresh", response_model=MarketEventCalendarResponse)
def refresh_market_events() -> MarketEventCalendarResponse:
    try:
        refresh_market_event_candidates(force_news_sync=True)
        return load_market_event_calendar()
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=f"市场事件刷新失败：{type(exc).__name__}") from exc


@app.get("/api/news/radar", response_model=NewsRadarResponse)
def news_radar(
    limit: int = 120,
    offset: int = 0,
    type: str | None = None,
    sentiment: str | None = None,
    scope: str | None = None,
    confidence: str | None = None,
    priority: str | None = None,
    q: str | None = None,
    sort: str = "smart",
    include_ignored: bool = False,
    refresh_key: str | None = None,
) -> NewsRadarResponse:
    _ = refresh_key
    return get_news_radar(
        limit=limit,
        offset=offset,
        type_filter=type,
        sentiment=sentiment,
        scope=scope,
        confidence=confidence,
        priority=priority,
        query_text=q,
        sort=sort,
        include_ignored=include_ignored,
        force_no_sync=True,
    )


@app.get("/api/news/events/{event_id}", response_model=NewsEventDetail)
def news_event_detail(event_id: str) -> NewsEventDetail:
    detail = get_news_event_detail(event_id)
    if not detail:
        raise HTTPException(status_code=404, detail="news_event_not_found")
    return detail


@app.patch("/api/news/events/{event_id}/mark", response_model=NewsRadarEvent)
def news_event_mark(event_id: str, payload: NewsEventMarkRequest) -> NewsRadarEvent:
    event = mark_news_event(event_id, ignored=payload.ignored, starred=payload.starred)
    if not event:
        raise HTTPException(status_code=404, detail="news_event_not_found")
    return event


@app.post("/api/news/events/{event_id}/enrich", response_model=NewsRadarEvent)
def news_event_enrich(event_id: str) -> NewsRadarEvent:
    event = enrich_news_event(event_id)
    if not event:
        raise HTTPException(status_code=404, detail="news_event_not_found")
    return event


@app.post("/api/news/sync", response_model=NewsRadarResponse)
def news_sync(force: bool = False) -> NewsRadarResponse:
    return sync_news_radar(force=force, use_llm=False)


@app.get("/api/tasks")
def tasks():
    return effective_tasks()


@app.post("/api/tasks/{task_id}/run")
def run_task_endpoint(task_id: str, include_dependencies: bool = True, force: bool = False):
    try:
        return run_manual_task(task_id, include_dependencies=include_dependencies, force=force)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/task-center")
def task_center(date: str | None = None, compact: bool = False):
    if compact:
        return task_center_compact_status(date)
    return task_center_status(date)


@app.put("/api/task-center/config")
def task_center_config(payload: SchedulerConfigUpdate):
    try:
        config = update_scheduler(payload)
        windows = sync_windows_schedule(update_only=True) if payload.poll_interval_minutes is not None else None
        if payload.enabled is not None:
            windows = set_windows_task_enabled(payload.enabled)
        return {"config": config, "windows": windows}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/task-center/start")
def task_center_start():
    config = set_scheduler_enabled(True)
    windows = sync_windows_schedule(update_only=False) if windows_task_state() == "未安装" else set_windows_task_enabled(True)
    return {"config": config, "windows": windows}


@app.post("/api/task-center/pause")
def task_center_pause():
    config = set_scheduler_enabled(False)
    return {"config": config, "windows": {"ok": True, "message": "自动调度已暂停，Windows 唤醒任务保持安装"}}


@app.post("/api/task-center/stop")
def task_center_stop():
    stopped = stop_current_task()
    config = set_scheduler_enabled(False)
    windows = set_windows_task_enabled(False)
    return {"stopped_current": stopped, "config": config, "windows": windows}


@app.post("/api/task-center/tick")
def task_center_tick(force: bool = True):
    return scheduler_tick(force=force)


@app.put("/api/tasks/{task_id}/schedule")
def task_schedule(task_id: str, payload: TaskScheduleUpdate):
    try:
        return update_task_schedule(task_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, AttributeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/tasks/{task_id}/enable")
def task_enable(task_id: str):
    return update_task_schedule(task_id, TaskScheduleUpdate(enabled=True))


@app.post("/api/tasks/{task_id}/disable")
def task_disable(task_id: str):
    return update_task_schedule(task_id, TaskScheduleUpdate(enabled=False))


@app.post("/api/tasks/{task_id}/stop")
def task_stop(task_id: str):
    if not stop_current_task(task_id):
        raise HTTPException(status_code=409, detail="该任务当前没有运行实例")
    return {"ok": True, "task_id": task_id}


@app.get("/api/runs")
def runs(limit: int = 100):
    return WorkbenchRepository().list_task_runs(limit=limit)


@app.get("/api/realtime/market")
def realtime_market():
    return get_market_overview()


@app.get("/api/realtime/market-monitor", response_model=MarketMonitorOverview)
def realtime_market_monitor(mode: str = "full") -> MarketMonitorOverview:
    if mode.strip().lower() in {"fast", "snapshot", "cached"}:
        return get_market_monitor_overview_fast()
    return get_market_monitor_overview()


@app.get("/api/market/risk-opportunity", response_model=MarketRiskOpportunitySnapshot)
def market_risk_opportunity() -> MarketRiskOpportunitySnapshot:
    snapshot = get_market_monitor_overview().risk_opportunity
    if snapshot is None:
        raise HTTPException(status_code=503, detail="风险机遇与仓位模型暂无可用数据")
    return snapshot


@app.get("/api/crowding/overview", response_model=CrowdingOverview)
def crowding_overview() -> CrowdingOverview:
    return CrowdingOverview.model_validate(get_crowding_overview())


@app.get("/api/crowding/history", response_model=CrowdingHistoryResponse)
def crowding_history(scope_type: str, scope_id: str, days: int = 60) -> CrowdingHistoryResponse:
    try:
        return CrowdingHistoryResponse.model_validate(get_crowding_history(scope_type, scope_id, days))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/theme-calendar", response_model=ThemeCalendarResponse)
def theme_calendar(days: int = 60, end_date: str | None = None) -> ThemeCalendarResponse:
    try:
        return ThemeCalendarResponse.model_validate(get_theme_calendar(days=days, end_date=end_date))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/crowding/watchlist", response_model=CrowdingWatchlistResponse)
def crowding_watchlist(payload: CrowdingWatchlistUpdate) -> CrowdingWatchlistResponse:
    try:
        return CrowdingWatchlistResponse.model_validate(update_crowding_watchlist(payload.codes))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/crowding/watchlist/refresh", response_model=CrowdingOverview)
def crowding_watchlist_refresh() -> CrowdingOverview:
    return CrowdingOverview.model_validate(refresh_crowding_watchlist())


@app.post("/api/crowding/refresh", response_model=CrowdingOverview)
def crowding_refresh() -> CrowdingOverview:
    return CrowdingOverview.model_validate(refresh_market_crowding("recalculate"))


@app.get("/api/realtime/heatmap", response_model=MarketHeatmap)
def realtime_heatmap(market: str = "全市场", period: str = "日内") -> MarketHeatmap:
    return get_market_heatmap(market=market, period=period)


@app.get("/api/heatmap/treemap", response_model=MarketHeatmap)
def heatmap_treemap(market: str = "全市场", period: str = "日内") -> MarketHeatmap:
    return get_market_heatmap(market=market, period=period)


@app.get("/api/heatmap/replay/dates")
def heatmap_replay_dates() -> list[str]:
    return list_heatmap_replay_dates()


@app.get("/api/heatmap/replay/timeline")
def heatmap_replay_timeline(date: str) -> list[dict]:
    return list_heatmap_replay_timeline(date)


@app.get("/api/heatmap/replay/snapshot", response_model=MarketHeatmap)
def heatmap_replay_snapshot(date: str, time: str) -> MarketHeatmap:
    snapshot = load_heatmap_replay_snapshot(date, time)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="热力图回放快照不存在")
    return snapshot


@app.get("/api/heatmap/replay/latest", response_model=MarketHeatmap)
def heatmap_replay_latest(date: str) -> MarketHeatmap:
    snapshot = load_latest_heatmap_replay_snapshot(date)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="热力图回放日期没有可用快照")
    return snapshot


@app.get("/api/emotion/timeline", response_model=list[EmotionTimelinePoint])
def emotion_timeline(start: str | None = None, end: str | None = None, refresh: bool = True) -> list[EmotionTimelinePoint]:
    if refresh:
        refresh_current_emotion_if_due()
    return list_emotion_timeline(start=start, end=end)


@app.get("/api/emotion/composite-timeline", response_model=list[EmotionTimelinePoint])
def emotion_composite_timeline(start: str | None = None, end: str | None = None, refresh: bool = True) -> list[EmotionTimelinePoint]:
    if refresh:
        refresh_current_emotion_if_due()
    return get_current_composite_emotion_timeline(start=start, end=end)


@app.get("/api/emotion/boards", response_model=list[EmotionBoardSnapshot])
def emotion_boards(start: str | None = None, end: str | None = None, limit: int = 120, refresh: bool = True) -> list[EmotionBoardSnapshot]:
    if refresh:
        refresh_current_emotion_if_due()
    safe_limit = max(0, min(limit, 300))
    return list_emotion_boards(start=start, end=end, limit=safe_limit)


@app.get("/api/emotion/trend-stage", response_model=EmotionTrendStage)
def emotion_trend_stage(end: str | None = None, refresh: bool = True) -> EmotionTrendStage:
    if refresh:
        refresh_current_emotion_if_due()
    return get_emotion_trend_stage(end=end)


@app.post("/api/emotion/refresh")
def emotion_refresh(payload: dict | None = None) -> dict:
    force = bool((payload or {}).get("force"))
    result = refresh_current_emotion_if_due(force=force)
    if not result.get("ok"):
        raise HTTPException(status_code=500, detail=result)
    return result


@app.get("/api/reports/strategy", response_model=StrategyReportIndex)
def strategy_reports(limit: int = 80, date: str | None = None) -> StrategyReportIndex:
    return list_strategy_reports(limit=limit, date_filter=date)


@app.get("/api/reports/strategy/detail", response_model=StrategyReportDetail)
def strategy_report_detail(report_id: str) -> StrategyReportDetail:
    try:
        return get_strategy_report_detail(report_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/trading-model", response_model=TradingModelDocument)
def trading_model_document() -> TradingModelDocument:
    return load_trading_model_document()


@app.post("/api/trading-model/open")
def open_trading_model() -> dict[str, object]:
    return open_trading_model_document()


@app.get("/api/realtime/intraday-t")
def intraday_t():
    return load_intraday_t_overview()


@app.get("/api/actions/cards")
def action_cards():
    cards = []
    cards.extend(get_market_overview().action_cards)
    cards.extend(load_intraday_t_overview().action_cards)
    return cards


@app.get("/api/skills/graph")
def skills_graph(refresh: bool = False):
    return build_skill_graph_cached(force=refresh)


@app.get("/api/skills/graph/version")
def skills_graph_version():
    return build_skill_graph_cached_version()


@app.post("/api/skills/open-file")
def open_skill_file(payload: dict):
    raw_path = str(payload.get("path", "")).strip()
    if not raw_path:
        raise HTTPException(status_code=400, detail="缺少 path")
    target = Path(raw_path)
    if not target.is_absolute():
        target = (APP_ROOT / raw_path).resolve()
    else:
        target = target.resolve()
    try:
        target.relative_to(APP_ROOT)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="只能打开仓库内文件") from exc
    if not target.exists():
        raise HTTPException(status_code=404, detail="文件不存在")
    if target.is_dir():
        os.startfile(str(target))  # type: ignore[attr-defined]
    else:
        try:
            subprocess.Popen(["code", "-g", str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            os.startfile(str(target))  # type: ignore[attr-defined]
    return {"ok": True, "path": str(target)}


@app.get("/api/notifications")
def notifications(limit: int = 100, include_acknowledged: bool = False):
    return WorkbenchRepository().list_notifications(limit=limit, include_acknowledged=include_acknowledged)


@app.post("/api/notifications")
def create_notification_endpoint(item: NotificationItem, desktop: bool = False):
    return create_notification(item, desktop=desktop)


@app.get("/api/stock-monitor", response_model=StockMonitorResponse)
def stock_monitor(refresh: bool = True) -> StockMonitorResponse:
    return list_stock_monitors(refresh=refresh)


@app.post("/api/stock-monitor", response_model=StockMonitorResponse)
def stock_monitor_add(payload: StockMonitorCreate) -> StockMonitorResponse:
    try:
        return add_stock_monitor(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/stock-monitor/{monitor_id}", response_model=StockMonitorResponse)
def stock_monitor_update(monitor_id: int, payload: StockMonitorUpdate) -> StockMonitorResponse:
    try:
        return update_stock_monitor(monitor_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="未找到该个股监控") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/stock-monitor/{monitor_id}")
def stock_monitor_delete(monitor_id: int) -> dict[str, bool]:
    try:
        delete_stock_monitor(monitor_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="未找到该个股监控") from exc
    return {"ok": True}


@app.post("/api/stock-monitor/refresh", response_model=StockMonitorResponse)
def stock_monitor_refresh() -> StockMonitorResponse:
    return refresh_stock_monitors()


@app.post("/api/stock-monitor/alerts/{alert_id}/ack")
def stock_monitor_alert_ack(alert_id: int) -> dict[str, bool]:
    if not acknowledge_stock_monitor_alert(alert_id):
        raise HTTPException(status_code=404, detail="未找到该个股监控提醒")
    return {"ok": True}


@app.post("/api/notifications/{notification_id}/ack")
def acknowledge_notification(notification_id: int):
    ok = WorkbenchRepository().acknowledge_notification(notification_id)
    if not ok:
        raise HTTPException(status_code=404, detail="未找到提醒")
    return {"ok": True}


@app.get("/api/trade-actions")
def trade_actions(limit: int = 200):
    return WorkbenchRepository().list_trade_actions(limit=limit)


@app.post("/api/trade-actions")
def create_trade_action(action: TradeAction):
    return WorkbenchRepository().save_trade_action(action)


@app.post("/api/trade-actions/import-text", response_model=ImportPreview)
def import_trade_text(payload: dict):
    text = str(payload.get("text", ""))
    default_date = payload.get("trade_date")
    return parse_trade_text(text, default_date=default_date)


@app.websocket("/ws/realtime")
async def websocket_realtime(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            await websocket.send_json(
                {
                    "type": "heartbeat",
                    "updated_at": datetime.now().isoformat(),
                    "market": get_market_overview().model_dump(mode="json"),
                }
            )
            await asyncio.sleep(3)
    except WebSocketDisconnect:
        return
