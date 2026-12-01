from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from .service import get_mom_index_service

router = APIRouter(prefix="/api/mom-index", tags=["mom-index"])


class TopicCreate(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    board_code: str = Field(min_length=4, max_length=20)
    board_name: str = Field(min_length=1, max_length=60)
    aliases: list[str] = Field(default_factory=list, max_length=20)


class TopicUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    enabled: bool | None = None


class RefreshRequest(BaseModel):
    mode: str = "all"
    topic_ids: list[str] | None = None


@router.get("/overview")
def overview(week: str | None = None, limit: int = Query(default=10, ge=1, le=20)) -> dict[str, Any]:
    return get_mom_index_service().overview(week, limit)


@router.get("/topics/search")
def search_topics(q: str = Query(min_length=1, max_length=120)) -> dict[str, Any]:
    try:
        return get_mom_index_service().search_topics(q)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"题材搜索失败：{type(exc).__name__}") from exc


@router.post("/topics")
def add_topic(payload: TopicCreate) -> dict[str, Any]:
    try:
        return get_mom_index_service().add_topic(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"题材添加失败：{type(exc).__name__}") from exc


@router.patch("/topics/{topic_id}")
def update_topic(topic_id: str, payload: TopicUpdate) -> dict[str, Any]:
    try:
        return get_mom_index_service().update_topic(topic_id, payload.model_dump(exclude_unset=True))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="topic_not_found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/topics/{topic_id}")
def delete_topic(topic_id: str) -> dict[str, Any]:
    try:
        return get_mom_index_service().disable_topic(topic_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="topic_not_found") from exc


@router.get("/topics/{topic_id}")
def topic_detail(topic_id: str, window: str = Query(default="8w", pattern=r"^\d{1,2}w$")) -> dict[str, Any]:
    try:
        return get_mom_index_service().topic_detail(topic_id, window)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="topic_not_found") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"题材详情暂不可用：{type(exc).__name__}") from exc


@router.get("/topics/{topic_id}/evidence")
def topic_evidence(
    topic_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    if not get_mom_index_service().store.get_topic(topic_id):
        raise HTTPException(status_code=404, detail="topic_not_found")
    return get_mom_index_service().evidence(topic_id, limit, offset)


@router.get("/topics/{topic_id}/comments")
def topic_comments(
    topic_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=30, ge=1, le=100),
) -> dict[str, Any]:
    if not get_mom_index_service().store.get_topic(topic_id):
        raise HTTPException(status_code=404, detail="topic_not_found")
    try:
        return get_mom_index_service().comments(topic_id, page, page_size)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"评论记录暂不可用：{type(exc).__name__}") from exc


@router.post("/refresh")
def refresh(payload: RefreshRequest | None = None) -> dict[str, Any]:
    request = payload or RefreshRequest()
    try:
        return get_mom_index_service().refresh(request.mode, request.topic_ids)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"宝妈指数刷新失败：{type(exc).__name__}") from exc


@router.get("/runs")
def runs(limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
    return get_mom_index_service().runs(limit)
