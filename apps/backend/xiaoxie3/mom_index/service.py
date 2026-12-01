from __future__ import annotations

import logging
import math
import re
import random
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from functools import lru_cache
from statistics import mean
from typing import Any

from ..config import MomIndexConfig, get_settings
from .constants import (
    MAX_ACTIVE_TOPICS,
    MAX_COMMENTS_PER_POST,
    METHOD_VERSION,
    SOURCE_STATE_PRODUCTION,
)
from .eastmoney import EastmoneyGubaAdapter, GubaError, VerificationRequired, canonical_post_url, parse_datetime
from .llm import MomIndexLlmClient
from .metrics import (
    acceleration_score,
    aggregate_sources,
    behavior_indices,
    blend_scores,
    comment_weight,
    comprehensive_heat,
    cross_source_cluster_ratio,
    merge_thread,
    percentile_rank,
    propagation_breadth,
)
from .rules import GENERIC_USERNAME_RE, analyze_text, author_hash, content_hash, near_text_key, strip_html
from .store import MomIndexStore

logger = logging.getLogger(__name__)


class MomIndexService:
    def __init__(
        self,
        store: MomIndexStore | None = None,
        adapter: EastmoneyGubaAdapter | None = None,
        llm: MomIndexLlmClient | None = None,
    ) -> None:
        self.store = store or MomIndexStore()
        self.adapter = adapter or EastmoneyGubaAdapter()
        self.llm = llm or MomIndexLlmClient()

    def search_topics(self, query: str) -> dict[str, Any]:
        match = re.search(r"(?i)BK\d{3,6}", str(query or ""))
        normalized_query = match.group(0).upper() if match else query
        candidates = self.adapter.search_boards(normalized_query)
        return self._envelope({"query": query, "candidates": candidates}, coverage=1 if candidates else 0, sample_count=len(candidates))

    def add_topic(self, payload: dict[str, Any]) -> dict[str, Any]:
        board_code = str(payload.get("board_code") or "").strip().upper()
        board_name = str(payload.get("board_name") or payload.get("name") or "").strip()
        name = str(payload.get("name") or board_name).strip()
        if not board_code.startswith("BK") or not board_code[2:].isdigit():
            raise ValueError("board_code 必须是东方财富 BK 板块代码")
        if not name or not board_name:
            raise ValueError("题材名称和板块名称不能为空")
        existing = self.store.get_topic_by_board(board_code)
        active_count = len(self.store.list_topics(enabled_only=True))
        if not existing and active_count >= MAX_ACTIVE_TOPICS:
            raise ValueError("最多同时启用20个题材")
        topic = self.store.save_topic(name, board_code, board_name, aliases=payload.get("aliases") or [])
        self.refresh_memberships(topic_ids=[str(topic["id"])])
        return self.topic_detail(str(topic["id"]))

    def update_topic(self, topic_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        enabled = payload.get("enabled")
        if enabled is True:
            topic = self.store.get_topic(topic_id)
            active_count = len(self.store.list_topics(enabled_only=True))
            if topic and not topic["enabled"] and active_count >= MAX_ACTIVE_TOPICS:
                raise ValueError("最多同时启用20个题材")
        topic = self.store.update_topic(topic_id, name=payload.get("name"), enabled=enabled)
        if not topic:
            raise KeyError(topic_id)
        return self.topic_detail(topic_id)

    def disable_topic(self, topic_id: str) -> dict[str, Any]:
        topic = self.store.update_topic(topic_id, enabled=False)
        if not topic:
            raise KeyError(topic_id)
        return self._envelope({"topic": topic}, coverage=1, sample_count=0)

    def refresh_memberships(self, topic_ids: list[str] | None = None, force: bool = False) -> dict[str, Any]:
        topics = self._topics(topic_ids)
        run_id = self.store.start_run("membership_daily")
        if not topics:
            details = [{"message": "无观察目标"}]
            self.store.finish_run(run_id, "success", topic_count=0, success_count=0, failure_count=0, details=details)
            return self._run_result(run_id, "success", details)
        if _quiet_hours():
            details = [{"message": "夜间静默期，未执行东方财富成员更新"}]
            self.store.finish_run(run_id, "success", topic_count=len(topics), success_count=0, failure_count=0, details=details)
            return self._run_result(run_id, "success", details)
        details: list[dict[str, Any]] = []
        success = 0
        topic_gap = _topic_gap_seconds(len(topics))
        for index, topic in enumerate(topics):
            try:
                rows = self._rank_members(topic, force=force)
                saved = self.store.save_membership(str(topic["id"]), datetime.now().date().isoformat(), rows, force=force)
                if force:
                    self.store.reset_validation_blocks(str(topic["id"]))
                    for row in rows:
                        self.adapter.clear_cooldown(str(row.get("source_code") or ""))
                details.append({"topic_id": topic["id"], "status": "success", "member_count": saved})
                success += 1
            except Exception as exc:
                details.append({"topic_id": topic["id"], "status": "failed", "error": _safe_error(exc)})
            if index < len(topics) - 1:
                _sleep(_human_delay(topic_gap))
        status = _run_status(len(topics), success)
        self.store.finish_run(run_id, status, topic_count=len(topics), success_count=success, failure_count=len(topics) - success, details=details)
        return self._run_result(run_id, status, details)

    def _rank_members(self, topic: dict[str, Any], force: bool = False) -> list[dict[str, Any]]:
        members = self.adapter.board_constituents(str(topic["board_code"]), force=force)
        discussions = self.store.discussion_counts(str(topic["id"]), datetime.now() - timedelta(hours=24))
        prepared: list[dict[str, Any]] = []
        for row in members:
            code = str(row.get("f12") or "").strip()
            name = str(row.get("f14") or "").strip()
            if len(code) != 6 or not code.isdigit() or not name:
                continue
            prepared.append(
                {
                    "source_code": code,
                    "source_name": name,
                    "amount": _number(row.get("f6")),
                    "turnover_rate": _number(row.get("f8")),
                    "change_pct": _number(row.get("f3")),
                    "main_net_inflow": _number(row.get("f62")),
                    "discussion_count": float(discussions.get(code, 0)),
                }
            )
        if not prepared:
            raise GubaError("板块成分中没有可用A股代码")
        use_discussion = any(row["discussion_count"] > 0 for row in prepared)
        fields = {
            "amount": 0.35,
            "turnover_rate": 0.25,
            "change_pct": 0.15,
            "main_net_inflow": 0.10,
            "discussion_count": 0.15,
        }
        if not use_discussion:
            fields.pop("discussion_count")
        weight_sum = sum(fields.values())
        baselines = {
            "amount": [abs(row["amount"]) for row in prepared],
            "turnover_rate": [abs(row["turnover_rate"]) for row in prepared],
            "change_pct": [abs(row["change_pct"]) for row in prepared],
            "main_net_inflow": [abs(row["main_net_inflow"]) for row in prepared],
            "discussion_count": [row["discussion_count"] for row in prepared],
        }
        for row in prepared:
            score = 0.0
            for field, weight in fields.items():
                value = abs(row[field]) if field != "discussion_count" else row[field]
                score += percentile_rank(value, baselines[field]) * (weight / weight_sum)
            row["hot_score"] = round(score, 2)
        top = sorted(prepared, key=lambda row: (row["hot_score"], row["amount"]), reverse=True)[:5]
        output = [
            {
                "source_type": "board",
                "source_code": str(topic["board_code"]).lower(),
                "source_name": str(topic["board_name"]),
                "source_rank": 0,
                "hot_score": 100.0,
            }
        ]
        for rank, row in enumerate(top, start=1):
            output.append({"source_type": "stock", "source_rank": rank, **row})
        return output

    def collect(self, topic_ids: list[str] | None = None) -> dict[str, Any]:
        topics = self._topics(topic_ids)
        run_id = self.store.start_run("hourly_collect")
        if not topics:
            details = [{"message": "无观察目标"}]
            self.store.finish_run(run_id, "success", topic_count=0, success_count=0, failure_count=0, details=details)
            return self._run_result(run_id, "success", details)
        if _quiet_hours():
            details = [{"message": "夜间静默期，未执行东方财富采集"}]
            self.store.finish_run(run_id, "success", topic_count=len(topics), success_count=0, failure_count=0, details=details)
            return self._run_result(run_id, "success", details)
        details: list[dict[str, Any]] = []
        source_statuses: list[str] = []
        topic_gap = _topic_gap_seconds(len(topics))
        for index, topic in enumerate(topics):
            try:
                detail = self._collect_topic(topic, topic_count=len(topics))
                details.append(detail)
                source_statuses.append(str(detail["status"]))
            except Exception as exc:
                logger.warning("宝妈指数题材采集失败：%s", _safe_error(exc))
                details.append({"topic_id": topic["id"], "status": "failed", "error": _safe_error(exc)})
                source_statuses.append("failed")
            if index < len(topics) - 1:
                _sleep(_human_delay(topic_gap))
        success = sum(status == "success" for status in source_statuses)
        partial = sum(status == "partial" for status in source_statuses)
        status = _run_status(len(topics), success, partial)
        self.store.finish_run(
            run_id,
            status,
            topic_count=len(topics),
            success_count=success,
            failure_count=len(topics) - success - partial,
            details=details,
        )
        self.refresh_snapshots(topic_ids=topic_ids)
        return self._run_result(run_id, status, details)

    def _collect_topic(self, topic: dict[str, Any], topic_count: int = 1) -> dict[str, Any]:
        memberships = self.store.latest_membership(str(topic["id"]))
        if not memberships:
            self.refresh_memberships([str(topic["id"])])
            memberships = self.store.latest_membership(str(topic["id"]))
        known_sources = {
            (str(row["source_type"]), str(row["source_code"]).lower()): row
            for row in self.store.source_states(str(topic["id"]))
        }
        source_results: list[dict[str, Any]] = []
        new_posts = 0
        new_comments = 0
        source_gap = _source_gap_seconds(topic_count, len(memberships))
        recovery_attempts = 0
        config = get_settings().mom_index
        for index, membership in enumerate(memberships):
            source_code = str(membership["source_code"])
            source_type = str(membership["source_type"])
            source_id = f"{topic['id']}:{source_type}:{source_code.lower()}"
            previous_state = known_sources.get((source_type, source_code.lower()))
            recovery_probe = False
            if previous_state and bool(previous_state.get("validation_blocked")):
                if _source_recovery_due(previous_state, recovery_attempts, config):
                    recovery_attempts += 1
                    clear_cooldown = getattr(self.adapter, "clear_cooldown", None)
                    if callable(clear_cooldown):
                        clear_cooldown(source_code)
                    recovery_probe = bool(config.recovery_probe_only)
                    logger.info("宝妈指数自动试探恢复来源 %s", source_code)
                else:
                    source_results.append(
                        {
                            "source_code": source_code,
                            "status": "blocked",
                            "error": str(previous_state.get("last_error") or "东方财富来源已被验证页阻断"),
                            "recovery": "cooldown",
                        }
                    )
                    if index < len(memberships) - 1:
                        _sleep(_human_delay(source_gap))
                    continue
            try:
                initial = self.store.source_post_count(str(topic["id"]), source_code) == 0
                if recovery_probe:
                    list_pages = 1
                    list_page_size = config.recovery_probe_page_size
                else:
                    list_pages = config.collect_initial_list_pages if initial else config.collect_incremental_list_pages
                    list_page_size = config.collect_list_page_size
                list_rows = self.adapter.fetch_posts(source_code, pages=list_pages, page_size=list_page_size)
                if recovery_probe:
                    self.store.update_source_state(
                        str(topic["id"]),
                        source_id,
                        source_code,
                        source_type,
                        ok=True,
                        status="partial",
                        error=f"恢复探针成功，获取到{len(list_rows)}条列表；下轮再采集正文",
                    )
                    source_results.append(
                        {
                            "source_code": source_code,
                            "status": "partial",
                            "new_posts": 0,
                            "new_comments": 0,
                            "recovery": "probe_ok",
                            "probe_posts": len(list_rows),
                        }
                    )
                    if index < len(memberships) - 1:
                        _sleep(_human_delay(source_gap))
                    continue
                source_new_posts = 0
                source_new_comments = 0
                detail_failures = 0
                incomplete_posts = 0
                comment_failures = 0
                detail_attempts = 0
                comment_attempts = 0
                for item in list_rows:
                    post_id = str(item.get("post_id") or "")
                    if not post_id:
                        continue
                    list_post_type = int(_number(item.get("post_type")))
                    published = parse_datetime(item.get("post_publish_time"))
                    if published < datetime.now() - timedelta(days=3):
                        continue
                    reads = int(_number(item.get("post_click_count")))
                    replies = int(_number(item.get("post_comment_count")))
                    if self.store.post_exists(str(topic["id"]), post_id):
                        self.store.update_post_interactions(str(topic["id"]), post_id, reads, replies)
                        continue
                    if detail_attempts >= config.max_detail_posts_per_source_per_run:
                        break
                    detail_attempts += 1
                    try:
                        detail = self.adapter.fetch_post_detail(post_id, list_post_type, source_code)
                        title = _clean_text(
                            detail.get("post_title"),
                            item.get("post_title"),
                            detail.get("post_subject"),
                            item.get("post_subject"),
                        )
                        content = _clean_text(
                            detail.get("content_text"),
                            detail.get("post_content"),
                            detail.get("post_abstract"),
                            item.get("post_content"),
                            item.get("post_abstract"),
                        )
                        if not title or not content:
                            incomplete_posts += 1
                            continue
                        username = str((detail.get("post_user") or {}).get("user_nickname") or item.get("user_nickname") or "")
                        analysis = analyze_text(title, content, username)
                        original_url = canonical_post_url(source_code, post_id)
                        post_type = int(_number(detail.get("post_type"))) or list_post_type
                        published = parse_datetime(detail.get("post_publish_time") or item.get("post_publish_time"))
                        full_text = f"{title} {content}".strip()
                        row = {
                            "topic_id": str(topic["id"]),
                            "source_id": source_id,
                            "source_type": source_type,
                            "source_code": source_code,
                            "post_id": post_id,
                            "post_type": post_type,
                            "title": title,
                            "content": content,
                            "full_text": full_text,
                            "normalized_url": original_url.lower(),
                            "original_url": original_url,
                            "author_hash": author_hash(username),
                            "author_name": username,
                            "generic_username": bool(GENERIC_USERNAME_RE.fullmatch(username.strip())),
                            "published_at": published,
                            "collected_at": datetime.now(),
                            "reads": int(_number(detail.get("post_click_count") or reads)),
                            "replies": int(_number(detail.get("post_comment_count") or replies)),
                            "content_hash": content_hash(full_text),
                            "near_text_key": near_text_key(full_text),
                            "is_spam": analysis.is_spam,
                            "behavior_weight": analysis.behavior_weight,
                            "comments_collected": 0,
                            "comments_expected": int(_number(detail.get("post_comment_count") or replies)),
                            "comments_truncated": False,
                            "source_state": SOURCE_STATE_PRODUCTION,
                        }
                        self.store.save_post(row)
                        self.store.save_rule_analysis("post", post_id, str(topic["id"]), analysis.model_dump())
                        source_new_posts += 1
                        if (
                            not analysis.is_spam
                            and analysis.newbie_score >= 20
                            and len(content.replace(" ", "")) < 1000
                            and comment_attempts < config.max_comment_posts_per_source_per_run
                        ):
                            self.store.queue_llm("post", post_id, str(topic["id"]))
                            comment_attempts += 1
                            comment_limit = min(MAX_COMMENTS_PER_POST, int(config.max_comments_per_post_per_run))
                            comment_result = self.adapter.fetch_comments(post_id, post_type, comment_limit, source_code)
                            comment_rows: list[dict[str, Any]] = []
                            comment_analyses: list[tuple[str, str, str, dict[str, Any]]] = []
                            comment_jobs: list[tuple[str, str, str]] = []
                            for comment in comment_result["comments"]:
                                comment_id = str(comment.get("reply_id") or "")
                                text = str(comment.get("reply_text") or "").strip()
                                comment_user = str((comment.get("reply_user") or {}).get("user_nickname") or "")
                                if not comment_id or not text:
                                    continue
                                try:
                                    comment_analysis = analyze_text("", text, comment_user)
                                    comment_rows.append(
                                        {
                                            "topic_id": str(topic["id"]),
                                            "post_id": post_id,
                                            "comment_id": comment_id,
                                            "parent_comment_id": comment.get("parent_comment_id"),
                                            "content": text,
                                            "author_hash": author_hash(comment_user),
                                            "generic_username": bool(GENERIC_USERNAME_RE.fullmatch(comment_user.strip())),
                                            "published_at": parse_datetime(comment.get("reply_publish_time") or comment.get("reply_time")),
                                            "collected_at": datetime.now(),
                                            "likes": int(_number(comment.get("reply_like_count"))),
                                            "content_hash": content_hash(text),
                                            "is_spam": comment_analysis.is_spam,
                                            "behavior_weight": comment_analysis.behavior_weight,
                                            "source_state": SOURCE_STATE_PRODUCTION,
                                        }
                                    )
                                    comment_analyses.append(("comment", comment_id, str(topic["id"]), comment_analysis.model_dump()))
                                    if not comment_analysis.is_spam:
                                        comment_jobs.append(("comment", comment_id, str(topic["id"])))
                                except Exception as exc:
                                    comment_failures += 1
                                    logger.info("宝妈指数跳过不可用评论 %s：%s", comment_id, _safe_error(exc))
                            self.store.save_comments_batch(comment_rows)
                            self.store.save_rule_analysis_batch(comment_analyses)
                            self.store.queue_llm_batch(comment_jobs)
                            source_new_comments += len(comment_rows)
                            self.store.update_post_comments(
                                str(topic["id"]), post_id, len(comment_rows), int(comment_result["expected"]), bool(comment_result["truncated"])
                            )
                    except VerificationRequired:
                        raise
                    except Exception as exc:
                        detail_failures += 1
                        logger.info("宝妈指数跳过不可用帖子 %s：%s", post_id, _safe_error(exc))
                source_status = "partial" if detail_failures or incomplete_posts or comment_failures else "success"
                source_error = "; ".join(
                    item for item in (
                        f"{detail_failures}条正文详情失败" if detail_failures else "",
                        f"{incomplete_posts}条标题或正文不完整" if incomplete_posts else "",
                        f"{comment_failures}条评论字段不完整" if comment_failures else "",
                    ) if item
                )
                self.store.update_source_state(
                    str(topic["id"]),
                    source_id,
                    source_code,
                    source_type,
                    ok=source_status == "success",
                    status=source_status,
                    error=source_error,
                )
                new_posts += source_new_posts
                new_comments += source_new_comments
                source_results.append(
                    {
                        "source_code": source_code,
                        "status": source_status,
                        "new_posts": source_new_posts,
                        "new_comments": source_new_comments,
                        "detail_failures": detail_failures,
                        "incomplete_posts": incomplete_posts,
                        "comment_failures": comment_failures,
                    }
                )
            except VerificationRequired as exc:
                self.store.update_source_state(str(topic["id"]), source_id, source_code, source_type, ok=False, error=str(exc), validation_blocked=True)
                source_results.append({"source_code": source_code, "status": "blocked", "error": str(exc)})
            except Exception as exc:
                self.store.update_source_state(str(topic["id"]), source_id, source_code, source_type, ok=False, error=_safe_error(exc))
                source_results.append({"source_code": source_code, "status": "failed", "error": _safe_error(exc)})
            if index < len(memberships) - 1:
                _sleep(_human_delay(source_gap))
        statuses = [str(item.get("status")) for item in source_results]
        if statuses and all(item == "success" for item in statuses):
            topic_status = "success"
        elif any(item in {"success", "partial"} for item in statuses):
            topic_status = "partial"
        else:
            topic_status = "failed"
        return {
            "topic_id": topic["id"],
            "status": topic_status,
            "new_posts": new_posts,
            "new_comments": new_comments,
            "sources": source_results,
        }

    def process_llm_queue(self) -> dict[str, Any]:
        run_id = self.store.start_run("hourly_llm")
        if not self._topics(None):
            details = [{"message": "无观察目标"}]
            self.store.finish_run(run_id, "success", topic_count=0, success_count=0, failure_count=0, details=details)
            return self._run_result(run_id, "success", details)
        jobs = self.store.pending_llm_jobs(2000)
        if not jobs:
            self.store.finish_run(run_id, "success", topic_count=0, success_count=0, failure_count=0, details={"message": "队列为空"})
            return self._run_result(run_id, "success", [{"message": "队列为空"}])
        if not self.llm.configured():
            details = {"message": "LLM未配置，队列保留", "pending": len(jobs)}
            self.store.finish_run(run_id, "success", topic_count=len({job['topic_id'] for job in jobs}), success_count=0, failure_count=0, details=details)
            return self._run_result(run_id, "success", [details])
        payloads: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for job in jobs:
            payload = self.store.llm_job_payload(job)
            if payload:
                payload["entity_type"] = job["entity_type"]
                payloads.append((job, payload))
            else:
                self.store.fail_llm_job(job, "待分析实体或规则结果缺失")
        batches = [payloads[index : index + 50] for index in range(0, len(payloads), 50)]
        completed = 0
        failed = 0
        errors: list[str] = []
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="mom-index-llm") as executor:
            futures = {executor.submit(self.llm.analyze, [payload for _job, payload in batch]): batch for batch in batches}
            for future in as_completed(futures):
                batch = futures[future]
                try:
                    result = future.result()
                    for job, _payload in batch:
                        item = result.items.get(str(job["entity_id"]))
                        if item:
                            self.store.save_llm_analysis(job, item, result.model, result.metadata)
                            completed += 1
                        else:
                            self.store.fail_llm_job(job, "LLM结果缺少该实体")
                            failed += 1
                except Exception as exc:
                    errors.append(_safe_error(exc))
                    for job, _payload in batch:
                        self.store.fail_llm_job(job, _safe_error(exc))
                        failed += 1
        status = "success" if failed == 0 else "partial" if completed else "failed"
        details = {"processed": completed, "failed": failed, "queued": len(jobs), "errors": errors[:5]}
        self.store.finish_run(run_id, status, topic_count=len({job['topic_id'] for job in jobs}), success_count=completed, failure_count=failed, details=details)
        self.refresh_snapshots()
        return self._run_result(run_id, status, [details])

    def refresh_snapshots(self, topic_ids: list[str] | None = None, now: datetime | None = None) -> dict[str, Any]:
        current = now or datetime.now()
        topics = self._topics(topic_ids)
        if not topics:
            return self._envelope({"snapshots": []}, coverage=0, sample_count=0, warnings=["无观察目标"])
        prepared = {str(topic["id"]): self._prepare_topic(topic, current) for topic in topics}
        cross = {
            field: [float(item[field]) for item in prepared.values()]
            for field in ("raw_posts", "raw_comments", "raw_reads_replies", "raw_participants", "comment_volume")
        }
        snapshots: list[dict[str, Any]] = []
        for topic in topics:
            topic_id = str(topic["id"])
            payload = self._calculate_snapshot(topic, prepared[topic_id], cross, current)
            self.store.save_hourly_snapshot(topic_id, current.replace(second=0, microsecond=0), payload)
            snapshots.append(payload)
        return self._envelope({"snapshots": snapshots}, coverage=1 if snapshots else 0, sample_count=sum(item["sample_count"] for item in snapshots))

    def _prepare_topic(self, topic: dict[str, Any], now: datetime) -> dict[str, Any]:
        current_rows = self.store.load_threads(str(topic["id"]), now - timedelta(hours=24), now + timedelta(seconds=1))
        previous_rows = self.store.load_threads(str(topic["id"]), now - timedelta(hours=48), now - timedelta(hours=24))
        threads = [self._final_thread(row) for row in current_rows]
        previous_threads = [self._final_thread(row) for row in previous_rows]
        nonspam = [row for row in threads if not row.get("is_spam")]
        comments = [comment for row in threads for comment in row.get("final_comments", []) if not comment.get("is_spam")]
        participants = {row.get("author_hash") for row in nonspam if row.get("author_hash")}
        participants.update(comment.get("author_hash") for comment in comments if comment.get("author_hash"))
        previous_nonspam = [row for row in previous_threads if not row.get("is_spam")]
        previous_comments = [comment for row in previous_threads for comment in row.get("final_comments", []) if not comment.get("is_spam")]
        previous_participants = {row.get("author_hash") for row in previous_nonspam if row.get("author_hash")}
        previous_participants.update(comment.get("author_hash") for comment in previous_comments if comment.get("author_hash"))
        return {
            "threads": threads,
            "nonspam": nonspam,
            "comments": comments,
            "raw_posts": float(len(nonspam)),
            "raw_comments": float(len(comments)),
            "raw_reads_replies": float(sum(int(row.get("reads") or 0) + int(row.get("replies") or 0) for row in nonspam)),
            "raw_participants": float(len(participants)),
            "comment_volume": float(len(comments)),
            "previous": {"posts": len(previous_nonspam), "comments": len(previous_comments), "participants": len(previous_participants)},
        }

    @staticmethod
    def _final_analysis(row: dict[str, Any]) -> dict[str, Any]:
        rule = {field: row.get(field) for field in ("newbie_score", "greed_score", "fear_score", "buy_intent", "sell_intent", "sentiment_extreme")}
        llm = None
        if row.get("llm_confidence") is not None:
            llm = {
                "newbie_score": row.get("llm_newbie_score"), "greed_score": row.get("llm_greed_score"),
                "fear_score": row.get("llm_fear_score"), "buy_intent": row.get("llm_buy_intent"),
                "sell_intent": row.get("llm_sell_intent"), "confidence": row.get("llm_confidence"),
            }
        return {**row, **blend_scores(rule, llm)}

    def _final_thread(self, row: dict[str, Any]) -> dict[str, Any]:
        post = self._final_analysis(row)
        comments = [self._final_analysis(comment) for comment in row.get("comments", [])]
        merged = merge_thread(post, comments)
        merged["final_comments"] = comments
        return merged

    def _calculate_snapshot(
        self,
        topic: dict[str, Any],
        prepared: dict[str, Any],
        cross: dict[str, list[float]],
        now: datetime,
    ) -> dict[str, Any]:
        threads = prepared["threads"]
        memberships = self.store.latest_membership(str(topic["id"]))
        source_types = {f"{topic['id']}:{row['source_type']}:{str(row['source_code']).lower()}": str(row["source_type"]) for row in memberships}
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in threads:
            grouped.setdefault(str(row["source_id"]), []).append(row)
        source_scores = {source_id: behavior_indices(rows) for source_id, rows in grouped.items()}
        aggregate = aggregate_sources(source_scores, source_types)
        history = self.store.baseline_values(str(topic["id"]), now - timedelta(weeks=8))
        baseline_ready = self.store.snapshot_span_days(str(topic["id"])) >= 55
        baseline = history if baseline_ready else cross
        discussion = (
            percentile_rank(prepared["raw_posts"], baseline["raw_posts"]) * 0.40
            + percentile_rank(prepared["raw_comments"], baseline["raw_comments"]) * 0.25
            + percentile_rank(prepared["raw_reads_replies"], baseline["raw_reads_replies"]) * 0.20
            + percentile_rank(prepared["raw_participants"], baseline["raw_participants"]) * 0.15
        )
        active_sources = len({row["source_id"] for row in prepared["nonspam"]})
        participant_score = percentile_rank(prepared["raw_participants"], baseline["raw_participants"])
        propagation = propagation_breadth(active_sources, len(source_types), participant_score, cross_source_cluster_ratio(prepared["nonspam"]))
        comment_newbie_ratio = (
            sum(float(row.get("newbie_score") or 0) >= 20 for row in prepared["comments"]) / len(prepared["comments"]) * 100
            if prepared["comments"] else 0.0
        )
        emotion_concentration = mean(float(row.get("sentiment_extreme") or 0) for row in prepared["comments"]) if prepared["comments"] else 0.0
        resonance = (
            percentile_rank(prepared["comment_volume"], baseline["comment_volume"]) * 0.50
            + comment_newbie_ratio * 0.30
            + emotion_concentration * 0.20
        )
        current_counts = {"posts": prepared["raw_posts"], "comments": prepared["raw_comments"], "participants": prepared["raw_participants"]}
        acceleration = acceleration_score(current_counts, prepared["previous"])
        llm_entities = [row for row in threads if float(row.get("newbie_score") or 0) >= 20]
        llm_entities.extend(comment for row in threads for comment in row.get("final_comments", []))
        llm_coverage = sum(bool(row.get("llm_used")) for row in llm_entities) / len(llm_entities) if llm_entities else 0.0
        source_states = self.store.source_states(str(topic["id"]))
        warnings: list[str] = []
        if not aggregate["sample_ready"]:
            warnings.append("最近24小时有效线程不足20条")
        if not aggregate["source_ready"]:
            warnings.append("至少需要题材股吧和2只热门股股吧有效")
        failed_sources = [row for row in source_states if row["status"] != "ok"]
        if failed_sources:
            warnings.append(f"{len(failed_sources)}个来源采集异常，已保留最后有效数据")
        if llm_entities and llm_coverage < 0.8:
            warnings.append("候选内容LLM覆盖不足80%，未完成部分使用规则分")
        ready = aggregate["data_status"] == "ready"
        provisional_heat = comprehensive_heat(float(discussion), propagation, float(aggregate["mom_index"]), float(resonance), acceleration)
        summary = _summary(float(provisional_heat), float(aggregate["mom_index"]), float(aggregate["greed_index"]), float(aggregate["fear_index"]))
        payload = {
            "topic_id": str(topic["id"]),
            "topic_name": str(topic["name"]),
            "board_code": str(topic["board_code"]),
            "method_version": METHOD_VERSION,
            "data_status": "ready" if ready else "insufficient",
            "source_status": "partial" if failed_sources else "ok",
            "baseline_state": "ready" if baseline_ready else "cold_start",
            "coverage": float(aggregate["coverage"]),
            "sample_count": int(aggregate["sample_count"]),
            "llm_coverage": round(llm_coverage, 4),
            "mom_index": float(aggregate["mom_index"]) if ready else None,
            "buy_index": float(aggregate["buy_index"]) if ready else None,
            "sell_index": float(aggregate["sell_index"]) if ready else None,
            "greed_index": float(aggregate["greed_index"]) if ready else None,
            "fear_index": float(aggregate["fear_index"]) if ready else None,
            "discussion_heat": round(float(discussion), 2),
            "propagation_breadth": propagation,
            "comment_resonance": round(float(resonance), 2),
            "acceleration": acceleration,
            "comprehensive_heat": provisional_heat if ready else None,
            "provisional_comprehensive_heat": provisional_heat,
            "raw_posts": prepared["raw_posts"],
            "raw_comments": prepared["raw_comments"],
            "raw_reads_replies": prepared["raw_reads_replies"],
            "raw_participants": prepared["raw_participants"],
            "comment_volume": prepared["comment_volume"],
            "valid_board_sources": aggregate["valid_board_sources"],
            "valid_stock_sources": aggregate["valid_stock_sources"],
            "comment_weight_cap": comment_weight(len(prepared["comments"])),
            "summary": summary,
            "warnings": warnings,
            "updated_at": now.isoformat(timespec="seconds"),
        }
        return payload

    def rollup_weekly(self, week_start: str | None = None, finalized: bool = False) -> dict[str, Any]:
        start = _week_start(week_start)
        topics = self._topics(None)
        if not topics:
            return self._envelope({"week_start": start, "snapshots": []}, coverage=0, sample_count=0, warnings=["无观察目标"])
        rows: list[dict[str, Any]] = []
        for topic in topics:
            latest = self.store.latest_snapshot(str(topic["id"]))
            if not latest:
                continue
            payload = {**latest, "week_start": start, "finalized": finalized}
            self.store.save_weekly_snapshot(str(topic["id"]), start, payload, finalized)
            rows.append(payload)
        return self._envelope({"week_start": start, "snapshots": rows}, coverage=1 if rows else 0, sample_count=len(rows))

    def overview(self, week: str | None = None, limit: int = 10) -> dict[str, Any]:
        week_start = _week_start(week)
        current_week_start = _week_start(None)
        previous_start = (datetime.fromisoformat(week_start) - timedelta(days=7)).date().isoformat()
        rows: list[dict[str, Any]] = []
        for topic in self.store.list_topics(enabled_only=False):
            if week_start == current_week_start:
                current = self.store.latest_snapshot(str(topic["id"])) or self.store.weekly_snapshot(str(topic["id"]), week_start)
            else:
                current = self.store.weekly_snapshot(str(topic["id"]), week_start)
            if not current:
                current = {
                    "topic_id": topic["id"], "topic_name": topic["name"], "data_status": "empty", "coverage": 0,
                    "sample_count": 0, "llm_coverage": 0, "warnings": ["尚无采集快照"], "updated_at": None,
                }
            previous = self.store.weekly_snapshot(str(topic["id"]), previous_start)
            current_score = current.get("comprehensive_heat")
            previous_score = previous.get("comprehensive_heat") if previous else None
            rows.append(
                {
                    **current,
                    "topic_id": str(topic["id"]),
                    "topic_name": str(topic["name"]),
                    "board_code": str(topic["board_code"]),
                    "enabled": bool(topic["enabled"]),
                    "week_change": round(float(current_score) - float(previous_score), 2) if current_score is not None and previous_score is not None else None,
                    "stage": _stage(current_score) if topic["enabled"] else "已暂停",
                }
            )
        rows.sort(
            key=lambda row: (
                bool(row.get("enabled")),
                row.get("comprehensive_heat") is not None,
                float(row.get("comprehensive_heat") or -1),
            ),
            reverse=True,
        )
        selected = rows[: max(1, min(limit, 20))]
        active_selected = [row for row in selected if row.get("enabled", True)]
        for rank, row in enumerate(active_selected, start=1):
            row["rank"] = rank
        ready = [row for row in active_selected if row.get("data_status") == "ready"]
        return self._envelope(
            {"week_start": week_start, "items": selected, "total_topics": len(rows), "ready_topics": len(ready)},
            coverage=len(ready) / len(rows) if rows else 0,
            sample_count=sum(int(row.get("sample_count") or 0) for row in active_selected),
            llm_coverage=mean(float(row.get("llm_coverage") or 0) for row in active_selected) if active_selected else 0,
            warnings=[] if rows else ["尚未添加题材"],
        )

    def topic_detail(self, topic_id: str, window: str = "8w") -> dict[str, Any]:
        topic = self.store.get_topic(topic_id)
        if not topic:
            raise KeyError(topic_id)
        weeks = 8
        if window.endswith("w") and window[:-1].isdigit():
            weeks = max(1, min(52, int(window[:-1])))
        snapshot = self.store.latest_snapshot(topic_id)
        trend = self._weekly_trend(topic_id, weeks)
        membership = self.store.latest_membership(topic_id)
        hot_members = [row for row in membership if str(row.get("source_type")) == "stock"]
        sources = _source_health_rows(self.store.source_states(topic_id))
        evidence = self.store.list_evidence(topic_id, limit=30)
        comment_total = int(self.store.list_comments(topic_id, limit=1)["total"])
        warnings = list((snapshot or {}).get("warnings") or [])
        if not snapshot:
            warnings.append("尚无快照，请先执行成员更新和采集")
        data = {
            "topic": topic,
            "snapshot": snapshot,
            "trend": trend,
            "members": membership,
            "hot_members": hot_members,
            "source_states": sources,
            "evidence": evidence,
            "comment_total": comment_total,
        }
        result = self._envelope(
            data,
            coverage=float((snapshot or {}).get("coverage") or 0),
            sample_count=int((snapshot or {}).get("sample_count") or 0),
            llm_coverage=float((snapshot or {}).get("llm_coverage") or 0),
            warnings=warnings,
            updated_at=(snapshot or {}).get("updated_at"),
        )
        if snapshot:
            result["source_status"] = snapshot.get("source_status") or result["source_status"]
        return result

    def _weekly_trend(self, topic_id: str, weeks: int) -> list[dict[str, Any]]:
        history = self.store.snapshot_history(topic_id, datetime.now() - timedelta(weeks=weeks))
        weekly: dict[str, dict[str, Any]] = {}
        for row in history:
            timestamp = str(row.get("snapshot_at") or row.get("updated_at") or "")
            week_start = str(row.get("week_start") or "")[:10]
            if not week_start:
                try:
                    parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).replace(tzinfo=None)
                    week_start = (parsed - timedelta(days=parsed.weekday())).date().isoformat()
                except ValueError:
                    continue
            previous = weekly.get(week_start)
            previous_timestamp = str((previous or {}).get("snapshot_at") or (previous or {}).get("updated_at") or "")
            if previous is None or timestamp >= previous_timestamp:
                item = dict(row)
                item["week_start"] = week_start
                item["updated_at"] = timestamp
                weekly[week_start] = item
        return [weekly[key] for key in sorted(weekly)[-weeks:]]

    def evidence(self, topic_id: str | None, limit: int = 50, offset: int = 0) -> dict[str, Any]:
        rows = self.store.list_evidence(topic_id, limit, offset)
        total = self.store.count_evidence(topic_id)
        return self._envelope({"items": rows, "limit": limit, "offset": offset, "total": total}, coverage=1 if rows else 0, sample_count=total)

    def comments(self, topic_id: str, page: int = 1, page_size: int = 30) -> dict[str, Any]:
        normalized_page = max(1, page)
        normalized_size = max(1, min(page_size, 100))
        result = self.store.list_comments(topic_id, normalized_size, (normalized_page - 1) * normalized_size)
        total = int(result["total"])
        total_pages = (total + normalized_size - 1) // normalized_size if total else 0
        return self._envelope(
            {
                "items": result["items"],
                "total": total,
                "page": normalized_page,
                "page_size": normalized_size,
                "total_pages": total_pages,
            },
            coverage=1 if result["items"] else 0,
            sample_count=total,
        )

    def runs(self, limit: int = 100) -> dict[str, Any]:
        rows = self.store.list_runs(limit)
        return self._envelope({"items": rows}, coverage=1 if rows else 0, sample_count=len(rows))

    def refresh(self, mode: str = "all", topic_ids: list[str] | None = None) -> dict[str, Any]:
        normalized = mode.strip().lower()
        if normalized == "membership":
            return self.refresh_memberships(topic_ids, force=True)
        if normalized == "collect":
            return self.collect(topic_ids)
        if normalized == "llm":
            return self.process_llm_queue()
        if normalized == "snapshot":
            return self.refresh_snapshots(topic_ids)
        if normalized == "weekly":
            return self.rollup_weekly()
        if normalized != "all":
            raise ValueError("mode 必须为 all/membership/collect/llm/snapshot/weekly")
        no_observation = not self._topics(topic_ids)
        results = {
            # 普通刷新不清除东方财富验证页停源标记，避免立即重复触发同一来源保护。
            # 需要人工确认来源已恢复时，再单独执行 membership 模式重置。
            "membership": self.refresh_memberships(topic_ids, force=False),
            "collect": self.collect(topic_ids),
            "llm": self.process_llm_queue(),
            "weekly": self.rollup_weekly(),
        }
        return self._envelope(
            {"results": results},
            coverage=1,
            sample_count=0,
            warnings=["无观察目标"] if no_observation else [],
        )

    def cleanup(self) -> dict[str, Any]:
        result = self.store.cleanup_raw()
        return self._envelope({"deleted": result}, coverage=1, sample_count=sum(result.values()))

    def _topics(self, topic_ids: list[str] | None) -> list[dict[str, Any]]:
        topics = self.store.list_topics(enabled_only=True)
        if topic_ids:
            selected = set(topic_ids)
            topics = [topic for topic in topics if str(topic["id"]) in selected]
        return topics

    @staticmethod
    def _envelope(
        data: dict[str, Any],
        *,
        coverage: float,
        sample_count: int,
        llm_coverage: float = 0,
        warnings: list[str] | None = None,
        updated_at: str | None = None,
    ) -> dict[str, Any]:
        return {
            **data,
            "method_version": METHOD_VERSION,
            "data_status": "ready" if sample_count else "empty",
            "source_status": "ok",
            "coverage": round(float(coverage), 4),
            "sample_count": int(sample_count),
            "llm_coverage": round(float(llm_coverage), 4),
            "updated_at": updated_at or datetime.now().isoformat(timespec="seconds"),
            "warnings": warnings or [],
        }

    def _run_result(self, run_id: str, status: str, details: list[dict[str, Any]]) -> dict[str, Any]:
        return self._envelope({"run_id": run_id, "run_status": status, "details": details}, coverage=1 if status == "success" else 0.5 if status == "partial" else 0, sample_count=0)


