from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class DataState(str, Enum):
    available = "可用"
    fallback = "回退"
    partial = "部分可用"
    missing = "缺失"
    expired = "过期"
    unsupported = "不支持"
    failed = "获取失败"


class ActionLevel(str, Enum):
    forbidden = "禁止做"
    watch = "只观察"
    wait = "等确认"
    probe = "小仓试错"
    position = "持仓处理"
    execute = "正常执行"
    retreat = "风险撤退"


class Priority(str, Enum):
    high = "高"
    medium = "中"
    low = "低"


class DataBlockStatus(BaseModel):
    name: str
    state: DataState
    source: str
    data_date: str | None = None
    updated_at: datetime | None = None
    is_fallback: bool = False
    reason: str = ""
    confidence: Literal["高", "中", "低"] = "中"


class QuoteSnapshot(BaseModel):
    code: str
    name: str = ""
    latest: float | None = None
    change_pct: float | None = None
    volume: float | None = None
    amount: float | None = None
    vwap: float | None = None
    updated_at: datetime = Field(default_factory=datetime.now)
    source: str = "未接入"
    state: DataState = DataState.missing
    reason: str = "实时行情适配器尚未完成或当前无数据"


class TradeAction(BaseModel):
    trade_date: str
    trade_time: str | None = None
    code: str
    name: str = ""
    direction: Literal["买入", "卖出", "持有", "观察"]
    price: float
    shares: int
    account: str = ""
    source: str = "手动录入"
    note: str = ""
    created_at: datetime = Field(default_factory=datetime.now)


class ActionCard(BaseModel):
    id: str
    module: str
    title: str
    current_conclusion: str
    can_do: str
    should_do: str
    how_to_do: list[str] = Field(default_factory=list)
    position_suggestion: str = "只观察"
    trigger_conditions: list[str] = Field(default_factory=list)
    invalid_conditions: list[str] = Field(default_factory=list)
    next_check_time: str = ""
    confidence: Literal["高", "中", "低"] = "中"
    reasons: list[str] = Field(default_factory=list)
    action_level: ActionLevel = ActionLevel.watch
    updated_at: datetime = Field(default_factory=datetime.now)


class TaskDefinition(BaseModel):
    id: str
    name: str
    stage: str
    schedule_time: str
    description: str
    command_task: str | None = None
    enabled: bool = True
    dependencies: list[str] = Field(default_factory=list)
    schedule_mode: Literal["fixed", "interval", "manual"] = "fixed"
    interval_minutes: int | None = None
    active_window: str | None = None
    trading_days_only: bool = True
    weekdays: list[int] | None = Field(default=None, min_length=1, max_length=7)
    timeout_minutes: int | None = None
    catch_up_until: str = "23:59"
    allow_degraded_dependencies: bool = False
    allow_manual_run: bool = True


class TaskRun(BaseModel):
    id: int | None = None
    task_id: str
    task_name: str
    status: str
    started_at: datetime = Field(default_factory=datetime.now)
    finished_at: datetime | None = None
    message: str = ""
    output: str = ""


class TaskScheduleUpdate(BaseModel):
    enabled: bool | None = None
    schedule_mode: Literal["fixed", "interval", "manual"] | None = None
    schedule_time: str | None = None
    interval_minutes: int | None = Field(default=None, ge=1, le=1440)
    active_window: str | None = None
    timeout_minutes: int | None = Field(default=None, ge=1, le=240)
    trading_days_only: bool | None = None
    weekdays: list[int] | None = Field(default=None, min_length=1, max_length=7)


class SchedulerConfigUpdate(BaseModel):
    enabled: bool | None = None
    poll_interval_minutes: int | None = Field(default=None, ge=1, le=60)
    retry_delays_minutes: list[int] | None = None
    default_timeout_minutes: int | None = Field(default=None, ge=1, le=240)
    catch_up_enabled: bool | None = None


class NotificationItem(BaseModel):
    id: int | None = None
    priority: Priority
    category: str
    title: str
    body: str
    code: str | None = None
    action_level: ActionLevel = ActionLevel.watch
    reason: str = ""
    created_at: datetime = Field(default_factory=datetime.now)
    acknowledged: bool = False


class StockMonitorCreate(BaseModel):
    code: str = Field(min_length=6, max_length=6)
    tag: str = Field(default="", max_length=80)
    pressure_price: float | None = Field(default=None, gt=0)
    stop_price: float | None = Field(default=None, gt=0)
    enabled: bool = True


class StockMonitorUpdate(BaseModel):
    tag: str | None = Field(default=None, max_length=80)
    pressure_price: float | None = Field(default=None, gt=0)
    stop_price: float | None = Field(default=None, gt=0)
    enabled: bool | None = None


class StockMonitorAlert(BaseModel):
    id: int
    monitor_id: int
    code: str
    name: str = ""
    alert_type: Literal["突破压力位", "跌破支撑位", "跌破止损位", "对子数提醒"]
    trigger_field: str = ""
    trigger_basis: str = ""
    trigger_price: float | None = None
    title: str
    message: str
    created_at: datetime
    acknowledged: bool = False


class StockMonitorItem(BaseModel):
    id: int
    code: str
    name: str = ""
    tag: str = ""
    pressure_price: float | None = None
    stop_price: float | None = None
    enabled: bool = True
    latest: float | None = None
    previous_close: float | None = None
    open_price: float | None = None
    high_price: float | None = None
    low_price: float | None = None
    change_pct: float | None = None
    distance_to_pressure: float | None = None
    distance_to_pressure_pct: float | None = None
    distance_to_stop: float | None = None
    distance_to_stop_pct: float | None = None
    pressure_status: str = "未设置"
    stop_status: str = "未设置"
    pair_status: str = "数据不足"
    pair_fields: list[str] = Field(default_factory=list)
    data_status: str = "不可用"
    source: str = ""
    updated_at: datetime = Field(default_factory=datetime.now)
    warnings: list[str] = Field(default_factory=list)


