from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .paths import WORKSPACE, latest_dated_file


@dataclass(frozen=True)
class DecisionInputs:
    target_date: str
    review_path: Path
    premarket_path: Path | None
    intraday_paths: tuple[Path, ...]
    review_text: str
    premarket_text: str
    intraday_text: str


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def dated_intraday_paths(target_date: str) -> tuple[Path, ...]:
    note_dir = WORKSPACE / "inputs" / "intraday_notes"
    return tuple(sorted(note_dir.glob(f"{target_date}_*.md")))


def resolve_inputs(target_date: str | None = None) -> DecisionInputs:
    latest_review_date, review_path = latest_dated_file(WORKSPACE / "outputs" / "daily_reviews", "*_a_share_review.md")
    resolved_date = target_date or latest_review_date or date.today().isoformat()
    if target_date:
        review_path = WORKSPACE / "outputs" / "daily_reviews" / f"{resolved_date}_a_share_review.md"

    premarket_candidate = WORKSPACE / "inputs" / "premarket_plans" / f"{resolved_date}_premarket_plan.md"
    premarket_path = premarket_candidate if premarket_candidate.exists() else None
    intraday_paths = dated_intraday_paths(resolved_date)
    fallback_review_text = "\n\n".join(read_text(path) for path in (premarket_path, *intraday_paths) if path)
    if not review_path or not review_path.exists():
        if not fallback_review_text:
            raise FileNotFoundError(
                f"No daily review or same-day input found for {resolved_date} under workspace outputs/inputs"
            )
        review_path = premarket_path or intraday_paths[0]
    review_text = read_text(review_path) if review_path.exists() and review_path.name.endswith("_a_share_review.md") else fallback_review_text
    return DecisionInputs(
        target_date=resolved_date,
        review_path=review_path,
        premarket_path=premarket_path,
        intraday_paths=intraday_paths,
        review_text=review_text,
        premarket_text=read_text(premarket_path) if premarket_path else "",
        intraday_text="\n\n".join(read_text(path) for path in intraday_paths),
    )
