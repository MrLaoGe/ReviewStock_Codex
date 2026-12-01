from __future__ import annotations

import json
import os
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

import duckdb

from ..paths import DATA_DIR
from .constants import METHOD_VERSION, RAW_RETENTION_DAYS

DEFAULT_DB_PATH = DATA_DIR / "runtime" / "mom_index" / "mom_index.duckdb"
_PATH_LOCKS: dict[str, threading.RLock] = {}
_PATH_LOCKS_GUARD = threading.Lock()


def _path_lock(path: Path) -> threading.RLock:
    key = str(path.resolve()).lower()
    with _PATH_LOCKS_GUARD:
        return _PATH_LOCKS.setdefault(key, threading.RLock())


class MomIndexStore:
    def __init__(self, path: Path | str = DEFAULT_DB_PATH) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = _path_lock(self.path)
        self._lock_path = self.path.with_name(f"{self.path.name}.lock")
        self.initialize()

    @contextmanager
    def _database_lock(self) -> Iterator[None]:
        """Serialize DuckDB writers across both threads and processes."""
        with self._lock:
            with self._lock_path.open("a+b") as handle:
                handle.seek(0, os.SEEK_END)
                if handle.tell() == 0:
                    handle.write(b"0")
                    handle.flush()
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt

                    while True:
                        try:
                            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                            break
                        except OSError:
                            time.sleep(0.1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    handle.seek(0)
                    if os.name == "nt":
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    @contextmanager
    def connection(self) -> Iterator[duckdb.DuckDBPyConnection]:
        with self._database_lock():
            connection = duckdb.connect(str(self.path))
            try:
                yield connection
            finally:
                connection.close()

    @staticmethod
    def _rows(cursor: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
        columns = [item[0] for item in cursor.description or []]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    @staticmethod
    def _json(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)

    @staticmethod
    def _loads(value: Any, fallback: Any) -> Any:
        if value in (None, ""):
            return fallback
        try:
            return json.loads(str(value))
        except (TypeError, ValueError):
            return fallback

    def initialize(self) -> None:
        with self.connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS method_versions (
                    version VARCHAR PRIMARY KEY,
                    created_at TIMESTAMP NOT NULL,
                    config_json VARCHAR NOT NULL,
                    active BOOLEAN NOT NULL DEFAULT TRUE
                );
                CREATE TABLE IF NOT EXISTS topics (
                    id VARCHAR PRIMARY KEY,
                    name VARCHAR NOT NULL,
                    board_code VARCHAR NOT NULL UNIQUE,
                    board_name VARCHAR NOT NULL,
                    board_url VARCHAR NOT NULL,
                    enabled BOOLEAN NOT NULL DEFAULT TRUE,
                    created_at TIMESTAMP NOT NULL,
                    updated_at TIMESTAMP NOT NULL,
                    disabled_at TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS topic_aliases (
                    topic_id VARCHAR NOT NULL,
                    alias VARCHAR NOT NULL,
                    created_at TIMESTAMP NOT NULL,
                    UNIQUE(topic_id, alias)
                );
                CREATE TABLE IF NOT EXISTS memberships (
                    topic_id VARCHAR NOT NULL,
                    membership_date DATE NOT NULL,
                    source_type VARCHAR NOT NULL,
                    source_code VARCHAR NOT NULL,
                    source_name VARCHAR NOT NULL,
                    source_rank INTEGER NOT NULL,
                    hot_score DOUBLE NOT NULL,
                    amount DOUBLE,
                    turnover_rate DOUBLE,
                    change_pct DOUBLE,
                    main_net_inflow DOUBLE,
                    discussion_count DOUBLE,
                    created_at TIMESTAMP NOT NULL,
                    UNIQUE(topic_id, membership_date, source_type, source_code)
                );
                CREATE TABLE IF NOT EXISTS posts (
                    topic_id VARCHAR NOT NULL,
                    source_id VARCHAR NOT NULL,
                    source_type VARCHAR NOT NULL,
                    source_code VARCHAR NOT NULL,
                    post_id VARCHAR NOT NULL,
                    post_type INTEGER NOT NULL DEFAULT 0,
                    title VARCHAR NOT NULL,
                    content VARCHAR NOT NULL,
                    full_text VARCHAR NOT NULL,
                    normalized_url VARCHAR NOT NULL,
                    original_url VARCHAR NOT NULL,
                    author_hash VARCHAR NOT NULL,
                    author_name VARCHAR NOT NULL DEFAULT '',
                    generic_username BOOLEAN NOT NULL DEFAULT FALSE,
                    published_at TIMESTAMP NOT NULL,
                    collected_at TIMESTAMP NOT NULL,
                    reads BIGINT NOT NULL DEFAULT 0,
                    replies BIGINT NOT NULL DEFAULT 0,
                    content_hash VARCHAR NOT NULL,
                    near_text_key VARCHAR NOT NULL,
                    is_spam BOOLEAN NOT NULL DEFAULT FALSE,
                    behavior_weight DOUBLE NOT NULL DEFAULT 1,
                    comments_collected INTEGER NOT NULL DEFAULT 0,
                    comments_expected INTEGER NOT NULL DEFAULT 0,
                    comments_truncated BOOLEAN NOT NULL DEFAULT FALSE,
                    source_state VARCHAR NOT NULL DEFAULT 'production',
                    UNIQUE(topic_id, post_id)
                );
                CREATE TABLE IF NOT EXISTS comments (
                    topic_id VARCHAR NOT NULL,
                    post_id VARCHAR NOT NULL,
                    comment_id VARCHAR NOT NULL,
                    parent_comment_id VARCHAR,
                    content VARCHAR NOT NULL,
                    author_hash VARCHAR NOT NULL,
                    generic_username BOOLEAN NOT NULL DEFAULT FALSE,
                    published_at TIMESTAMP NOT NULL,
                    collected_at TIMESTAMP NOT NULL,
                    likes BIGINT NOT NULL DEFAULT 0,
                    content_hash VARCHAR NOT NULL,
                    is_spam BOOLEAN NOT NULL DEFAULT FALSE,
                    behavior_weight DOUBLE NOT NULL DEFAULT 1,
                    source_state VARCHAR NOT NULL DEFAULT 'production',
                    UNIQUE(topic_id, post_id, comment_id)
                );
                CREATE TABLE IF NOT EXISTS rule_analyses (
                    entity_type VARCHAR NOT NULL,
                    entity_id VARCHAR NOT NULL,
                    topic_id VARCHAR NOT NULL,
                    method_version VARCHAR NOT NULL,
                    newbie_score DOUBLE NOT NULL,
                    greed_score DOUBLE NOT NULL,
                    fear_score DOUBLE NOT NULL,
                    buy_intent DOUBLE NOT NULL,
                    sell_intent DOUBLE NOT NULL,
                    sentiment_extreme DOUBLE NOT NULL,
                    confidence DOUBLE NOT NULL,
                    level VARCHAR NOT NULL,
                    is_spam BOOLEAN NOT NULL,
                    behavior_weight DOUBLE NOT NULL,
                    signals_json VARCHAR NOT NULL,
                    reason VARCHAR NOT NULL,
                    analyzed_at TIMESTAMP NOT NULL,
                    UNIQUE(entity_type, entity_id, topic_id, method_version)
                );
                CREATE TABLE IF NOT EXISTS llm_jobs (
                    entity_type VARCHAR NOT NULL,
                    entity_id VARCHAR NOT NULL,
                    topic_id VARCHAR NOT NULL,
                    status VARCHAR NOT NULL DEFAULT 'pending',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    created_at TIMESTAMP NOT NULL,
                    updated_at TIMESTAMP NOT NULL,
                    last_error VARCHAR NOT NULL DEFAULT '',
                    UNIQUE(entity_type, entity_id, topic_id)
                );
                CREATE TABLE IF NOT EXISTS llm_analyses (
                    entity_type VARCHAR NOT NULL,
                    entity_id VARCHAR NOT NULL,
                    topic_id VARCHAR NOT NULL,
                    method_version VARCHAR NOT NULL,
                    model VARCHAR NOT NULL,
                    newbie_score DOUBLE NOT NULL,
                    greed_score DOUBLE NOT NULL,
                    fear_score DOUBLE NOT NULL,
                    buy_intent DOUBLE NOT NULL,
                    sell_intent DOUBLE NOT NULL,
                    confidence DOUBLE NOT NULL,
                    labels_json VARCHAR NOT NULL,
                    reason VARCHAR NOT NULL,
                    raw_meta_json VARCHAR NOT NULL,
                    analyzed_at TIMESTAMP NOT NULL,
                    UNIQUE(entity_type, entity_id, topic_id, method_version)
                );
                CREATE TABLE IF NOT EXISTS hourly_snapshots (
                    topic_id VARCHAR NOT NULL,
                    snapshot_at TIMESTAMP NOT NULL,
                    method_version VARCHAR NOT NULL,
                    data_status VARCHAR NOT NULL,
                    baseline_state VARCHAR NOT NULL,
                    coverage DOUBLE NOT NULL,
                    sample_count INTEGER NOT NULL,
                    llm_coverage DOUBLE NOT NULL,
                    mom_index DOUBLE,
                    buy_index DOUBLE,
                    sell_index DOUBLE,
                    greed_index DOUBLE,
                    fear_index DOUBLE,
                    discussion_heat DOUBLE,
                    propagation_breadth DOUBLE,
                    comment_resonance DOUBLE,
                    acceleration DOUBLE,
                    comprehensive_heat DOUBLE,
                    raw_json VARCHAR NOT NULL,
                    warnings_json VARCHAR NOT NULL,
                    UNIQUE(topic_id, snapshot_at, method_version)
                );
                CREATE TABLE IF NOT EXISTS weekly_snapshots (
                    topic_id VARCHAR NOT NULL,
                    week_start DATE NOT NULL,
                    finalized BOOLEAN NOT NULL DEFAULT FALSE,
                    method_version VARCHAR NOT NULL,
                    comprehensive_heat DOUBLE,
                    mom_index DOUBLE,
                    buy_index DOUBLE,
                    sell_index DOUBLE,
                    summary VARCHAR NOT NULL,
                    raw_json VARCHAR NOT NULL,
                    updated_at TIMESTAMP NOT NULL,
                    UNIQUE(topic_id, week_start, method_version)
                );
                CREATE TABLE IF NOT EXISTS collection_runs (
                    id VARCHAR PRIMARY KEY,
                    task_type VARCHAR NOT NULL,
                    status VARCHAR NOT NULL,
                    started_at TIMESTAMP NOT NULL,
                    finished_at TIMESTAMP,
                    topic_count INTEGER NOT NULL DEFAULT 0,
                    success_count INTEGER NOT NULL DEFAULT 0,
                    failure_count INTEGER NOT NULL DEFAULT 0,
                    details_json VARCHAR NOT NULL,
                    error VARCHAR NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS source_states (
                    topic_id VARCHAR NOT NULL,
                    source_id VARCHAR NOT NULL,
                    source_code VARCHAR NOT NULL,
                    source_type VARCHAR NOT NULL,
                    status VARCHAR NOT NULL,
                    consecutive_failures INTEGER NOT NULL DEFAULT 0,
                    last_success_at TIMESTAMP,
                    last_attempt_at TIMESTAMP NOT NULL,
                    last_error VARCHAR NOT NULL DEFAULT '',
                    validation_blocked BOOLEAN NOT NULL DEFAULT FALSE,
                    UNIQUE(topic_id, source_id)
                );
                """
            )
            post_columns = {str(row[1]) for row in connection.execute("PRAGMA table_info('posts')").fetchall()}
            if "author_name" not in post_columns:
                # DuckDB does not support adding a constrained column in-place.
                connection.execute("ALTER TABLE posts ADD COLUMN author_name VARCHAR DEFAULT ''")
            connection.execute(
                """
                UPDATE posts
                SET source_state='incomplete'
                WHERE source_state='production'
                  AND (trim(title)='' OR trim(content)='')
                """
            )
            connection.execute(
                "INSERT OR IGNORE INTO method_versions VALUES (?, ?, ?, TRUE)",
                [METHOD_VERSION, datetime.now(), self._json({"source": "eastmoney_guba", "simulation": False})],
            )

    def list_topics(self, enabled_only: bool = False) -> list[dict[str, Any]]:
        where = "WHERE enabled = TRUE" if enabled_only else ""
        with self.connection() as connection:
            return self._rows(connection.execute(f"SELECT * FROM topics {where} ORDER BY created_at"))

    def get_topic(self, topic_id: str) -> dict[str, Any] | None:
        with self.connection() as connection:
            rows = self._rows(connection.execute("SELECT * FROM topics WHERE id = ?", [topic_id]))
            return rows[0] if rows else None

    def get_topic_by_board(self, board_code: str) -> dict[str, Any] | None:
        with self.connection() as connection:
            rows = self._rows(connection.execute("SELECT * FROM topics WHERE upper(board_code) = upper(?)", [board_code]))
            return rows[0] if rows else None

    def save_topic(self, name: str, board_code: str, board_name: str, aliases: list[str] | None = None) -> dict[str, Any]:
        current = self.get_topic_by_board(board_code)
        now = datetime.now()
        if current:
            with self.connection() as connection:
                connection.execute(
                    "UPDATE topics SET name=?, board_name=?, enabled=TRUE, disabled_at=NULL, updated_at=? WHERE id=?",
                    [name, board_name, now, current["id"]],
                )
            topic_id = str(current["id"])
        else:
            topic_id = uuid.uuid4().hex
            board_url = f"https://guba.eastmoney.com/list,{board_code.lower()}.html"
            with self.connection() as connection:
                connection.execute(
                    "INSERT INTO topics VALUES (?, ?, ?, ?, ?, TRUE, ?, ?, NULL)",
                    [topic_id, name, board_code.upper(), board_name, board_url, now, now],
                )
        values = {name, board_name, board_code.upper(), *(aliases or [])}
        with self.connection() as connection:
            for alias in sorted(str(item).strip() for item in values if str(item).strip()):
                connection.execute("INSERT OR IGNORE INTO topic_aliases VALUES (?, ?, ?)", [topic_id, alias, now])
        return self.get_topic(topic_id) or {}

    def update_topic(self, topic_id: str, *, name: str | None = None, enabled: bool | None = None) -> dict[str, Any] | None:
        topic = self.get_topic(topic_id)
        if not topic:
            return None
        next_name = str(name).strip() if name is not None else str(topic["name"])
        next_enabled = bool(enabled) if enabled is not None else bool(topic["enabled"])
        now = datetime.now()
        with self.connection() as connection:
            connection.execute(
                "UPDATE topics SET name=?, enabled=?, updated_at=?, disabled_at=? WHERE id=?",
                [next_name, next_enabled, now, None if next_enabled else now, topic_id],
            )
        return self.get_topic(topic_id)

    def save_membership(self, topic_id: str, membership_date: str, rows: list[dict[str, Any]], force: bool = False) -> int:
        with self.connection() as connection:
            existing = connection.execute(
                "SELECT count(*) FROM memberships WHERE topic_id=? AND membership_date=?",
                [topic_id, membership_date],
            ).fetchone()[0]
            if existing and not force:
                return int(existing)
            connection.execute("BEGIN TRANSACTION")
            try:
                if force:
                    connection.execute("DELETE FROM memberships WHERE topic_id=? AND membership_date=?", [topic_id, membership_date])
                for row in rows:
                    connection.execute(
                        """INSERT OR IGNORE INTO memberships VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        [
                            topic_id,
                            membership_date,
                            row["source_type"],
                            row["source_code"],
                            row["source_name"],
                            row["source_rank"],
                            row["hot_score"],
                            row.get("amount"),
                            row.get("turnover_rate"),
                            row.get("change_pct"),
                            row.get("main_net_inflow"),
                            row.get("discussion_count"),
                            datetime.now(),
                        ],
                    )
                connection.execute("COMMIT")
            except Exception:
                connection.execute("ROLLBACK")
                raise
        return len(rows)

    def latest_membership(self, topic_id: str) -> list[dict[str, Any]]:
        with self.connection() as connection:
            return self._rows(
                connection.execute(
                    """
                    SELECT * FROM memberships
                    WHERE topic_id=? AND membership_date=(SELECT max(membership_date) FROM memberships WHERE topic_id=?)
                    ORDER BY source_rank
                    """,
                    [topic_id, topic_id],
                )
            )

    def discussion_counts(self, topic_id: str, since: datetime) -> dict[str, int]:
        with self.connection() as connection:
            rows = self._rows(
                connection.execute(
                    """
                    SELECT source_code, count(*) AS count
                    FROM posts
                    WHERE topic_id=? AND published_at>=? AND source_state='production'
                      AND trim(title)<>'' AND trim(content)<>''
                    GROUP BY source_code
                    """,
                    [topic_id, since],
                )
            )
        return {str(row["source_code"]): int(row["count"]) for row in rows}

    def post_exists(self, topic_id: str, post_id: str) -> bool:
        with self.connection() as connection:
            return bool(
                connection.execute(
                    """
                    SELECT count(*) FROM posts
                    WHERE topic_id=? AND post_id=? AND source_state='production'
                      AND trim(title)<>'' AND trim(content)<>''
                    """,
                    [topic_id, post_id],
                ).fetchone()[0]
            )

    def source_post_count(self, topic_id: str, source_code: str) -> int:
        with self.connection() as connection:
            return int(
                connection.execute(
                    """
                    SELECT count(*) FROM posts
                    WHERE topic_id=? AND source_code=? AND source_state='production'
                      AND trim(title)<>'' AND trim(content)<>''
                    """,
                    [topic_id, source_code],
                ).fetchone()[0]
            )

    def update_post_interactions(self, topic_id: str, post_id: str, reads: int, replies: int) -> None:
        with self.connection() as connection:
            connection.execute(
                "UPDATE posts SET reads=?, replies=?, collected_at=? WHERE topic_id=? AND post_id=?",
                [max(0, reads), max(0, replies), datetime.now(), topic_id, post_id],
            )

    def save_post(self, row: dict[str, Any]) -> None:
        values = [
            row.get(key, "") if key == "author_name" else row[key]
            for key in (
                "topic_id", "source_id", "source_type", "source_code", "post_id", "post_type", "title", "content", "full_text",
                "normalized_url", "original_url", "author_hash", "author_name", "generic_username", "published_at", "collected_at", "reads", "replies",
                "content_hash", "near_text_key", "is_spam", "behavior_weight", "comments_collected", "comments_expected", "comments_truncated",
                "source_state",
            )
        ]
        placeholders = ",".join("?" for _ in values)
        with self.connection() as connection:
            connection.execute(
                f"""
                INSERT OR REPLACE INTO posts VALUES ({placeholders})
                """,
                values,
            )

    def save_comment(self, row: dict[str, Any]) -> None:
        self.save_comments_batch([row])

    def save_comments_batch(self, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        keys = (
            "topic_id", "post_id", "comment_id", "parent_comment_id", "content", "author_hash", "generic_username",
            "published_at", "collected_at", "likes", "content_hash", "is_spam", "behavior_weight", "source_state",
        )
        with self.connection() as connection:
            connection.execute("BEGIN TRANSACTION")
            try:
                for row in rows:
                    values = [row[key] for key in keys]
                    connection.execute(f"INSERT OR REPLACE INTO comments VALUES ({','.join('?' for _ in values)})", values)
                connection.execute("COMMIT")
            except Exception:
                connection.execute("ROLLBACK")
                raise

    def update_post_comments(self, topic_id: str, post_id: str, collected: int, expected: int, truncated: bool) -> None:
        with self.connection() as connection:
            connection.execute(
                "UPDATE posts SET comments_collected=?, comments_expected=?, comments_truncated=? WHERE topic_id=? AND post_id=?",
                [collected, expected, truncated, topic_id, post_id],
            )

    def save_rule_analysis(self, entity_type: str, entity_id: str, topic_id: str, result: dict[str, Any]) -> None:
        self.save_rule_analysis_batch([(entity_type, entity_id, topic_id, result)])

    def save_rule_analysis_batch(self, rows: list[tuple[str, str, str, dict[str, Any]]]) -> None:
        if not rows:
            return
        values: list[list[Any]] = []
        for entity_type, entity_id, topic_id, result in rows:
            signals = {
                "newbie": result.get("matched_newbie") or [],
                "professional": result.get("matched_professional") or [],
                "greed": result.get("matched_greed") or [],
                "fear": result.get("matched_fear") or [],
                "labels": result.get("labels") or [],
            }
            values.append(
                [
                    entity_type, entity_id, topic_id, result.get("method_version") or METHOD_VERSION,
                    result["newbie_score"], result["greed_score"], result["fear_score"], result["buy_intent"], result["sell_intent"],
                    result["sentiment_extreme"], result["confidence"], result["level"], result["is_spam"], result["behavior_weight"],
                    self._json(signals), result.get("reason") or "", datetime.now(),
                ]
            )
        with self.connection() as connection:
            connection.execute("BEGIN TRANSACTION")
            try:
                for row in values:
                    connection.execute("INSERT OR REPLACE INTO rule_analyses VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", row)
                connection.execute("COMMIT")
            except Exception:
                connection.execute("ROLLBACK")
                raise

    def queue_llm(self, entity_type: str, entity_id: str, topic_id: str) -> None:
        self.queue_llm_batch([(entity_type, entity_id, topic_id)])

    def queue_llm_batch(self, rows: list[tuple[str, str, str]]) -> None:
        if not rows:
            return
        now = datetime.now()
        with self.connection() as connection:
            connection.execute("BEGIN TRANSACTION")
            try:
                for entity_type, entity_id, topic_id in rows:
                    connection.execute(
                        "INSERT OR IGNORE INTO llm_jobs VALUES (?, ?, ?, 'pending', 0, ?, ?, '')",
                        [entity_type, entity_id, topic_id, now, now],
                    )
                connection.execute("COMMIT")
            except Exception:
                connection.execute("ROLLBACK")
                raise

    def pending_llm_jobs(self, limit: int = 2000) -> list[dict[str, Any]]:
        with self.connection() as connection:
            return self._rows(
                connection.execute(
                    "SELECT * FROM llm_jobs WHERE status IN ('pending','retry') ORDER BY created_at LIMIT ?",
                    [max(1, min(int(limit), 2000))],
                )
            )

    def llm_job_payload(self, job: dict[str, Any]) -> dict[str, Any] | None:
        table = "posts" if job["entity_type"] == "post" else "comments"
        id_column = "post_id" if job["entity_type"] == "post" else "comment_id"
        content_column = "full_text" if job["entity_type"] == "post" else "content"
        with self.connection() as connection:
            rows = self._rows(
                connection.execute(
                    f"""
                    SELECT e.{id_column} AS entity_id, e.{content_column} AS text, r.*
                    FROM {table} e
                    JOIN rule_analyses r ON r.entity_type=? AND r.entity_id=e.{id_column} AND r.topic_id=e.topic_id AND r.method_version=?
                    WHERE e.{id_column}=? AND e.topic_id=?
                    LIMIT 1
                    """,
                    [job["entity_type"], METHOD_VERSION, job["entity_id"], job["topic_id"]],
                )
            )
            return rows[0] if rows else None

    def save_llm_analysis(self, job: dict[str, Any], result: dict[str, Any], model: str, metadata: dict[str, Any]) -> None:
        now = datetime.now()
        with self.connection() as connection:
            connection.execute("BEGIN TRANSACTION")
            try:
                connection.execute(
                    """
                    INSERT OR REPLACE INTO llm_analyses VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        job["entity_type"], job["entity_id"], job["topic_id"], METHOD_VERSION, model,
                        result["newbie_score"], result["greed_score"], result["fear_score"], result["buy_intent"], result["sell_intent"],
                        result["confidence"], self._json(result.get("labels") or []), str(result.get("reason") or "")[:500],
                        self._json(metadata), now,
                    ],
                )
                connection.execute(
                    "UPDATE llm_jobs SET status='completed', attempts=attempts+1, updated_at=?, last_error='' WHERE entity_type=? AND entity_id=? AND topic_id=?",
                    [now, job["entity_type"], job["entity_id"], job["topic_id"]],
                )
                connection.execute("COMMIT")
            except Exception:
                connection.execute("ROLLBACK")
                raise

    def fail_llm_job(self, job: dict[str, Any], error: str) -> None:
        with self.connection() as connection:
            connection.execute(
                """
                UPDATE llm_jobs SET status=CASE WHEN attempts+1>=3 THEN 'failed' ELSE 'retry' END,
                attempts=attempts+1, updated_at=?, last_error=? WHERE entity_type=? AND entity_id=? AND topic_id=?
                """,
                [datetime.now(), str(error)[:500], job["entity_type"], job["entity_id"], job["topic_id"]],
            )

    def load_threads(self, topic_id: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
        with self.connection() as connection:
            posts = self._rows(
                connection.execute(
                    """
                    SELECT p.*, r.newbie_score, r.greed_score, r.fear_score, r.buy_intent, r.sell_intent,
                           r.sentiment_extreme, r.level, r.confidence AS rule_confidence,
                           l.newbie_score AS llm_newbie_score, l.greed_score AS llm_greed_score,
                           l.fear_score AS llm_fear_score, l.buy_intent AS llm_buy_intent,
                           l.sell_intent AS llm_sell_intent, l.confidence AS llm_confidence
                    FROM posts p
                    JOIN rule_analyses r ON r.entity_type='post' AND r.entity_id=p.post_id AND r.topic_id=p.topic_id AND r.method_version=?
                    LEFT JOIN llm_analyses l ON l.entity_type='post' AND l.entity_id=p.post_id AND l.topic_id=p.topic_id AND l.method_version=?
                    WHERE p.topic_id=? AND p.published_at>=? AND p.published_at<?
                      AND p.source_state='production' AND trim(p.title)<>'' AND trim(p.content)<>''
                    ORDER BY p.published_at DESC
                    """,
                    [METHOD_VERSION, METHOD_VERSION, topic_id, start, end],
                )
            )
            comments = self._rows(
                connection.execute(
                    """
                    SELECT c.*, r.newbie_score, r.greed_score, r.fear_score, r.buy_intent, r.sell_intent,
                           r.sentiment_extreme, r.level, r.confidence AS rule_confidence,
                           l.newbie_score AS llm_newbie_score, l.greed_score AS llm_greed_score,
                           l.fear_score AS llm_fear_score, l.buy_intent AS llm_buy_intent,
                           l.sell_intent AS llm_sell_intent, l.confidence AS llm_confidence
                    FROM comments c
                    JOIN rule_analyses r ON r.entity_type='comment' AND r.entity_id=c.comment_id AND r.topic_id=c.topic_id AND r.method_version=?
                    LEFT JOIN llm_analyses l ON l.entity_type='comment' AND l.entity_id=c.comment_id AND l.topic_id=c.topic_id AND l.method_version=?
                    WHERE c.topic_id=? AND c.post_id IN (
                         SELECT post_id FROM posts
                         WHERE topic_id=? AND published_at>=? AND published_at<?
                           AND source_state='production' AND trim(title)<>'' AND trim(content)<>''
                    ) AND c.source_state='production'
                    """,
                    [METHOD_VERSION, METHOD_VERSION, topic_id, topic_id, start, end],
                )
            )
        grouped: dict[str, list[dict[str, Any]]] = {}
        for comment in comments:
            grouped.setdefault(str(comment["post_id"]), []).append(comment)
        for post in posts:
            post["comments"] = grouped.get(str(post["post_id"]), [])
        return posts

    def save_hourly_snapshot(self, topic_id: str, snapshot_at: datetime, payload: dict[str, Any]) -> None:
        with self.connection() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO hourly_snapshots VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    topic_id, snapshot_at, METHOD_VERSION, payload["data_status"], payload["baseline_state"], payload["coverage"],
                    payload["sample_count"], payload["llm_coverage"], payload.get("mom_index"), payload.get("buy_index"),
                    payload.get("sell_index"), payload.get("greed_index"), payload.get("fear_index"), payload.get("discussion_heat"),
                    payload.get("propagation_breadth"), payload.get("comment_resonance"), payload.get("acceleration"),
                    payload.get("comprehensive_heat"), self._json(payload), self._json(payload.get("warnings") or []),
                ],
            )

    def latest_snapshot(self, topic_id: str) -> dict[str, Any] | None:
        with self.connection() as connection:
            rows = self._rows(
                connection.execute(
                    "SELECT * FROM hourly_snapshots WHERE topic_id=? ORDER BY snapshot_at DESC LIMIT 1",
                    [topic_id],
                )
            )
        if not rows:
            return None
        raw = self._loads(rows[0].get("raw_json"), {})
        raw.setdefault("snapshot_at", rows[0]["snapshot_at"])
        return raw

    def snapshot_history(self, topic_id: str, since: datetime) -> list[dict[str, Any]]:
        with self.connection() as connection:
            rows = self._rows(
                connection.execute(
                    "SELECT * FROM hourly_snapshots WHERE topic_id=? AND snapshot_at>=? ORDER BY snapshot_at",
                    [topic_id, since],
                )
            )
        return [self._loads(row.get("raw_json"), row) for row in rows]

    def baseline_values(self, topic_id: str, since: datetime) -> dict[str, list[float]]:
        fields = ("raw_posts", "raw_comments", "raw_reads_replies", "raw_participants", "comment_volume")
        output = {field: [] for field in fields}
        for row in self.snapshot_history(topic_id, since):
            for field in fields:
                value = row.get(field)
                if value is not None:
                    output[field].append(float(value))
        return output

    def snapshot_span_days(self, topic_id: str) -> float:
        with self.connection() as connection:
            row = connection.execute(
                "SELECT min(snapshot_at), max(snapshot_at) FROM hourly_snapshots WHERE topic_id=?",
                [topic_id],
            ).fetchone()
        if not row or not row[0] or not row[1]:
            return 0.0
        return max(0.0, (row[1] - row[0]).total_seconds() / 86400)

    def save_weekly_snapshot(self, topic_id: str, week_start: str, payload: dict[str, Any], finalized: bool) -> None:
        with self.connection() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO weekly_snapshots VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    topic_id, week_start, finalized, METHOD_VERSION, payload.get("comprehensive_heat"), payload.get("mom_index"),
                    payload.get("buy_index"), payload.get("sell_index"), payload.get("summary") or "", self._json(payload), datetime.now(),
                ],
            )

    def weekly_snapshot(self, topic_id: str, week_start: str) -> dict[str, Any] | None:
        with self.connection() as connection:
            rows = self._rows(
                connection.execute(
                    "SELECT * FROM weekly_snapshots WHERE topic_id=? AND week_start=? ORDER BY updated_at DESC LIMIT 1",
                    [topic_id, week_start],
                )
            )
        return self._loads(rows[0].get("raw_json"), {}) if rows else None

    def list_evidence(self, topic_id: str | None, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        where = "WHERE p.topic_id=?" if topic_id else "WHERE 1=1"
        params: list[Any] = [topic_id] if topic_id else []
        params.extend([max(1, min(limit, 200)), max(0, offset)])
        with self.connection() as connection:
            rows = self._rows(
                connection.execute(
                    f"""
                    SELECT p.topic_id, t.name AS topic_name,
                           CASE WHEN lower(p.source_code)=lower(t.board_code) THEN t.name
                                ELSE coalesce((SELECT m.source_name FROM memberships m
                                               WHERE m.topic_id=p.topic_id AND lower(m.source_code)=lower(p.source_code)
                                               ORDER BY m.membership_date DESC LIMIT 1), p.source_code)
                           END AS source_name,
                           p.source_code, p.author_name, p.title, p.content, p.original_url AS url,
                           p.published_at, p.reads, p.replies, p.comments_collected, p.comments_truncated,
                           r.newbie_score, r.greed_score, r.fear_score, r.buy_intent, r.sell_intent,
                           r.level, r.reason, r.signals_json
                    FROM posts p JOIN topics t ON t.id=p.topic_id
                    JOIN rule_analyses r ON r.entity_type='post' AND r.entity_id=p.post_id AND r.topic_id=p.topic_id AND r.method_version='{METHOD_VERSION}'
                    {where} AND p.source_state='production' AND trim(p.title)<>'' AND trim(p.content)<>''
                    ORDER BY p.published_at DESC LIMIT ? OFFSET ?
                    """,
                    params,
                )
            )
        for row in rows:
            row["signals"] = self._loads(row.pop("signals_json", ""), {})
        return rows

    def count_evidence(self, topic_id: str | None) -> int:
        where = "WHERE p.topic_id=?" if topic_id else "WHERE 1=1"
        params: list[Any] = [topic_id] if topic_id else []
        with self.connection() as connection:
            row = connection.execute(
                f"""
                SELECT COUNT(*)
                FROM posts p
                JOIN rule_analyses r ON r.entity_type='post' AND r.entity_id=p.post_id
                    AND r.topic_id=p.topic_id AND r.method_version='{METHOD_VERSION}'
                {where} AND p.source_state='production' AND trim(p.title)<>'' AND trim(p.content)<>''
                """,
                params,
            ).fetchone()
            return int(row[0] or 0) if row else 0

    def list_comments(self, topic_id: str, limit: int = 30, offset: int = 0) -> dict[str, Any]:
        page_limit = max(1, min(limit, 100))
        page_offset = max(0, offset)
        with self.connection() as connection:
            total_row = connection.execute(
                """
                SELECT count(*)
                FROM comments c
                JOIN posts p ON p.topic_id=c.topic_id AND p.post_id=c.post_id
                WHERE c.topic_id=? AND c.source_state='production'
                  AND p.source_state='production' AND trim(p.title)<>'' AND trim(p.content)<>''
                """,
                [topic_id],
            ).fetchone()
            rows = self._rows(
                connection.execute(
                    f"""
                    SELECT c.topic_id, c.post_id, c.comment_id, c.parent_comment_id,
                           c.content, c.published_at, c.likes, c.author_hash,
                           p.source_code, p.title AS post_title, p.original_url AS post_url,
                           r.newbie_score, r.greed_score, r.fear_score, r.buy_intent, r.sell_intent,
                           r.level, r.reason, r.signals_json
                    FROM comments c
                    JOIN posts p ON p.topic_id=c.topic_id AND p.post_id=c.post_id
                    LEFT JOIN rule_analyses r ON r.entity_type='comment'
                      AND r.entity_id=c.comment_id AND r.topic_id=c.topic_id
                      AND r.method_version='{METHOD_VERSION}'
                    WHERE c.topic_id=? AND c.source_state='production'
                      AND p.source_state='production' AND trim(p.title)<>'' AND trim(p.content)<>''
                    ORDER BY c.published_at DESC, c.comment_id DESC
                    LIMIT ? OFFSET ?
                    """,
                    [topic_id, page_limit, page_offset],
                )
            )
        for row in rows:
            row["signals"] = self._loads(row.pop("signals_json", ""), {})
        return {"items": rows, "total": int(total_row[0] if total_row else 0)}

    def source_states(self, topic_id: str) -> list[dict[str, Any]]:
        with self.connection() as connection:
            return self._rows(connection.execute("SELECT * FROM source_states WHERE topic_id=? ORDER BY source_type, source_code", [topic_id]))

    def reset_validation_blocks(self, topic_id: str) -> None:
        with self.connection() as connection:
            connection.execute(
                """
                UPDATE source_states
                SET status='failed', validation_blocked=FALSE, last_error='等待重新采集', last_attempt_at=?
                WHERE topic_id=? AND validation_blocked=TRUE
                """,
                [datetime.now(), topic_id],
            )

    def update_source_state(
        self,
        topic_id: str,
        source_id: str,
        source_code: str,
        source_type: str,
        *,
        ok: bool,
        error: str = "",
        validation_blocked: bool = False,
        status: str | None = None,
    ) -> None:
        now = datetime.now()
        with self.connection() as connection:
            current = self._rows(connection.execute("SELECT * FROM source_states WHERE topic_id=? AND source_id=?", [topic_id, source_id]))
            reachable = ok or status == "partial"
            failures = 0 if reachable else int(current[0]["consecutive_failures"] if current else 0) + 1
            last_success = now if reachable else (current[0].get("last_success_at") if current else None)
            next_status = status or ("ok" if ok else "blocked" if validation_blocked else "failed")
            connection.execute(
                "INSERT OR REPLACE INTO source_states VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [topic_id, source_id, source_code, source_type, next_status, failures, last_success, now, error[:500], validation_blocked],
            )

    def start_run(self, task_type: str) -> str:
        run_id = uuid.uuid4().hex
        with self.connection() as connection:
            connection.execute(
                """
                UPDATE collection_runs
                SET status='failed', finished_at=?, error='上一次采集进程中断或超时，已由新任务自动收敛'
                WHERE task_type=? AND status='running' AND started_at<?
                """,
                [datetime.now(), task_type, datetime.now() - timedelta(minutes=50)],
            )
            connection.execute(
                "INSERT INTO collection_runs VALUES (?, ?, 'running', ?, NULL, 0, 0, 0, '{}', '')",
                [run_id, task_type, datetime.now()],
            )
        return run_id

    def finish_run(self, run_id: str, status: str, *, topic_count: int, success_count: int, failure_count: int, details: Any, error: str = "") -> None:
        with self.connection() as connection:
            connection.execute(
                """
                UPDATE collection_runs SET status=?, finished_at=?, topic_count=?, success_count=?, failure_count=?, details_json=?, error=? WHERE id=?
                """,
                [status, datetime.now(), topic_count, success_count, failure_count, self._json(details), error[:1000], run_id],
            )

    def list_runs(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connection() as connection:
            rows = self._rows(connection.execute("SELECT * FROM collection_runs ORDER BY started_at DESC LIMIT ?", [max(1, min(limit, 500))]))
        for row in rows:
            row["details"] = self._loads(row.pop("details_json", ""), {})
        return rows

    def cleanup_raw(self, days: int = RAW_RETENTION_DAYS) -> dict[str, int]:
        cutoff = datetime.now() - timedelta(days=max(1, days))
        with self.connection() as connection:
            comments = connection.execute("SELECT count(*) FROM comments WHERE collected_at<?", [cutoff]).fetchone()[0]
            posts = connection.execute("SELECT count(*) FROM posts WHERE collected_at<?", [cutoff]).fetchone()[0]
            connection.execute("DELETE FROM comments WHERE collected_at<?", [cutoff])
            connection.execute("DELETE FROM posts WHERE collected_at<?", [cutoff])
        return {"posts": int(posts), "comments": int(comments)}