@lru_cache(maxsize=1)
def get_mom_index_service() -> MomIndexService:
    return MomIndexService()


def _number(value: Any) -> float:
    try:
        result = float(value)
        return result if math.isfinite(result) else 0.0
    except (TypeError, ValueError):
        return 0.0


def _run_status(total: int, success: int, partial: int = 0) -> str:
    if total == 0 or success == total:
        return "success"
    if success or partial:
        return "partial"
    return "failed"


def _safe_error(exc: Exception) -> str:
    return f"{type(exc).__name__}: {str(exc)}"[:500]


def _clean_text(*values: Any) -> str:
    for value in values:
        text = strip_html(str(value or "")).strip()
        if text:
            return text
    return ""


def _week_start(value: str | None) -> str:
    if value:
        parsed = datetime.fromisoformat(value[:10])
    else:
        parsed = datetime.now()
    return (parsed - timedelta(days=parsed.weekday())).date().isoformat()


def _stage(score: Any) -> str:
    if score is None:
        return "样本不足"
    value = float(score)
    if value >= 75:
        return "舆论沸腾"
    if value >= 60:
        return "快速发酵"
    if value >= 40:
        return "扩散升温"
    if value >= 20:
        return "常态讨论"
    return "低位观察"


def _summary(heat: float, mom: float, greed: float, fear: float) -> str:
    direction = "追涨占优" if greed >= fear + 10 else "恐慌占优" if fear >= greed + 10 else "情绪分化"
    return f"{_stage(heat)}，宝妈指数{mom:.1f}，{direction}。仅作散户讨论观察，不进入交易模型。"