class StockMonitorResponse(BaseModel):
    items: list[StockMonitorItem] = Field(default_factory=list)
    alerts: list[StockMonitorAlert] = Field(default_factory=list)
    updated_at: datetime = Field(default_factory=datetime.now)


class SkillNode(BaseModel):
    id: str
    label: str
    node_type: Literal["Skill", "脚本", "参考文档", "任务", "输出", "数据源"]
    path: str
    description: str = ""
    source_path: str = ""
    modified_at: datetime | None = None
    scan_status: Literal["正常", "缺失", "待补模板", "路径异常"] = "正常"
    template_missing: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    summary: str = ""
    inputs: list[str] = Field(default_factory=list)
    outputs: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    scenarios: list[str] = Field(default_factory=list)
    scripts: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)
    full_text: str = ""


class SkillEdge(BaseModel):
    id: str
    source: str
    target: str
    relation: Literal["读取", "调用", "生成", "依赖", "兜底", "渲染", "验证", "登记", "治理"]


class SkillValidationIssue(BaseModel):
    id: str
    severity: Literal["错误", "警告", "提示"]
    kind: Literal["断链", "重复引用", "无效路径", "孤儿Skill", "缺少模板字段"]
    node_id: str = ""
    path: str = ""
    message: str


class SkillGraph(BaseModel):
    nodes: list[SkillNode]
    edges: list[SkillEdge]
    graph_version: str = ""
    generated_at: datetime = Field(default_factory=datetime.now)
    warnings: list[str] = Field(default_factory=list)
    validation_issues: list[SkillValidationIssue] = Field(default_factory=list)


class SkillGraphVersion(BaseModel):
    graph_version: str
    generated_at: datetime = Field(default_factory=datetime.now)
    skill_count: int = 0
    warning_count: int = 0


class DataAuditItem(BaseModel):
    data_id: str
    category: str
    priority: Literal["高", "中", "低"] = "中"
    data_name: str
    primary_source: str
    fallback_sources: list[str]
    usage: str
    downstream_modules: list[str] = Field(default_factory=list)
    required_fields: list[str] = Field(default_factory=list)
    refresh_policy: str
    rate_limit_policy: str = ""
    probe_method: str = "人工确认"
    probe_status: Literal["可用", "部分可用", "不可用", "未验证", "缺凭证"] = "未验证"
    last_checked_at: datetime | None = None
    evidence_summary: str = ""
    owning_skill: str = "zhitu-market-data"
    stability: Literal["高", "中", "低", "待验证"]
    adapter_status: Literal["已接入", "待接入", "部分接入"]
    gap_rule: str


class DataAuditProbeResult(BaseModel):
    data_id: str
    data_name: str
    status: Literal["可用", "部分可用", "不可用", "未验证", "缺凭证"]
    source: str
    checked_at: datetime = Field(default_factory=datetime.now)
    message: str
    evidence_summary: str = ""
    field_status: list[str] = Field(default_factory=list)


class NewsAiReading(BaseModel):
    why_matters: str = ""
    watch_points: list[str] = Field(default_factory=list)
    risk: str = ""


class NewsEvent(BaseModel):
    id: str
    source: str = ""
    source_tier: Literal["A", "B", "C"] = "C"
    publish_time: str = ""
    title: str
    summary: str = ""
    url: str = ""
    type: Literal["宏观政策", "产业政策", "公司公告", "业绩财报", "市场异动", "题材催化", "海外映射", "风险事件", "资金机构", "交易日历"]
    scope: Literal["全市场", "指数", "行业", "个股", "海外", "未知"] = "未知"
    sentiment: Literal["利好", "利空", "中性", "分歧"] = "中性"
    horizon: Literal["短线催化", "中线逻辑", "长期趋势", "事件跟踪"] = "事件跟踪"
    confidence: Literal["高", "中", "低"] = "低"
    market_state: Literal["未反映", "已反映", "过度反应", "需验证"] = "需验证"
    related_codes: list[str] = Field(default_factory=list)
    related_sectors: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    ai_reading: NewsAiReading = Field(default_factory=NewsAiReading)
    raw_source: str = ""


class NewsInsight(BaseModel):
    event_id: str
    generated_by: Literal["llm", "rule"] = "rule"
    llm_status: Literal["可用", "缺配置", "失败", "超时", "规则兜底", "未请求"] = "未请求"
    llm_model: str = ""
    impact_path: str = ""
    affected_targets: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    watch_conditions: list[str] = Field(default_factory=list)
    invalid_conditions: list[str] = Field(default_factory=list)
    actionability: Literal["高优先级跟踪", "需要确认", "仅观察"] = "仅观察"
    investor_note: str = ""
    risk_score: int = 0
    catalyst_score: int = 0
    priority_score: int = 0
    updated_at: datetime = Field(default_factory=datetime.now)


class NewsRadarEvent(NewsEvent):
    insight: NewsInsight | None = None
    ignored: bool = False
    starred: bool = False


class NewsTopicCluster(BaseModel):
    topic_id: str
    title: str
    topic_type: str = "主题"
    sentiment: Literal["利好", "利空", "中性", "分歧"] = "中性"
    priority_score: int = 0
    actionability: Literal["高优先级跟踪", "需要确认", "仅观察"] = "仅观察"
    event_ids: list[str] = Field(default_factory=list)
    related_codes: list[str] = Field(default_factory=list)
    related_sectors: list[str] = Field(default_factory=list)
    investor_note: str = ""
    watch_conditions: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    updated_at: datetime = Field(default_factory=datetime.now)


class NewsRadarSummary(BaseModel):
    total_events: int = 0
    visible_events: int = 0
    filtered_events: int = 0
    offset: int = 0
    page_size: int = 0
    high_priority_events: int = 0
    risk_events: int = 0
    announcement_events: int = 0
    starred_events: int = 0
    ignored_events: int = 0
    topic_count: int = 0
    latest_sync_time: str = ""


