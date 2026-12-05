"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None
    values: dict[str, Any] = Field(default_factory=dict)


class CorrectPayload(BaseModel):
    """人工复核补充证据/更正意见：values 为要更新的复核字段。"""

    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class AdoptCredentialPayload(BaseModel):
    """报告草稿采用一份复核签字凭据；三种定位方式任选其一。"""

    review_id: int | str | None = None
    复核编号: str | None = None
    凭据编号: str | None = None
    意见方: str | None = None
    remark: str | None = None


class RecheckPayload(BaseModel):
    """对报告上的单个采用项重新核对（重开复核后逐项办理）。"""

    review_id: int | str | None = None
    意见方: str | None = None
    remark: str | None = None