def _quiet_hours(now: datetime | None = None, config: MomIndexConfig | None = None) -> bool:
    settings = config or get_settings().mom_index
    if not settings.quiet_hours_enabled:
        return False
    current = now or datetime.now()
    start = int(settings.quiet_start_hour)
    end = int(settings.quiet_end_hour)
    if start == end:
        return True
    if start < end:
        return start <= current.hour < end
    return current.hour >= start or current.hour < end


def _topic_gap_seconds(topic_count: int, config: MomIndexConfig | None = None) -> float:
    settings = config or get_settings().mom_index
    count = max(1, int(topic_count))
    return min(settings.topic_gap_max_seconds, settings.topic_gap_base_seconds + count * settings.topic_gap_per_topic_seconds)


def _source_gap_seconds(topic_count: int, source_count: int, config: MomIndexConfig | None = None) -> float:
    settings = config or get_settings().mom_index
    topics = max(1, int(topic_count))
    sources = max(1, int(source_count))
    return min(
        settings.source_gap_max_seconds,
        settings.source_gap_base_seconds
        + topics * settings.source_gap_per_topic_seconds
        + sources * settings.source_gap_per_source_seconds,
    )


def _human_delay(base: float, config: MomIndexConfig | None = None) -> float:
    settings = config or get_settings().mom_index
    delay = max(0.0, float(base)) + _random_between(settings.human_jitter_min_seconds, settings.human_jitter_max_seconds)
    if random.random() < settings.human_pause_probability:
        delay += _random_between(settings.human_pause_min_seconds, settings.human_pause_max_seconds)
    return delay