class NewsRadarResponse(BaseModel):
    summary: NewsRadarSummary = Field(default_factory=NewsRadarSummary)
    topics: list[NewsTopicCluster] = Field(default_factory=list)
    events: list[NewsRadarEvent] = Field(default_factory=list)
    llm_status: str = "规则兜底"
    source_status: str = ""
    source_state: Literal["live", "fallback", "empty", "error"] = "live"
    source_message: str = ""
    sync_interval_seconds: int = 60


class NewsEventDetail(BaseModel):
    event: NewsRadarEvent
    topic: NewsTopicCluster | None = None
    related_events: list[NewsRadarEvent] = Field(default_factory=list)


class NewsEventMarkRequest(BaseModel):
    ignored: bool | None = None
    starred: bool | None = None


class MarketEventItem(BaseModel):
    id: str
    title: str
    category: str
    event_type: str
    date_start: str | None = None
    date_end: str | None = None
    date_precision: Literal["exact", "window", "tbd"]
    display_date: str
    status: str
    status_label: str
    verification_status: Literal["confirmed", "rumor"]
    verification_label: Literal["已确认消息", "市场流言（未确认）"]
    certainty: Literal["official", "high", "medium", "low"]
    importance: Literal["high", "medium"]
    claim_type: Literal["event", "schedule", "parameter", "participant", "outcome", "other"] = "event"
    related_event_id: str | None = None
    affected_sectors: list[str] = Field(default_factory=list)
    expected_impact: str
    watch_points: list[str] = Field(default_factory=list)
    risk_note: str
    source_name: str
    source_url: str
    source_published_at: str
    verified_at: str


class MarketEventMaintenance(BaseModel):
    last_refresh_at: datetime | None = None
    source_status: Literal["live", "fallback", "empty", "error"] = "empty"
    source_message: str = ""
    candidate_count: int = 0
    stale_event_count: int = 0


class MarketEventCalendarResponse(BaseModel):
    updated_at: datetime
    as_of: str
    confirmed_count: int = 0
    rumor_count: int = 0
    completed_count: int = 0
    confirmed: list[MarketEventItem] = Field(default_factory=list)
    rumors: list[MarketEventItem] = Field(default_factory=list)
    completed: list[MarketEventItem] = Field(default_factory=list)
    maintenance: MarketEventMaintenance = Field(default_factory=MarketEventMaintenance)


class HomepageRefreshSettings(BaseModel):
    index_seconds: int = 60
    breadth_seconds: int = 30
    emotion_seconds: int = 60
    market_monitor_poll_seconds: int = 30


class CapitalFlowSettingsUpdate(BaseModel):
    refresh_interval_seconds: int = Field(ge=10, le=300)


class CapitalFlowSettingsResponse(BaseModel):
    refresh_interval_seconds: int = 30
    min_refresh_interval_seconds: int = 10
    max_refresh_interval_seconds: int = 300
    retention_trading_days: int = 60
    collector_status: str = "等待启动"
    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None
    last_message: str = ""


class CapitalFlowBoardPoint(BaseModel):
    category: Literal["industry", "subindustry", "concept"]
    code: str
    name: str
    change_pct: float | None = None
    main_net_inflow: float | None = None
    main_net_inflow_pct: float | None = None
    super_large_net_inflow: float | None = None
    super_large_net_inflow_pct: float | None = None
    large_net_inflow: float | None = None
    large_net_inflow_pct: float | None = None
    medium_net_inflow: float | None = None
    medium_net_inflow_pct: float | None = None
    small_net_inflow: float | None = None
    small_net_inflow_pct: float | None = None
    leading_stock: str = ""
    leading_stock_code: str = ""
    classification_level: Literal["level1", "level2", "concept"] | None = None
    aggregation_method: Literal["source_parent", "child_sum", "source_direct"] = "source_direct"
    component_names: list[str] = Field(default_factory=list)


class CapitalFlowLatestResponse(BaseModel):
    category: Literal["industry", "subindustry", "concept"]
    trading_date: str = ""
    captured_at: datetime | None = None
    source_updated_at: datetime | None = None
    source: str = ""
    status: str = "暂无数据"
    is_fallback: bool = False
    warnings: list[str] = Field(default_factory=list)
    rows: list[CapitalFlowBoardPoint] = Field(default_factory=list)


class CapitalFlowSeriesPoint(BaseModel):
    captured_at: datetime
    value: float | None = None


class CapitalFlowSeries(BaseModel):
    code: str
    name: str
    points: list[CapitalFlowSeriesPoint] = Field(default_factory=list)


class CapitalFlowHistoryResponse(BaseModel):
    date: str
    category: Literal["industry", "subindustry", "concept"]
    selected_codes: list[str] = Field(default_factory=list)
    available_boards: list[CapitalFlowBoardPoint] = Field(default_factory=list)
    snapshot_times: list[datetime] = Field(default_factory=list)
    series: list[CapitalFlowSeries] = Field(default_factory=list)


class CapitalFlowStockPoint(BaseModel):
    trade_date: str
    main_net_inflow: float | None = None
    super_large_net_inflow: float | None = None
    large_net_inflow: float | None = None
    medium_net_inflow: float | None = None
    small_net_inflow: float | None = None


class CapitalFlowStockBoard(BaseModel):
    category: Literal["industry", "subindustry"]
    code: str
    name: str
    trade_date: str = ""
    source: str = ""
    history_days: int = 0
    current_main_net_inflow: float | None = None
    stock_5d: float | None = None
    stock_10d: float | None = None
    stock_20d: float | None = None
    stock_60d: float | None = None
    stock_120d: float | None = None
    stock_all: float | None = None
    super_large_stock_20d: float | None = None
    large_stock_20d: float | None = None
    medium_stock_20d: float | None = None
    small_stock_20d: float | None = None
    window_coverage: dict[str, float] = Field(default_factory=dict)
    latest_points: list[CapitalFlowStockPoint] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CapitalFlowStockResponse(BaseModel):
    category: Literal["industry", "subindustry"]
    trading_date: str = ""
    as_of: datetime | None = None
    source: str = ""
    status: str = "暂无数据"
    coverage: float = 0.0
    history_window_days: int = 120
    baseline_days: int = 0
    warnings: list[str] = Field(default_factory=list)
    rows: list[CapitalFlowStockBoard] = Field(default_factory=list)


