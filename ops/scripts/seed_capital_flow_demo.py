from __future__ import annotations

import argparse
import math
import sys
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import delete, or_


REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "apps" / "backend"
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from xiaoxie3.capital_flow import _save_category_snapshot, cleanup_old_snapshots  # noqa: E402
from xiaoxie3.database import CapitalFlowPointModel, CapitalFlowSnapshotModel, get_session  # noqa: E402


INDUSTRY_NAMES = [
    "半导体", "通信设备", "计算机设备", "消费电子", "汽车零部件", "电池", "光伏设备",
    "电网设备", "工业金属", "证券", "银行", "保险", "医疗服务", "生物制品",
    "中药", "食品饮料", "白酒", "旅游酒店", "家电", "房地产开发", "建筑装饰",
    "煤炭", "石油石化", "航运港口", "农牧饲渔", "环保", "纺织服装", "教育",
]

CONCEPT_NAMES = [
    "人工智能", "算力租赁", "机器人", "低空经济", "华为概念", "国产芯片", "数据要素",
    "卫星互联网", "液冷服务器", "智能驾驶", "固态电池", "储能", "光伏概念", "风电",
    "创新药", "医疗器械", "国企改革", "一带一路", "跨境电商", "新零售", "黄金概念",
    "稀土永磁", "军工", "农业种植", "绿色电力", "房地产概念", "免税概念", "教育概念",
]

SNAPSHOT_TIMES = [
    "09:30", "09:45", "10:00", "10:15", "10:30", "10:45", "11:00", "11:15", "11:30",
    "13:00", "13:15", "13:30", "13:45", "14:00", "14:15", "14:30", "14:45", "15:00",
]

SOURCE = "模拟体验数据（非真实行情）"


def remove_existing_demo(trading_date: str) -> tuple[int, int]:
    with get_session() as session:
        snapshot_ids = [
            row[0]
            for row in session.query(CapitalFlowPointModel.snapshot_id)
            .filter(
                CapitalFlowPointModel.trading_date == trading_date,
                or_(CapitalFlowPointModel.board_code.like("BKD%"), CapitalFlowPointModel.board_code.like("BKC%")),
            )
            .distinct()
            .all()
        ]
        if not snapshot_ids:
            return 0, 0
        point_count = session.query(CapitalFlowPointModel).filter(CapitalFlowPointModel.snapshot_id.in_(snapshot_ids)).count()
        session.execute(delete(CapitalFlowPointModel).where(CapitalFlowPointModel.snapshot_id.in_(snapshot_ids)))
        session.execute(delete(CapitalFlowSnapshotModel).where(CapitalFlowSnapshotModel.id.in_(snapshot_ids)))
        session.commit()
        return len(snapshot_ids), point_count


def build_rows(category: str, names: list[str], prefix: str, top: float, captured: datetime, frame: int) -> list[dict]:
    progress = frame / (len(SNAPSHOT_TIMES) - 1)
    rows = []
    for index, name in enumerate(names):
        final_yi = top - index * (top * 2.0 / (len(names) - 1))
        amplitude = 16.0 + (index % 5) * 4.0
        phase = (index % 7) * 0.16
        wave = amplitude * math.sin((progress * 2.2 + phase) * math.pi) * progress * (1.0 - progress)
        value_yi = final_yi * progress + wave
        if index < 5:
            value_yi -= (34.0 - index * 3.5) * math.sin(math.pi * progress) ** 2
        elif index >= len(names) - 5:
            value_yi += (26.0 - (len(names) - 1 - index) * 2.5) * math.sin(math.pi * progress) ** 2
        value = round(value_yi * 100_000_000, 2)
        change_pct = max(-8.5, min(8.5, value_yi / 18.0 + math.sin(progress * math.pi + phase) * 0.7))
        main_pct = max(-18.0, min(18.0, value_yi / 6.8))
        rows.append({
            "category": category,
            "code": f"{prefix}{index + 1:03d}",
            "name": name,
            "change_pct": round(change_pct, 2),
            "main_net_inflow": value,
            "main_net_inflow_pct": round(main_pct, 2),
            "super_large_net_inflow": round(value * 0.58, 2),
            "super_large_net_inflow_pct": round(main_pct * 0.58, 2),
            "large_net_inflow": round(value * 0.42, 2),
            "large_net_inflow_pct": round(main_pct * 0.42, 2),
            "medium_net_inflow": round(-value * 0.17, 2),
            "medium_net_inflow_pct": round(-main_pct * 0.17, 2),
            "small_net_inflow": round(-value * 0.28, 2),
            "small_net_inflow_pct": round(-main_pct * 0.28, 2),
            "leading_stock": f"体验龙头{index + 1:02d}",
            "leading_stock_code": f"60{index + 1:04d}",
            "source_updated_at": captured.isoformat(),
        })
    return rows


def seed(trading_date: str) -> tuple[int, int]:
    written = 0
    points = 0
    for category, names, prefix, top in (
        ("industry", INDUSTRY_NAMES, "BKD", 72.0),
        ("concept", CONCEPT_NAMES, "BKC", 96.0),
    ):
        for frame, clock in enumerate(SNAPSHOT_TIMES):
            captured = datetime.fromisoformat(f"{trading_date}T{clock}:00")
            rows = build_rows(category, names, prefix, top, captured, frame)
            saved, _ = _save_category_snapshot(
                category,
                rows,
                captured_at=captured,
                source=SOURCE,
                status="可用",
                is_fallback=True,
                warning="",
            )
            if saved:
                written += 1
                points += len(rows)
    cleanup_old_snapshots()
    return written, points


def main() -> None:
    parser = argparse.ArgumentParser(description="生成资金流动页面的模拟体验快照")
    parser.add_argument("--date", default=date.today().isoformat(), help="体验数据日期，格式 YYYY-MM-DD")
    args = parser.parse_args()
    date.fromisoformat(args.date)
    removed_snapshots, removed_points = remove_existing_demo(args.date)
    snapshots, points = seed(args.date)
    print(
        f"模拟资金流已生成：日期 {args.date}，删除旧快照 {removed_snapshots} 个/明细 {removed_points} 条，"
        f"写入新快照 {snapshots} 个/明细 {points} 条。"
    )


if __name__ == "__main__":
    main()
