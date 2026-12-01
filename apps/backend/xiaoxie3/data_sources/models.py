from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


DataSourceStatus = Literal["可用", "部分可用", "回退", "缺凭证", "过期", "不可用", "未验证", "不支持"]
Confidence = Literal["高", "中", "低"]


class DataSourceError(RuntimeError):
    pass


class MissingCredentialError(DataSourceError):
    pass


class DataSourceMetadata(BaseModel):
    updated_at: datetime = Field(default_factory=datetime.now)
    data_date: str | None = None
    cache_hit: bool = False
    cache_age_seconds: int | None = None
    endpoint: str = ""
    endpoint_family: str = ""
    is_fallback: bool = False
    confidence: Confidence = "中"
    warnings: list[str] = Field(default_factory=list)


class DataSourceFields(BaseModel):
    required: list[str] = Field(default_factory=list)
    present: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    raw_summary: list[str] = Field(default_factory=list)


class DataResult(BaseModel):
    data_id: str
    status: DataSourceStatus
    source: str
    message: str = ""
    data: Any = None
    metadata: DataSourceMetadata = Field(default_factory=DataSourceMetadata)
    fields: DataSourceFields = Field(default_factory=DataSourceFields)
    evidence_summary: str = ""
    error: str | None = None


@dataclass
class DataSourceResult:
    data_id: str
    status: str
    source: str
    message: str
    evidence_summary: str = ""
    field_status: list[str] = field(default_factory=list)
    data: Any = None

    @classmethod
    def from_data_result(cls, result: DataResult) -> "DataSourceResult":
        status = result.status
        if status in {"回退", "过期"}:
            status = "部分可用"
        elif status == "不支持":
            status = "不可用"
        fields = result.fields.present or result.fields.required
        evidence = result.evidence_summary or result.message
        if result.metadata.cache_hit and result.metadata.cache_age_seconds is not None:
            evidence = f"{evidence} 缓存年龄 {result.metadata.cache_age_seconds} 秒。".strip()
        if result.metadata.warnings:
            evidence = f"{evidence} {'；'.join(result.metadata.warnings)}".strip()
        return cls(
            data_id=result.data_id,
            status=status,
            source=result.source,
            message=result.message,
            evidence_summary=evidence,
            field_status=fields,
            data=result.data,
        )


@dataclass(frozen=True)
class DataSourcePolicy:
    ttl_seconds: int | None = None
    allow_fallback: bool = True
    archive: bool = True