class CapitalFlowConstituentPoint(BaseModel):
    code: str
    name: str
    price: float | None = None
    change_pct: float | None = None
    amount: float | None = None
    turnover_rate: float | None = None
    pe_ttm: float | None = None
    main_net_inflow: float | None = None
    main_net_inflow_pct: float | None = None
    super_large_net_inflow: float | None = None
    super_large_net_inflow_pct: float | None = None
    large_net_inflow: float | None = None
    large_net_inflow_pct: float | None = None
    medium_net_inflow: float | None = None
    medium_net_inflow_pct: float | None = None
    small_net_inflow: float | None = None
    small_net_inflow_pct: float | None = None
    industry: str = ""
    source_updated_at: datetime | None = None


class CapitalFlowConstituentsResponse(BaseModel):
    category: Literal["industry", "subindustry", "concept"]
    board_code: str
    board_name: str = ""
    captured_at: datetime = Field(default_factory=datetime.now)
    source: str = ""
    status: str = "暂无数据"
    is_fallback: bool = False
    warnings: list[str] = Field(default_factory=list)
    rows: list[CapitalFlowConstituentPoint] = Field(default_factory=list)


class BoardIndexDefinition(BaseModel):
    code: str
    name: str
    category: Literal["industry", "concept"] = "concept"
    latest: float | None = None
    change_pct: float | None = None
    amount: float | None = None
    advance_count: int | None = Field(default=None, ge=0)
    decline_count: int | None = Field(default=None, ge=0)
    breadth_ratio: float | None = Field(default=None, ge=0, le=100)
    heat_score: float = 0
    heat_rank: int | None = None
    heat_updated_at: datetime | None = None
    source: str = ""
    data_status: Literal["正常", "缓存", "过期", "不可用"] = "不可用"
    data_updated_at: datetime | None = None
    cache_age_seconds: int | None = None
    data_message: str = ""


class HomepageBoardIndexSettings(BaseModel):
    updated_at: datetime = Field(default_factory=datetime.now)
    source: str = ""
    heat_refresh_seconds: int = 60
    display_limit: int = 50
    selected_codes: list[str] = Field(default_factory=list)
    available_indices: list[BoardIndexDefinition] = Field(default_factory=list)


class HomepageBoardIndexUpdateRequest(BaseModel):
    selected_codes: list[str] = Field(default_factory=list)


class HomepageMarketStatusSummary(BaseModel):
    trading_phase: str = ""
    market_pulse: str = ""
    index_up_count: int = 0
    index_down_count: int = 0
    index_flat_count: int = 0
    emotion_score: int | None = None
    emotion_delta: int | None = None
    turnover_amount: float | None = None
    updated_at: datetime = Field(default_factory=datetime.now)


class HomepageAlertSummary(BaseModel):
    id: str
    type: str
    priority: Literal["高", "中", "低"] = "中"
    title: str
    target: str = ""
    trigger_time: str = ""
    reason: str = ""
    status: str = "提示"
    tick_signal: str | None = None
    order_book_signal: str | None = None
    seal_signal: str | None = None


class HomepageWatchlistItem(BaseModel):
    code: str
    name: str = ""
    pool: str = ""
    latest: float | None = None
    change_pct: float | None = None
    intraday_bias: str = "待接入"
    trigger_status: str = "待观察"
    note: str = ""
    has_abnormal_tick: bool = False
    has_orderbook_shift: bool = False
    has_big_order: bool = False


class HomepageWatchlistSummary(BaseModel):
    position_count: int = 0
    watch_count: int = 0
    triggered_count: int = 0
    pending_l2_count: int = 0
    items: list[HomepageWatchlistItem] = Field(default_factory=list)


class HomepageDailyPlanSummary(BaseModel):
    focus_label: str = ""
    latest_report_title: str = ""
    latest_report_type: str = ""
    latest_report_date: str = ""
    latest_report_path: str = ""
    highlights: list[str] = Field(default_factory=list)
    pending_items: list[str] = Field(default_factory=list)


class HomepageDashboardSummary(BaseModel):
    market_status_summary: HomepageMarketStatusSummary = Field(default_factory=HomepageMarketStatusSummary)
    top_alerts_summary: list[HomepageAlertSummary] = Field(default_factory=list)
    watchlist_summary: HomepageWatchlistSummary = Field(default_factory=HomepageWatchlistSummary)
    daily_plan_summary: HomepageDailyPlanSummary = Field(default_factory=HomepageDailyPlanSummary)


class TradingModelDocument(BaseModel):
    title: str = "交易模型"
    path: str
    markdown: str = ""
    html: str = ""
    updated_at: datetime | None = None
    exists: bool = False


class HealthStatus(BaseModel):
    status: Literal["正常", "部分可用", "异常"]
    repo_root: str
    database_mode: str
    database_url_masked: str
    stock_pool_exists: bool
    token_exists: bool
    skill_count: int
    task_count: int
    warnings: list[str] = Field(default_factory=list)


class MarketOverview(BaseModel):
    updated_at: datetime = Field(default_factory=datetime.now)
    stage: str = "待接入"
    conclusion: str = "实时市场模块已预留，等待数据适配器接入"
    data_blocks: list[DataBlockStatus] = Field(default_factory=list)
    action_cards: list[ActionCard] = Field(default_factory=list)


class MarketMonitorDataStatus(BaseModel):
    data_id: str
    name: str
    status: str
    source: str
    message: str = ""
    updated_at: datetime | None = None
    cache_hit: bool = False
    cache_age_seconds: int | None = None
    confidence: str = "中"
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None


