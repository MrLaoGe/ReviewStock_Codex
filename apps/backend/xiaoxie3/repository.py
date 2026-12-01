from __future__ import annotations

from datetime import datetime

from .contracts import NotificationItem, TaskRun, TradeAction
from .database import NotificationModel, TaskRunModel, TradeActionModel, get_session


class WorkbenchRepository:
    def save_task_run(self, run: TaskRun) -> TaskRun:
        with get_session() as session:
            model = TaskRunModel(
                task_id=run.task_id,
                task_name=run.task_name,
                status=run.status,
                started_at=run.started_at,
                finished_at=run.finished_at,
                message=run.message,
                output=run.output,
            )
            session.add(model)
            session.commit()
            session.refresh(model)
            return TaskRun(
                id=model.id,
                task_id=model.task_id,
                task_name=model.task_name,
                status=model.status,
                started_at=model.started_at,
                finished_at=model.finished_at,
                message=model.message,
                output=model.output,
            )

    def list_task_runs(self, limit: int = 100) -> list[TaskRun]:
        with get_session() as session:
            rows = (
                session.query(TaskRunModel)
                .order_by(TaskRunModel.started_at.desc())
                .limit(limit)
                .all()
            )
            return [
                TaskRun(
                    id=row.id,
                    task_id=row.task_id,
                    task_name=row.task_name,
                    status=row.status,
                    started_at=row.started_at,
                    finished_at=row.finished_at,
                    message=row.message,
                    output=row.output,
                )
                for row in rows
            ]

    def save_notification(self, item: NotificationItem) -> NotificationItem:
        with get_session() as session:
            model = NotificationModel(
                priority=item.priority.value,
                category=item.category,
                title=item.title,
                body=item.body,
                code=item.code,
                action_level=item.action_level.value,
                reason=item.reason,
                created_at=item.created_at,
                acknowledged=item.acknowledged,
            )
            session.add(model)
            session.commit()
            session.refresh(model)
            item.id = model.id
            return item

    def list_notifications(self, limit: int = 100, include_acknowledged: bool = False) -> list[NotificationItem]:
        with get_session() as session:
            query = session.query(NotificationModel)
            if not include_acknowledged:
                query = query.filter(NotificationModel.acknowledged.is_(False))
            rows = query.order_by(NotificationModel.created_at.desc()).limit(limit).all()
            return [
                NotificationItem(
                    id=row.id,
                    priority=row.priority,
                    category=row.category,
                    title=row.title,
                    body=row.body,
                    code=row.code,
                    action_level=row.action_level,
                    reason=row.reason,
                    created_at=row.created_at,
                    acknowledged=row.acknowledged,
                )
                for row in rows
            ]

    def acknowledge_notification(self, notification_id: int) -> bool:
        with get_session() as session:
            row = session.get(NotificationModel, notification_id)
            if not row:
                return False
            row.acknowledged = True
            row.created_at = row.created_at or datetime.now()
            session.commit()
            return True

    def save_trade_action(self, action: TradeAction) -> TradeAction:
        with get_session() as session:
            model = TradeActionModel(
                trade_date=action.trade_date,
                trade_time=action.trade_time,
                code=action.code,
                name=action.name,
                direction=action.direction,
                price=str(action.price),
                shares=action.shares,
                account=action.account,
                source=action.source,
                note=action.note,
                created_at=action.created_at,
            )
            session.add(model)
            session.commit()
            session.refresh(model)
            return TradeAction(
                trade_date=model.trade_date,
                trade_time=model.trade_time,
                code=model.code,
                name=model.name,
                direction=model.direction,
                price=float(model.price),
                shares=model.shares,
                account=model.account,
                source=model.source,
                note=model.note,
                created_at=model.created_at,
            )

    def list_trade_actions(self, limit: int = 200) -> list[TradeAction]:
        with get_session() as session:
            rows = (
                session.query(TradeActionModel)
                .order_by(TradeActionModel.trade_date.desc(), TradeActionModel.trade_time.desc().nullslast(), TradeActionModel.id.desc())
                .limit(limit)
                .all()
            )
            return [
                TradeAction(
                    trade_date=row.trade_date,
                    trade_time=row.trade_time,
                    code=row.code,
                    name=row.name,
                    direction=row.direction,
                    price=float(row.price),
                    shares=row.shares,
                    account=row.account,
                    source=row.source,
                    note=row.note,
                    created_at=row.created_at,
                )
                for row in rows
            ]
