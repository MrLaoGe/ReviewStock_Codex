from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String, Text, UniqueConstraint, create_engine, insert
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


class TaskRunModel(Base):
    __tablename__ = "task_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(String(120), index=True)
    task_name: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(20))
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    message: Mapped[str] = mapped_column(Text, default="")
    output: Mapped[str] = mapped_column(Text, default="")


class TaskInstanceModel(Base):
    __tablename__ = "task_instances"
    __table_args__ = (UniqueConstraint("task_id", "scheduled_for", name="uix_task_instance_schedule"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(String(120), index=True)
    task_name: Mapped[str] = mapped_column(String(160))
    trading_date: Mapped[str] = mapped_column(String(20), index=True)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime, index=True)
    trigger: Mapped[str] = mapped_column(String(30), default="auto")
    state: Mapped[str] = mapped_column(String(30), index=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    current_pid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    message: Mapped[str] = mapped_column(Text, default="")
    output_tail: Mapped[str] = mapped_column(Text, default="")
    log_path: Mapped[str] = mapped_column(Text, default="")


class SchedulerStateModel(Base):
    __tablename__ = "scheduler_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    status: Mapped[str] = mapped_column(String(30), default="已关闭")
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    current_task_id: Mapped[str] = mapped_column(String(120), default="")
    current_instance_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    worker_id: Mapped[str] = mapped_column(String(160), default="")
    message: Mapped[str] = mapped_column(Text, default="")


class NotificationModel(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    priority: Mapped[str] = mapped_column(String(20), index=True)
    category: Mapped[str] = mapped_column(String(80), index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    code: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    action_level: Mapped[str] = mapped_column(String(40), default="只观察")
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)


class StockMonitorModel(Base):
    __tablename__ = "stock_monitors"
    __table_args__ = (UniqueConstraint("owner_key", "code", name="uix_stock_monitor_owner_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_key: Mapped[str] = mapped_column(String(40), default="local", index=True)
    code: Mapped[str] = mapped_column(String(6), index=True)
    name: Mapped[str] = mapped_column(String(80), default="")
    tag: Mapped[str] = mapped_column(String(80), default="")
    pressure_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    stop_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    pressure_state: Mapped[str] = mapped_column(String(20), default="未设置")
    stop_state: Mapped[str] = mapped_column(String(20), default="未设置")
    pair_alert_fields: Mapped[str] = mapped_column(Text, default="[]")
    pair_alert_date: Mapped[str] = mapped_column(String(20), default="")
    pressure_extreme_alert_date: Mapped[str] = mapped_column(String(20), default="")
    stop_extreme_alert_date: Mapped[str] = mapped_column(String(20), default="")
    last_snapshot_json: Mapped[str] = mapped_column(Text, default="{}")
    last_data_status: Mapped[str] = mapped_column(String(30), default="不可用")
    last_source: Mapped[str] = mapped_column(String(160), default="")
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class StockMonitorAlertModel(Base):
    __tablename__ = "stock_monitor_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    monitor_id: Mapped[int] = mapped_column(Integer, index=True)
    owner_key: Mapped[str] = mapped_column(String(40), default="local", index=True)
    code: Mapped[str] = mapped_column(String(6), index=True)
    name: Mapped[str] = mapped_column(String(80), default="")
    alert_type: Mapped[str] = mapped_column(String(30), index=True)
    trigger_field: Mapped[str] = mapped_column(String(30), default="")
    trigger_basis: Mapped[str] = mapped_column(String(30), default="")
    trigger_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)


class TradeActionModel(Base):
    __tablename__ = "trade_actions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trade_date: Mapped[str] = mapped_column(String(20), index=True)
    trade_time: Mapped[str | None] = mapped_column(String(20), nullable=True)
    code: Mapped[str] = mapped_column(String(20), index=True)
    name: Mapped[str] = mapped_column(String(80), default="")
    direction: Mapped[str] = mapped_column(String(20), index=True)
    price: Mapped[str] = mapped_column(String(40))
    shares: Mapped[int] = mapped_column(Integer)
    account: Mapped[str] = mapped_column(String(80), default="")
    source: Mapped[str] = mapped_column(String(80), default="手动录入")
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime)


class CapitalFlowSnapshotModel(Base):
    __tablename__ = "capital_flow_snapshots"
    __table_args__ = (
        UniqueConstraint("category", "fingerprint", name="uix_capital_flow_category_fingerprint"),
        Index("ix_capital_flow_snapshot_date_category_time", "trading_date", "category", "captured_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trading_date: Mapped[str] = mapped_column(String(20), index=True)
    category: Mapped[str] = mapped_column(String(20), index=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    source_updated_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    source: Mapped[str] = mapped_column(String(160), default="")
    status: Mapped[str] = mapped_column(String(30), default="正常")
    is_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    warning: Mapped[str] = mapped_column(Text, default="")
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    board_count: Mapped[int] = mapped_column(Integer, default=0)


class CapitalFlowPointModel(Base):
    __tablename__ = "capital_flow_points"
    __table_args__ = (
        UniqueConstraint("snapshot_id", "board_code", name="uix_capital_flow_snapshot_board"),
        Index("ix_capital_flow_point_lookup", "trading_date", "category", "board_code", "captured_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    snapshot_id: Mapped[int] = mapped_column(Integer, index=True)
    trading_date: Mapped[str] = mapped_column(String(20), index=True)
    category: Mapped[str] = mapped_column(String(20), index=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    board_code: Mapped[str] = mapped_column(String(24), index=True)
    board_name: Mapped[str] = mapped_column(String(120))
    change_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    main_net_inflow: Mapped[float | None] = mapped_column(Float, nullable=True)
    main_net_inflow_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    super_large_net_inflow: Mapped[float | None] = mapped_column(Float, nullable=True)
    super_large_net_inflow_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    large_net_inflow: Mapped[float | None] = mapped_column(Float, nullable=True)
    large_net_inflow_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    medium_net_inflow: Mapped[float | None] = mapped_column(Float, nullable=True)
    medium_net_inflow_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    small_net_inflow: Mapped[float | None] = mapped_column(Float, nullable=True)
    small_net_inflow_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    leading_stock: Mapped[str] = mapped_column(String(120), default="")
    leading_stock_code: Mapped[str] = mapped_column(String(24), default="")


class CapitalFlowDailyModel(Base):
    __tablename__ = "capital_flow_daily"
    __table_args__ = (
        UniqueConstraint("trade_date", "category", "board_key", name="uix_capital_flow_daily_board"),
        Index("ix_capital_flow_daily_lookup", "category", "trade_date", "board_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trade_date: Mapped[str] = mapped_column(String(20), index=True)
    category: Mapped[str] = mapped_column(String(20), index=True)
    board_key: Mapped[str] = mapped_column(String(180), index=True)
    board_code: Mapped[str] = mapped_column(String(40), default="")
    board_name: Mapped[str] = mapped_column(String(120), index=True)
    source: Mapped[str] = mapped_column(String(160), default="")
    source_api: Mapped[str] = mapped_column(String(120), default="")
    collected_at: Mapped[datetime] = mapped_column(DateTime)
    is_final: Mapped[bool] = mapped_column(Boolean, default=True)
    change_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    main_net_inflow: Mapped[float | None] = mapped_column(Float, nullable=True)
    main_net_inflow_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    super_large_net_inflow: Mapped[float | None] = mapped_column(Float, nullable=True)
    large_net_inflow: Mapped[float | None] = mapped_column(Float, nullable=True)
    medium_net_inflow: Mapped[float | None] = mapped_column(Float, nullable=True)
    small_net_inflow: Mapped[float | None] = mapped_column(Float, nullable=True)


class CapitalFlowBoardModel(Base):
    __tablename__ = "capital_flow_boards"
    __table_args__ = (UniqueConstraint("category", "board_key", name="uix_capital_flow_board_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category: Mapped[str] = mapped_column(String(20), index=True)
    board_key: Mapped[str] = mapped_column(String(180), index=True)
    board_code: Mapped[str] = mapped_column(String(40), default="")
    board_name: Mapped[str] = mapped_column(String(120), index=True)
    parent_code: Mapped[str] = mapped_column(String(40), default="")
    parent_name: Mapped[str] = mapped_column(String(120), default="")
    source: Mapped[str] = mapped_column(String(160), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class CapitalFlowStockIndustryModel(Base):
    __tablename__ = "capital_flow_stock_industries"
    __table_args__ = (UniqueConstraint("stock_code", name="uix_capital_flow_stock_industry"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    stock_code: Mapped[str] = mapped_column(String(16), index=True)
    l1_code: Mapped[str] = mapped_column(String(40), default="")
    l1_name: Mapped[str] = mapped_column(String(120), default="", index=True)
    l2_code: Mapped[str] = mapped_column(String(40), default="")
    l2_name: Mapped[str] = mapped_column(String(120), default="", index=True)
    source: Mapped[str] = mapped_column(String(160), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class CapitalFlowHistoryBatchModel(Base):
    __tablename__ = "capital_flow_history_batches"
    __table_args__ = (UniqueConstraint("trade_date", "source_api", name="uix_capital_flow_history_batch"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trade_date: Mapped[str] = mapped_column(String(20), index=True)
    source: Mapped[str] = mapped_column(String(160), default="")
    source_api: Mapped[str] = mapped_column(String(120), index=True)
    status: Mapped[str] = mapped_column(String(30), index=True)
    raw_count: Mapped[int] = mapped_column(Integer, default=0)
    industry_count: Mapped[int] = mapped_column(Integer, default=0)
    subindustry_count: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class NewsIntelEventModel(Base):
    __tablename__ = "news_intel_events"
    __table_args__ = (
        UniqueConstraint("event_id", name="uix_news_intel_event_id"),
        UniqueConstraint("dedupe_key", name="uix_news_intel_dedupe_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), index=True)
    dedupe_key: Mapped[str] = mapped_column(String(80), index=True)
    source: Mapped[str] = mapped_column(String(120), default="")
    source_tier: Mapped[str] = mapped_column(String(4), default="C")
    publish_time: Mapped[str] = mapped_column(String(40), default="", index=True)
    title: Mapped[str] = mapped_column(String(500))
    summary: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(String(1000), default="")
    type: Mapped[str] = mapped_column(String(40), index=True)
    scope: Mapped[str] = mapped_column(String(40), default="未知", index=True)
    sentiment: Mapped[str] = mapped_column(String(20), default="中性", index=True)
    horizon: Mapped[str] = mapped_column(String(40), default="事件跟踪")
    confidence: Mapped[str] = mapped_column(String(20), default="低", index=True)
    market_state: Mapped[str] = mapped_column(String(20), default="需验证")
    related_codes_json: Mapped[str] = mapped_column(Text, default="[]")
    related_sectors_json: Mapped[str] = mapped_column(Text, default="[]")
    tags_json: Mapped[str] = mapped_column(Text, default="[]")
    ai_reading_json: Mapped[str] = mapped_column(Text, default="{}")
    raw_source: Mapped[str] = mapped_column(String(200), default="")
    ignored: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    starred: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime)


class NewsIntelInsightModel(Base):
    __tablename__ = "news_intel_insights"
    __table_args__ = (UniqueConstraint("event_id", name="uix_news_intel_insight_event_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), index=True)
    generated_by: Mapped[str] = mapped_column(String(20), default="rule")
    llm_status: Mapped[str] = mapped_column(String(30), default="规则兜底")
    llm_model: Mapped[str] = mapped_column(String(120), default="")
    impact_path: Mapped[str] = mapped_column(Text, default="")
    affected_targets_json: Mapped[str] = mapped_column(Text, default="[]")
    evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    watch_conditions_json: Mapped[str] = mapped_column(Text, default="[]")
    invalid_conditions_json: Mapped[str] = mapped_column(Text, default="[]")
    actionability: Mapped[str] = mapped_column(String(40), default="仅观察", index=True)
    investor_note: Mapped[str] = mapped_column(Text, default="")
    risk_score: Mapped[int] = mapped_column(Integer, default=0)
    catalyst_score: Mapped[int] = mapped_column(Integer, default=0)
    priority_score: Mapped[int] = mapped_column(Integer, default=0, index=True)
    raw_payload_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class NewsIntelEventTargetModel(Base):
    __tablename__ = "news_intel_event_targets"
    __table_args__ = (
        UniqueConstraint("target_type", "target_key", "event_id", name="uix_news_intel_event_target"),
        Index("ix_news_intel_target_lookup", "target_type", "target_key", "publish_time"),
        Index("ix_news_intel_target_event", "event_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    target_type: Mapped[str] = mapped_column(String(30), index=True)
    target_key: Mapped[str] = mapped_column(String(80), index=True)
    event_id: Mapped[str] = mapped_column(String(64), index=True)
    publish_time: Mapped[str] = mapped_column(String(40), default="", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class NewsIntelTopicModel(Base):
    __tablename__ = "news_intel_topics"
    __table_args__ = (UniqueConstraint("topic_id", name="uix_news_intel_topic_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    topic_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(240))
    topic_type: Mapped[str] = mapped_column(String(40), default="主题")
    sentiment: Mapped[str] = mapped_column(String(20), default="中性")
    priority_score: Mapped[int] = mapped_column(Integer, default=0, index=True)
    actionability: Mapped[str] = mapped_column(String(40), default="仅观察")
    event_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    related_codes_json: Mapped[str] = mapped_column(Text, default="[]")
    related_sectors_json: Mapped[str] = mapped_column(Text, default="[]")
    investor_note: Mapped[str] = mapped_column(Text, default="")
    watch_conditions_json: Mapped[str] = mapped_column(Text, default="[]")
    evidence_json: Mapped[str] = mapped_column(Text, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


def _migrate_stock_monitor_schema(engine) -> None:
    """Upgrade pre-release monitor tables without discarding stored rows."""
    if engine.dialect.name != "sqlite":
        return
    expected = {
        "stock_monitors": set(StockMonitorModel.__table__.columns.keys()),
        "stock_monitor_alerts": set(StockMonitorAlertModel.__table__.columns.keys()),
    }
    with engine.begin() as connection:
        for table_name, expected_columns in expected.items():
            existing_columns = {
                row[1]
                for row in connection.exec_driver_sql(f"PRAGMA table_info({table_name})").all()
            }
            if not existing_columns or expected_columns.issubset(existing_columns):
                continue

            # `tag` is an additive field. Keep the existing rows in place instead
            # of rebuilding the table when this is the only schema difference.
            if table_name == "stock_monitors" and existing_columns == expected_columns - {"tag"}:
                connection.exec_driver_sql(
                    'ALTER TABLE stock_monitors ADD COLUMN tag VARCHAR(80) NOT NULL DEFAULT ""'
                )
                continue

            legacy_name = f"{table_name}__legacy_{datetime.now().strftime('%Y%m%d%H%M%S%f')}"
            legacy_rows = connection.exec_driver_sql(f"SELECT * FROM {table_name}").mappings().all()
            connection.exec_driver_sql(f"ALTER TABLE {table_name} RENAME TO {legacy_name}")
            for index_row in connection.exec_driver_sql(f"PRAGMA index_list('{legacy_name}')").all():
                index_name = str(index_row[1])
                if not index_name.startswith("sqlite_autoindex"):
                    connection.exec_driver_sql(f'DROP INDEX IF EXISTS "{index_name.replace(chr(34), chr(34) + chr(34))}"')
            if table_name == "stock_monitors":
                StockMonitorModel.__table__.create(connection, checkfirst=True)
                for old in legacy_rows:
                    trade_date = str(old.get("last_quote_date") or "")[:10]
                    snapshot = {"trade_date": trade_date} if trade_date else {}
                    connection.execute(insert(StockMonitorModel.__table__).values(
                        id=old.get("id"),
                        owner_key=old.get("owner_key") or "local",
                        code=old.get("code") or "",
                        name=old.get("name") or "",
                        tag=old.get("tag") or "",
                        pressure_price=old.get("pressure_price"),
                        stop_price=old.get("stop_price"),
                        enabled=bool(old.get("enabled", True)),
                        pressure_state=old.get("pressure_state") or "未设置",
                        stop_state=old.get("stop_state") or "未设置",
                        pair_alert_fields="[]",
                        pair_alert_date=trade_date,
                        pressure_extreme_alert_date="",
                        stop_extreme_alert_date="",
                        last_snapshot_json=json.dumps(snapshot, ensure_ascii=False),
                        last_data_status="未刷新",
                        last_source="",
                        updated_at=old.get("updated_at") or datetime.now(),
                    ))
            else:
                StockMonitorAlertModel.__table__.create(connection, checkfirst=True)
                for old in legacy_rows:
                    connection.execute(insert(StockMonitorAlertModel.__table__).values(
                        id=old.get("id"),
                        monitor_id=old.get("monitor_id"),
                        owner_key=old.get("owner_key") or "local",
                        code=old.get("code") or "",
                        name=old.get("name") or "",
                        alert_type=old.get("alert_type") or "对子数提醒",
                        trigger_field="",
                        trigger_basis="",
                        trigger_price=None,
                        title=old.get("title") or "个股监控提醒",
                        message=old.get("message") or "",
                        created_at=old.get("created_at") or datetime.now(),
                        acknowledged=bool(old.get("acknowledged", False)),
                    ))
            connection.exec_driver_sql(f"DROP TABLE {legacy_name}")


def create_session_factory() -> sessionmaker[Session]:
    settings = get_settings()
    engine = create_engine(settings.database_url, future=True, pool_pre_ping=True)
    Base.metadata.create_all(engine)
    _migrate_stock_monitor_schema(engine)
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


SessionLocal = create_session_factory()


def get_session() -> Session:
    return SessionLocal()