class MarketMonitorIndexQuote(BaseModel):
    code: str
    name: str = ""
    category: str = ""
    latest: float | None = None
    change_pct: float | None = None
    volume: float | None = None
    amount: float | None = None
    advance_count: int | None = Field(default=None, ge=0)
    decline_count: int | None = Field(default=None, ge=0)
    breadth_ratio: float | None = Field(default=None, ge=0, le=100)
    heat_score: float = 0
    heat_rank: int | None = None
    updated_at: str | None = None
    source: str = ""
    status: str = "未验证"
    message: str = ""


class MarketMonitorRankItem(BaseModel):
    code: str = ""
    name: str
    industry: str = ""
    value: float | None = None
    change_pct: float | None = None
    amount: float | None = None
    extra: str = ""
    source: str = ""


class MarketRiskOpportunityFactor(BaseModel):
    id: str
    label: str
    score: float | None = Field(default=None, ge=0, le=100)
    weight: float = Field(ge=0, le=100)
    coverage: float = Field(default=0, ge=0, le=1)
    available: bool = False
    source: str = ""
    evidence: str = ""


class MarketEffectMetric(BaseModel):
    score: float | None = Field(default=None, ge=0, le=100)
    previous_score: float | None = Field(default=None, ge=0, le=100)
    level: str = "数据不足"
    status: Literal["正式冻结", "盘中估算", "研究观察", "数据不足"] = "数据不足"
    coverage: float = Field(default=0, ge=0, le=1)
    sample_size: int = Field(default=0, ge=0)
    components: dict[str, float | None] = Field(default_factory=dict)
    source: str = ""
    evidence: str = ""


class MarketProfitLossEffects(BaseModel):
    method_version: str = "market-profit-loss-v1"
    as_of: datetime | None = None
    data_status: Literal["正式冻结", "盘中估算", "研究观察", "数据不足"] = "数据不足"
    model_enabled: bool = False
    validation_status: str = "未回测"
    profit: MarketEffectMetric = Field(default_factory=MarketEffectMetric)
    loss: MarketEffectMetric = Field(default_factory=MarketEffectMetric)
    warnings: list[str] = Field(default_factory=list)


class MarketCyclePosition(BaseModel):
    anchor_index: str = "000001.SH"
    anchor_name: str = "上证指数"
    latest: float | None = None
    history_days: int = 0
    ma20: float | None = None
    ma60: float | None = None
    ma120: float | None = None
    ma250: float | None = None
    position_60: float | None = Field(default=None, ge=0, le=100)
    position_120: float | None = Field(default=None, ge=0, le=100)
    position_250: float | None = Field(default=None, ge=0, le=100)
    composite_position: float | None = Field(default=None, ge=0, le=100)
    return_20: float | None = None
    return_60: float | None = None
    return_120: float | None = None
    return_250: float | None = None
    drawdown_60: float | None = None
    drawdown_120: float | None = None
    drawdown_250: float | None = None
    long_cycle_state: Literal["长期上行", "长期中性", "长期下行", "数据不足"] = "数据不足"
    growth_confirmation_score: float | None = Field(default=None, ge=0, le=100)
    stage_scores: dict[str, float] = Field(default_factory=dict)
    reasons: list[str] = Field(default_factory=list)


class MarketThemeSignal(BaseModel):
    name: str
    score: float = Field(default=0, ge=0, le=100)
    change_pct: float = 0
    relative_strength: float = 0
    breadth_ratio: float = Field(default=0, ge=0, le=1)
    turnover_share: float = Field(default=0, ge=0, le=1)
    attention_ratio: float | None = Field(default=None, ge=0)
    stock_count: int = Field(default=0, ge=0)
    reasons: list[str] = Field(default_factory=list)


class MarketThemeState(BaseModel):
    state: Literal["无主线", "题材启动", "结构性主升", "题材分歧", "题材退潮", "数据不足"] = "数据不足"
    candidate: str = "数据不足"
    market_context: Literal["普涨共振", "结构性行情", "风险逆势", "数据不足"] = "数据不足"
    coverage: float = Field(default=0, ge=0, le=1)
    confirmation_days: int = Field(default=0, ge=0)
    confirmation_dates: list[str] = Field(default_factory=list)
    leaders: list[MarketThemeSignal] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


class MarketModelAuditSummary(BaseModel):
    """The verified scope of the historical replay, separate from live freshness."""

    method_version: str = ""
    generated_at: datetime | None = None
    status: Literal["未审计", "数据不足", "研究观察", "中期风险参考"] = "未审计"
    replayed_rows: int = Field(default=0, ge=0)
    risk_reference_horizon_days: int | None = Field(default=None, ge=1)
    risk_drawdown_ic: float | None = None
    risk_drawdown_ci95: list[float | None] = Field(default_factory=list)
    risk_conclusion: str = ""
    opportunity_conclusion: str = ""
    position_conclusion: str = ""