def _source_recovery_due(state: dict[str, Any], attempted_count: int, config: MomIndexConfig | None = None, now: datetime | None = None) -> bool:
    settings = config or get_settings().mom_index
    if not settings.auto_recovery_enabled:
        return False
    if attempted_count >= settings.auto_recovery_max_sources_per_topic:
        return False
    last_attempt = _coerce_datetime(state.get("last_attempt_at"))
    if not last_attempt:
        return True
    current = now or datetime.now()
    return current - last_attempt >= timedelta(minutes=_source_recovery_cooldown_minutes(state, settings))


def _source_recovery_cooldown_minutes(state: dict[str, Any], config: MomIndexConfig | None = None) -> int:
    settings = config or get_settings().mom_index
    failures = max(0, int(state.get("consecutive_failures") or 0))
    multiplier = min(8, 2 ** max(0, failures - 1))
    return int(min(settings.auto_recovery_max_cooldown_minutes, settings.auto_recovery_cooldown_minutes * multiplier))


def _source_next_recovery_at(state: dict[str, Any], config: MomIndexConfig | None = None, now: datetime | None = None) -> str | None:
    settings = config or get_settings().mom_index
    if not settings.auto_recovery_enabled:
        return None
    if not bool(state.get("validation_blocked")):
        return None
    current = now or datetime.now()
    last_attempt = _coerce_datetime(state.get("last_attempt_at"))
    if not last_attempt:
        return current.isoformat(timespec="seconds")
    return (last_attempt + timedelta(minutes=_source_recovery_cooldown_minutes(state, settings))).isoformat(timespec="seconds")


def _source_health_rows(rows: list[dict[str, Any]], config: MomIndexConfig | None = None, now: datetime | None = None) -> list[dict[str, Any]]:
    return [{**row, "next_recovery_at": _source_next_recovery_at(row, config, now)} for row in rows]


def _coerce_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _sleep(seconds: float) -> None:
    if seconds > 0:
        time.sleep(seconds)


def _random_between(left: float, right: float) -> float:
    low = min(float(left), float(right))
    high = max(float(left), float(right))
    return random.uniform(low, high) if high > low else low