class MarketRiskOpportunitySnapshot(BaseModel):
    method_version: str
    as_of: datetime = Field(default_factory=datetime.now)
    slot: str = ""
    previous_as_of: datetime | None = None
    previous_risk_score: float | None = Field(default=None, ge=0, le=100)
    previous_opportunity_score: float | None = Field(default=None, ge=0, le=100)
    previous_recommended_position: int | None = Field(default=None, ge=0, le=200)
    risk_score: float | None = Field(default=None, ge=0, le=100)
    risk_level: str = "数据不足"
    opportunity_score: float | None = Field(default=None, ge=0, le=100)
    opportunity_level: str = "数据不足"
    market_stage: Literal["底部筑底", "复苏启动", "主升浪", "高位狂热", "见顶分歧", "下跌回落", "恐慌杀跌", "数据不足"] = "数据不足"
    stage_candidate: str = "数据不足"
    stage_confirmation_count: int = Field(default=0, ge=0)
    stage_confirmation_dates: list[str] = Field(default_factory=list)
    theme_state: MarketThemeState | None = None
    market_strategic_position: int = Field(default=60, ge=0, le=200)
    theme_position_adjustment: int = Field(default=0, ge=0, le=100)
    strategic_position: int = Field(default=60, ge=0, le=200)
    risk_cap: int = Field(default=200, ge=0, le=200)
    data_cap: int = Field(default=60, ge=0, le=200)
    recommended_position: int = Field(default=60, ge=0, le=200)
    own_capital_position: int = Field(default=60, ge=0, le=100)
    financing_position: int = Field(default=0, ge=0, le=100)
    current_own_capital_position: int = Field(default=0, ge=0, le=100)
    current_financing_position: int = Field(default=0, ge=0, le=100)
    current_total_position: int = Field(default=0, ge=0, le=200)
    current_position_note: str = "未配置"
    position_gap: int = Field(default=0, ge=-200, le=200)
    data_coverage: float = Field(default=0, ge=0, le=1)
    confidence: Literal["高", "中", "低", "数据不足"] = "数据不足"
    validation_status: Literal["数据积累中", "研究观察", "通过", "未通过", "不适用"] = "数据积累中"
    validation_samples: int = Field(default=0, ge=0)
    validation_evidence: str = ""
    historical_audit: MarketModelAuditSummary | None = None
    hard_risk: bool = False
    main_confirmation_count: int = Field(default=0, ge=0)
    cycle_position: MarketCyclePosition | None = None
    market_effects: MarketProfitLossEffects | None = None
    risk_factors: list[MarketRiskOpportunityFactor] = Field(default_factory=list)
    opportunity_factors: list[MarketRiskOpportunityFactor] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class MarketPassLineSummary(BaseModel):
    month: str
    pass_return_pct: float | None = None
    sample_day_count: int = Field(default=0, ge=0)
    expected_trading_day_count: int = Field(default=0, ge=0)
    coverage: float = Field(default=0, ge=0, le=1)
    status: Literal["有效", "部分可用", "数据不足"] = "数据不足"
    is_stale: bool = False
    updated_at: datetime = Field(default_factory=datetime.now)
    refresh_seconds: int = Field(default=30, ge=1)


class MarketMonitorOverview(BaseModel):
    updated_at: datetime = Field(default_factory=datetime.now)
    indexes: list[MarketMonitorIndexQuote] = Field(default_factory=list)
    custom_board_indexes: list[MarketMonitorIndexQuote] = Field(default_factory=list)
    breadth: dict[str, Any] | None = None
    monthly_pass_line: MarketPassLineSummary | None = None
    capital_flow: dict[str, Any] | list[dict[str, Any]] | None = None
    heatmap_summary: dict[str, Any] = Field(default_factory=dict)
    emotion_summary: dict[str, Any] = Field(default_factory=dict)
    stock_rankings: dict[str, list[MarketMonitorRankItem]] = Field(default_factory=dict)
    industry_rankings: dict[str, list[MarketMonitorRankItem]] = Field(default_factory=dict)
    data_status: list[MarketMonitorDataStatus] = Field(default_factory=list)
    risk_opportunity: MarketRiskOpportunitySnapshot | None = None


class CrowdingComponent(BaseModel):
    id: str
    weight: float = Field(ge=0, le=1)
    raw: float | None = None
    score: float | None = Field(default=None, ge=0, le=100)
    available: bool = False


class CrowdingItem(BaseModel):
    method_version: str
    trade_date: str = ""
    as_of: str
    snapshot_type: str
    scope_type: str
    scope_id: str
    scope_name: str
    score: float | None = Field(default=None, ge=0, le=100)
    raw_concentration: float | None = None
    level: str
    side: str
    trend: str
    coverage: float = Field(default=0, ge=0, le=1)
    factor_coverage: float = Field(default=0, ge=0, le=1)
    member_count: int | None = Field(default=None, ge=0)
    components: list[CrowdingComponent] = Field(default_factory=list)
    source_status: str
    warnings: list[str] = Field(default_factory=list)
    backfill_status: Literal["pending", "running", "partial", "done", "failed"] | None = None
    history_points: int = Field(default=0, ge=0)
    missing_history_dates: int = Field(default=0, ge=0)


class CrowdingOverview(BaseModel):
    method_version: str
    trade_date: str = ""
    as_of: str
    snapshot_type: str
    market: CrowdingItem
    industry_rankings: list[CrowdingItem] = Field(default_factory=list)
    concept_rankings: list[CrowdingItem] = Field(default_factory=list)
    watchlist: list[CrowdingItem] = Field(default_factory=list)
    source_status: dict[str, Any] = Field(default_factory=dict)
    bootstrap: dict[str, Any] = Field(default_factory=dict)
    update_policy: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class CrowdingWatchlistUpdate(BaseModel):
    codes: list[str] = Field(default_factory=list, max_length=30)


class CrowdingWatchlistResponse(BaseModel):
    codes: list[str] = Field(default_factory=list)
    count: int = Field(default=0, ge=0, le=30)
    pending_backfills: list[str] = Field(default_factory=list)
    updated_at: str


class CrowdingHistoryResponse(BaseModel):
    method_version: str
    scope_type: str
    scope_id: str
    points: list[dict[str, Any]] = Field(default_factory=list)


class ThemeLeadershipDataQuality(BaseModel):
    member_count: int = Field(default=0, ge=0)
    coverage: float = Field(default=0, ge=0, le=1)
    factor_coverage: float = Field(default=0, ge=0, le=1)
    source: str = ""
    membership_mode: Literal["current_reconstructed"] = "current_reconstructed"


class ThemeLeadershipItem(BaseModel):
    theme_id: str
    theme_name: str
    rank: int = Field(ge=1, le=5)
    score: float = Field(ge=-1, le=1)
    change_pct: float | None = None
    relative_return: float | None = None
    breadth: float | None = Field(default=None, ge=0, le=1)
    turnover_attention: float | None = Field(default=None, ge=-1, le=1)
    leader_contribution: float | None = None
    persistence: float | None = None
    qualification: Literal["core", "watch", "missing"]
    leader_stocks: list[str] = Field(default_factory=list)
    data_quality: ThemeLeadershipDataQuality


class ThemeLeadershipDay(BaseModel):
    trade_date: str
    snapshot_type: Literal["official", "intraday_estimate"]
    leaders: list[ThemeLeadershipItem] = Field(default_factory=list, max_length=5)
    laggards: list[ThemeLeadershipItem] = Field(default_factory=list, max_length=5)


class ThemeCalendarResponse(BaseModel):
    method_version: str
    end_date: str = ""
    as_of: str = ""
    available_days: int = Field(default=0, ge=0, le=60)
    days: list[ThemeLeadershipDay] = Field(default_factory=list, max_length=60)
    warnings: list[str] = Field(default_factory=list)


class StrategyReportItem(BaseModel):
    id: str
    report_type: str
    date: str = ""
    title: str
    path: str
    updated_at: datetime
    summary: str = ""
    format: str = "md"
    stage: Literal["premarket", "intraday", "postmarket"] | None = None
    snapshot: str = ""
    status: Literal["待生成", "生成中", "已生成", "数据不完整", "规则兜底", "生成失败"] = "已生成"
    legacy: bool = False
    detail_id: str = ""


class StrategyHypothesis(BaseModel):
    id: str
    statement: str
    trigger_conditions: list[str] = Field(default_factory=list)
    validation_metrics: list[str] = Field(default_factory=list)
    invalid_conditions: list[str] = Field(default_factory=list)
    weight: int = Field(default=1, ge=1, le=3)
    confidence: Literal["高", "中", "低"] = "中"
    status: Literal[
        "待验证",
        "未触发",
        "初步确认",
        "部分确认",
        "已确认",
        "已失效",
        "数据不足",
        "命中",
        "部分命中",
        "未命中",
        "无法验证",
    ] = "待验证"
    evidence: list[str] = Field(default_factory=list)
    score: float | None = Field(default=None, ge=0, le=1)
    failure_tags: list[str] = Field(default_factory=list)


class StrategyReportSection(BaseModel):
    id: str
    title: str
    summary: str = ""
    items: list[str] = Field(default_factory=list)
    table: list[dict[str, Any]] = Field(default_factory=list)
    collapsed: bool = False


class StrategyReportDataQuality(BaseModel):
    state: Literal["完整", "部分可用", "缓存回退", "不可用"] = "部分可用"
    confidence: Literal["高", "中", "低"] = "中"
    missing: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)


class StrategyReportGeneration(BaseModel):
    generated_by: Literal["rule", "llm"] = "rule"
    llm_status: Literal["可用", "缺配置", "失败", "超时", "规则兜底"] = "规则兜底"
    llm_model: str = ""
    fallback_reason: str = "确定性规则生成"
    duration_ms: int = Field(default=0, ge=0)


class ForecastEvidenceRef(BaseModel):
    id: str
    title: str
    publisher: str = ""
    published_at: str = ""
    captured_at: str = ""
    confidence: Literal["高", "中", "低"] = "低"
    url: str = ""
    verification_status: Literal["confirmed", "rumor", "market-data"] = "market-data"


class ForecastIndexPrediction(BaseModel):
    code: str
    name: str
    direction: Literal["强偏多", "偏多", "中性", "偏空", "强偏空", "数据不足"] = "数据不足"
    rule_score: float | None = Field(default=None, ge=-100, le=100)
    up_probability: float | None = Field(default=None, ge=0, le=1)
    expected_range: list[float] | None = None
    probability_status: Literal["已校准", "样本不足", "数据缺失"] = "样本不足"
    confidence: Literal["高", "中", "低", "数据不足"] = "数据不足"
    feature_coverage: float = Field(default=0, ge=0, le=1)
    factor_agreement: float = Field(default=0, ge=0, le=1)
    drivers: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)


class ForecastSectorPrediction(BaseModel):
    name: str
    standard: Literal["SW1", "重点方向"]
    direction: Literal["强偏多", "偏多", "中性", "偏空", "强偏空", "数据不足"] = "数据不足"
    up_probability: float | None = Field(default=None, ge=0, le=1)
    probability_status: Literal["已校准", "样本不足", "数据缺失"] = "样本不足"
    impact_horizon: str = "上午"
    reasons: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class ForecastMarketStructure(BaseModel):
    primary: Literal["普涨", "普跌", "权重行情", "题材行情", "震荡分化", "数据不足"] = "数据不足"
    secondary: list[Literal["高低切换", "震荡分化", "成长占优", "价值占优", "无"]] = Field(default_factory=list)
    rationale: list[str] = Field(default_factory=list)


class ForecastScenario(BaseModel):
    name: Literal["基准情景", "乐观情景", "悲观情景"]
    probability: float | None = Field(default=None, ge=0, le=1)
    probability_status: Literal["已校准", "样本不足", "数据缺失"] = "样本不足"
    description: str
    confirmation: list[str] = Field(default_factory=list)
    invalidation: list[str] = Field(default_factory=list)


class PremarketForecast(BaseModel):
    schema_version: str = "1.0.0"
    run_mode: Literal["PRE_OPEN_0850", "AUCTION_0926"] = "PRE_OPEN_0850"
    as_of: str
    method_version: str = "premarket-forecast-v1"
    status: Literal["可用", "部分可用", "无法回放", "调试样品"] = "部分可用"
    summary: str = ""
    feature_coverage: float = Field(default=0, ge=0, le=1)
    indexes: list[ForecastIndexPrediction] = Field(default_factory=list)
    sw_industries: list[ForecastSectorPrediction] = Field(default_factory=list)
    key_sectors: list[ForecastSectorPrediction] = Field(default_factory=list)
    market_structure: ForecastMarketStructure = Field(default_factory=ForecastMarketStructure)
    scenarios: list[ForecastScenario] = Field(default_factory=list)
    opening_observations: list[str] = Field(default_factory=list)
    counter_evidence: list[str] = Field(default_factory=list)
    evidence_refs: list[ForecastEvidenceRef] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class StrategyReportDocument(BaseModel):
    schema_version: str = "1.1.0"
    report_id: str
    trading_date: str
    stage: Literal["premarket", "intraday", "postmarket"]
    snapshot: str
    status: Literal["待生成", "生成中", "已生成", "数据不完整", "规则兜底", "生成失败"] = "规则兜底"
    title: str
    summary: str
    generated_at: datetime = Field(default_factory=datetime.now)
    hypotheses: list[StrategyHypothesis] = Field(default_factory=list)
    sections: list[StrategyReportSection] = Field(default_factory=list)
    forecast: PremarketForecast | None = None
    data_quality: StrategyReportDataQuality = Field(default_factory=StrategyReportDataQuality)
    source_refs: list[str] = Field(default_factory=list)
    generation: StrategyReportGeneration = Field(default_factory=StrategyReportGeneration)


class StrategyReportDay(BaseModel):
    date: str
    status: Literal["完整", "部分生成", "仅历史", "空"] = "部分生成"
    premarket: list[StrategyReportItem] = Field(default_factory=list)
    intraday: list[StrategyReportItem] = Field(default_factory=list)
    postmarket: list[StrategyReportItem] = Field(default_factory=list)


class StrategyReportDetail(BaseModel):
    item: StrategyReportItem
    document: StrategyReportDocument | None = None
    content: str = ""
    supporting_reports: list[StrategyReportItem] = Field(default_factory=list)


class StrategyReportIndex(BaseModel):
    updated_at: datetime = Field(default_factory=datetime.now)
    report_count: int = 0
    categories: dict[str, int] = Field(default_factory=dict)
    reports: list[StrategyReportItem] = Field(default_factory=list)
    days: list[StrategyReportDay] = Field(default_factory=list)


class HeatmapNode(BaseModel):
    code: str
    name: str
    industry: str
    sub_industry: str = ""
    price: float | None = None
    change_pct: float = 0
    turnover_amount: float = 0
    weight: float = 1
    market_cap_yi: float = 0
    market_cap_source: Literal["zhitu", "eastmoney", "fallback"] = "fallback"
    board: Literal["主板", "创业板", "科创板", "北交所"] = "主板"
    source: str = "本地兜底快照"


class HeatmapIndustry(BaseModel):
    name: str
    stock_count: int
    advance_count: int = 0
    flat_count: int = 0
    decline_count: int = 0
    turnover_amount: float = 0
    weight: float = 1
    change_pct: float = 0
    children: list[HeatmapNode] = Field(default_factory=list)
    sub_industries: list["HeatmapSubIndustry"] = Field(default_factory=list)


class HeatmapSubIndustry(BaseModel):
    name: str
    stock_count: int
    advance_count: int = 0
    flat_count: int = 0
    decline_count: int = 0
    turnover_amount: float = 0
    weight: float = 1
    change_pct: float = 0
    children: list[HeatmapNode] = Field(default_factory=list)


class HeatmapSummary(BaseModel):
    advance_count: int = 0
    flat_count: int = 0
    decline_count: int = 0
    limit_up_count: int = 0
    limit_down_count: int = 0
    turnover_amount: float = 0
    pass_return_pct: float | None = None
    pass_return_sample_count: int = 0
    pass_return_coverage: float = 0
    pass_return_status: str = "数据不足"
    pass_return_is_stale: bool = False
    pass_return_method_version: str = "market-pass-line-v1.0.0"
    pass_return_refresh_seconds: int = 30
    pass_return_updated_at: datetime | None = None
    market_stage: str = "未验证快照"
    updated_at: datetime = Field(default_factory=datetime.now)
    source: str = "本地兜底快照"
    snapshot_type: Literal["实时", "缓存", "兜底"] = "兜底"
    warnings: list[str] = Field(default_factory=list)


class MarketHeatmap(BaseModel):
    market: str = "全市场"
    period: str = "日内"
    updated_at: datetime = Field(default_factory=datetime.now)
    source: str = "本地兜底快照"
    stock_count: int = 0
    industry_count: int = 0
    summary: HeatmapSummary
    industries: list[HeatmapIndustry] = Field(default_factory=list)


class EmotionTimelinePoint(BaseModel):
    date: str
    score: int
    level: str = ""
    tone: str = ""
    index_id: str = "shanghai"
    index_code: str = ""
    index_name: str = ""
    index_label: str = ""
    ar: float | None = None
    br: float | None = None
    volume: float | None = None
    amount: float | None = None
    period: int | None = None
    method: str = ""
    source: str = ""
    updated_at: datetime | None = None
    refresh_slot: str | None = None
    component_scores: dict[str, float] = Field(default_factory=dict)
    weights: dict[str, float] = Field(default_factory=dict)
    weight_basis: str | None = None
    weight_inputs: dict[str, float] = Field(default_factory=dict)


class EmotionBoardSnapshot(BaseModel):
    index_id: str
    index_code: str
    index_name: str
    index_label: str
    latest: EmotionTimelinePoint | None = None
    previous: EmotionTimelinePoint | None = None
    timeline: list[EmotionTimelinePoint] = Field(default_factory=list)


class EmotionTrendComponent(BaseModel):
    index_id: str
    index_label: str
    score: int
    previous_score: int
    delta: int
    direction: Literal["上涨", "下降", "不动"]
    price_change_pct: float | None = None
    price_direction: Literal["上涨", "下降", "不动", "数据不足"] = "数据不足"
    opportunity_line: int
    risk_line: int
    local_bottom: bool = False
    local_top: bool = False


class EmotionTrendStage(BaseModel):
    method_version: str
    stage: Literal["冰点", "升温", "震荡", "分化", "降温", "高潮", "数据不足"]
    score: int | None = None
    previous_score: int | None = None
    delta: int | None = None
    direction: Literal["上涨", "下降", "不动", "数据不足"] = "数据不足"
    components: list[EmotionTrendComponent] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)


class IntradayTOverview(BaseModel):
    updated_at: datetime = Field(default_factory=datetime.now)
    source_file: str
    positions: list[dict[str, Any]]
    data_state: DataBlockStatus
    action_cards: list[ActionCard] = Field(default_factory=list)
